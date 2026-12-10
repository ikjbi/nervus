"""The Data Inspector: the plots: adding and arranging them, fitting, zooming and scrolling."""

from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtWidgets import (
    QInputDialog,
    QMenu,
)

from nervus.gui.models.simulation_model import Run
from nervus.gui.theme import current_theme
from nervus.gui.views.inspector_dialogs import (
    FindDialog,
)
from nervus.gui.views.inspector_widgets import (
    READABLE,
    InspectorPart,
)
from nervus.inspector_project import (
    MAX_SIZE,
    MIN_SIZE,
    Plot,
)


class _PlotsMixin(InspectorPart):
    """The plots: adding and arranging them, fitting, zooming and scrolling."""

    # ------------------------------------------------------------------ plots

    def add_plot(self) -> None:
        self.project.plots.append(Plot())
        self.active = len(self.project.plots) - 1
        self.refresh()

    def remove_plot(self, index: int | None = None) -> None:
        k = self.active if index is None else index
        if not 0 <= k < len(self.project.plots):
            return
        del self.project.plots[k]
        if not self.project.plots:
            self.project.plots = [Plot()]
        self.active = min(k, len(self.project.plots) - 1)
        self._runs_changed()

    def move_plot(self, index: int, step: int) -> None:
        """Move plot *index* up (-1) or down (+1); it stays active."""
        self.active = self.project.move_plot(index, index + step)
        self.changed()

    def _relayout(self, change: Any) -> None:
        change()
        self.active = 0
        n = len(self.project.plots)
        if not self.tall and n > 1 and (self.scroll_area.viewport().height() - 40) / n < READABLE:
            # too many plots to read squeezed into the window: they scroll instead, each readable
            self.plot_height_box.setValue(max(self.plot_height, 160))
            self.set_tall(True)
            self.summary.setText(f"{n} plots: they scroll now, {self.plot_height} px each (Arrange ▾ ▸ Height of "
                                 "each plot)")  # fmt: skip
        self.refresh()
        self.projectChanged.emit()

    HEIGHTS: ClassVar[tuple[int, ...]] = (120, 160, 220, 300, 400, 600)

    def _fill_height_menu(self, menu: QMenu) -> None:
        menu.clear()
        for px in self.HEIGHTS:
            act = menu.addAction(f"{px} px")
            act.setCheckable(True)
            act.setChecked(self.tall and self.plot_height == px)
            act.triggered.connect(lambda _c=False, px=px: self.set_plot_height(px))
        menu.addSeparator()
        menu.addAction("Other…").triggered.connect(self._ask_plot_height)

    def _ask_plot_height(self) -> None:
        px, ok = QInputDialog.getInt(self, "Height of each plot", "Pixels per plot (the plots scroll):",
                                     self.plot_height, 80, 2000, 20)  # fmt: skip
        if ok:
            self.set_plot_height(px)

    def set_plot_height(self, px: int) -> None:
        """Every plot *px* pixels tall, scrolling down to the others."""
        self.plot_height_box.setValue(int(px))
        if not self.tall:
            self.set_tall(True)

    def _units(self) -> dict[str, str]:
        units: dict[str, str] = {}
        for run in self.checked_runs():
            for shown in self.shown_names(run):
                if shown not in units and self.unit(run, shown):
                    units[shown] = self.unit(run, shown)
        return units

    def set_active(self, index: int) -> None:
        if 0 <= index < len(self.project.plots) and index != self.active:
            self.active = index
            self._mark_active()
            self._sync_buttons()

    # ------------------------------------------------------------------ dropping signals on a plot

    DROP_CHOICES: ClassVar[tuple[tuple[str, str], ...]] = (
        ("same", "Add to this plot"), ("above", "New plot above"), ("below", "New plot below"),
        ("right", "Add on this plot's right axis"))  # fmt: skip

    def plot_at(self, scene_pos: QPointF) -> int | None:
        """The plot at a point of the plot area (None: below or beside them all)."""
        for k, item in enumerate(self.plot_items):
            if item.sceneBoundingRect().contains(scene_pos):
                return k
        return None

    def drag_over(self, scene_pos: QPointF) -> None:
        """Signals are dragged over the plots: the plot under them is marked as the one they would go to."""
        k = self.plot_at(scene_pos)
        if k is not None:
            self.set_active(k)

    def signals_dropped(self, names: list[str], scene_pos: QPointF, global_pos: Any) -> QMenu | None:
        """Signals dropped on a plot: a small menu asks where they go (as INCA's MDA does). Below the plots: a new
        plot at the end, without asking."""
        k = self.plot_at(scene_pos)
        if k is None:
            self.drop_signals(names, len(self.project.plots), "same")
            return None
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        title = names[0] if len(names) == 1 else f"{len(names)} signals"
        menu.addSection(title)
        for where, label in self.DROP_CHOICES:
            action = menu.addAction(label)
            action.triggered.connect(lambda _c=False, where=where: self.drop_signals(names, k, where))
        menu.popup(global_pos)
        self._drop_menu = menu
        return menu

    def drop_signals(self, names: list[str], plot: int, where: str = "same") -> None:
        """Show *names* in plot *plot* (``same``, its ``right`` axis), or in a new plot just ``above`` or ``below``
        it (moved there from another plot, if one showed them). *plot* = the number of plots: a new one at the
        end."""
        plots = self.project.plots
        had_signals = {id(p) for p in plots if p.signals}
        if where in ("above", "below"):
            plots.insert(plot + (where == "below"), Plot())
            plot += where == "below"
        while plot >= len(plots):
            plots.append(Plot())
        target = plots[plot]
        for name in names:
            self.project.add_signal(name, plots.index(target))
            if where == "right" and name not in target.right:
                target.right.append(name)
        # a plot whose signals all moved away goes; one that was empty before, or keeps lines, zones or notes, stays
        emptied = [p for p in plots if not p.signals and p is not target and id(p) in had_signals
                   and not (p.lines or p.zones or p.notes)]  # fmt: skip
        if emptied and len(plots) > 1:
            gone = {id(p) for p in emptied}  # by identity: an emptied plot equals every other empty Plot()
            self.project.plots = [p for p in plots if id(p) not in gone] or [target]
        self.active = self.project.plots.index(target)
        self._runs_changed()
        self.projectChanged.emit()

    def _scene_clicked(self, event: Any) -> None:
        for k, item in enumerate(self.plot_items):
            if item.sceneBoundingRect().contains(event.scenePos()):
                self.set_active(k)
                self._click_pos[k] = item.vb.mapSceneToView(event.scenePos())
                return

    def _mark_active(self) -> None:
        t = current_theme()
        many = len(self.plot_items) > 1
        for k, item in enumerate(self.plot_items):
            item.vb.setBorder(pg.mkPen(t.accent, width=2) if many and k == self.active else None)

    def _sync_buttons(self) -> None:
        plot = self.project.plots[self.active] if self.project.plots else Plot()
        for key, on in (
            ("normalize", plot.normalized),
            ("histogram", bool(plot.histogram)),
            ("spectrum", plot.spectrum),
        ):
            tb = self.tools[key]
            tb.blockSignals(True)
            tb.setChecked(on)
            tb.blockSignals(False)

    @property
    def plot(self) -> pg.PlotItem:
        """The active plot."""
        return self.plot_items[min(self.active, len(self.plot_items) - 1)]

    def changed(self) -> None:
        """The project changed (a line, a style, a setting): draw it again."""
        self.refresh()
        self.projectChanged.emit()

    # ------------------------------------------------------------------ view: fit, zoom, scroll

    def _time_plots(self) -> list[pg.PlotItem]:
        return [item for item, p in zip(self.plot_items, self.project.plots, strict=False) if p.over_time]

    def fit(self) -> None:
        """Show everything in every plot (fixed y ranges stay)."""
        self.project.xrange = None
        for item, plot in zip(self.plot_items, self.project.plots, strict=False):
            item.enableAutoRange(x=True, y=plot.ymin is None or plot.ymax is None)
            item.vb.autoRange(padding=0.02)
            if plot.ymin is not None and plot.ymax is not None:
                item.setYRange(plot.ymin, plot.ymax, padding=0)
        self._stats_timer.start()

    def pan(self, fraction: float) -> None:
        """Move the time axis by *fraction* of the visible time (a sideways swipe)."""
        plots = self._time_plots()
        if not plots:
            return
        (x0, x1), _ = plots[0].vb.viewRange()
        d = (x1 - x0) * fraction
        plots[0].setXRange(x0 + d, x1 + d, padding=0)
        self.project.xrange = (x0 + d, x1 + d)

    def zoom(self, factor: float, scene_pos: QPointF | None = None) -> None:
        """Zoom the time axis by *factor* (< 1: in) around a point of the scene (a pinch)."""
        plots = self._time_plots()
        if not plots:
            return
        (x0, x1), _ = plots[0].vb.viewRange()
        c = (x0 + x1) / 2 if scene_pos is None else float(plots[0].vb.mapSceneToView(scene_pos).x())
        lo, hi = c - (c - x0) * factor, c + (x1 - c) * factor
        plots[0].setXRange(lo, hi, padding=0)
        self.project.xrange = (lo, hi)

    def show_time(self, start: float, end: float) -> None:
        """Zoom every time plot to *start* .. *end* seconds."""
        plots = self._time_plots()
        if plots and end > start:
            plots[0].setXRange(start, end, padding=0)
            self.project.xrange = (float(start), float(end))
            for item, plot in zip(self.plot_items, self.project.plots, strict=False):
                if not plot.x_signal and (plot.ymin is None or plot.ymax is None):
                    item.enableAutoRange(y=True)

    def find_dialog(self) -> FindDialog:
        dlg = FindDialog(self)
        dlg.show()
        return dlg

    def set_zoom_box(self, on: bool) -> None:
        if on and self.tools["select"].isChecked():
            self.tools["select"].setChecked(False)
        self._zoom_box(on)

    def _zoom_box(self, on: bool) -> None:
        mode = pg.ViewBox.RectMode if on else pg.ViewBox.PanMode
        for item in self.plot_items:
            item.vb.setMouseMode(mode)
        if self.tools["zoombox"].isChecked() != on:
            self.tools["zoombox"].setChecked(on)

    def set_wheel_zoom(self, on: bool) -> None:
        self.area.wheel_zooms = on
        if self.tools["wheel"].isChecked() != on:
            self.tools["wheel"].setChecked(on)

    def set_tall(self, on: bool) -> None:
        """Every plot its own height, scrolling down to the others (instead of all squeezed into the window)."""
        self.tall = on
        if self.tools["tall"].isChecked() != on:
            self.tools["tall"].setChecked(on)
        self._apply_height()

    def _set_plot_height(self, px: int) -> None:
        self.plot_height = px
        if not self.tall:
            self.set_tall(True)  # a height only means something when the plots scroll
        else:
            self._apply_height()

    def _plot_px(self) -> float:
        """About how tall each plot is, in pixels."""
        n = max(1, len(self.project.plots))
        if self.tall:
            return float(self.plot_height)
        return max(1.0, self.scroll_area.viewport().height() - 40) / n

    def _apply_height(self) -> None:
        total = sum(p.size for p in self.project.plots) or 1.0
        self.area.setMinimumHeight(round(total * self.plot_height) + 40 if self.tall else 0)

    def resize_plot(self, index: int, factor: float) -> None:
        """Make plot *index* taller (*factor* > 1) or lower than the others."""
        if 0 <= index < len(self.project.plots):
            plot = self.project.plots[index]
            plot.size = min(MAX_SIZE, max(MIN_SIZE, round(plot.size * factor, 3)))
            self.changed()

    def set_axes(self, axes: str, index: int | None = None) -> None:
        """The y axes of a plot (the active one): ``shared``, ``unit`` (one per unit) or ``signal`` (one per
        signal), side by side on the left."""
        k = self.active if index is None else index
        if 0 <= k < len(self.project.plots):
            self.project.plots[k].axes = axes
            self.changed()

    def fit_time(self) -> None:
        """Show the whole time again (a double-click on a time axis or the timeline); the values follow, except
        fixed ranges."""
        self.project.xrange = None
        plots = self._time_plots()
        if plots:
            plots[0].enableAutoRange(x=True)
        for item, plot in zip(self.plot_items, self.project.plots, strict=False):
            if plot.over_time and (plot.ymin is None or plot.ymax is None):
                item.enableAutoRange(y=True)
        self._stats_timer.start()

    def fit_values(self, index: int) -> None:
        """Show all the values of plot *index* again (a double-click on its y axis): its fixed range if it has
        one."""
        if not 0 <= index < len(self.project.plots) or index >= len(self.plot_items):
            return
        plot, item = self.project.plots[index], self.plot_items[index]
        if plot.ymin is not None and plot.ymax is not None and plot.ymax > plot.ymin:
            item.setYRange(plot.ymin, plot.ymax, padding=0)
        else:
            item.enableAutoRange(y=True)
            if not plot.over_time:
                item.enableAutoRange(x=True)

    def zoom_rect(self, vb: pg.ViewBox, rect: QRectF) -> None:
        """Zoom into *rect* (in the values of plot *vb*): its time in every plot, its values in this one; the
        axes of signals of their own follow the time."""
        vb.setRange(rect, padding=0)
        if not getattr(vb, "xy", False):
            self.project.xrange = (float(rect.left()), float(rect.right()))
        self._stats_timer.start()

    def show_timeline(self, on: bool) -> None:
        self.timeline.setVisible(on)
        if self.qsettings is not None:
            self.qsettings.setValue("inspector/timeline", "true" if on else "false")
        if on:
            self.refresh()

    def set_normalized(self, on: bool, index: int | None = None) -> None:
        """Scale the signals of a plot (the active one) from 0 to 1."""
        self.project.plots[self.active if index is None else index].normalized = on
        self.changed()

    ORDERS: ClassVar[tuple[float, ...]] = (0.5, 1.0, 2.0, 4.0)
    """The engine orders marked in a spectrum: half (a four-stroke's camshaft), the crankshaft, and the firing
    frequencies of a four-cylinder (2) and an eight-cylinder (4) four-stroke engine."""

    def engine_orders(self, run: Run, xs: np.ndarray) -> list[tuple[float, float]]:
        """(order, frequency in Hz) at the run's mean engine speed in the time *xs* covers; [] without one."""
        rpm_name = next((n for n in self.shown_names(run) if self.unit(run, n, raw=True).lower() == "rpm"), None)
        if rpm_name is None or not len(xs):
            return []
        t, rpm = self.run_t(run), self.values(run, rpm_name, raw=True)
        if rpm is None:
            return []
        inside = (t >= float(np.min(xs))) & (t <= float(np.max(xs))) & np.isfinite(rpm)
        if not inside.any():
            return []
        mean = float(np.mean(rpm[inside]))
        return [(k, k * mean / 60.0) for k in self.ORDERS] if mean > 100 else []

    def _draw_orders(self, item: pg.PlotItem, run: Run, xs: np.ndarray) -> None:
        """Dashed lines at the engine orders, so a peak can be told to come from the engine (or not)."""
        colour = current_theme().text_secondary
        for k, f in self.engine_orders(run, xs):
            name = {0.5: "½", 1.0: "1st", 2.0: "2nd", 4.0: "4th"}.get(k, f"{k:g}")
            line = pg.InfiniteLine(f, angle=90, pen=pg.mkPen(colour, width=1, style=Qt.PenStyle.DashLine),
                                   label=f"{name} order", labelOpts={"position": 0.92, "color": colour})  # fmt: skip
            item.addItem(line, ignoreBounds=True)

    def set_spectrum(self, on: bool, index: int | None = None) -> None:
        """Draw a plot (the active one) as the spectrum of its signals (False: as curves again)."""
        plot = self.project.plots[self.active if index is None else index]
        plot.spectrum = on
        if on:
            plot.histogram = 0
        self.changed()

    def performance_dialog(self) -> Any:
        from nervus.gui.views.inspector_dialogs import PerformanceDialog

        dlg = PerformanceDialog(self)
        dlg.show()
        return dlg

    def set_histogram(self, bins: int, index: int | None = None) -> None:
        """Draw a plot (the active one) as a histogram with *bins* bins (0: as curves again)."""
        plot = self.project.plots[self.active if index is None else index]
        plot.histogram = max(0, int(bins))
        if plot.histogram:
            plot.spectrum = False
        self.changed()

    def _range_changed_by_user(self, vb: pg.ViewBox) -> None:
        if not getattr(vb, "xy", False):
            x0, x1 = vb.viewRange()[0]
            self.project.xrange = (float(x0), float(x1))
        self._stats_timer.start()
