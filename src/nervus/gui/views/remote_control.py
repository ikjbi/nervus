"""The Calibration window under remote control (see :mod:`nervus.remote`): *Experiment ▾ ▸ Remote control…* starts
the HTTP interface, shows its address and token, and an example. Every request is carried out in the window, on
its own thread, as if it were done by hand."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class _GuiCall(QObject):
    """Runs a function on the GUI thread and waits for it (from the server's thread)."""

    call = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(self._run, Qt.ConnectionType.BlockingQueuedConnection)

    def _run(self, job: Any) -> None:
        fn, box = job
        try:
            box["value"] = fn()
        except Exception as exc:  # handed to the server's thread, which answers with it
            box["error"] = exc

    def __call__(self, fn: Callable[[], Any]) -> Any:
        if threading.current_thread() is threading.main_thread():
            return fn()
        box: dict[str, Any] = {}
        self.call.emit((fn, box))
        if "error" in box:
            raise box["error"]
        return box.get("value")


class CalibrationRemote:
    """The requests of :mod:`nervus.remote` on a Calibration window."""

    def __init__(self, window: Any) -> None:
        self.w = window
        self.gui = _GuiCall()

    def _a2l(self) -> Any:
        if self.w.a2l is None:
            raise RuntimeError("no A2L file loaded in the Calibration window")
        return self.w.a2l

    def status(self) -> dict[str, Any]:
        def get() -> dict[str, Any]:
            a2l = self.w.a2l
            return {"connected": self.w.master is not None, "target": self.w.target.currentText(),
                    "a2l": getattr(a2l, "path", "") if a2l is not None else "", "writes": self.w.allow_writes.isChecked(),
                    "recording": self.w.recording is not None, "measured": list(self.w.watched)}  # fmt: skip

        return self.gui(get)

    def characteristics(self) -> list[str]:
        return self.gui(lambda: sorted(self._a2l().characteristics))

    def read(self, name: str) -> Any:
        def get() -> Any:
            self._a2l().characteristics[name]  # KeyError: 404
            return self.w.read(name)

        return self.gui(get)

    def write(self, name: str, body: dict[str, Any]) -> Any:
        def put() -> Any:
            a2l = self._a2l()
            c = a2l.characteristics[name]
            if self.w.master is None:
                raise RuntimeError("not connected")
            if not self.w.allow_writes.isChecked():
                raise PermissionError("writes are off: tick Allow writes in the Calibration window")
            if not a2l.writable(c.address, c.size(a2l)):
                raise PermissionError(f"{name} is not in a calibration memory segment")
            if "values" in body:
                if not self.w.write_values(name, list(body["values"]), f"{name}: written remotely", force=False):
                    raise PermissionError(self.w.status.text() or f"{name} was not written")
            elif "value" in body:
                self.w.write(name, float(body["value"]), int(body.get("row", 0)), int(body.get("column", 0)))
            else:
                raise ValueError('send {"value": ...} or {"values": [...]}')
            return self.w.read(name)

        return self.gui(put)

    def measurements(self) -> dict[str, Any]:
        return self.gui(lambda: {"names": sorted(self._a2l().measurements), "measured": list(self.w.watched)})

    def measure(self, names: list[str]) -> list[str]:
        def put() -> list[str]:
            known = self._a2l().measurements
            missing = [n for n in names if n not in known]
            if missing:
                raise KeyError(", ".join(missing))
            self.w.watch(names)
            return list(self.w.watched)

        return self.gui(put)

    def value(self, name: str) -> float | None:
        def get() -> float | None:
            if name not in self._a2l().measurements:
                raise KeyError(name)
            if name not in self.w.watched:
                raise ValueError(f"{name} is not measured: PUT /api/measurements first")
            return self.w.value(name)

        return self.gui(get)

    def record(self, on: bool, path: str | None) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            if self.w.master is None:
                raise RuntimeError("not connected")
            self.w.record_to = path or ""
            try:
                self.w.record_btn.setChecked(on)
            finally:
                self.w.record_to = None
            return {"recording": self.w.recording is not None, "saved": path if (path and not on) else None}

        return self.gui(go)


class RemoteDialog(QDialog):
    """Start and stop the remote interface of a Calibration window."""

    def __init__(self, window: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent or window)
        self.w = window
        self.setWindowTitle("Remote control")
        self.port = QSpinBox()
        self.port.setRange(0, 65535)
        self.port.setValue(8765)
        self.port.setSpecialValueText("any free port")
        self.start_button = QPushButton("Start")
        self.start_button.clicked.connect(self.toggle)
        copy = QPushButton("Copy the token")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.w.remote.token) if self.w.remote else None)
        self.address = QLabel("Not running.")
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.example = QPlainTextEdit()
        self.example.setReadOnly(True)
        self.example.setMinimumHeight(130)
        note = QLabel("Test automation reads and writes characteristics, chooses measurements and records, through "
                      "HTTP and JSON. Only this computer can connect, and only with the token. Writes follow this "
                      "window's rules: Allow writes must be ticked here, the A2L limits hold, and large steps are "
                      "refused.")  # fmt: skip
        note.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(QLabel("Port"))
        row.addWidget(self.port)
        row.addWidget(self.start_button)
        row.addWidget(copy)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addLayout(row)
        layout.addWidget(self.address)
        layout.addWidget(self.example)
        self.resize(640, 360)
        self._show_state()

    def toggle(self) -> None:
        if self.w.remote is None:
            self.w.start_remote(self.port.value())
        else:
            self.w.stop_remote()
        self._show_state()

    def _show_state(self) -> None:
        server = self.w.remote
        self.start_button.setText("Stop" if server else "Start")
        self.port.setEnabled(server is None)
        if server is None:
            self.address.setText("Not running.")
            self.example.setPlainText("")
            return
        self.address.setText(f"Listening at {server.url}, {server.requests} requests so far")
        self.example.setPlainText(
            f'curl -H "Authorization: Bearer {server.token}" {server.url}/api/status\n'
            f'curl -H "Authorization: Bearer {server.token}" {server.url}/api/characteristics\n'
            f'curl -X PUT -H "Authorization: Bearer {server.token}" -d \'{{"value": 0.9}}\' '
            f"{server.url}/api/characteristics/<name>\n\nSee Help ▸ Calibration ▸ Remote control for every request."
        )
