"""The PID finder (OBD recorder ▸ Find manufacturer PIDs…): scan an ECU for the identifiers it answers, record
them on a drive next to the standard values, and keep what they turn out to be (see :mod:`nervus.pid_discovery`)."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.threads import delete_when_finished
from nervus.gui.views.guided_marks import GuidedMarks, banner_label
from nervus.pid_discovery import (
    DRIVE_SUFFIX,
    ECUS,
    RANGES,
    Drive,
    Found,
    Suggestion,
    changes,
    load_drive,
    match,
    record_drive,
    save_drive,
    scan,
)

REFERENCES = ("rpm", "speed", "coolant_temp", "intake_temp", "oil_temp", "engine_load", "maf", "map", "boost",
              "fuel_rail_pressure", "throttle", "pedal_d", "module_voltage", "ambient_temp", "fuel_level", "egt_b1s1",
              "torque_actual", "baro", "fuel_rate")  # fmt: skip
"""Standard values to record beside the answers (those the car reports): what the answers are matched to."""


def parse_ranges(text: str) -> list[tuple[int, int]]:
    """``0100-01FF, 1310, 2000-20FF`` as ranges of identifiers (hex)."""
    out = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        lo, _dash, hi = part.partition("-")
        out.append((int(lo, 16), int(hi or lo, 16)))
    return out


FINDER = "the PID finder"
"""Who uses the OBD adapter while the finder scans or drives."""


class _Worker(QObject):
    """Runs a scan or a discovery drive in a thread (each request takes some 50 ms over Bluetooth)."""

    progress = Signal(float, int)
    done = Signal(object)

    def __init__(self, job: Any) -> None:
        super().__init__()
        self.job = job

    @Slot()
    def run(self) -> None:
        try:
            self.done.emit(self.job(self.progress.emit))
        except Exception as exc:  # the link went away
            self.done.emit(exc)


class PidFinder(QWidget):
    """Find a car's manufacturer PIDs with the OBD recorder's connection (*recorder*: the OBD dialog)."""

    def __init__(self, recorder: Any) -> None:
        super().__init__(recorder, Qt.WindowType.Window)
        self.recorder = recorder
        self.setWindowTitle("Find manufacturer PIDs")
        self.resize(1000, 720)
        self.found: list[Found] = []
        self.drive: Drive | None = None
        self.suggestions: list[Suggestion] = []
        self.marks: dict[str, tuple[float, float]] = {}
        self._stop = threading.Event()
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._drive_t0 = 0.0

        intro = QLabel(
            "Finds the car maker's own values with this adapter: <b>1</b> ask the ECU for every identifier in some "
            "ranges (read requests only, parked, ignition on), <b>2</b> drive while Nervus reads them beside the "
            "standard values, <b>3</b> match: an answer that follows coolant temperature exactly is one. Check every "
            "value against the car before trusting it.")  # fmt: skip
        intro.setWordWrap(True)
        self.ecu = QComboBox()
        self.ecu.setEditable(True)
        for header, what in ECUS.items():
            self.ecu.addItem(f"{header} {what}", header)
        self.service = QComboBox()
        self.service.addItem("22 (most cars since 2008)", 0x22)
        self.service.addItem("21 (older Hyundai, Kia …)", 0x21)
        self.service.currentIndexChanged.connect(self._service_changed)
        self.ranges = QComboBox()
        self.ranges.setEditable(True)
        self._service_changed()
        self.ranges.setToolTip("Identifiers to ask for, in hex: common ranges (a few minutes), wide ones (half an hour "
                               "or more), or your own: 0100-01FF, 1310, 2000-20FF")  # fmt: skip
        self.scan_btn = QPushButton("1. Scan")
        self.scan_btn.clicked.connect(lambda: self.start_scan())
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.clicked.connect(self._stop.set)
        self.stop_btn.setEnabled(False)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        top = QHBoxLayout()
        for w in (QLabel("ECU"), self.ecu, QLabel("Service"), self.service, QLabel("Identifiers"), self.ranges):
            top.addWidget(w)
        top.addWidget(self.scan_btn)
        top.addWidget(self.stop_btn)

        self.found_table = QTableWidget(0, 3)
        self.found_table.setHorizontalHeaderLabels(["Request", "Bytes", "First answer"])
        self.found_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.found_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.found_table.verticalHeader().setVisible(False)

        self.drive_btn = QPushButton("2. Start the discovery drive")
        self.drive_btn.setCheckable(True)
        self.drive_btn.setEnabled(False)
        self.drive_btn.toggled.connect(self._drive_toggled)
        self.mark_btn = QPushButton("Mark an action…")
        self.mark_btn.setToolTip("Guided, for Find changes: first do nothing while it counts down, then do one thing "
                                 "(switch the A/C or the lights, shift gear) while it counts down again. The times "
                                 "are in Preferences.")  # fmt: skip
        self.mark_btn.clicked.connect(lambda: self.start_marking())
        self.mark_btn.setEnabled(False)
        self.banner = banner_label()  # what to do now, large: read at a glance in the car
        self.guide = GuidedMarks(self, self.banner, lambda: time.monotonic() - self._drive_t0, self._marked,
                                 getattr(recorder, "qsettings", None))  # fmt: skip
        self.match_btn = QPushButton("3. Match")
        self.match_btn.setEnabled(False)
        self.match_btn.clicked.connect(lambda: self.show_matches())
        self.changes_btn = QPushButton("Find changes")
        self.changes_btn.setEnabled(False)
        self.changes_btn.clicked.connect(lambda: self.show_changes())
        self.save_drive_btn = QPushButton("Save drive…")
        self.save_drive_btn.setToolTip("Keep this drive to match again later (it holds the raw answers, which can "
                                       "include the VIN: keep it to yourself; share the car profile)")  # fmt: skip
        self.save_drive_btn.setEnabled(False)
        self.save_drive_btn.clicked.connect(lambda: self._save_drive())
        self.open_drive_btn = QPushButton("Open drive…")
        self.open_drive_btn.setToolTip("A drive kept before (also the last one, kept by itself), to Match and Find "
                                       "changes again: no car needed")  # fmt: skip
        self.open_drive_btn.clicked.connect(lambda: self._open_drive())
        drive_row = QHBoxLayout()
        for button in (self.drive_btn, self.mark_btn, self.match_btn, self.changes_btn, self.save_drive_btn,
                       self.open_drive_btn):  # fmt: skip
            drive_row.addWidget(button)
        drive_row.addStretch(1)

        self.results = QTableWidget(0, 7)
        self.results.setHorizontalHeaderLabels(["Keep", "Name", "Request", "Field", "Formula", "Follows", "R²"])
        self.results.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.results.verticalHeader().setVisible(False)
        self.changes_label = QLabel("")
        self.changes_label.setWordWrap(True)
        self.changes_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.add_btn = QPushButton("Add the kept ones to my PIDs")
        self.add_btn.clicked.connect(lambda: self._keep_clicked())
        self.save_btn = QPushButton("Save to a car profile…")
        self.save_btn.setToolTip("Add the kept ones to a .nervcar file (made if it is new): the car's profile")
        self.save_btn.clicked.connect(lambda: self._save_profile())
        keep_row = QHBoxLayout()
        keep_row.addStretch(1)
        keep_row.addWidget(self.add_btn)
        keep_row.addWidget(self.save_btn)

        box1 = QGroupBox("1. What the ECU answers")
        b1 = QVBoxLayout(box1)
        b1.addLayout(top)
        b1.addWidget(self.found_table)
        box2 = QGroupBox("2. and 3. What the answers are")
        b2 = QVBoxLayout(box2)
        b2.addLayout(drive_row)
        b2.addWidget(self.banner)
        b2.addWidget(self.results, 1)
        b2.addWidget(self.changes_label)
        b2.addLayout(keep_row)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(box1, 1)
        layout.addWidget(box2, 2)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------ 1. scan

    def _service_changed(self) -> None:
        self.ranges.clear()
        if self.service.currentData() == 0x21:
            self.ranges.addItem("00-FF")
        else:
            for key in ("common", "wide"):
                self.ranges.addItem(", ".join(f"{lo:04X}-{hi:04X}" for lo, hi in RANGES[key]))

    @property
    def header(self) -> str:
        data = self.ecu.currentData()
        text = self.ecu.currentText().split()[0] if self.ecu.currentText().strip() else "7E0"
        return str(data) if data and self.ecu.currentText().startswith(str(data)) else text

    def _client(self) -> Any:
        client = getattr(self.recorder, "client", None)
        if client is None or not callable(getattr(client, "read_identifier", None)):
            raise ValueError("connect to the car first (an ELM327 or a CAN interface)")
        busy = self.recorder.adapter_busy() if hasattr(self.recorder, "adapter_busy") else (
            "stop the recording first" if getattr(self.recorder, "is_recording", False) else "")  # fmt: skip
        if busy:
            raise ValueError(busy)
        return client

    def start_scan(self, wait: bool = False) -> None:
        try:
            client = self._client()
            ranges = parse_ranges(self.ranges.currentText())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        header, service = self.header, int(self.service.currentData())
        n = sum(hi - lo + 1 for lo, hi in ranges)
        self.status.setText(f"Asking {header} for {n} identifiers … parked, ignition on (engine running is fine).")
        self._run(lambda progress: scan(client, header, service, ranges, progress=progress,
                                        should_stop=self._stop.is_set), self._scanned, wait)  # fmt: skip

    def _scanned(self, found: Any) -> None:
        if isinstance(found, Exception):
            self.status.setText(f"The scan stopped: {found}")
            return
        self.found = list(found)
        self.found_table.setRowCount(len(self.found))
        for r, f in enumerate(self.found):
            for c, text in enumerate((f.label, str(len(f.data)), f.data.hex(" ").upper())):
                self.found_table.setItem(r, c, QTableWidgetItem(text))
        self.drive_btn.setEnabled(bool(self.found))
        self.status.setText(f"{len(self.found)} identifiers answered. Now 2: a discovery drive, so their values change."
                            if self.found else "No identifier answered: try the other service, another ECU or wider "
                            "ranges.")  # fmt: skip

    # ------------------------------------------------------------------ 2. drive

    def references(self) -> list[Any]:
        """The standard values to record beside the answers: those of :data:`REFERENCES` the car reports."""
        from nervus.obd import PIDS

        supported = getattr(self.recorder, "supported", None)
        return [PIDS[n] for n in REFERENCES if n in PIDS and (supported is None or PIDS[n].pid in supported)]

    def _drive_toggled(self, on: bool) -> None:
        if on:
            self.start_drive()
        else:
            self._stop.set()

    def start_drive(self, duration: float = 0.0, wait: bool = False, clock: Any = None) -> None:
        try:
            client = self._client()
        except ValueError as exc:
            self.status.setText(str(exc))
            self.drive_btn.setChecked(False)
            return
        refs, found = self.references(), list(self.found)
        self._drive_t0 = time.monotonic()
        self.marks.clear()
        self.mark_btn.setEnabled(True)
        self.drive_btn.setText("Stop the discovery drive")
        self.status.setText(f"Recording {len(found)} identifiers and {len(refs)} standard values: drive, idle, let "
                            "the engine warm up, use the gears. Stop when done.")  # fmt: skip
        self.timer.start()
        kwargs: dict[str, Any] = {"should_stop": self._stop.is_set}
        if clock is not None:
            kwargs["clock"] = clock
        self._run(lambda progress: record_drive(client, found, refs, duration, **kwargs), self._driven, wait)

    def _tick(self) -> None:
        if self.drive_btn.isChecked() or self._thread is not None:
            self.status.setText(f"Discovery drive: {time.monotonic() - self._drive_t0:.0f} s. "
                                + ", ".join(f"{k} marked" for k in self.marks))  # fmt: skip

    def mark(self, kind: str, at: float | None = None, length: float = 5.0) -> None:
        """Mark *kind* (quiet or action) as the next *length* seconds of the drive (or from *at*)."""
        start = time.monotonic() - self._drive_t0 if at is None else at
        self.marks[kind] = (start, start + length)

    # the guided marking: quiet, then action, each with a countdown (nervus.gui.views.guided_marks)

    def start_marking(self) -> None:
        """Count down a quiet stretch (do nothing), then an action stretch (do one thing): the drive's marks for
        Find changes. Clicking again while it runs starts over."""
        if self.drive_btn.isChecked() or self._thread is not None:
            self.guide.start()

    def _marked(self, kind: str, start: float, end: float) -> None:
        self.mark(kind, start, end - start)
        if kind == "action":
            self.banner.setText("Recorded. Stop the drive, then Find changes (or mark another action instead).")

    def _driven(self, drive: Any) -> None:
        self.timer.stop()
        self.drive_btn.blockSignals(True)
        self.drive_btn.setChecked(False)
        self.drive_btn.blockSignals(False)
        self.drive_btn.setText("2. Start the discovery drive")
        self.mark_btn.setEnabled(False)
        self.guide.cancel("The drive stopped before the action was marked.")
        if isinstance(drive, Exception):
            self.status.setText(f"The drive stopped: {drive}")
            return
        self.use_drive(drive, dict(self.marks))
        kept = self._keep_last(drive)
        self.status.setText(f"{len(drive.frames)} answers recorded{kept}. Now 3: Match.")

    # ------------------------------------------------------------------ keeping drives

    def use_drive(self, drive: Drive, marks: dict[str, tuple[float, float]]) -> None:
        """Work with *drive* (just recorded, or opened): Match and Find changes use it."""
        self.drive, self.marks = drive, dict(marks)
        self.match_btn.setEnabled(True)
        self.save_drive_btn.setEnabled(True)
        self.changes_btn.setEnabled({"quiet", "action"} <= set(self.marks))

    @staticmethod
    def last_drive_path() -> Path:
        """Where the last discovery drive is kept by itself (so a crash or a closed window loses nothing)."""
        from PySide6.QtCore import QStandardPaths

        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        return Path(folder or Path.home() / ".nervus") / "discovery" / f"last_drive{DRIVE_SUFFIX}"

    def _keep_last(self, drive: Drive) -> str:
        try:
            path = self.last_drive_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            save_drive(drive, path, self.marks)
        except OSError:
            return ""
        return " (kept: Open drive… finds it again)"

    def save_drive(self, path: str) -> Path:
        if self.drive is None:
            raise ValueError("record a drive (or open one) first")
        return save_drive(self.drive, path, self.marks)

    def open_drive(self, path: str) -> None:
        drive, marks = load_drive(path)
        self.use_drive(drive, marks)
        self.status.setText(f"{Path(path).name}: {len(drive.frames)} answers of {len(drive.found)} identifiers"
                            f"{', quiet and action marked' if len(marks) == 2 else ''}. Now 3: Match.")  # fmt: skip

    def _save_drive(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Keep the drive", f"discovery_drive{DRIVE_SUFFIX}",
                                              f"Discovery drives (*{DRIVE_SUFFIX})")  # fmt: skip
        if path:
            try:
                out = self.save_drive(path)
                self.status.setText(f"Kept as {out.name}.")
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Keep the drive", str(exc))

    def _open_drive(self) -> None:
        last = self.last_drive_path()
        start = str(last if last.exists() else Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open a drive", start, f"Discovery drives (*{DRIVE_SUFFIX})")
        if path:
            try:
                self.open_drive(path)
            except ValueError as exc:
                QMessageBox.warning(self, "Open a drive", str(exc))

    # ------------------------------------------------------------------ 3. match, changes, keep

    def show_matches(self) -> list[Suggestion]:
        if self.drive is None:
            return []
        self.suggestions = match(self.drive)
        self.results.setRowCount(len(self.suggestions))
        taken: set[str] = set()
        for r, s in enumerate(self.suggestions):
            keep = QCheckBox()
            first = s.reference not in taken  # the best match of each standard value is ticked
            keep.setChecked(first)
            taken.add(s.reference)
            self.results.setCellWidget(r, 0, keep)
            name = f"{s.reference}_{s.found.identifier:X}"
            self.results.setItem(r, 1, QTableWidgetItem(name))
            for c, text in enumerate((s.found.label, s.field_text, s.formula,
                                      f"{s.reference} [{s.unit}]",
                                      f"{s.fit.r2:.4f}" + (" when steady" if s.steady else "")), start=2):  # fmt: skip
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.results.setItem(r, c, item)
        self.status.setText(f"{len(self.suggestions)} matches (R² 1 is exact). Rename the ones to keep (oil_temp, "
                            "gear …) and add them." if self.suggestions else "Nothing followed a standard value: drive "
                            "longer, with more change (warm-up, revs, speed), or try Find changes.")  # fmt: skip
        return self.suggestions

    def show_changes(self) -> list[Any]:
        if self.drive is None or not {"quiet", "action"} <= set(self.marks):
            self.changes_label.setText("Mark a quiet and an action stretch during the drive first.")
            return []
        found = changes(self.drive, self.marks["quiet"], self.marks["action"])
        lines = [f"{f.label} byte {c.bit // 8} bit {c.bit % 8}" + (" (next to bits that change: part of a value?)"
                 if c.busy_neighbours else "") for f, c in found[:12]]  # fmt: skip
        self.changes_label.setText("Changed only in the action: " + "; ".join(lines) if lines else
                                   "Nothing changed only in the action.")  # fmt: skip
        return found

    def kept(self) -> list[Any]:
        """The manufacturer PIDs of the ticked rows, with their names."""
        out = []
        for r, s in enumerate(self.suggestions):
            box = self.results.cellWidget(r, 0)
            if isinstance(box, QCheckBox) and box.isChecked():
                item = self.results.item(r, 1)
                name = (item.text().strip().replace(" ", "_") if item is not None else "") or None
                out.append(s.custom_pid(name))
        return out

    def keep(self) -> int:
        pids = self.kept()
        if pids:
            names = {p.name for p in pids}
            self.recorder.set_custom([p for p in self.recorder.custom if p.name not in names] + pids)
            self.status.setText(f"{len(pids)} added to Manufacturer PIDs: tick them to record them.")
        return len(pids)

    def _keep_clicked(self) -> None:
        try:
            self.keep()
        except ValueError as exc:  # never fail without a word
            QMessageBox.warning(self, "Manufacturer PIDs", f"The ticked matches cannot be added: {exc}")

    def save_profile(self, path: str, name: str = "") -> Path:
        from nervus.car_file import CarFile

        p = Path(path)
        profile = CarFile.load(p) if p.exists() else CarFile(name or p.stem.replace("_", " "))
        profile.add_pids(self.kept(), source=f"found by the PID finder, {time.strftime('%Y-%m-%d')}")
        out = profile.save(p)
        self.status.setText(f"{out.name}: {profile.summary()}")
        return out

    def _save_profile(self) -> None:
        try:
            kept = self.kept()
        except ValueError as exc:  # a formula that cannot be read back: say so, never fail without a word
            QMessageBox.warning(self, "Car profile", f"The ticked matches cannot be saved: {exc}")
            return
        if not kept:
            self.status.setText("Tick the matches to keep first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Car profile", "my_car.nervcar", "Car profiles (*.nervcar)")
        if path:
            try:
                self.save_profile(path)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Car profile", str(exc))

    # ------------------------------------------------------------------ threads

    def _claim(self) -> bool:
        claim = getattr(self.recorder, "claim_adapter", None)
        return claim(FINDER) if callable(claim) else True

    def _release(self) -> None:
        release = getattr(self.recorder, "release_adapter", None)
        if callable(release):
            release(FINDER)

    def _run(self, job: Any, done: Any, wait: bool) -> None:
        self._stop.clear()
        if not self._claim():  # something else started on the adapter meanwhile
            self.status.setText(f"Not now: {self.recorder.adapter_busy()}.")
            self.drive_btn.setChecked(False)
            return
        if wait:  # tests and scripts: in this thread
            try:
                done(job(lambda _f, _n: None))
            finally:
                self._release()
            return
        self.scan_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        thread = QThread(self)
        worker = _Worker(job)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        # Methods of this window, not lambdas: a lambda would run in the worker's thread and touch the widgets
        # from there (PySide calls a slot without a receiver where the signal is emitted).
        worker.progress.connect(self._on_progress)
        worker.done.connect(done)
        worker.done.connect(self._on_done)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._thread, self._worker = thread, worker
        thread.start()

    @Slot(float, int)
    def _on_progress(self, fraction: float, answered: int) -> None:
        self.status.setText(f"{fraction:.0%} asked, {answered} answered …")

    @Slot(object)
    def _on_done(self, _result: object) -> None:
        self._finished()

    def _finished(self) -> None:
        self._release()
        self.scan_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._thread = None

    def closeEvent(self, event: Any) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
        self._release()
        super().closeEvent(event)
