"""The Data Inspector's operating map: a log as a table over two signals (engine speed × load), each cell the mean
of a third (lambda, knock retard, fuel rate), the time spent there, or how often; written into a calibration map
of the Calibration window if it has the same axes."""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.theme import current_theme
from nervus.inspector_project import OPERATING_STATS, nice_breakpoints, operating_map

STAT_NAMES = {"mean": "Mean of the value", "time": "Time spent [s]", "share": "Share of the time [%]",
              "count": "Number of samples", "min": "Lowest value", "max": "Highest value"}  # fmt: skip


def _numbers(text: str) -> list[float]:
    return [float(x) for x in text.replace(";", ",").replace(" ", ",").split(",") if x.strip()]


class OperatingMapDialog(QDialog):
    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)
        self.setWindowTitle("Operating map")
        self.resize(900, 600)
        self.inspector = inspector
        self.values = np.zeros((0, 0))
        self.seconds = np.zeros((0, 0))
        self.run = QComboBox()
        self.x_box = QComboBox()
        self.y_box = QComboBox()
        self.z_box = QComboBox()
        self.stat = QComboBox()
        for s in OPERATING_STATS:
            self.stat.addItem(STAT_NAMES[s], s)
        self.xb = QLineEdit()
        self.yb = QLineEdit()
        for edit in (self.xb, self.yb):
            edit.setToolTip("The breakpoints, as in the calibration map: 800, 1500, 2000, … (each sample counts in "
                            "the cell of its nearest breakpoints)")  # fmt: skip
        self.min_time = QDoubleSpinBox()
        self.min_time.setRange(0.0, 3600.0)
        self.min_time.setSuffix(" s")
        self.min_time.setToolTip("Leave cells empty where the drive spent less time (too few samples to trust)")
        self.table = QTableWidget(0, 0)
        self.table.horizontalHeader().setDefaultSectionSize(64)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        from_cal = QPushButton("Axes from the Calibration map")
        from_cal.setToolTip("The breakpoints of the map shown in the Calibration window")
        from_cal.clicked.connect(lambda: self.axes_from_calibration())
        copy = QPushButton("Copy")
        copy.clicked.connect(self.copy)
        self.to_cal = QPushButton("Write into the Calibration map…")
        self.to_cal.setToolTip("The mean values into the map shown in the Calibration window (same axes); empty "
                               "cells keep their values. With the Calibration window's checks and Undo.")  # fmt: skip
        self.to_cal.clicked.connect(lambda: self.write_to_calibration())
        form = QFormLayout()
        form.addRow("Run", self.run)
        rows = QHBoxLayout()
        rows.addWidget(self.x_box, 1)
        rows.addWidget(QLabel("at"))
        rows.addWidget(self.xb, 2)
        form.addRow("Rows", rows)
        cols = QHBoxLayout()
        cols.addWidget(self.y_box, 1)
        cols.addWidget(QLabel("at"))
        cols.addWidget(self.yb, 2)
        form.addRow("Columns", cols)
        cell = QHBoxLayout()
        cell.addWidget(self.stat)
        cell.addWidget(QLabel("of"))
        cell.addWidget(self.z_box, 1)
        cell.addWidget(QLabel("at least"))
        cell.addWidget(self.min_time)
        form.addRow("Each cell", cell)
        buttons = QHBoxLayout()
        for b in (from_cal, copy, self.to_cal):
            b.setAutoDefault(False)  # Enter in a breakpoint field computes, it does not press a button
            buttons.addWidget(b)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.message)
        layout.addLayout(buttons)
        self.fill()
        for box in (self.run,):
            box.currentIndexChanged.connect(lambda _k: self.fill())
        for box in (self.x_box, self.y_box):
            box.currentIndexChanged.connect(lambda _k: self._auto_breakpoints())
        for box in (self.z_box, self.stat):
            box.currentIndexChanged.connect(lambda _k: self.compute())
        for edit in (self.xb, self.yb):
            edit.editingFinished.connect(self.compute)
        self.min_time.valueChanged.connect(lambda _v: self.compute())
        self.compute()

    def _run(self) -> Any:
        return next((r for r in self.inspector.sim.runs if r.label == self.run.currentText()), None)

    def fill(self) -> None:
        """The runs and their signals; engine speed and load are chosen if they are there."""
        insp = self.inspector
        keep = self.run.currentText()
        for b in (self.run, self.x_box, self.y_box, self.z_box):
            b.blockSignals(True)
            b.clear()
        self.run.addItems([r.label for r in insp.checked_runs()])
        if self.run.findText(keep) >= 0:
            self.run.setCurrentText(keep)
        run = self._run()
        names = sorted(insp.shown_names(run)) if run is not None else []
        for b in (self.x_box, self.y_box, self.z_box):
            b.addItems(names)

        def pick(words: tuple[str, ...], unit: str = "") -> str:
            return next((n for n in names if any(w in n.lower() for w in words)
                         and (not unit or insp.unit(run, n, raw=True).lower() == unit)), names[0] if names else "")  # fmt: skip

        self.x_box.setCurrentText(pick(("rpm", "engine speed", "motor"), "rpm"))
        self.y_box.setCurrentText(pick(("load", "belastning", "throttle", "gasspj"), "%"))
        self.z_box.setCurrentText(pick(("lambda", "fuel", "bränsle", "timing", "advance")))
        for b in (self.run, self.x_box, self.y_box, self.z_box):
            b.blockSignals(False)
        self._auto_breakpoints()

    def _auto_breakpoints(self) -> None:
        run = self._run()
        if run is None:
            return
        for box, edit in ((self.x_box, self.xb), (self.y_box, self.yb)):
            v = self.inspector.values(run, box.currentText())
            if v is not None:
                edit.setText(", ".join(f"{b:g}" for b in nice_breakpoints(v)))
        self.compute()

    def compute(self) -> np.ndarray:
        """The table for the choices made."""
        insp, run = self.inspector, self._run()
        stat = str(self.stat.currentData())
        try:
            xb, yb = _numbers(self.xb.text()), _numbers(self.yb.text())
            if run is None or not xb or not yb:
                raise ValueError("choose a run, and the breakpoints of the rows and columns")
            if sorted(xb) != xb or sorted(yb) != yb:
                raise ValueError("the breakpoints must go up")
            x, y = insp.values(run, self.x_box.currentText()), insp.values(run, self.y_box.currentText())
            z = insp.values(run, self.z_box.currentText())
            if x is None or y is None:
                raise ValueError("the run has no such signal")
            values, seconds = operating_map(insp.run_t(run), x, y, z, xb, yb, stat)
        except ValueError as exc:
            self.message.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
            self.values, self.seconds = np.zeros((0, 0)), np.zeros((0, 0))  # nothing to write
            self._axes: tuple[list[float], list[float]] = ([], [])
            self.table.setRowCount(0)
            self.to_cal.setEnabled(False)
            return self.values
        self.to_cal.setEnabled(stat == "mean")  # only a mean is a value for the map; time or counts are not
        values = np.where(seconds >= self.min_time.value(), values, np.nan)
        self.values, self.seconds, self._axes = values, seconds, (xb, yb)
        self._show(values, xb, yb)
        filled = int(np.isfinite(values).sum())
        unit = insp.unit(run, self.z_box.currentText()) if stat in ("mean", "min", "max") else ""
        what = f"{STAT_NAMES[stat].lower()} of {self.z_box.currentText()}" if stat in ("mean", "min", "max") \
            else STAT_NAMES[stat].lower()  # fmt: skip
        self.message.setText(f"{filled} of {values.size} cells reached; {what}{' [' + unit + ']' if unit else ''}. "
                             "Hover a cell for the time spent there.")  # fmt: skip
        return values

    def _show(self, values: np.ndarray, xb: list[float], yb: list[float]) -> None:
        self.table.setRowCount(len(xb))
        self.table.setColumnCount(len(yb))
        self.table.setVerticalHeaderLabels([f"{v:g}" for v in xb])
        self.table.setHorizontalHeaderLabels([f"{v:g}" for v in yb])
        finite = values[np.isfinite(values)]
        lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
        accent = QColor(current_theme().accent)
        for i in range(len(xb)):
            for j in range(len(yb)):
                v = values[i, j]
                item = QTableWidgetItem("" if not np.isfinite(v) else f"{v:.4g}")
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(f"{self.x_box.currentText()} {xb[i]:g}, {self.y_box.currentText()} {yb[j]:g}: "
                                f"{self.seconds[i, j]:.1f} s")  # fmt: skip
                if np.isfinite(v) and hi > lo:
                    c = QColor(accent)
                    c.setAlphaF(0.08 + 0.5 * (v - lo) / (hi - lo))
                    item.setBackground(QBrush(c))
                self.table.setItem(i, j, item)

    def copy(self) -> str:
        """The table with its breakpoints as tab-separated text (for a spreadsheet)."""
        xb, yb = getattr(self, "_axes", ([], []))
        lines = ["\t" + "\t".join(f"{v:g}" for v in yb)]
        for i, b in enumerate(xb):
            lines.append(f"{b:g}\t" + "\t".join("" if not np.isfinite(v) else f"{v:.6g}" for v in self.values[i]))
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text

    def _calibration(self) -> Any:
        main = self.inspector.parent()
        cal = getattr(main, "_calibration", None)
        if cal is None or cal.current is None or cal.current.type != "MAP" or not cal.shown_values:
            self.message.setText("Show a map in the Calibration window first (Tools → Calibration).")
            return None
        return cal

    def axes_from_calibration(self) -> bool:
        cal = self._calibration()
        if cal is None:
            return False
        xb, yb = cal.shown_axes[0], cal.shown_axes[1]
        self.xb.setText(", ".join(f"{v:g}" for v in xb))
        self.yb.setText(", ".join(f"{v:g}" for v in yb))
        self.compute()
        return True

    def write_to_calibration(self, force: bool | None = None) -> bool:
        """The cells reached into the Calibration window's map (the others keep their values)."""
        if str(self.stat.currentData()) != "mean" or not self.values.size:
            self.message.setText("Only the mean of a value can go into a calibration map: choose “Mean of the "
                                 "value”.")  # fmt: skip
            return False
        cal = self._calibration()
        if cal is None:
            return False
        xb, yb = getattr(self, "_axes", ([], []))
        if [list(map(float, a)) for a in cal.shown_axes[:2]] != [list(xb), list(yb)]:
            self.message.setText("The breakpoints differ from the Calibration map's: press *Axes from the "
                                 "Calibration map* first.")  # fmt: skip
            return False
        current = np.asarray(cal.shown_values, dtype=float)
        new = np.where(np.isfinite(self.values), self.values, current)
        n = int(np.isfinite(self.values).sum())
        return bool(cal.write_values(cal.current.name, [list(map(float, r)) for r in new],
                                     f"{cal.current.name}: {n} cells from the log ({self.run.currentText()})",
                                     force))  # fmt: skip


def show(inspector: QWidget) -> OperatingMapDialog:
    dlg = OperatingMapDialog(inspector)
    dlg.show()
    return dlg
