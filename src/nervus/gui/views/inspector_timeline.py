"""The Data Inspector's timeline: the whole time of the ticked runs in a strip under the plots, with the time the
plots show as a shaded window (as in INCA's MDA). Drag the window to move along the time, drag its edges to zoom,
click beside it to move it there, and double-click to show everything again."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from nervus.gui.theme import current_theme

HEIGHT = 64
"""The height of the strip, in pixels."""


class Timeline(pg.PlotWidget):  # type: ignore[misc]
    def __init__(self, inspector: Any, axis: pg.AxisItem) -> None:
        super().__init__(axisItems={"bottom": axis})
        self.inspector = inspector
        self.setFixedHeight(HEIGHT)
        self.setToolTip("The whole time: drag the window to move along, its edges to zoom; click beside it to go "
                        "there; double-click to show everything")  # fmt: skip
        item = self.getPlotItem()
        item.hideAxis("left")
        item.setMouseEnabled(x=False, y=False)
        item.hideButtons()
        item.setMenuEnabled(False)
        item.getViewBox().setDefaultPadding(0)
        self.span = (0.0, 1.0)
        self.region = pg.LinearRegionItem((0.0, 1.0), swapMode="block")
        self.region.setZValue(10)
        self.region.sigRegionChanged.connect(self._moved)
        self._following = False
        self.scene().sigMouseClicked.connect(self._clicked)
        self.apply_theme()

    def apply_theme(self) -> None:
        t = current_theme()
        self.setBackground(t.plot_surface)
        axis = self.getPlotItem().getAxis("bottom")
        axis.setPen(pg.mkPen(t.plot_grid))
        axis.setTextPen(pg.mkPen(t.text_secondary))
        fill = QColor(t.accent)
        fill.setAlpha(50)
        self.region.setBrush(pg.mkBrush(fill))
        hover = QColor(t.accent)
        hover.setAlpha(80)
        self.region.setHoverBrush(pg.mkBrush(hover))
        for line in self.region.lines:
            line.setPen(pg.mkPen(t.accent, width=2))

    def redraw(self, curves: list[tuple[np.ndarray, np.ndarray, str]]) -> None:
        """The whole time of the runs, with their first plotted signal each, faintly (*curves*: time, values,
        colour)."""
        item = self.getPlotItem()
        item.clear()
        lo, hi = np.inf, -np.inf
        for t, y, color in curves:
            if len(t) < 2:
                continue
            lo, hi = min(lo, float(t[0])), max(hi, float(t[-1]))
            finite = y[np.isfinite(y)]
            if not finite.size:
                continue
            a, b = float(finite.min()), float(finite.max())
            pen = QColor(color)
            pen.setAlpha(150)
            item.plot(t, (y - a) / (b - a) if b > a else y * 0 + 0.5, pen=pg.mkPen(pen, width=1), connect="finite",
                      antialias=False)  # fmt: skip
        item.setDownsampling(auto=True, mode="peak")
        item.setClipToView(True)
        if not np.isfinite(lo) or hi <= lo:
            lo, hi = 0.0, 1.0
        self.span = (lo, hi)
        item.addItem(self.region)
        item.setXRange(lo, hi, padding=0)
        item.setYRange(-0.08, 1.08, padding=0)

    def follow(self, x0: float, x1: float) -> None:
        """Show the time the plots show as the window (without moving the plots again)."""
        self._following = True
        try:
            self.region.setRegion((x0, x1))
        finally:
            self._following = False

    def _moved(self) -> None:
        if self._following:
            return
        lo, hi = self.region.getRegion()
        if hi > lo:
            self.inspector.show_time(float(lo), float(hi))

    def _clicked(self, ev: Any) -> None:
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        if ev.double():
            ev.accept()
            self.inspector.fit_time()
            return
        x = float(self.getPlotItem().vb.mapSceneToView(ev.scenePos()).x())
        lo, hi = self.region.getRegion()
        if not lo <= x <= hi:  # beside the window: the window moves there, the same width
            half = (hi - lo) / 2
            self.region.setRegion((x - half, x + half))
