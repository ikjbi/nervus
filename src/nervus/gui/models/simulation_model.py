"""Qt model holding the state and result of the latest simulation run."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import QObject, Signal

from nervus.sim import SimResult


class SimulationState(Enum):
    IDLE = "idle"
    RUNNING = "running"
    FINISHED = "finished"
    STOPPED = "stopped"
    FAILED = "failed"


MAX_RUNS = 20


@dataclass
class Run:
    label: str
    result: SimResult
    path: str | None = None
    """The file it was loaded from (a log, a result, a measurement); None for a simulation."""
    dbc: str | None = None
    note: str = ""
    """What was changed for this run (*Kp = 120*), when the Tune panel ran it."""


class SimulationModel(QObject):
    stateChanged = Signal(object)  # SimulationState
    runsChanged = Signal()
    progressChanged = Signal(float)  # fraction 0..1
    resultChanged = Signal(object)  # SimResult | None
    liveResult = Signal(object)  # SimResult: the Scope signals so far, while a simulation runs
    errorOccurred = Signal(str, tuple)  # message, block names
    showEarlierChanged = Signal(bool)  # Scopes show the runs before the latest one, faded
    referenceChanged = Signal(object)  # Run | None: the run pinned in every Scope, dashed

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = SimulationState.IDLE
        self._result: SimResult | None = None
        self._error: str = ""
        self.runs: list[Run] = []
        """Recent results (newest last), for the Data Inspector."""
        self._counter = 0
        self._show_earlier = False
        self.reference: Run | None = None
        """The run pinned in every Scope (drawn dashed), to compare the next runs with."""
        self.note = ""
        """What the next simulation run changes (the Tune panel sets it); the run keeps it as :attr:`Run.note`."""

    @property
    def state(self) -> SimulationState:
        return self._state

    @property
    def result(self) -> SimResult | None:
        return self._result

    @property
    def error(self) -> str:
        return self._error

    @property
    def is_running(self) -> bool:
        return self._state is SimulationState.RUNNING

    @property
    def show_earlier(self) -> bool:
        """Whether every Scope also draws the runs before the latest one, faded (to compare tuned values)."""
        return self._show_earlier

    def set_show_earlier(self, show: bool) -> None:
        if show != self._show_earlier:
            self._show_earlier = show
            self.showEarlierChanged.emit(show)

    def set_state(self, state: SimulationState) -> None:
        if state is not self._state:
            self._state = state
            self.stateChanged.emit(state)

    def set_progress(self, fraction: float) -> None:
        self.progressChanged.emit(max(0.0, min(1.0, fraction)))

    def set_result(self, result: SimResult | None) -> None:
        self._result = result
        if result is None:  # a new model: its Scopes have nothing to compare with
            self.set_reference(None)
        self.resultChanged.emit(result)

    def set_live_result(self, partial: SimResult) -> None:
        """Scope signals logged so far by a running simulation (not stored; the final result follows)."""
        if self.is_running:
            self.liveResult.emit(partial)

    def set_reference(self, run: Run | None) -> None:
        if run is not self.reference:
            self.reference = run
            self.referenceChanged.emit(run)

    def run_of(self, result: SimResult | None) -> Run | None:
        """The run in the list whose result is *result*."""
        return None if result is None else next((r for r in reversed(self.runs) if r.result is result), None)

    def add_run(self, result: SimResult, label: str | None = None, note: str = "") -> Run:
        self._counter += 1
        run = Run(label or f"Run {self._counter}", result, note=note)
        self.runs.append(run)
        del self.runs[:-MAX_RUNS]
        self.runsChanged.emit()
        return run

    def remove_run(self, run: Run) -> None:
        if run in self.runs:
            self.runs.remove(run)
            self.runsChanged.emit()

    def clear_runs(self) -> None:
        self.runs.clear()
        self.runsChanged.emit()

    def set_error(self, message: str, blocks: tuple[str, ...] = ()) -> None:
        self._error = message
        self.errorOccurred.emit(message, blocks)
