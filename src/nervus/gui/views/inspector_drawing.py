"""The Data Inspector: drawing the plots, undo and redo, the y axes and the timeline."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap

from nervus.gui.models.simulation_model import Run
from nervus.gui.theme import Theme, current_theme
from nervus.gui.views.inspector_widgets import (
    ANTIALIAS_POINTS,
    AXIS_WIDTH,
    DASHES,
    LONG_RUN,
    PENS,
    InspectorPart,
    Series,
    _Axis,
    _TimeAxis,
    _View,
    on_times,
)
from nervus.inspector_project import (
    InspectorProject,
    Plot,
    Style,
    amplitude_spectrum,
    binned_mean,
    time_histogram,
)


def _cached(curve: Any) -> Any:
    """A curve over time drawn once into a picture that is reused until the view changes: moving the cursor (or a
    line, a note) then does not draw tens of thousands of antialiased points again. The curve is clipped to the
    view, so the picture is never larger than the plot."""
    from PySide6.QtWidgets import QGraphicsItem

    curve.curve.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
    return curve


class _DrawingMixin(InspectorPart):
    """Drawing the plots, undo and redo, and the drawing's helpers."""

    # ------------------------------------------------------------------ drawing

    def _apply_theme(self, t: Theme) -> None:
        self.area.setBackground(t.plot_surface)
        self.refresh()

    def _series(self) -> list[Series]:
        """(plot, run, shown name, x, y) for everything plotted (differences already taken, normalised, against
        the x signal of an x-y plot)."""
        runs = self.checked_runs()
        diff = self.project.difference and len(runs) >= 2
        ref = runs[0] if diff else None
        out: list[Series] = []
        for k, plot in enumerate(self.project.plots):
            for shown in plot.signals:
                for run in runs:
                    y = self.values(run, shown)
                    if y is None:
                        continue
                    t = self.run_t(run)
                    if ref is not None:
                        yr = self.values(ref, shown)
                        if run is ref or yr is None:
                            continue
                        y = y - on_times(t, self.run_t(ref), yr)
                    if plot.normalized:
                        finite = y[np.isfinite(y)]
                        if finite.size:
                            lo, hi = float(finite.min()), float(finite.max())
                            y = (y - lo) / (hi - lo) if hi > lo else y - lo
                    x = t
                    span = self.selection or (
                        tuple(sorted((self.cursor_t, self.cursor_b)))
                        if self.cursor_t is not None and self.cursor_b is not None else None)  # fmt: skip
                    if (plot.histogram or plot.spectrum) and span is not None:
                        a, b = span
                        inside = (t >= a) & (t <= b)
                        out.append((k, run, shown, t[inside], y[inside]))
                        continue
                    if plot.x_signal and not plot.histogram:
                        xv = self.values(run, plot.x_signal)
                        if xv is None:
                            continue
                        x = xv
                    out.append((k, run, shown, x, y))
        return out

    def _ensure_plots(self, n: int) -> None:
        """Exactly *n* plot items, reused from the last drawing (creating plots is the slow part)."""
        while len(self.plot_items) > n:
            item = self.plot_items.pop()
            self._extra_axes(item, 0)
            self._axis_boxes.pop(id(item), None)
            right = self._right_views.pop(id(item), None)
            if right is not None and right.scene() is not None:
                right.scene().removeItem(right)
            self.area.removeItem(item)
        while len(self.plot_items) < n:
            vb = _View(self)
            item = self.area.addPlot(
                row=len(self.plot_items),
                col=0,
                viewBox=vb,
                axisItems={
                    "bottom": _TimeAxis("bottom"),
                    "top": _TimeAxis("top"),
                    "left": _Axis("left"),
                    "right": _Axis("right"),
                },
            )  # _Axis: no "(x0.001)" or "mkm", the values as they are, in their unit; a double-click fits
            for side in ("bottom", "top"):
                item.getAxis(side).on_double = self.fit_time
            item.getAxis("left").on_double = lambda v=vb: self.fit_values(v.index)
            item.showGrid(x=True, y=True, alpha=0.4)
            item.setDownsampling(auto=True, mode="peak")
            item.setClipToView(True)
            item.addLegend(offset=(10, 10))
            vb.sigRangeChangedManually.connect(lambda _m, v=vb: self._range_changed_by_user(v))
            vb.sigXRangeChanged.connect(lambda *_a: self._stats_timer.start())
            vb.sigXRangeChanged.connect(lambda *_a, v=vb: self._follow_timeline(v))
            if self.tools["zoombox"].isChecked():
                vb.setMouseMode(pg.ViewBox.RectMode)
            self.plot_items.append(item)

    def refresh(self) -> None:
        t = current_theme()
        project = self.project
        if not project.plots:
            project.plots = [Plot()]
        self.active = min(self.active, len(project.plots) - 1)
        old_x = None
        time_plots = self._time_plots()
        if project.xrange is None and time_plots and not time_plots[0].vb.autoRangeEnabled()[0]:
            old_x = tuple(time_plots[0].vb.viewRange()[0])
        for owner, bar in getattr(self, "_colorbars", []):
            owner.layout.removeItem(bar)
            bar.setParentItem(None)
            if bar.scene() is not None:
                bar.scene().removeItem(bar)
        self._colorbars: list[tuple[Any, Any]] = []
        self._ensure_plots(len(project.plots))
        grid = self.area.ci.layout
        for k, plot in enumerate(project.plots):  # each plot's height compared to the others
            grid.setRowStretchFactor(k, max(1, round(plot.size * 20)))
        self._cursors, self._drawn = [], {}
        self._markers = []
        series = self._series()
        keys: list[tuple[str, str]] = []  # (run, signal): the colour follows it, in the order first plotted
        for _k, run, shown, _x, _y in series:
            if (run.label, shown) not in keys:
                keys.append((run.label, shown))
        n_runs = len(self.checked_runs())
        diff = project.difference and n_runs >= 2
        n = len(project.plots)
        first_time: pg.PlotItem | None = None
        duration = max((float(r.result.t[-1] - r.result.t[0]) for r in self.checked_runs() if len(r.result.t)),
                       default=0.0)  # fmt: skip
        from nervus.gui.views.preferences import time_format

        long_run = duration >= LONG_RUN and time_format(self.qsettings) == "auto"
        for k, plot in enumerate(project.plots):
            item = self.plot_items[k]
            vb = item.vb
            vb.index, vb.xy = k, not plot.over_time
            item.clear()
            item.setTitle(None)
            # x-y: the x values are not in order, which clipping and downsampling assume
            item.setClipToView(plot.over_time)
            item.setDownsampling(auto=plot.over_time, mode="peak")
            legend = item.legend
            legend.clear()
            for axis in ("left", "bottom"):
                ax = item.getAxis(axis)
                ax.setPen(pg.mkPen(t.plot_grid))
                ax.setTextPen(pg.mkPen(t.text_secondary))
            legend.setLabelTextColor(t.text_secondary)
            surface = QColor(t.plot_surface)
            surface.setAlpha(200)
            legend.setBrush(pg.mkBrush(surface))
            item.setLogMode(y=plot.log_y)
            mine = [s for s in series if s[0] == k]
            units = set()
            right_units: set[str] = set()
            right = self._right_views.get(id(item))
            if right is not None:
                right.clear()
            # an axis per unit or per signal: the first on the plot's own axis, the others beside it
            multi = plot.over_time and plot.axes != "shared" and not plot.normalized and not plot.log_y
            groups: dict[str, list[tuple[str, str]]] = {}  # axis -> (signal, colour)
            if multi:
                for _k, run, shown, _x, _y in mine:
                    groups.setdefault(self.unit(run, shown) if plot.axes == "unit" else shown, [])
            group_names = list(groups)
            extras = self._extra_axes(item, max(0, len(group_names) - 1))
            for extra, _ax, _f in extras:
                extra.clear()
            for _k, run, shown, xs, y in mine:
                idx = keys.index((run.label, shown))
                unit = self.unit(run, shown)
                group = (unit if plot.axes == "unit" else shown) if multi else ""
                if (group_names.index(group) == 0) if multi else (shown not in plot.right or not plot.over_time):
                    units.add(unit)
                style = project.styles.get(shown, Style())
                if style.color:  # its own colour: runs differ by the dash
                    color, dash = style.color, DASHES[self.checked_runs().index(run) % 4]
                else:
                    color, dash = t.series[idx % len(t.series)], DASHES[(idx // len(t.series)) % 4]
                if style.line != "solid" and style.line in PENS:
                    dash = PENS[style.line]
                dense = len(xs) > ANTIALIAS_POINTS
                width = style.width
                if dense and dash != Qt.PenStyle.SolidLine:  # a dashed dense curve takes seconds to draw, and its
                    dash, width = Qt.PenStyle.SolidLine, max(1.0, width - 1)  # dashes cannot be seen: thinner
                pen = None if style.line == "none" else pg.mkPen(color, width=width, style=dash)
                label = self._series_name(run, shown)
                label += (f" [{unit}]" if unit and not plot.normalized else "") + (" − first" if diff else "")
                kwargs: dict[str, Any] = {"pen": pen, "name": label, "antialias": not dense, "connect": "finite"}
                if style.markers or style.line == "none" or (plot.x_signal and len(xs) < 3000):
                    kwargs.update(symbol="o", symbolSize=4 if style.line != "none" else 5, symbolPen=None,
                                  symbolBrush=pg.mkBrush(color))  # fmt: skip
                if plot.spectrum:
                    freq, amp = amplitude_spectrum(xs, y)
                    item.plot(freq, amp, pen=pg.mkPen(color, width=1.5), name=label)
                elif plot.histogram:
                    edges, seconds = time_histogram(xs, y, plot.histogram)
                    fill = QColor(color)
                    fill.setAlpha(90)
                    item.plot(edges, seconds, stepMode="center", fillLevel=0, brush=pg.mkBrush(fill),
                              pen=pg.mkPen(color, width=1.5), name=label)  # fmt: skip
                elif plot.x_signal:
                    self._draw_xy(item, plot, run, xs, y, color, pen, style, label, kwargs)
                elif multi and group_names.index(group) > 0:  # against an axis of its own beside the plot's
                    curve = _cached(pg.PlotDataItem(xs, y, **{k: v for k, v in kwargs.items() if k != "name"}))
                    extras[group_names.index(group) - 1][0].addItem(curve)
                    legend.addItem(curve, label)
                elif shown in plot.right and not multi:  # against the second y axis
                    curve = _cached(pg.PlotDataItem(xs, y, **{k: v for k, v in kwargs.items() if k != "name"}))
                    self._right_view(item).addItem(curve)
                    legend.addItem(curve, label + " (right)")
                    right_units.add(unit)
                else:
                    _cached(item.plot(xs, y, **kwargs))
                if multi:
                    groups[group].append((shown, color))
                if self.tools["samples"].isChecked() and plot.over_time and not plot.histogram:
                    if multi:
                        k_axis = group_names.index(group)
                        target = item if k_axis == 0 else extras[k_axis - 1][0]
                    else:
                        target = item if shown not in plot.right else self._right_view(item)
                    self._draw_samples(target, run, shown, xs, y, color)
            legend.setVisible(bool(mine) and (len(mine) > 1 or n > 1))
            if plot.spectrum and mine:
                self._draw_orders(item, mine[0][1], mine[0][3])
            if plot.spectrum:
                ylabel = plot.ylabel or (
                    "amplitude" + (f" [{next(iter(units))}]" if len(units) == 1 and next(iter(units)) else "")
                )
            elif plot.histogram:
                ylabel = plot.ylabel or "time (s)"
            elif plot.normalized:
                ylabel = plot.ylabel or "normalised (0–1)"
            else:
                ylabel = plot.ylabel or (next(iter(units)) if len(units) == 1 else "")
            item.getAxis("left").labelStyle = {}  # its colour, after an axis of a signal of its own
            item.setLabel("left", ylabel)
            if multi and group_names:
                self._label_axes(item, plot, groups, [item.getAxis("left")] + [ax for _v, ax, _f in extras])
            if right_units and not multi:
                item.showAxis("right")
                item.getAxis("right").setStyle(showValues=True)
                item.setLabel("right", " / ".join(sorted(u for u in right_units if u)))
                item.getAxis("right").setPen(pg.mkPen(t.plot_grid))
                item.getAxis("right").setTextPen(pg.mkPen(t.text_secondary))
                item.getAxis("right").setWidth(64)  # room for its numbers and label (it does not grow by itself)
                self._right_view(item).enableAutoRange(y=True)
            elif plot.over_time and any(p.right and p.axes == "shared" for p in project.plots if p.over_time):
                item.showAxis("right")  # an empty margin as wide as another plot's right axis: times line up
                item.setLabel("right", None)
                item.getAxis("right").setStyle(showValues=False)
                item.getAxis("right").setPen(pg.mkPen(None))
                item.getAxis("right").setWidth(64)
            else:
                item.hideAxis("right")
            if plot.title:
                item.setTitle(plot.title, color=t.text, size="11pt")
            if plot.ymin is not None and plot.ymax is not None and plot.ymax > plot.ymin:
                item.setYRange(plot.ymin, plot.ymax, padding=0)
                item.enableAutoRange(y=False)
            else:
                item.enableAutoRange(y=True)
                vb.setAutoVisible(y=True)
            own = [(x, False) for x in plot.zones] + ([(x, True) for x in project.zones] if plot.over_time else [])
            for zone, shared in own:
                self._draw_zone(item, zone, t, label=k == 0 or not shared or not zone.vertical)
            lines = [(x, False) for x in plot.lines] + ([(x, True) for x in project.lines] if plot.over_time else [])
            for line, shared in lines:
                self._draw_line(item, line, t, label=k == 0 or not shared or not line.vertical)  # a time's label once
            for note in plot.notes:
                self._draw_note(item, note, t)
            if not plot.over_time:
                if plot.spectrum:
                    item.setLabel("bottom", "frequency", units="Hz")
                elif plot.histogram:
                    item.setLabel("bottom", " / ".join(sorted(u for u in units if u)) or "value")
                else:
                    item.setLabel("bottom", plot.x_signal + self._x_unit(plot.x_signal))
                item.getAxis("bottom").setStyle(showValues=True)
                item.setXLink(None)
                item.enableAutoRange(x=True)
            else:
                last_time = all(not p.over_time for p in project.plots[k + 1 :])
                # below: the time into the run (seconds, or m:ss for long runs); above the first plot: the
                # time of day, when it is on and the log has it
                start = self.start_of_day()
                axis = item.getAxis("bottom")
                axis.mode = "elapsed" if long_run else "seconds"
                small = self._plot_px() < 140  # many plots squeezed: the time only under the last one
                item.getAxis("left").setStyle(maxTickLevel=0 if self._plot_px() < 110 else 1)  # fewer, apart
                axis.setStyle(showValues=last_time or not small)  # else every plot: where in time, also zoomed in
                fmt = "h:mm:ss" if duration >= 3600 else "m:ss"
                item.setLabel("bottom", (project.xlabel or f"time ({fmt if long_run else 's'})") if last_time else None)
                top = item.getAxis("top")
                if start is not None and first_time is None:
                    top.mode, top.start = "clock", start
                    item.showAxis("top")
                    top.setStyle(showValues=True)
                    top.setTextPen(pg.mkPen(t.accent))
                    top.setPen(pg.mkPen(t.plot_grid))
                    item.setLabel("top", "time of day", color=t.accent)
                else:
                    item.hideAxis("top")
                if first_time is None:
                    first_time = item
                    item.setXLink(None)
                else:
                    item.setXLink(first_time)
                for which, at in (("A", self.cursor_t), ("B", self.cursor_b)):
                    if at is None:
                        continue
                    cur = pg.InfiniteLine(at, angle=90, movable=True,
                                          pen=pg.mkPen(t.text_secondary if which == "A" else t.accent, width=1,
                                                       style=Qt.PenStyle.DashLine),
                                          hoverPen=pg.mkPen(t.accent, width=2),
                                          label=which if self.cursor_b is not None and k == 0 else None,
                                          labelOpts={"position": 0.97, "color": t.text_secondary})  # fmt: skip
                    cur.cursor = which
                    cur.sigPositionChanged.connect(self._move_cursor)
                    item.addItem(cur, ignoreBounds=True)
                    self._cursors.append(cur)
            if plot.x_signal and not plot.histogram and self.cursor_t is not None:
                self._add_markers(item, k)
        self._align_axes()
        if first_time is not None:
            if project.xrange is not None:
                first_time.setXRange(*project.xrange, padding=0)
            elif old_x is not None:
                first_time.setXRange(*old_x, padding=0)
            else:
                first_time.enableAutoRange(x=True)
        self._selection_items = []  # the plots were cleared
        self._draw_timeline(series, keys, long_run)
        self._draw_selection()
        self._mark_active()
        self._sync_buttons()
        self._apply_height()
        self.diff.blockSignals(True)
        self.diff.setChecked(project.difference)
        self.diff.blockSignals(False)
        self.summary.setText(self._cursor_text() if self.cursor_t is not None else self._summary())
        self._stats_timer.start()
        self._update_swatches(keys)
        table = getattr(self, "_table", None)
        if table is not None and self.side_open("table"):
            table.reload()
        bookmarks = getattr(self, "_bookmarks", None)
        if bookmarks is not None and self.side_open("bookmarks"):
            bookmarks.reload()
        self.snapshot()

    # ------------------------------------------------------------------ undo

    def _project_state(self) -> str:
        data = self.project.to_dict()
        for key in ("xrange", "sources", "shown_runs", "version"):  # zooming and loading are not undone
            data.pop(key, None)
        return json.dumps(data, sort_keys=True)

    def snapshot(self) -> None:
        """Remember the project as it is now, if it changed (one undo step)."""
        if self._restoring:
            return
        state = self._project_state()
        if state != self._state:
            if self._state:
                self._undo.append(self._state)
                del self._undo[:-100]
            self._redo.clear()
            self._state = state
        self.tools["undo"].setEnabled(bool(self._undo))
        self.tools["redo"].setEnabled(bool(self._redo))

    def _restore(self, state: str) -> None:
        data = json.loads(state)
        keep = self.project
        project = InspectorProject.from_dict(data)
        project.sources, project.shown_runs, project.xrange = keep.sources, keep.shown_runs, keep.xrange
        self.project = project
        self._state = state
        self._restoring = True
        try:
            self.invalidate()
            self._runs_changed()
        finally:
            self._restoring = False
        self.tools["undo"].setEnabled(bool(self._undo))
        self.tools["redo"].setEnabled(bool(self._redo))
        self.projectChanged.emit()

    def undo(self) -> None:
        if self._undo:
            self._redo.append(self._state)
            self._restore(self._undo.pop())

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self._state)
            self._restore(self._redo.pop())

    # ------------------------------------------------------------------ helpers of the drawing

    def _update_swatches(self, keys: list[tuple[str, str]]) -> None:
        """A square of its colour next to every plotted signal in the list (and the plot it is in)."""
        t = current_theme()
        colors: dict[str, str] = {}
        for idx, (_run, shown) in enumerate(keys):
            style = self.project.styles.get(shown)
            colors.setdefault(shown, style.color if style and style.color else t.series[idx % len(t.series)])
        self.series_colors = colors
        self.signals.blockSignals(True)
        for i in range(self.signals.count()):
            item = self.signals.item(i)
            color = colors.get(item.text())
            if color is None:
                item.setIcon(QIcon())
                continue
            pix = QPixmap(12, 12)
            pix.fill(QColor(color))
            item.setIcon(QIcon(pix))
        self.signals.blockSignals(False)

    def measured_times(self, run: Run, shown: str) -> np.ndarray | None:
        """The times a log's value was really measured (None: a simulation or a computed signal)."""
        names = self.file_names(run)
        return run.result.measured_times(names[shown]) if shown in names else None

    def _draw_samples(self, target: Any, run: Run, shown: str, xs: np.ndarray, y: np.ndarray, color: str) -> None:
        """Dots at the measured samples of a logged value, on its (drawn) line."""
        times = self.measured_times(run, shown)
        if times is None or len(xs) < 2:
            return
        times = times[(times >= xs[0]) & (times <= xs[-1])]
        dots = pg.ScatterPlotItem(times, on_times(times, xs, y), size=5, brush=pg.mkBrush(color),
                                  pen=pg.mkPen(current_theme().plot_surface, width=1))  # fmt: skip
        dots.setZValue(5)
        target.addItem(dots)

    def _draw_xy(self, item: pg.PlotItem, plot: Plot, run: Run, xs: np.ndarray, y: np.ndarray, color: str,
                 pen: Any, style: Style, label: str, kwargs: dict[str, Any]) -> None:  # fmt: skip
        """One series of an x-y plot: a line, points (coloured by another signal), or the mean in ranges of x."""
        if plot.xy_mode == "binned":
            centres, means, _count = binned_mean(xs, y, plot.xy_bins)
            item.plot(centres, means, pen=pg.mkPen(color, width=2), symbol="o", symbolSize=7, symbolPen=None,
                      symbolBrush=pg.mkBrush(color), name=label + " (mean)", connect="finite")  # fmt: skip
            return
        if plot.xy_mode == "points":
            c = self.values(run, plot.color_by) if plot.color_by else None
            if c is not None:
                ok = np.isfinite(c) & np.isfinite(xs) & np.isfinite(y)
                lo, hi = (float(np.min(c[ok])), float(np.max(c[ok]))) if ok.any() else (0.0, 1.0)
                cmap = pg.colormap.get("viridis")
                norm = (c[ok] - lo) / (hi - lo) if hi > lo else np.zeros(int(ok.sum()))
                brushes = [pg.mkBrush(q) for q in cmap.map(norm, mode="qcolor")]
                item.addItem(pg.ScatterPlotItem(xs[ok], y[ok], size=5, pen=None, brush=brushes, name=label))
                unit = self.unit(run, plot.color_by)
                bar = pg.ColorBarItem(values=(lo, hi), colorMap=cmap, interactive=False, width=14,
                                      label=plot.color_by + (f" [{unit}]" if unit else ""))  # fmt: skip
                item.layout.addItem(bar, 2, 5)
                self._colorbars.append((item, bar))
                return
            item.plot(xs, y, pen=None, symbol="o", symbolSize=4, symbolPen=None, symbolBrush=pg.mkBrush(color),
                      name=label)  # fmt: skip
            return
        kwargs["pen"] = pen if style.line != "solid" or style.color else pg.mkPen(color, width=1)
        item.plot(xs, y, **kwargs)

    def xy_dialog(self, index: int | None = None) -> Any:
        from nervus.gui.views.inspector_dialogs import XyDialog

        dlg = XyDialog(self, self.active if index is None else index)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ y axes and the timeline

    def _extra_axes(self, item: pg.PlotItem, n: int) -> list[tuple[pg.ViewBox, _Axis, Any]]:
        """*n* more y axes on the left of a plot, beside its own, each with a view of its own over the same time
        (made or taken away as needed): an axis per unit or per signal."""
        box, extras = self._axis_boxes.get(id(item), (None, []))
        left = item.getAxis("left")
        while len(extras) > n:
            vb, ax, follow = extras.pop()
            item.vb.sigResized.disconnect(follow)
            if box is not None:
                box.layout.removeItem(ax)
            for gone in (ax, vb):
                if gone.scene() is not None:
                    gone.scene().removeItem(gone)
        while len(extras) < n and item.scene() is not None:
            vb = pg.ViewBox()
            vb.setZValue(-10)  # under the plot's own view, which keeps the mouse (drag, zoom, menu)
            item.scene().addItem(vb)
            vb.setXLink(item.vb)
            ax = _Axis("left")
            ax.linkToView(vb)
            ax.setWidth(AXIS_WIDTH)

            def follow(*_a: Any, main: pg.ViewBox = item.vb, other: pg.ViewBox = vb) -> None:
                other.setGeometry(main.sceneBoundingRect())
                other.linkedViewChanged(main, other.XAxis)

            item.vb.sigResized.connect(follow)
            extras.append((vb, ax, follow))
        if extras and box is None:  # the plot's own axis moves into a box with the others
            item.layout.removeItem(left)
            box = pg.GraphicsLayout()
            box.layout.setContentsMargins(0, 0, 0, 0)
            box.layout.setHorizontalSpacing(0)
            item.layout.addItem(box, 2, 0)
            box.layout.addItem(left, 0, 0)
        if box is not None:
            for j, (_vb, ax, _f) in enumerate(extras, 1):
                if ax.parentItem() is not box:
                    box.layout.addItem(ax, 0, j)
            if not extras:  # back where it was
                box.layout.removeItem(left)
                item.layout.removeItem(box)
                left.setParentItem(item)
                item.layout.addItem(left, 2, 0)
                if box.scene() is not None:
                    box.scene().removeItem(box)
                box = None
        for _vb, _ax, follow in extras:
            follow()
        self._axis_boxes[id(item)] = (box, extras)
        return extras

    def _label_axes(self, item: pg.PlotItem, plot: Plot, groups: dict[str, list[tuple[str, str]]],
                    axes: list[pg.AxisItem]) -> None:  # fmt: skip
        """The axes of a plot with an axis per unit or per signal: each named and, with one signal, in its
        colour."""
        t = current_theme()
        for (name, members), ax in zip(groups.items(), axes, strict=False):
            signals = list(dict.fromkeys(s for s, _c in members))
            color = members[0][1] if len(signals) == 1 and members else t.text_secondary
            if plot.axes == "signal":
                run = self.checked_runs()[0] if self.checked_runs() else None
                unit = self.unit(run, name) if run is not None else ""
                text = name + (f" [{unit}]" if unit else "")
            else:
                text = name or "value"
            ax.setPen(pg.mkPen(color))
            ax.setTextPen(pg.mkPen(color))
            ax.labelStyle = {}
            ax.setLabel(text, color=color)
            ax.setStyle(maxTickLevel=0 if self._plot_px() < 110 else 1)
        for vb in (ax.linkedView() for ax in axes[1:]):
            if vb is not None and plot.ymin is None:
                vb.enableAutoRange(y=True)
                vb.setAutoVisible(y=True)

    def _align_axes(self) -> None:
        """The same room on the left of every plot over time, so their times line up also when one has several
        y axes side by side."""
        counts = {}
        for item, plot in zip(self.plot_items, self.project.plots, strict=False):
            if plot.over_time:
                counts[id(item)] = 1 + len(self._axis_boxes.get(id(item), (None, []))[1])
        widest = max(counts.values(), default=1)
        for item, plot in zip(self.plot_items, self.project.plots, strict=False):
            if plot.over_time:
                more = widest - counts[id(item)]
                item.getAxis("left").setWidth(None if widest == 1 else AXIS_WIDTH * (1 + more))

    def _draw_timeline(self, series: list[Series], keys: list[tuple[str, str]], long_run: bool) -> None:
        """The timeline under the plots: every ticked run's first plotted signal, faintly, over the whole time."""
        if not self.timeline.isVisible():
            return
        t = current_theme()
        curves, seen = [], set()
        for k, run, shown, xs, y in series:
            if self.project.plots[k].over_time and run.label not in seen:
                seen.add(run.label)
                idx = keys.index((run.label, shown))
                curves.append((xs, y, t.series[idx % len(t.series)]))
        if not curves:  # nothing plotted: the runs' time still
            curves = [(self.run_t(r), np.full(len(r.result.t), np.nan), t.text_secondary) for r in self.checked_runs()]
        axis = self.timeline.getPlotItem().getAxis("bottom")
        axis.mode = "elapsed" if long_run else "seconds"
        self.timeline.apply_theme()
        self.timeline.redraw(curves)
        plots = self._time_plots()
        if plots:
            self._follow_timeline(plots[0].vb)

    def _follow_timeline(self, vb: pg.ViewBox) -> None:
        plots = self._time_plots()
        if self.timeline.isVisible() and plots and vb is plots[0].vb:
            x0, x1 = vb.viewRange()[0]
            self.timeline.follow(float(x0), float(x1))

    def _right_view(self, item: pg.PlotItem) -> pg.ViewBox:
        """The second view of a plot, for its right y axis (shares the time axis), made when first needed."""
        vb = self._right_views.get(id(item))
        if vb is None:
            vb = pg.ViewBox()
            item.scene().addItem(vb)
            item.getAxis("right").linkToView(vb)
            vb.setXLink(item.vb)

            def follow(main: pg.ViewBox = item.vb, other: pg.ViewBox = vb) -> None:
                other.setGeometry(main.sceneBoundingRect())
                other.linkedViewChanged(main, other.XAxis)

            item.vb.sigResized.connect(lambda *_a: follow())
            follow()
            self._right_views[id(item)] = vb
        return vb

    def set_right_axis(self, name: str, on: bool) -> None:
        """Draw a signal against the right y axis of its plot (or back on the left)."""
        k = self.project.plot_of(name)
        if k is None:
            return
        right = self.project.plots[k].right
        if on and name not in right:
            right.append(name)
        elif not on and name in right:
            right.remove(name)
        self.changed()
