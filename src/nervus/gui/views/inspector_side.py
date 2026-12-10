"""The Data Inspector: beside the plots: the map, the dashboard, the table, the video, bookmarks."""

from __future__ import annotations

import json
from typing import Any, ClassVar

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
)

from nervus.gui.models.simulation_model import Run
from nervus.gui.theme import Theme, current_theme
from nervus.gui.views.inspector_widgets import (
    PENS,
    InspectorPart,
    _literal,
    _SideWindow,
    on_times,
)
from nervus.inspector_project import (
    Note,
    RefLine,
    Zone,
    evaluate,
)


class _SideMixin(InspectorPart):
    """Beside the plots: the map, the dashboard, the table, the video, bookmarks."""

    # ------------------------------------------------------------------ beside the plots: map and dashboard

    SIDE_TITLES: ClassVar[dict[str, str]] = {"map": "Map", "dashboard": "Dashboard", "table": "Table",
                                             "video": "Video", "bookmarks": "Bookmarks"}  # fmt: skip

    def side_page(self, key: str) -> QWidget:
        """The map or the dashboard (made when first needed)."""
        if key not in self._side_pages:
            if key == "map":
                from nervus.gui.views.inspector_map import MapWindow

                self._map = MapWindow(self)
                self._side_pages[key] = self._map
            elif key == "table":
                from nervus.gui.views.inspector_table import SampleTable

                self._table = SampleTable(self)
                self._side_pages[key] = self._table
            elif key == "bookmarks":
                from nervus.gui.views.inspector_bookmarks import BookmarkPanel

                self._bookmarks = BookmarkPanel(self)
                self._side_pages[key] = self._bookmarks
            elif key == "video":
                from nervus.gui.views.inspector_video import VideoPanel

                self._video = VideoPanel(self)
                self._side_pages[key] = self._video
            else:
                from nervus.gui.views.dashboard import DashboardWidget

                dash = DashboardWidget(self)
                dash.suggest_from = self._plotted_with_units
                self._dashboard = dash
                self._side_pages[key] = dash
        return self._side_pages[key]

    def _side_key(self, page: QWidget | None) -> str:
        return next((k for k, p in self._side_pages.items() if p is page), "")

    def side_open(self, key: str) -> bool:
        """Whether the map or the dashboard is shown (beside the plots or in a window of its own)."""
        page = self._side_pages.get(key)
        return page is not None and (key in self._floating or self.side.indexOf(page) >= 0)

    def show_side(self, key: str) -> QWidget:
        """Show the map or the dashboard: beside the plots (or its own window, if it has one)."""
        page = self.side_page(key)
        if key in self._floating:
            self._floating[key].show()
            self._floating[key].raise_()
            return page
        if self.side.indexOf(page) < 0:
            self.side.addTab(page, self.SIDE_TITLES[key])
        self.side.setCurrentWidget(page)
        if not self.side.isVisible():
            self.side.setVisible(True)
            total = sum(self.center.sizes()) or self.width()
            stored = self._layout().get("sizes")
            if isinstance(stored, list) and len(stored) == 2 and min(stored) > 50:
                self.center.setSizes([int(v) for v in stored])
            else:
                self.center.setSizes([int(total * 0.58), int(total * 0.42)])
        self._save_layout()
        return page

    def close_side(self, key: str) -> None:
        """Close the map or the dashboard (beside the plots or its window)."""
        page = self._side_pages.get(key)
        if page is None:
            return
        win = self._floating.pop(key, None)
        if win is not None:
            page.setParent(self)  # a widget without a parent may be freed on another thread
            win.deleteLater()
        index = self.side.indexOf(page)
        if index >= 0:
            self.side.removeTab(index)
        page.setParent(self)  # a widget without a parent may be freed on another thread
        page.hide()
        self.side.setVisible(self.side.count() > 0)
        self._save_layout()

    def float_side(self, key: str) -> QWidget | None:
        """The map or the dashboard in a window of its own; closing that window docks it beside the plots again."""
        page = self._side_pages.get(key)
        if page is None or key in self._floating:
            return None
        index = self.side.indexOf(page)
        if index >= 0:
            self.side.removeTab(index)
        self.side.setVisible(self.side.count() > 0)
        win = _SideWindow(self, key, page)
        win.setWindowTitle(f"{self.SIDE_TITLES[key]} · Data Inspector")
        self._floating[key] = win
        win.resize(1000, 720)
        win.show()
        self._save_layout()
        return win

    def dock_side(self, key: str) -> None:
        """Back beside the plots from its own window."""
        win = self._floating.pop(key, None)
        page = self._side_pages.get(key)
        if win is None or page is None:
            return
        page.setParent(self)  # a widget without a parent may be freed on another thread
        win.deleteLater()
        self.show_side(key)
        page.show()

    def _layout(self) -> dict[str, Any]:
        if self.qsettings is None:
            return {}
        try:
            data = json.loads(str(self.qsettings.value("inspector/layout", "{}")))
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _save_layout(self) -> None:
        """Remember what is beside the plots (and in its own window) and how wide, for the next time."""
        if self.qsettings is None or self._restoring_layout:
            return
        tabs = [self._side_key(self.side.widget(i)) for i in range(self.side.count())]
        data: dict[str, Any] = {"tabs": tabs, "floating": list(self._floating),
                                "current": self._side_key(self.side.currentWidget())}  # fmt: skip
        if self.side.isVisible() and min(self.center.sizes() or [0]) > 50:
            data["sizes"] = self.center.sizes()
        else:
            data["sizes"] = self._layout().get("sizes")
        self.qsettings.setValue("inspector/layout", json.dumps(data))

    def _restore_layout(self) -> None:
        data = self._layout()
        self._restoring_layout = True
        try:
            for key in data.get("tabs", []):
                if key in self.SIDE_TITLES:
                    self.show_side(key)
            for key in data.get("floating", []):
                if key in self.SIDE_TITLES:
                    self.show_side(key)
                    self.float_side(key)
            if data.get("current") in self._side_pages and data["current"] not in self._floating:
                self.side.setCurrentWidget(self._side_pages[data["current"]])
        finally:
            self._restoring_layout = False

    def map_window(self) -> Any:
        """The map of the GPS route, beside the plots (or in its window)."""
        page: Any = self.show_side("map")
        page.reload()
        return page

    def operating_map(self) -> Any:
        """The operating map dialog (Analyse ▸ Operating map…)."""
        from nervus.gui.views.inspector_opmap import show

        return show(self)

    def order_analysis(self) -> Any:
        """The order analysis dialog (Analyse ▸ Find ▸ Order analysis…)."""
        from nervus.gui.views.inspector_orders import show

        return show(self)

    def table_panel(self) -> Any:
        """The plotted signals sample by sample, beside the plots (the cursor goes on if it is off)."""
        table: Any = self.show_side("table")
        if self.cursor_t is None:
            self.set_cursor(True)
        table.reload()
        return table

    def _update_table(self) -> None:
        table = getattr(self, "_table", None)
        if table is not None and self.side_open("table"):
            table.follow(self.cursor_t)
        video = getattr(self, "_video", None)
        if video is not None and self.side_open("video"):
            video.follow(self.cursor_t)

    def bookmark_panel(self) -> Any:
        """Saved views and the notes of the plots, beside the plots."""
        return self.show_side("bookmarks")

    def visible_range(self) -> tuple[float, float] | None:
        """The time shown in the time plots (None if no time plot shows a run)."""
        plots = self._time_plots()
        if not plots or not self.checked_run_labels():
            return None
        x0, x1 = plots[0].vb.viewRange()[0]
        return float(x0), float(x1)

    def video_panel(self) -> Any:
        """A video of the drive beside the plots, in step with the cursor."""
        return self.show_side("video")

    def run_t(self, run: Run) -> np.ndarray:
        """A run's times as shown: its own, shifted by the run's offset (see :meth:`shift_run`)."""
        return np.asarray(run.result.t, dtype=float) + self.project.offsets.get(run.label, 0.0)

    def shift_run(self, label: str, seconds: float) -> None:
        """Show a run *seconds* later (earlier if negative), to line it up with another; 0 takes the shift away."""
        if seconds:
            self.project.offsets[label] = float(seconds)
        else:
            self.project.offsets.pop(label, None)
        self.rebuild_runs()
        self.changed()

    def align_runs(self, condition: str) -> dict[str, float]:
        """Shift the ticked runs so that *condition* (``{Speed} > 5``) first holds at the same time in all of them
        as in the first; returns the shifts. Raises ValueError (naming the run) where it never holds."""
        runs = self.checked_runs()
        events: dict[str, float] = {}
        for run in runs:
            t = np.asarray(run.result.t, dtype=float)

            def get(n: str, r: Run = run) -> np.ndarray | None:
                return self.values(r, n, raw=True)

            holds = np.asarray(evaluate(condition, t, get), dtype=np.float64)
            hits = np.flatnonzero(np.nan_to_num(holds) != 0)
            if not len(hits):
                raise ValueError(f"{run.label}: {condition} never holds")
            events[run.label] = float(t[hits[0]])
        if not runs:
            return {}
        ref = runs[0].label
        target = events[ref] + self.project.offsets.get(ref, 0.0)
        for run in runs[1:]:
            off = target - events[run.label]
            if abs(off) > 1e-12:
                self.project.offsets[run.label] = off
            else:
                self.project.offsets.pop(run.label, None)
        self.rebuild_runs()
        self.changed()
        return {r.label: self.project.offsets.get(r.label, 0.0) for r in runs}

    def against_distance(self) -> str:
        """Draw every time plot against the distance driven (a computed *Distance* from the vehicle speed), so two
        drives of the same road line up place by place. Returns the distance signal's name ('' if none)."""
        name = "Distance"
        if self.project.derived_named(name) is None:
            runs = self.checked_runs()
            speed = next((n for r in runs for n in self.shown_names(r) if self.unit(r, n, raw=True) == "km/h"
                          and "gps" not in n.lower() and "average" not in n.lower()
                          and "genomsnitt" not in n.lower()), None)  # fmt: skip
            if speed is None:
                self.summary.setText("No vehicle speed in km/h to compute the distance from.")
                return ""
            if not self.add_derived(name, f"integral({{{speed}}}) / 3600", "km", plot=False):
                return ""
        for k, plot in enumerate(self.project.plots):
            if plot.over_time and not plot.histogram:
                plot.x_signal = name
                plot.xy_mode = "line"
            del k
        self.changed()
        return name

    def move_cursor_to(self, t: float) -> None:
        """Put cursor A at time *t* (the view follows if *t* is outside it)."""
        if self.cursor_t is None:
            self.set_cursor(True)
        plots = self._time_plots()
        if plots:
            (x0, x1), _ = plots[0].vb.viewRange()
            if not x0 <= t <= x1:
                plots[0].setXRange(t - (x1 - x0) / 2, t + (x1 - x0) / 2, padding=0)
        lines = [c for c in self._cursors if getattr(c, "cursor", "A") == "A"]
        if lines:
            lines[0].setValue(t)  # moves the others and everything that follows the cursor
        else:
            self.cursor_t = t
            self._update_dashboard()
            self._update_table()

    def step_cursor(self, n: int) -> float | None:
        """Move cursor A *n* samples (of the first ticked run) on; returns its new time."""
        runs = self.checked_runs()
        if not runs or not len(runs[0].result.t):
            return None
        t = self.run_t(runs[0])
        if self.cursor_t is None:
            self.set_cursor(True)
        assert self.cursor_t is not None
        k = int(np.clip(np.searchsorted(t, self.cursor_t - 1e-9), 0, len(t) - 1))
        if n > 0 and t[k] > self.cursor_t + 1e-9:
            k -= 1  # between two samples: the next one is one step on
        new = float(t[int(np.clip(k + n, 0, len(t) - 1))])
        self.move_cursor_to(new)
        return new

    def dashboard_panel(self) -> Any:
        """The dashboard: the values at the cursor as instruments (the cursor goes on if it is off)."""
        dash: Any = self.show_side("dashboard")
        self._dashboard_signals()
        if not dash.dashboard.instruments:
            dash.suggest()
        if self.cursor_t is None:
            self.set_cursor(True)
        self._update_dashboard()
        return dash

    def _plotted_with_units(self) -> list[tuple[str, str]]:
        runs = self.checked_runs()
        names = [n for n in self.project.shown_signals()]
        return [(n, next((self.unit(r, n) for r in runs if n in self.shown_names(r)), "")) for n in names]

    def _dashboard_signals(self) -> None:
        dash = getattr(self, "_dashboard", None)
        if dash is None:
            return
        runs = self.checked_runs()
        units: dict[str, str] = {}
        for r in runs:
            for n in self.shown_names(r):
                units.setdefault(n, self.unit(r, n))
        dash.set_signals(sorted(units.items()))

    def _update_dashboard(self) -> None:
        """The dashboard's instruments at the cursor, of the first ticked run."""
        dash = getattr(self, "_dashboard", None)
        runs = self.checked_runs()
        if dash is None or not self.side_open("dashboard") or not runs or self.cursor_t is None:
            return
        run = runs[0]
        t = self.run_t(run)  # shown time: the cursor's, with the run's shift
        at = np.array([self.cursor_t])
        values: dict[str, float] = {}
        for name in dash.dashboard.signals():
            v = self.values(run, name)
            if v is not None and len(t):
                values[name] = float(on_times(at, t, v)[0])
        dash.set_values(values)

    def start_of_day(self) -> float | None:
        """The clock time of t = 0 when *Time of day* is on (of the first ticked run that has one), else None."""
        if not self.tools["clock"].isChecked():
            return None
        return next((r.result.start_of_day for r in self.checked_runs() if r.result.start_of_day is not None), None)

    def _x_unit(self, name: str) -> str:
        for run in self.checked_runs():
            u = self.unit(run, name)
            if u:
                return f" [{u}]"
        return ""

    def _add_markers(self, item: pg.PlotItem, k: int) -> None:
        """In an x-y plot: a dot where each series is at the cursor's time (the car on the route, say)."""
        marker = pg.ScatterPlotItem(size=11, pen=pg.mkPen(current_theme().text, width=1.5),
                                    brush=pg.mkBrush(current_theme().accent))  # fmt: skip
        marker.plot_index = k
        item.addItem(marker, ignoreBounds=True)
        self._markers.append(marker)
        self._update_markers()

    def _update_markers(self) -> None:
        if not getattr(self, "_markers", None) or self.cursor_t is None:
            return
        for marker in self._markers:
            plot = self.project.plots[marker.plot_index]
            pts = []
            for run in self.checked_runs():
                xv = self.values(run, plot.x_signal)
                for shown in plot.signals:
                    y = self.values(run, shown)
                    if xv is not None and y is not None and len(run.result.t):
                        pts.append((float(np.interp(self.cursor_t, self.run_t(run), xv)),
                                    float(np.interp(self.cursor_t, self.run_t(run), y))))  # fmt: skip
            marker.setData(pos=pts)

    def _pen(self, color: str, style: str, width: float) -> Any:
        return pg.mkPen(color, width=width, style=PENS.get(style, Qt.PenStyle.DashLine))

    def _draw_line(self, item: pg.PlotItem, line: RefLine, t: Theme, label: bool = True) -> None:
        text = (_literal(line.label) + ": " if line.label else "") + (
            "{value:.4g}" if not line.vertical else "{value:.4g} s"
        )
        color = line.color or t.warning
        inf = pg.InfiniteLine(line.value, angle=90 if line.vertical else 0, movable=True,
                              pen=self._pen(color, line.style, line.width),
                              hoverPen=pg.mkPen(t.accent, width=line.width + 1), label=text if label else None,
                              labelOpts={"position": 0.92 if line.vertical else 0.97, "color": color,
                                         "anchors": [(0, 0), (0, 0)] if line.vertical else [(1, 1), (1, 1)],
                                         "movable": True})  # fmt: skip
        copies = self._drawn.setdefault(id(line), [])
        copies.append(inf)

        def moving(l_: pg.InfiniteLine = inf, ref: RefLine = line) -> None:
            ref.value = float(l_.value())
            for other in self._drawn.get(id(ref), []):
                if other is not l_:
                    other.blockSignals(True)
                    other.setValue(ref.value)
                    other.blockSignals(False)

        inf.sigPositionChanged.connect(lambda _l: moving())
        inf.sigPositionChangeFinished.connect(lambda _l: self._moved())
        inf.mouseDoubleClickEvent = lambda _ev, ref=line, k=item.vb.index: self.line_dialog(
            ref.vertical, plot=k, line=ref
        )
        item.addItem(inf, ignoreBounds=True)

    def _moved(self) -> None:
        """A line or a zone was dragged: one undo step."""
        self.snapshot()
        self.projectChanged.emit()

    def _draw_zone(self, item: pg.PlotItem, zone: Zone, t: Theme, label: bool = True) -> None:
        color = QColor(zone.color or t.accent)
        fill = QColor(color)
        fill.setAlphaF(max(0.02, min(1.0, zone.opacity)))
        hover = QColor(color)
        hover.setAlphaF(min(1.0, zone.opacity + 0.1))
        region = pg.LinearRegionItem(values=(zone.start, zone.end),
                                     orientation="vertical" if zone.vertical else "horizontal",
                                     brush=pg.mkBrush(fill), hoverBrush=pg.mkBrush(hover),
                                     pen=pg.mkPen(color, width=1), movable=True)  # fmt: skip
        region.setZValue(-10)
        if zone.label and label:
            # inside the zone: right of its start (a time), or above its bottom at the right end (values)
            pg.InfLineLabel(region.lines[0], _literal(zone.label), position=0.96 if zone.vertical else 0.97,
                            anchors=[(0, 0), (0, 0)] if zone.vertical else [(1, 1), (1, 1)],
                            color=color.name())  # fmt: skip
        copies = self._drawn.setdefault(id(zone), [])
        copies.append(region)

        def moving(r: pg.LinearRegionItem = region, ref: Zone = zone) -> None:
            ref.start, ref.end = (float(v) for v in r.getRegion())
            for other in self._drawn.get(id(ref), []):
                if other is not r:
                    other.blockSignals(True)
                    other.setRegion((ref.start, ref.end))
                    other.blockSignals(False)

        region.sigRegionChanged.connect(lambda _r: moving())
        region.sigRegionChangeFinished.connect(lambda _r: self._moved())
        region.mouseDoubleClickEvent = lambda _ev, ref=zone, k=item.vb.index: self.zone_dialog(
            ref.vertical, plot=k, zone=ref
        )
        item.addItem(region, ignoreBounds=True)

    def _draw_note(self, item: pg.PlotItem, note: Note, t: Theme) -> None:
        dot = pg.ScatterPlotItem([note.x], [note.y], size=7, pen=None, brush=pg.mkBrush(t.text))
        text = pg.TextItem(note.text, color=t.text, anchor=(0, 1), fill=pg.mkBrush(QColor(t.plot_surface)))
        text.setPos(note.x, note.y)
        item.addItem(dot, ignoreBounds=True)
        item.addItem(text, ignoreBounds=True)

    def _summary(self) -> str:
        runs, signals = self.checked_runs(), self.project.shown_signals()
        if len(runs) >= 2 and signals:
            a, b = runs[1], runs[0]
            pairs = [(s, self.values(a, s), self.values(b, s)) for s in signals]
            both = [(s, ya, yb) for s, ya, yb in pairs if ya is not None and yb is not None]
            if both:
                parts = []
                for s, ya, yb in both:
                    d = ya - on_times(self.run_t(a), self.run_t(b), yb)
                    d = d[np.isfinite(d)]
                    parts.append(f"{s}: max |Δ| = {float(np.max(np.abs(d))):.3g}" if d.size else
                                 f"{s}: no common time to compare")  # fmt: skip
                return f"{a.label} vs {b.label} — " + ", ".join(parts)
        if not runs:
            return "Tick one or more runs. Every simulation and test result appears here; Load… opens logs."
        return ("Tick signals to plot them in the active plot (click a plot to make it active), or drag them onto a "
                "plot. Right-click a "
                "signal or a plot for more. Right-drag (trackpad: ⌥ + drag) zooms into a rectangle, ⌘/Ctrl + scroll "
                "zooms the time, double-click an axis or F fits.")  # fmt: skip

    def _diff_toggled(self, on: bool) -> None:
        self.project.difference = on
        self.refresh()
