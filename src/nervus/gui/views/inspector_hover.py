"""The Data Inspector's hover read-out: the mouse over a plot against time shows the time and each line's value
there in a small box, with a dot on each line, so a value need not be guessed from the axis."""

from __future__ import annotations

import html
import math
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF

from nervus.gui.theme import current_theme
from nervus.gui.views.inspector_widgets import InspectorPart, clock, value_at


def _number(v: float) -> str:
    return f"{v:.4g}" if abs(v) < 1e4 else f"{v:.0f}"


class _HoverMixin(InspectorPart):
    _hover: tuple[Any, Any, Any] | None = None
    """(plot item, text, dots) of the read-out, or None while it is not shown."""

    def hover_values(self, k: int, at: float) -> list[tuple[str, float, str, str, bool]]:
        """(name, value, unit, colour, on the left axis) of every line in plot *k* at time *at*; NaN where the
        signal was not logged."""
        plot = self.project.plots[k]
        colors = getattr(self, "series_colors", {})
        fallback = current_theme().text_secondary
        out = []
        for p, run, shown, x, y in self._series():
            if p != k:
                continue
            v = value_at(x, y, at) if len(x) else math.nan
            unit = "" if plot.normalized else self.unit(run, shown)
            out.append((self._series_name(run, shown), v, unit, colors.get(shown, fallback), shown not in plot.right))
        return out

    def _hover_moved(self, pos: QPointF) -> None:
        k = next((k for k, item in enumerate(self.plot_items) if item.vb.sceneBoundingRect().contains(pos)), None)
        if k is None or k >= len(self.project.plots) or not self.project.plots[k].over_time:
            self.hide_hover()
            return
        item = self.plot_items[k]
        at = float(item.vb.mapSceneToView(pos).x())
        rows = self.hover_values(k, at)
        if not rows:
            self.hide_hover()
            return
        if self._hover is None or self._hover[0] is not item or self._hover[1].scene() is None:
            self.hide_hover()
            t = current_theme()
            text = pg.TextItem(anchor=(0, 1), fill=pg.mkBrush(t.panel), border=pg.mkPen(t.border))
            text.setZValue(1000)
            dots = pg.ScatterPlotItem(size=8, pen=pg.mkPen(t.text, width=1))
            dots.setZValue(999)
            item.vb.addItem(text, ignoreBounds=True)
            item.vb.addItem(dots, ignoreBounds=True)
            self._hover = (item, text, dots)
        _item, text, dots = self._hover
        start = self.start_of_day()
        head = self.time_text(at) + (f" · {clock(start + at)}" if start is not None else "")
        lines = [f"<b>{html.escape(head)}</b>"]
        for name, v, unit, color, _left in rows:
            value = "not logged here" if not math.isfinite(v) else f"<b>{_number(v)}</b>" + (f" {unit}" if unit else "")
            lines.append(f"<span style='color:{color}'>●</span> {html.escape(name)}: {value}")
        text.setHtml(f"<div style='color:{current_theme().text}'>{'<br>'.join(lines)}</div>")
        left = [(v, c) for _n, v, _u, c, on_left in rows if on_left and math.isfinite(v)]
        dots.setData([at] * len(left), [v for v, _c in left], brush=[pg.mkBrush(c) for _v, c in left])
        (x0, x1), (y0, y1) = item.vb.viewRange()
        mouse = item.vb.mapSceneToView(pos)
        right = at > (x0 + x1) / 2
        low = mouse.y() < (y0 + y1) / 2
        text.setAnchor((1 if right else 0, 1 if low else 0))  # towards the middle: inside the plot
        gap = 14 * item.vb.viewPixelSize()[0]  # beside the dots, not over them
        text.setPos(at - gap if right else at + gap, float(np.clip(mouse.y(), y0, y1)))

    def hide_hover(self) -> None:
        if self._hover is not None:
            item, text, dots = self._hover
            for gi in (text, dots):
                if gi.scene() is not None:
                    item.vb.removeItem(gi)
            self._hover = None
