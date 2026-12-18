"""Runs simulations on a worker thread so the window stays responsive."""

from __future__ import annotations

import threading
import time
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from nervus.core import ModelError, NervusError, SimulationSettings
from nervus.gui.controllers.editor_controller import EditorController
from nervus.gui.models.diagram_model import DiagramModel
from nervus.gui.models.simulation_model import SimulationModel, SimulationState
from nervus.gui.threads import delete_when_finished
from nervus.sim import CompiledModel, SimResult, compile_diagram, simulate


class _Worker(QObject):
    progress = Signal(float)
    partial = Signal(object)  # SimResult with the Scope signals so far
    finished = Signal(object)  # SimResult
    failed = Signal(str, tuple)

    def __init__(self, model: CompiledModel, settings: SimulationSettings, stop: threading.Event) -> None:
        super().__init__()
        self.model, self.settings, self.stop = model, settings, stop
        self._last_emit = 0.0

    def _on_progress(self, t: float) -> None:
        now = time.monotonic()
        if now - self._last_emit > 0.05:  # at most 20 updates per second
            self._last_emit = now
            span = self.settings.t_final - self.settings.t_start
            self.progress.emit((t - self.settings.t_start) / span if span > 0 else 1.0)

    @Slot()
    def run(self) -> None:
        try:
            result = simulate(
                self.model,
                settings=self.settings,
                progress=self._on_progress,
                should_stop=self.stop.is_set,
                live=self.partial.emit,
            )
        except (NervusError, ValueError) as exc:
            blocks = getattr(exc, "blocks", ())
            self.failed.emit(str(exc), tuple(blocks))
        except Exception as exc:  # a bug in a block or user code; report rather than crash the GUI
            self.failed.emit(f"Unexpected error: {exc}\n\n{traceback.format_exc()}", ())
        else:
            self.finished.emit(result)


class SimulationController(QObject):
    profiled = Signal(object)  # nervus.profiler.Profile, after a Profile Run

    def __init__(
        self,
        diagram_model: DiagramModel,
        sim_model: SimulationModel,
        editor: EditorController,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.diagram_model = diagram_model
        self.sim_model = sim_model
        self.editor = editor
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._stop = threading.Event()
        self._note = ""
        self._profiler: Any = None
        """Times the blocks during a Profile Run (None in a normal run)."""
        self.busy_reason: Callable[[], str] = lambda: ""
        """Why a run cannot start now ("" when it can): the main window says when the Test Manager is running
        tests on the same blocks."""
        diagram_model.diagramReset.connect(lambda: sim_model.set_result(None))

    @property
    def is_running(self) -> bool:
        return self.sim_model.is_running

    def run(self, profile: bool = False) -> bool:
        """Compile the diagram and start simulating. Returns False if compilation failed, or a run cannot start
        now (:attr:`busy_reason`, given as the error). *profile*: measure the time of each block (a normal run, not
        accelerated); :attr:`profiled` gives the :class:`nervus.profiler.Profile` at the end."""
        if self.is_running:
            return False
        reason = self.busy_reason()
        if reason:  # the Test Manager's worker simulates these blocks: compiling would change them under it
            self.sim_model.set_error(reason)
            return False
        try:
            # Compile on the GUI thread: it touches the blocks, which only this thread may change.
            compiled = compile_diagram(self.diagram_model.root)
        except ModelError as exc:
            self.sim_model.set_error(str(exc), exc.blocks)
            self.sim_model.set_state(SimulationState.FAILED)
            return False
        settings = SimulationSettings(**self.diagram_model.root.settings.to_dict())
        if profile:
            from dataclasses import replace

            from nervus.profiler import Profiler

            settings = replace(settings, mode="normal")
            self._profiler = Profiler(compiled)
        self._note, self.sim_model.note = self.sim_model.note, ""
        self._stop.clear()
        self.editor.set_editing_enabled(False)
        self.sim_model.set_error("")
        self.sim_model.set_state(SimulationState.RUNNING)
        self.sim_model.set_progress(0.0)

        thread = QThread(self)
        worker = _Worker(compiled, settings, self._stop)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self.sim_model.set_progress)
        worker.partial.connect(self.sim_model.set_live_result)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        # Direct: quit() is thread-safe, and a queued call would never run while the GUI thread waits in wait().
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.failed.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(self._thread_finished)  # queued: runs here, before the thread is deleted
        delete_when_finished(thread, worker, delete_thread=True)  # not deleteLater: see nervus.gui.threads
        self._thread, self._worker = thread, worker
        if self._profiler is not None:
            self._profiler.start()
        thread.start()
        return True

    def stop(self) -> None:
        if self.is_running:
            self._stop.set()

    def wait(self, timeout_ms: int = 30000) -> None:
        """Block until the current run ends (used by tests and on application exit)."""
        if self._thread is not None:
            self._thread.wait(timeout_ms)

    @Slot()
    def _thread_finished(self) -> None:
        if self._thread is not None and self._thread is self.sender():
            self._thread, self._worker = None, None

    def _end_profile(self) -> Any:
        profiler, self._profiler = self._profiler, None
        if profiler is None:
            return None
        profiler.stop()
        return profiler.result()

    @Slot(object)
    def _on_finished(self, result: SimResult) -> None:
        measured = self._end_profile()
        self.editor.set_editing_enabled(True)
        self.sim_model.set_progress(1.0)
        self.sim_model.add_run(result, note=self._note)  # first, so the Scopes find the run of the result
        self.sim_model.set_result(result)
        stopped = result.stats is not None and result.stats.stopped_early
        self.sim_model.set_state(SimulationState.STOPPED if stopped else SimulationState.FINISHED)
        if measured is not None:
            self.profiled.emit(measured)

    @Slot(str, tuple)
    def _on_failed(self, message: str, blocks: tuple[str, ...]) -> None:
        self._end_profile()
        self.editor.set_editing_enabled(True)
        self.sim_model.set_error(message, blocks)
        self.sim_model.set_state(SimulationState.FAILED)


__all__ = ["SimulationController"]
