"""The CAN Monitor's *Reverse* tab: find the messages of a car that has no DBC file (see :mod:`nervus.can_reverse`)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.can_reverse import (
    Candidate,
    Fit,
    FoundSignal,
    bit_activity,
    find_action,
    fit_signal,
    obd_references,
    read_frames,
    write_dbc,
)
from nervus.gui.theme import current_theme
from nervus.gui.views.guided_marks import GuidedMarks, banner_label

MAX_FRAMES = 2_000_000
"""A capture keeps at most this many frames (about an hour of a busy bus)."""


def _spin(maximum: float = 1e6) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(0.0, maximum)
    s.setDecimals(1)
    s.setSuffix(" s")
    return s


class ReversePanel(QWidget):
    """Capture, bit activity, find an action, fit to a value, and a DBC file of what was found."""

    def __init__(self, monitor: Any) -> None:
        super().__init__(monitor)
        self.monitor = monitor
        self.frames: list[tuple[float, int, bool, bytes]] = []
        self.capturing = False
        self.t0: float | None = None
        self.found: list[FoundSignal] = []
        self.candidates: list[Candidate] = []
        self.fits: list[Fit] = []

        self.capture_btn = QPushButton("● Capture")
        self.capture_btn.setCheckable(True)
        self.capture_btn.setToolTip("Keep every frame from now on, for the tools below")
        self.capture_btn.toggled.connect(self.set_capturing)
        open_btn = QPushButton("Open a log…")
        open_btn.setToolTip("A recorded log (BLF, ASC, TRC, candump) instead of a live capture")
        open_btn.clicked.connect(self._open)
        self.info = QLabel("No capture yet.")
        self.info.setObjectName("muted")
        top = QHBoxLayout()
        top.addWidget(self.capture_btn)
        top.addWidget(open_btn)
        top.addWidget(self.info, 1)

        # bit activity of one identifier
        self.ident = QComboBox()
        self.ident.currentIndexChanged.connect(lambda _k: self.show_bits())
        self.bits = QTableWidget(8, 8)
        self.bits.setHorizontalHeaderLabels([str(b) for b in range(7, -1, -1)])  # bit 7 (MSB) … bit 0
        self.bits.setVerticalHeaderLabels([f"byte {k}" for k in range(8)])
        self.bits.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bits.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.bits.setToolTip("How often each bit changed in the capture: constant (empty), a switch (a few), a "
                             "counter or a value (many)")  # fmt: skip
        bit_box = QGroupBox("Bit activity")
        bv = QVBoxLayout(bit_box)
        bv.addWidget(self.ident)
        bv.addWidget(self.bits, 1)

        # find an action
        self.quiet_from, self.quiet_to, self.action_from, self.action_to = (_spin() for _ in range(4))
        self.mark_btn = QPushButton("Mark an action…")
        self.mark_btn.setToolTip("Guided, while capturing: do nothing while it counts down, then do one thing (press "
                                 "the brake, switch the lights on, turn the wheel) while it counts down again. The "
                                 "times are in Preferences; the stretches can also be typed in.")  # fmt: skip
        self.mark_btn.clicked.connect(lambda: self.start_marking())
        self.banner = banner_label()
        self._last_wall = time.monotonic()
        self.guide = GuidedMarks(self, self.banner, self.clock, self._marked, None,  # the main window's settings
                                 "do it now (brake, lights, steering)")  # fmt: skip
        find = QPushButton("Find")
        find.clicked.connect(lambda: self.find_bits())
        self.found_table = QTableWidget(0, 3)
        self.found_table.setHorizontalHeaderLabels(["Bit", "Changes", "Note"])
        self.found_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.found_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.found_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.found_table.verticalHeader().setVisible(False)
        self.found_table.itemDoubleClicked.connect(lambda item: self._show_candidate(item.row()))
        act_box = QGroupBox("Find an action")
        av = QVBoxLayout(act_box)
        marks_row = QHBoxLayout()
        marks_row.addWidget(self.mark_btn)
        for label, a, b in (("Quiet", self.quiet_from, self.quiet_to), ("Action", self.action_from, self.action_to)):
            marks_row.addWidget(QLabel(label))
            marks_row.addWidget(a)
            marks_row.addWidget(QLabel("to"))
            marks_row.addWidget(b)
        marks_row.addStretch(1)
        av.addLayout(marks_row)
        av.addWidget(self.banner)
        keep_bit = QPushButton("Keep as a signal…")
        keep_bit.setToolTip("The selected bit as an on/off signal in the DBC file (brake_switch, cruise_active)")
        keep_bit.clicked.connect(lambda: self.keep_bit())
        av.addWidget(find)
        av.addWidget(self.found_table, 1)
        av.addWidget(keep_bit)

        # fit a field to a value
        self.fit_id = QLineEdit()
        self.fit_id.setPlaceholderText("ID (hex), e.g. 0C9")
        self.reference = QComboBox()
        self.reference.setToolTip("A value known at the same time: the OBD-II answers in the capture (ask the car "
                                  "for engine speed with the OBD recorder while capturing), or a DBC signal")  # fmt: skip
        fit = QPushButton("Fit")
        fit.clicked.connect(lambda: self.fit())
        keep = QPushButton("Keep as a signal…")
        keep.clicked.connect(lambda: self.keep())
        save = QPushButton("Save DBC…")
        save.clicked.connect(self._save)
        to_profile = QPushButton("Add to a car profile…")
        to_profile.setToolTip("Add the signals kept to a car profile (.nervcar, made if new): the car's PIDs and CAN "
                              "messages together")  # fmt: skip
        to_profile.clicked.connect(self._add_to_profile)
        self.fit_table = QTableWidget(0, 6)
        self.fit_table.setHorizontalHeaderLabels(["Field", "Order", "Factor", "Offset", "R²", ""])
        self.fit_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.fit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.fit_table.verticalHeader().setVisible(False)
        self.kept = QLabel("")
        self.kept.setWordWrap(True)
        fit_box = QGroupBox("Fit to a value")
        fv = QVBoxLayout(fit_box)
        row = QHBoxLayout()
        row.addWidget(self.fit_id)
        row.addWidget(QLabel("follows"))
        row.addWidget(self.reference, 1)
        row.addWidget(fit)
        fv.addLayout(row)
        fv.addWidget(self.fit_table, 1)
        row = QHBoxLayout()
        row.addWidget(keep)
        row.addWidget(save)
        row.addWidget(to_profile)
        row.addStretch(1)
        fv.addLayout(row)
        fv.addWidget(self.kept)

        split = QSplitter()
        for w in (bit_box, act_box, fit_box):
            split.addWidget(w)
        split.setSizes([300, 380, 480])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(split, 1)
        self.note = QLabel("Capture while the car is on (ignition, or the engine running), mark a quiet and an "
                           "action stretch, and look at the bits found. Sending is not needed: this only listens.")  # fmt: skip
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        layout.addWidget(self.note)

    # capture ------------------------------------------------------------------------------------------------

    def set_capturing(self, on: bool) -> None:
        self.capturing = on
        if on:
            self.frames, self.t0 = [], None
            self._last_wall = time.monotonic()
        else:
            self.guide.cancel("The capture stopped before the action was marked.")
        self.capture_btn.setText("■ Stop capture" if on else "● Capture")
        self._refresh()

    def add(self, t: float, can_id: int, extended: bool, data: bytes) -> None:
        """A frame from the monitor (while capturing)."""
        if self.capturing and len(self.frames) < MAX_FRAMES:
            if self.t0 is None:
                self.t0 = t
            self.frames.append((t - self.t0, can_id, extended, bytes(data)))
            self._last_wall = time.monotonic()

    def now(self) -> float:
        return self.frames[-1][0] if self.frames else 0.0

    def clock(self) -> float:
        """The capture's time now: the last frame's, and the time since it arrived (frames may pause)."""
        return self.now() + (time.monotonic() - self._last_wall)

    def load(self, path: str) -> int:
        """Read a CAN log (on a worker thread, at most :data:`MAX_FRAMES` frames); raises if it cannot be read."""
        from nervus.gui.controllers.codegen_controller import in_background

        frames = in_background(f"Reading {Path(path).name}…", lambda: read_frames(path, limit=MAX_FRAMES + 1))
        self.capturing = False
        self.capture_btn.setChecked(False)
        self.frames, self.t0 = frames[:MAX_FRAMES], None
        self._refresh()
        if len(frames) > MAX_FRAMES:
            self.info.setText(self.info.text() + f" (the first {MAX_FRAMES} frames of the log)")
        return len(self.frames)

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "A CAN log", "", "CAN logs (*.blf *.asc *.trc *.log *.csv)")
        if path:
            try:
                self.load(path)
            except Exception as exc:  # python-can could not read it (or the format is not one it knows)
                self.info.setText(f"<span style='color:{current_theme().error}'>Could not read {Path(path).name}: "
                                  f"{exc}</span>")  # fmt: skip

    def _refresh(self) -> None:
        ids = sorted({(cid, ext) for _t, cid, ext, _d in self.frames})
        keep = self.ident.currentText()
        self.ident.blockSignals(True)
        self.ident.clear()
        self.ident.addItems([f"{c:08X}" if e else f"{c:03X}" for c, e in ids])
        if self.ident.findText(keep) >= 0:
            self.ident.setCurrentText(keep)
        self.ident.blockSignals(False)
        refs = list(obd_references(self.frames)) if self.frames else []
        refs += [f"DBC: {n}" for n in self.monitor.monitor.history]
        keep = self.reference.currentText()
        self.reference.clear()
        self.reference.addItems(refs)
        if self.reference.findText(keep) >= 0:
            self.reference.setCurrentText(keep)
        span = self.now()
        self.info.setText(f"{len(self.frames)} frames, {len(ids)} identifiers, {span:.1f} s"
                          + (" (capturing)" if self.capturing else ""))  # fmt: skip
        self.show_bits()

    def start_marking(self) -> None:
        """Count down a quiet stretch and then an action stretch (see :mod:`nervus.gui.views.guided_marks`)."""
        if not self.capturing:
            self.info.setText("Press Capture first, then mark an action.")
            return
        self.guide.start()

    def _marked(self, kind: str, start: float, end: float) -> None:
        first, last = (self.quiet_from, self.quiet_to) if kind == "quiet" else (self.action_from, self.action_to)
        first.setValue(start)
        last.setValue(end)
        if kind == "action":
            self.banner.setText("Recorded. Press Find to see the bits that changed only in the action.")
            self._refresh()

    # tools --------------------------------------------------------------------------------------------------

    def _key(self, text: str) -> tuple[int, bool]:
        value = int(text.strip().lower().removeprefix("0x"), 16)
        return value, len(text.strip()) > 3 or value > 0x7FF

    def show_bits(self) -> None:
        text = self.ident.currentText()
        self.bits.clearContents()
        if not text:
            return
        act = bit_activity([f for f in self.frames if f[1] == self._key(text)[0]]).get(self._key(text))
        if act is None:
            return
        top = max(1, int(act.max()))
        accent = QColor(current_theme().accent)
        for bit, n in enumerate(act[:64]):
            byte, b = divmod(bit, 8)
            item = QTableWidgetItem(str(int(n)) if n else "")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if n:
                c = QColor(accent)
                c.setAlphaF(0.15 + 0.7 * min(1.0, np.log1p(n) / np.log1p(top)))
                item.setBackground(QBrush(c))
            self.bits.setItem(byte, 7 - b, item)

    def find_bits(self) -> list[Candidate]:
        self.candidates = find_action(self.frames, (self.quiet_from.value(), self.quiet_to.value()),
                                      (self.action_from.value(), self.action_to.value()))  # fmt: skip
        self.found_table.setRowCount(len(self.candidates))
        for r, c in enumerate(self.candidates):
            note = "next to bits that changed while quiet: part of a value?" if c.busy_neighbours else "switch-like"
            for col, text in enumerate((c.label, str(c.changes), note)):
                self.found_table.setItem(r, col, QTableWidgetItem(text))
        self.info.setText(f"{len(self.candidates)} bits changed only in the action" if self.candidates else
                          "Nothing changed only in the action: mark longer stretches, or do the action again.")  # fmt: skip
        return self.candidates

    def _show_candidate(self, row: int) -> None:
        c = self.candidates[row]
        self.ident.setCurrentText(f"{c.can_id:08X}" if c.extended else f"{c.can_id:03X}")
        self.monitor.filter.setText(f"{c.can_id:X}")
        self.monitor.tabs.setCurrentIndex(0)

    def _reference(self) -> tuple[np.ndarray, np.ndarray, str] | None:
        name = self.reference.currentText()
        if name.startswith("DBC: "):
            h = self.monitor.monitor.history.get(name[5:])
            if h is None or len(h[0]) < 2:
                return None
            t0 = self.t0 if self.t0 is not None else 0.0
            return np.fromiter(h[0], float) - t0, np.fromiter(h[1], float), ""
        return obd_references(self.frames).get(name)

    def fit(self) -> list[Fit]:
        ref = self._reference()
        try:
            can_id, ext = self._key(self.fit_id.text())
        except ValueError:
            self.info.setText("Give the identifier in hex (0C9).")
            return []
        if ref is None:
            self.info.setText("Choose a reference value (the OBD answers or a DBC signal in the capture).")
            return []
        self.fits = fit_signal(self.frames, can_id, ref[0], ref[1], ext)
        self.fit_table.setRowCount(len(self.fits))
        for r, f in enumerate(self.fits):
            field = f"byte {f.start}" + (f"-{f.start + 1}" if f.length == 16 else "") + (" signed" if f.signed else "")
            order = "" if f.length == 8 else "Intel" if f.little_endian else "Motorola"
            for col, text in enumerate((field, order, f"{f.factor:.6g}", f"{f.offset:.6g}", f"{f.r2:.4f}",
                                        "follows it" if f.r2 > 0.99 else "")):  # fmt: skip
                self.fit_table.setItem(r, col, QTableWidgetItem(text))
        if self.fits:
            self.fit_table.selectRow(0)
        self.info.setText(f"{len(self.fits)} fields tried best" if self.fits else "Too few frames of that identifier.")
        return self.fits

    def keep(self, name: str | None = None, unit: str = "") -> FoundSignal | None:
        r = self.fit_table.currentRow()
        if not 0 <= r < len(self.fits):
            return None
        if name is None:
            name, ok = QInputDialog.getText(self, "Keep as a signal", "Name of the signal (no spaces):")
            if not ok or not name.strip():
                return None
            ref = self._reference()
            unit = ref[2] if ref is not None else ""
        found = FoundSignal(name.strip().replace(" ", "_"), self.fits[r], unit)
        self.found.append(found)
        self.kept.setText("Kept: " + ", ".join(f"{s.name} ({s.fit.can_id:X})" for s in self.found))
        return found

    def keep_bit(self, name: str | None = None) -> FoundSignal | None:
        """The bit selected in *Find an action* as a one-bit signal."""
        r = self.found_table.currentRow()
        if not 0 <= r < len(self.candidates):
            self.info.setText("Select a bit in the list first.")
            return None
        if name is None:
            name, ok = QInputDialog.getText(self, "Keep as a signal", "Name of the signal (no spaces):")
            if not ok or not name.strip():
                return None
        found = FoundSignal(name.strip().replace(" ", "_"), Fit.switch(self.candidates[r]))
        self.found.append(found)
        self.kept.setText("Kept: " + ", ".join(f"{s.name} ({s.fit.can_id:X})" for s in self.found))
        return found

    def add_to_profile(self, path: str) -> int:
        """Add the signals kept to the car profile at *path* (made if it is new); returns how many were added."""
        import tempfile
        import time

        from nervus.car_file import CarFile

        lengths: dict[tuple[int, bool], int] = {}
        for _t, cid, ext, data in self.frames:
            lengths[(cid, ext)] = max(lengths.get((cid, ext), 0), len(data))
        text = write_dbc(self.found, Path(tempfile.mkdtemp()) / "found.dbc", lengths).read_text(encoding="utf-8")
        p = Path(path)
        profile = CarFile.load(p) if p.exists() else CarFile(p.stem.replace("_", " "))
        added = profile.add_dbc(text, source=f"found with the CAN Monitor's Reverse tab, {time.strftime('%Y-%m-%d')}")
        profile.save(p)
        self.info.setText(f"{p.name}: {profile.summary()}")
        return added

    def _add_to_profile(self) -> None:
        if not self.found:
            self.info.setText("Keep a signal first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Car profile", "my_car.nervcar", "Car profiles (*.nervcar)")
        if path:
            self.add_to_profile(path)

    def save_dbc(self, path: str) -> str:
        lengths: dict[tuple[int, bool], int] = {}
        for _t, cid, ext, data in self.frames:
            lengths[(cid, ext)] = max(lengths.get((cid, ext), 0), len(data))
        out = write_dbc(self.found, path, lengths)
        self.monitor.load_dbc(str(out))
        return str(out)

    def _save(self) -> None:
        if not self.found:
            self.info.setText("Keep a signal first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save DBC", "my_car.dbc", "DBC files (*.dbc)")
        if path:
            self.save_dbc(path)
