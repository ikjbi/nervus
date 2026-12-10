"""Automatic calibration in the Calibration window (*Experiment ▾ ▸ Automatic calibration…*): sweep one to three
values on the ECU while a measurement is averaged at every point, fit a model, and write the best setting.
The work is done by :mod:`nervus.autocal`; every write goes through the window, with its checks and its log."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.autocal import Model, Point, fit, grid, latin_hypercube, optimum, sweep
from nervus.gui.theme import current_theme

NONE = "—"


class AutoCalDialog(QDialog):
    def __init__(self, cal: Any) -> None:
        super().__init__(cal)
        self.cal = cal
        self.setWindowTitle("Automatic calibration")
        self.points: list[Point] = []
        self.model: Model | None = None
        self.best: dict[str, float] = {}
        self._stop = False
        self._running = False
        a2l = cal.a2l
        values = sorted(n for n, c in a2l.characteristics.items() if c.type == "VALUE") if a2l else []
        measurements = sorted(a2l.measurements) if a2l else []
        self.vars = QTableWidget(3, 4)
        self.vars.setHorizontalHeaderLabels(["Value to sweep", "From", "To", "Steps"])
        self.vars.verticalHeader().setVisible(False)
        self.var_rows: list[tuple[QComboBox, QDoubleSpinBox, QDoubleSpinBox, QSpinBox]] = []
        for row in range(3):
            name = QComboBox()
            name.addItems([NONE, *values])
            lo, hi = QDoubleSpinBox(), QDoubleSpinBox()
            for box in (lo, hi):
                box.setRange(-1e9, 1e9)
                box.setDecimals(4)
            steps = QSpinBox()
            steps.setRange(2, 50)
            steps.setValue(5)
            name.currentTextChanged.connect(lambda text, lo=lo, hi=hi: self._limits(text, lo, hi))
            for col, w in enumerate((name, lo, hi, steps)):
                self.vars.setCellWidget(row, col, w)
            self.var_rows.append((name, lo, hi, steps))
        self.vars.setMaximumHeight(130)
        self.vars.horizontalHeader().setStretchLastSection(True)
        self.vars.setColumnWidth(0, 220)
        self.response = QComboBox()
        self.response.addItems(measurements)
        self.response.setToolTip("The measurement that tells how good a setting is (torque, error, fuel flow)")
        self.plan = QComboBox()
        self.plan.addItems(["Every combination (grid)", "Spread points (Latin hypercube)"])
        self.n_points = QSpinBox()
        self.n_points.setRange(3, 500)
        self.n_points.setValue(20)
        self.n_points.setPrefix("points: ")
        self.settle = QDoubleSpinBox()
        self.settle.setRange(0, 600)
        self.settle.setValue(1.0)
        self.settle.setSuffix(" s to settle")
        self.average = QDoubleSpinBox()
        self.average.setRange(0, 600)
        self.average.setValue(1.0)
        self.average.setSuffix(" s averaged")
        self.run_button = QPushButton("Run the sweep")
        self.run_button.clicked.connect(self.toggle)
        self.progress = QProgressBar()
        self.results = QTableWidget(0, 0)
        self.results.verticalHeader().setVisible(False)
        self.degree = QSpinBox()
        self.degree.setRange(1, 4)
        self.degree.setValue(2)
        self.degree.setPrefix("degree ")
        self.degree.valueChanged.connect(lambda _v: self.fit_model())
        self.goal = QComboBox()
        self.goal.addItems(["highest", "lowest", "nearest to"])
        self.target = QDoubleSpinBox()
        self.target.setRange(-1e9, 1e9)
        self.target.setDecimals(4)
        self.goal.currentIndexChanged.connect(lambda k: self.target.setEnabled(k == 2))
        self.target.setEnabled(False)
        find = QPushButton("Find the best")
        find.clicked.connect(lambda: self.find_best())
        self.write_button = QPushButton("Write the best")
        self.write_button.setEnabled(False)
        self.write_button.clicked.connect(lambda: self.write_best())
        self.model_label = QLabel("Run a sweep, then the model is fitted to its points.")
        self.model_label.setWordWrap(True)
        self.best_label = QLabel("")
        self.best_label.setWordWrap(True)
        self.plot = pg.PlotWidget()
        self.plot.setBackground(current_theme().plot_surface)
        self.plot.setMinimumHeight(200)
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        warn = QLabel("A sweep writes the ECU's calibration point by point: run it only on a bench or a test "
                      "vehicle where that is safe. The values get their first settings back at the end.")  # fmt: skip
        warn.setWordWrap(True)
        warn.setObjectName("muted")
        form = QFormLayout()
        form.addRow("Measure", self.response)
        plan_row = QHBoxLayout()
        for w in (self.plan, self.n_points, self.settle, self.average):
            plan_row.addWidget(w)
        form.addRow("Plan", plan_row)
        run_row = QHBoxLayout()
        run_row.addWidget(self.run_button)
        run_row.addWidget(self.progress, 1)
        best_row = QHBoxLayout()
        for w in (QLabel("Model"), self.degree, QLabel("Best:"), self.goal, self.target, find, self.write_button):
            best_row.addWidget(w)
        best_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(warn)
        layout.addWidget(self.vars)
        layout.addLayout(form)
        layout.addLayout(run_row)
        middle = QHBoxLayout()
        middle.addWidget(self.results, 1)
        middle.addWidget(self.plot, 1)
        layout.addLayout(middle, 1)
        layout.addLayout(best_row)
        layout.addWidget(self.model_label)
        layout.addWidget(self.best_label)
        self.resize(1000, 720)

    # ------------------------------------------------------------------ the plan

    def _limits(self, name: str, lo: QDoubleSpinBox, hi: QDoubleSpinBox) -> None:
        c = self.cal.a2l.characteristics.get(name) if self.cal.a2l else None
        if c is not None:
            lo.setValue(c.lower)
            hi.setValue(c.upper)

    def set_variable(self, row: int, name: str, lo: float, hi: float, steps: int = 5) -> None:
        box, low, high, n = self.var_rows[row]
        box.setCurrentText(name)
        low.setValue(lo)
        high.setValue(hi)
        n.setValue(steps)

    def ranges(self) -> dict[str, tuple[float, float]]:
        return {box.currentText(): (lo.value(), hi.value()) for box, lo, hi, _n in self.var_rows
                if box.currentText() != NONE}  # fmt: skip

    def make_plan(self) -> list[dict[str, float]]:
        ranges = self.ranges()
        if self.plan.currentIndex() == 1:
            return latin_hypercube(ranges, self.n_points.value())
        steps = {box.currentText(): n.value() for box, _lo, _hi, n in self.var_rows if box.currentText() != NONE}
        return grid(ranges, steps)

    # ------------------------------------------------------------------ the sweep

    def _wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self._stop:
            QApplication.processEvents()
            time.sleep(0.01)

    def _read(self, name: str) -> Any:
        if self.cal.a2l is not None and name in self.cal.a2l.characteristics:
            return self.cal.read(name)
        return self.cal.value(name)

    def toggle(self) -> None:
        if self._running:
            self._stop = True
        else:
            self.run()

    def run(self) -> bool:
        """Run the sweep (see the module docs); False if it could not start or was refused."""
        ranges = self.ranges()
        response = self.response.currentText()
        if not ranges or not response:
            self.model_label.setText("Choose at least one value to sweep, and a measurement.")
            return False
        if self.cal.master is None:
            self.model_label.setText("Connect to the ECU first.")
            return False
        if response not in self.cal.watched:
            self.cal.watch([*self.cal.watched, response])
        plan = self.make_plan()
        self._stop, self._running = False, True
        self.run_button.setText("Stop")
        self.progress.setRange(0, len(plan))
        self.progress.setValue(0)
        self.points = []
        before = self._values_now(list(plan[0]) if plan else [])
        refused = ""
        try:
            self.points = sweep(plan, lambda n, v: self.cal.write(n, v), self._read, [response],
                                self.settle.value(), self.average.value(), wait=self._wait,
                                stop=lambda: self._stop, progress=self._progress, restore=False)  # fmt: skip
        except PermissionError as exc:
            refused = str(exc)
        finally:
            self._running = False
            self.run_button.setText("Run the sweep")
            not_restored = self._restore(before)
        if not_restored:
            self.model_label.setText(f"The values from before could not be written back: {not_restored}. Check the "
                                     "ECU's calibration in the Calibration window.")  # fmt: skip
            return False
        if refused:
            self.model_label.setText(f"Stopped: a write was refused ({refused}). The values from before are back.")
            return False
        self._show_points()
        self.fit_model()
        return True

    def _values_now(self, names: list[str]) -> dict[str, float]:
        """The characteristics' values on the ECU now (those that are one number), to put back after a sweep."""
        out = {}
        for name in names:
            try:
                value = self._read(name)
            except Exception:  # not readable: it cannot be put back either
                continue
            if isinstance(value, int | float):
                out[name] = float(value)
        return out

    def _restore(self, before: dict[str, float]) -> str:
        """Write the values from before the sweep back. They were on the ECU a moment ago, so the large-step
        question does not apply (force). Returns what could not be written back ("" if all were)."""
        failed = []
        for name, value in before.items():
            try:
                self.cal.write(name, value, force=True)
            except Exception as exc:  # writes turned off meanwhile, the link failed
                failed.append(f"{name} ({exc})")
        return ", ".join(failed)

    def _progress(self, k: int, _n: int, point: Point) -> None:
        self.progress.setValue(k)
        self.points.append(point)
        self._show_points()

    def _show_points(self) -> None:
        names = list(self.ranges())
        response = self.response.currentText()
        self.results.setColumnCount(len(names) + 2)
        self.results.setHorizontalHeaderLabels([*names, response, "spread"])
        self.results.setRowCount(len(self.points))
        for row, p in enumerate(self.points):
            cells = [p.settings.get(n, np.nan) for n in names]
            cells += [p.responses.get(response, np.nan), p.spread.get(response, np.nan)]
            for col, v in enumerate(cells):
                self.results.setItem(row, col, QTableWidgetItem(f"{v:.5g}"))
        self._draw()

    # ------------------------------------------------------------------ the model

    def fit_model(self) -> Model | None:
        response = self.response.currentText()
        if not self.points:
            return None
        try:
            self.model = fit(self.points, response, self.degree.value(), list(self.ranges()))
        except ValueError as exc:
            self.model = None
            self.model_label.setText(str(exc))
            return None
        quality = "describes the points well" if self.model.r2 > 0.9 else "describes the points poorly: try " \
                  "another degree, more points, or a longer averaging time"  # fmt: skip
        self.model_label.setText(f"{self.model.text()}: it {quality}.")
        self._draw()
        return self.model

    def find_best(self) -> dict[str, float]:
        if self.model is None and self.fit_model() is None:
            return {}
        assert self.model is not None
        goal = ("max", "min", "target")[self.goal.currentIndex()]
        self.best, value = optimum(self.model, self.ranges(), goal, self.target.value())
        shown = ", ".join(f"{n} = {v:.5g}" for n, v in self.best.items())
        self.best_label.setText(f"Best: {shown}, where the model gives {self.response.currentText()} = {value:.5g}.")
        self.write_button.setEnabled(True)
        self._draw()
        return self.best

    def write_best(self) -> bool:
        if not self.best:
            return False
        try:
            for name, value in self.best.items():
                self.cal.write(name, value)
        except PermissionError as exc:
            self.best_label.setText(f"Not written: {exc}")
            return False
        self.best_label.setText(self.best_label.text() + " Written to the ECU.")
        return True

    def _draw(self) -> None:
        self.plot.clear()
        names = list(self.ranges())
        response = self.response.currentText()
        if not names or not self.points:
            return
        t = current_theme()
        first = names[0]
        x = np.array([p.settings[first] for p in self.points])
        y = np.array([p.responses.get(response, np.nan) for p in self.points])
        self.plot.setLabel("bottom", first)
        self.plot.setLabel("left", response)
        self.plot.plot(x, y, pen=None, symbol="o", symbolSize=7, symbolBrush=t.series[0])
        if self.model is not None and len(names) == 1:
            lo, hi = self.ranges()[first]
            xs = np.linspace(lo, hi, 200)
            self.plot.plot(xs, self.model.predict([{first: float(v)} for v in xs]), pen=pg.mkPen(t.series[1], width=2))
        if self.best:
            self.plot.addItem(
                pg.InfiniteLine(self.best[first], pen=pg.mkPen(t.accent, style=pg.QtCore.Qt.PenStyle.DashLine))
            )


def show(cal: Any, parent: QWidget | None = None) -> AutoCalDialog:
    dlg = AutoCalDialog(cal)
    dlg.show()
    return dlg
