"""The Data Inspector's order analysis (*Analyse ▸ Find ▸ Order analysis…*): how strongly a vibration or a sound
shakes at each engine order over a run-up, as a map (engine speed × order, the colour the amplitude) and the chosen
orders against the engine speed. The work is done by :func:`nervus.inspector_project.order_map`."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.theme import current_theme
from nervus.inspector_project import order_map


class OrderDialog(QDialog):
    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)
        self.setWindowTitle("Order analysis")
        self.resize(1000, 720)
        self.inspector = inspector
        self.speeds = np.zeros(0)
        self.orders = np.zeros(0)
        self.amplitudes = np.zeros((0, 0))
        self.run = QComboBox()
        self.signal = QComboBox()
        self.signal.setToolTip("The vibration or sound: an accelerometer or a microphone, logged fast (a few hundred "
                               "samples a second or more)")  # fmt: skip
        self.rpm = QComboBox()
        self.piece = QDoubleSpinBox()
        self.piece.setRange(0.02, 10.0)
        self.piece.setDecimals(2)
        self.piece.setValue(0.5)
        self.piece.setSuffix(" s pieces")
        self.piece.setToolTip("Longer pieces separate the orders better; shorter ones follow a fast run-up")
        self.max_order = QDoubleSpinBox()
        self.max_order.setRange(1.0, 64.0)
        self.max_order.setDecimals(1)
        self.max_order.setValue(12.0)
        self.max_order.setPrefix("up to order ")
        self.rpm_step = QDoubleSpinBox()
        self.rpm_step.setRange(10.0, 2000.0)
        self.rpm_step.setDecimals(0)
        self.rpm_step.setValue(100.0)
        self.rpm_step.setSuffix(" rpm bands")
        self.follow = QLineEdit("1, 2, 4")
        self.follow.setToolTip("The orders drawn against the engine speed under the map")
        self.message = QLabel("")
        self.message.setWordWrap(True)
        t = current_theme()
        self.map_view = pg.PlotWidget()
        self.map_view.setBackground(t.plot_surface)
        self.map_view.setLabel("bottom", "Engine speed", "rpm")
        self.map_view.setLabel("left", "Order")
        self.image = pg.ImageItem()
        self.map_view.addItem(self.image)
        self.colorbar = pg.ColorBarItem(colorMap=pg.colormap.get("viridis"), interactive=False, width=14)
        self.colorbar.setImageItem(self.image, insert_in=self.map_view.getPlotItem())
        self.cuts = pg.PlotWidget()
        self.cuts.setBackground(t.plot_surface)
        self.cuts.setLabel("bottom", "Engine speed", "rpm")
        self.cuts.addLegend(offset=(10, 10))
        self.cuts.showGrid(x=True, y=True, alpha=0.3)
        for view in (self.map_view, self.cuts):  # 3000 rpm, not 3 krpm
            for side in ("bottom", "left"):
                view.getAxis(side).enableAutoSIPrefix(False)
        form = QFormLayout()
        form.addRow("Run", self.run)
        sig = QHBoxLayout()
        sig.addWidget(self.signal, 2)
        sig.addWidget(QLabel("against"))
        sig.addWidget(self.rpm, 1)
        form.addRow("Signal", sig)
        how = QHBoxLayout()
        for w in (self.piece, self.max_order, self.rpm_step):
            how.addWidget(w)
        form.addRow("Analysis", how)
        form.addRow("Follow the orders", self.follow)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.map_view, 3)
        layout.addWidget(self.cuts, 2)
        layout.addWidget(self.message)
        self.fill()
        self.run.currentIndexChanged.connect(lambda _k: self.fill())
        for box in (self.signal, self.rpm):
            box.currentIndexChanged.connect(lambda _k: self.compute())
        for spin in (self.piece, self.max_order, self.rpm_step):
            spin.editingFinished.connect(self.compute)
        self.follow.editingFinished.connect(self.draw_cuts)
        self.compute()

    def _run(self) -> Any:
        return next((r for r in self.inspector.sim.runs if r.label == self.run.currentText()), None)

    def fill(self) -> None:
        """The runs and their signals: the engine speed (rpm) and a fast signal are chosen if they are there."""
        insp = self.inspector
        keep = self.run.currentText()
        for b in (self.run, self.signal, self.rpm):
            b.blockSignals(True)
            b.clear()
        self.run.addItems([r.label for r in insp.checked_runs()])
        if self.run.findText(keep) >= 0:
            self.run.setCurrentText(keep)
        run = self._run()
        names = sorted(insp.shown_names(run)) if run is not None else []
        rpm_names = [n for n in names if insp.unit(run, n, raw=True).lower() == "rpm"]
        self.rpm.addItems(rpm_names or names)
        others = [n for n in names if n not in rpm_names]
        self.signal.addItems(others)
        words = ("acc", "vib", "sound", "mic", "noise", "knock")
        pick = next((n for n in others if any(w in n.lower() for w in words)), others[0] if others else "")
        self.signal.setCurrentText(pick)
        for b in (self.run, self.signal, self.rpm):
            b.blockSignals(False)
        self.compute()

    def compute(self) -> np.ndarray:
        """The order map of the chosen signal (the selection's time, if there is one)."""
        insp, run = self.inspector, self._run()
        if run is None or not self.signal.currentText() or not self.rpm.currentText():
            self.message.setText("Choose a run with an engine speed (rpm) and a vibration or sound signal.")
            return self.amplitudes
        t = insp.run_t(run)
        y, rpm = (
            insp.values(run, self.signal.currentText(), raw=True),
            insp.values(run, self.rpm.currentText(), raw=True),
        )
        if y is None or rpm is None:
            return self.amplitudes
        sel = getattr(insp, "selection", None)
        inside = (t >= sel[0]) & (t <= sel[1]) if sel is not None else np.ones(len(t), bool)
        self.speeds, self.orders, self.amplitudes = order_map(t[inside], y[inside], rpm[inside],
                                                              self.max_order.value(), 0.5, self.piece.value(),
                                                              self.rpm_step.value())  # fmt: skip
        if not len(self.speeds):
            self.message.setText("Too few samples for an order analysis: a fast signal over a run-up is needed.")
            self.image.clear()
            self.cuts.clear()
            return self.amplitudes
        dt = float(np.median(np.diff(t[inside]))) if inside.sum() > 1 else 0.0
        top = 60.0 / (2 * dt) / max(float(np.max(self.speeds)), 1.0) if dt > 0 else 0.0
        img = np.nan_to_num(self.amplitudes, nan=0.0)
        self.image.setImage(img, autoLevels=False)
        hi = float(np.nanmax(self.amplitudes)) if np.isfinite(self.amplitudes).any() else 1.0
        self.colorbar.setLevels((0.0, hi or 1.0))
        unit = insp.unit(run, self.signal.currentText())
        self.colorbar.setLabel("left", f"Amplitude{' [' + unit + ']' if unit else ''}")
        step = float(self.speeds[1] - self.speeds[0]) if len(self.speeds) > 1 else self.rpm_step.value()
        self.image.setRect(float(self.speeds[0] - step / 2), float(self.orders[0] - 0.25), step * len(self.speeds),
                           0.5 * len(self.orders))  # fmt: skip
        self.map_view.autoRange()
        where = "in the selection" if sel is not None else "over the whole run"
        strongest = np.unravel_index(int(np.nanargmax(self.amplitudes)), self.amplitudes.shape) \
            if np.isfinite(self.amplitudes).any() else None  # fmt: skip
        found = (f"; the strongest is order {self.orders[strongest[1]]:g} at {self.speeds[strongest[0]]:.0f} rpm"
                 if strongest is not None else "")  # fmt: skip
        limit = f" Orders above {top:.1f} are faster than the samples show at the top speed." if 0 < top < \
            self.max_order.value() else ""  # fmt: skip
        self.message.setText(f"{self.signal.currentText()} {where}, {self.speeds[0]:.0f} to {self.speeds[-1]:.0f} "
                             f"rpm{found}.{limit}")  # fmt: skip
        self.draw_cuts()
        return self.amplitudes

    def followed(self) -> list[float]:
        out = []
        for part in self.follow.text().replace(";", ",").split(","):
            try:
                out.append(float(part))
            except ValueError:
                continue
        return out

    def draw_cuts(self) -> None:
        """The followed orders' amplitudes against the engine speed."""
        self.cuts.clear()
        series = current_theme().series
        for k, order in enumerate(self.followed()):
            col = np.flatnonzero(np.isclose(self.orders, order))
            if not len(col):
                continue
            self.cuts.plot(self.speeds, self.amplitudes[:, col[0]], pen=pg.mkPen(series[k % len(series)], width=2),
                           name=f"order {order:g}", connect="finite")  # fmt: skip


def show(inspector: QWidget) -> OrderDialog:
    dlg = OrderDialog(inspector)
    dlg.show()
    return dlg
