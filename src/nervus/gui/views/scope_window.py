"""Scope windows: the signals going into a Scope block, live while the model runs, with what helps to compare and
measure them: earlier runs faded, a pinned run dashed, the values under the mouse, two measuring cursors, a target
band and the step response numbers. **All Scopes** shows every Scope of the model in one window, on one time
axis, with one hover line through them all."""

from __future__ import annotations

import html
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.core import Block
from nervus.gui.models.simulation_model import SimulationModel
from nervus.gui.theme import Theme, ThemeManager, current_theme
from nervus.sim import SimResult
from nervus.step_response import StepInfo, pick_signals, step_info

EARLIER = 3
"""How many complete runs before the latest a Scope keeps to draw."""
AUTO, NO_SETPOINT = "", "-"
"""A Scope's response and setpoint choice: found from the signals, or (setpoint) none."""
BANDS = (2.0, 5.0, 10.0)
"""The target bands offered, in % of the step."""
STEP_COLUMNS = ("Run", "Changed", "Overshoot", "Rise time", "Settling time", "Peak", "Error")


@dataclass
class Trace:
    """The signals of one Scope in one run."""

    t: np.ndarray
    series: list[tuple[str, np.ndarray]]
    label: str = ""
    """The run's name (*Run 4*)."""
    note: str = ""
    """What was changed for it (*Kp = 120*), set by the Tune panel."""

    def get(self, name: str | None) -> np.ndarray | None:
        return next((y for n, y in self.series if n == name), None)


def trace_of(result: SimResult | None, path: str, label: str = "", note: str = "") -> Trace | None:
    """The signals into the Scope at *path* in *result*, or None when it has none."""
    if result is None or path not in result.input_keys:
        return None
    series: list[tuple[str, np.ndarray]] = []
    for key in result.input_keys[path]:
        data = result.signals[key]
        name = key[:-2] if key.endswith(":0") else key
        if data.shape[1] == 1:
            series.append((name, data[:, 0]))
        else:
            series.extend((f"{name}[{j}]", data[:, j]) for j in range(data.shape[1]))
    return Trace(result.t, series, label, note)


def number(v: float) -> str:
    if not math.isfinite(v):
        return "—"
    if abs(v) < 1e-12:
        return "0"  # rounding noise (-2.7e-15)
    return f"{v:.4g}" if abs(v) < 1e4 else f"{v:.0f}"


def seconds(v: float | None) -> str:
    if v is None or not math.isfinite(v):
        return "—"
    return f"{v * 1000:.3g} ms" if 0 < abs(v) < 0.1 else f"{v:.3g} s"


def step_cells(info: StepInfo | None) -> list[str]:
    """The step response columns of :data:`STEP_COLUMNS` after *Run* and *Changed*."""
    if info is None:
        return ["no step"] + [""] * 4
    settle = "not settled" if info.settling_time is None else seconds(info.settling_time)
    return [f"{info.overshoot:.1f} %", seconds(info.rise_time), settle,
            f"{number(info.peak)} at {seconds(info.peak_time)}", number(info.error)]  # fmt: skip


class ScopeOptions(QObject):
    """What the Scopes of one window draw. The earlier runs and the pinned run are the simulation model's, so
    every Scope shows the same ones."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.markers = False
        self.cursors = False
        self.band = False
        self.band_pct = BANDS[0]
        self.steps = False

    def set(self, **values: object) -> None:
        for name, value in values.items():
            setattr(self, name, value)
        self.changed.emit()


class ScopePlot(QWidget):
    """The plot of one Scope (see the module docs). *hovered* gives the time under the mouse (None: it left), for
    the window to show it in this plot or in every plot of All Scopes."""

    hovered = Signal(object)
    fitRequested = Signal()
    """The plot was double-clicked: show all of the data again."""
    cursorsMoved = Signal(float, float)
    changed = Signal()
    """The data, the choice of signals or the cursors changed: the numbers shown with the plot follow."""

    def __init__(self, path: str, sim: SimulationModel, options: ScopeOptions, title: str = "") -> None:
        super().__init__()
        self.path, self.sim, self.options, self.title = path, sim, options, title
        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget()
        # A long run has tens of thousands of points per signal: draw what the screen can show (every peak kept),
        # so the live updates and every repaint stay quick. (Not clipped to the view: Fit needs all the data.)
        self.plot.getPlotItem().setDownsampling(auto=True, mode="peak")
        self.plot.showGrid(x=True, y=True, alpha=0.6)
        self.plot.setLabel("bottom", "time", units="s")
        self.legend = self.plot.addLegend(offset=(10, 10))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)

        self.current: Trace | None = None
        """What is drawn as the latest run: the signals so far while a run is going."""
        self.latest: Trace | None = None
        """The latest complete run."""
        self.earlier: list[Trace] = []
        """The complete runs before it, newest first."""
        self.response, self.setpoint = AUTO, AUTO
        self.cursor_pos: tuple[float, float] | None = None
        self._hover_x: float | None = None
        self._curves: list[Any] = []
        """The latest run's curves, updated in place while a simulation runs."""

        self._vline = pg.InfiniteLine(angle=90, movable=False)
        self._box = pg.TextItem(anchor=(0, 1))
        self._box.setZValue(1000)
        self._dots = pg.ScatterPlotItem(size=8)
        self._dots.setZValue(999)
        self.cursor_lines = [pg.InfiniteLine(angle=90, movable=True, label=name, labelOpts={"position": 0.95})
                             for name in ("C1", "C2")]  # fmt: skip
        for line in self.cursor_lines:
            line.setZValue(900)
            line.sigPositionChanged.connect(self._cursor_dragged)
        self._target = pg.InfiniteLine(angle=0, movable=False)
        self._band = pg.LinearRegionItem(orientation="horizontal", movable=False)
        self._band.setZValue(-10)

        self.plot.scene().sigMouseMoved.connect(self._mouse_moved)
        self.plot.scene().sigMouseClicked.connect(self._clicked)
        self.plot.installEventFilter(self)
        sim.resultChanged.connect(self._on_final)
        sim.liveResult.connect(self._on_live)
        sim.showEarlierChanged.connect(self._redraw)
        sim.referenceChanged.connect(self._redraw)
        options.changed.connect(self.refresh)
        ThemeManager.instance().themeChanged.connect(self._apply_theme)
        self._apply_theme(current_theme())
        self._on_final(sim.result)

    # ------------------------------------------------------------------ data

    def _redraw(self, _value: object = None) -> None:
        self.refresh()

    def _on_live(self, result: SimResult) -> None:
        """Signals so far of a running simulation, up to 20 times a second: only the latest run's curves get the
        new data (the earlier and pinned runs, the band and the numbers stay until the run ends)."""
        self.current = trace_of(result, self.path)
        cur = self.current
        if cur is None or len(self._curves) != min(len(cur.series), len(current_theme().series)):
            self.refresh()
            return
        for curve, (_name, y) in zip(self._curves, cur.series, strict=False):
            curve.setData(cur.t, y)
        if self._hover_x is not None:
            self.hover_at(self._hover_x)

    def _on_final(self, result: SimResult | None) -> None:
        """A run ended (or the result was cleared: a new model). A run stopped early is shown but not kept to
        compare with: it was cut short (often by the next value of a parameter being tuned)."""
        run = self.sim.run_of(result)
        self.current = trace_of(result, self.path, run.label if run else "", run.note if run else "")
        if result is None:
            self.latest, self.earlier = None, []
        elif self.current is not None and not (result.stats is not None and result.stats.stopped_early):
            if self.latest is not None:
                self.earlier = [self.latest, *self.earlier][:EARLIER]
            self.latest = self.current
        self.refresh()

    def reference(self) -> Trace | None:
        run = self.sim.reference
        return None if run is None else trace_of(run.result, self.path, run.label, run.note)

    def names(self) -> list[str]:
        return [n for n, _y in self.current.series] if self.current is not None else []

    def signals(self, trace: Trace) -> tuple[str | None, str | None]:
        """(response, setpoint) of the step response numbers in *trace*: chosen, or found from the signals."""
        found = pick_signals(trace.series)
        response = self.response if trace.get(self.response) is not None else found[0]
        if self.setpoint == NO_SETPOINT:
            setpoint = None
        else:
            setpoint = self.setpoint if trace.get(self.setpoint) is not None else found[1]
        return response, (setpoint if setpoint != response else None)

    def info(self, trace: Trace | None) -> StepInfo | None:
        if trace is None:
            return None
        response, setpoint = self.signals(trace)
        y = trace.get(response)
        if y is None:
            return None
        return step_info(trace.t, y, trace.get(setpoint), self.options.band_pct / 100)

    def step_rows(self) -> list[tuple[str, str, StepInfo | None]]:
        """(run, what changed, numbers) of the latest run, the earlier ones shown and the pinned one."""
        rows = []
        if self.current is not None:
            rows.append((f"{self.current.label or 'Latest'} (latest)", self.current.note, self.info(self.current)))
        ref = self.reference()
        if self.sim.show_earlier:
            rows += [(tr.label, tr.note, self.info(tr)) for tr in self.earlier if ref is None or tr.label != ref.label]
        if ref is not None:
            rows.append((f"{ref.label} (pinned)", ref.note, self.info(ref)))
        return rows

    # ------------------------------------------------------------------ drawing

    def _apply_theme(self, t: Theme) -> None:
        self.plot.setBackground(t.plot_surface)
        for axis in ("left", "bottom"):
            ax = self.plot.getAxis(axis)
            ax.setPen(pg.mkPen(t.plot_grid))
            ax.setTextPen(pg.mkPen(t.text_secondary))
        if self.title:
            self.plot.setTitle(html.escape(self.title), color=t.text_secondary, size="10pt")
        self._vline.setPen(pg.mkPen(t.text_muted, width=1, style=Qt.PenStyle.DashLine))
        self._box.fill = pg.mkBrush(t.panel)
        self._box.border = pg.mkPen(t.border)
        self._dots.setPen(pg.mkPen(t.text, width=1))
        for line in self.cursor_lines:
            line.setPen(pg.mkPen(t.text, width=1.5))
            line.setHoverPen(pg.mkPen(t.accent, width=2.5))
            line.label.setColor(t.text_secondary)
        self._target.setPen(pg.mkPen(t.text_secondary, width=1, style=Qt.PenStyle.DashLine))
        band = pg.mkColor(t.text_muted)
        band.setAlphaF(0.15)
        self._band.setBrush(pg.mkBrush(band))
        for line in self._band.lines:
            line.setPen(pg.mkPen(None))
        self.legend.setLabelTextColor(t.text_secondary)
        self.refresh()

    def refresh(self) -> None:
        t = current_theme()
        item = self.plot.getPlotItem()
        item.clear()
        self.legend.clear()
        cur = self.current
        colours = t.series
        for age, tr in reversed(list(enumerate(self.earlier if self.sim.show_earlier else [], start=1))):
            for i, (_n, y) in enumerate(tr.series[: len(colours)]):  # oldest first, under the rest
                c = pg.mkColor(colours[i])
                c.setAlphaF(0.5 / age)
                item.plot(tr.t, y, pen=pg.mkPen(c, width=1.5))
        ref = self.reference()
        if ref is not None:
            for i, (_n, y) in enumerate(ref.series[: len(colours)]):
                item.plot(ref.t, y, pen=pg.mkPen(colours[i], width=1.5, style=Qt.PenStyle.DashLine))
        self._curves = []
        if cur is not None:
            for i, (name, y) in enumerate(cur.series[: len(colours)]):
                kwargs = {}
                if self.options.markers:
                    kwargs = {"symbol": "o", "symbolSize": 5, "symbolBrush": colours[i], "symbolPen": None}
                self._curves.append(item.plot(cur.t, y, pen=pg.mkPen(colours[i], width=2), name=name, **kwargs))
        self.legend.setVisible(cur is not None and len(cur.series) > 1)
        info = self.info(cur) if self.options.band else None
        if info is not None:
            half = info.band * abs(info.target - info.initial)
            self._band.setRegion((info.target - half, info.target + half))
            self._target.setPos(info.target)
            item.addItem(self._band, ignoreBounds=True)
            item.addItem(self._target, ignoreBounds=True)
        if self.options.cursors and cur is not None and cur.t.size:
            if self.cursor_pos is None:
                t0, t1 = float(cur.t[0]), float(cur.t[-1])
                self.cursor_pos = (t0 + (t1 - t0) / 3, t0 + 2 * (t1 - t0) / 3)
            self.set_cursors(*self.cursor_pos)
            for line in self.cursor_lines:
                item.addItem(line, ignoreBounds=True)
        item.addItem(self._vline, ignoreBounds=True)
        item.vb.addItem(self._box, ignoreBounds=True)
        item.vb.addItem(self._dots, ignoreBounds=True)
        if self._hover_x is None:
            self.hide_hover()
        else:
            self.hover_at(self._hover_x)
        self.changed.emit()

    # ------------------------------------------------------------------ hover

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.plot and event.type() == QEvent.Type.Leave:
            self.hovered.emit(None)
        return False

    def fit(self) -> None:
        """Show all of the data again after zooming or panning (and follow it as a run goes on)."""
        self.plot.getPlotItem().vb.autoRange()  # now, not at the next paint
        self.plot.enableAutoRange()

    def _clicked(self, event: object) -> None:
        if getattr(event, "double", lambda: False)():
            self.fitRequested.emit()

    def _mouse_moved(self, pos: QPointF) -> None:
        vb = self.plot.getPlotItem().vb
        if vb.sceneBoundingRect().contains(pos):
            self.hovered.emit(float(vb.mapSceneToView(pos).x()))
        else:
            self.hovered.emit(None)

    def values_at(self, x: float) -> list[tuple[str, float, str]]:
        """(name, value, colour) of each signal of the latest run at time *x* (NaN outside the run)."""
        cur, colours = self.current, current_theme().series
        if cur is None or cur.t.size == 0:
            return []
        inside = cur.t[0] <= x <= cur.t[-1]
        return [(name, float(np.interp(x, cur.t, y)) if inside else math.nan, colours[i])
                for i, (name, y) in enumerate(cur.series[: len(colours)])]  # fmt: skip

    def hover_at(self, x: float) -> None:
        """Show the time *x* and each signal's value there, with a dot on each line."""
        self._hover_x = x
        rows = self.values_at(x)
        if not rows:
            self.hide_hover()
            return
        t = current_theme()
        lines = [f"<b>t = {html.escape(seconds(x))}</b>"]
        for name, v, colour in rows:
            lines.append(f"<span style='color:{colour}'>●</span> {html.escape(name)}: <b>{number(v)}</b>")
        self._box.setHtml(f"<div style='color:{t.text}'>{'<br>'.join(lines)}</div>")
        finite = [(v, c) for _n, v, c in rows if math.isfinite(v)]
        self._dots.setData([x] * len(finite), [v for v, _c in finite], brush=[pg.mkBrush(c) for _v, c in finite])
        vb = self.plot.getPlotItem().vb
        (x0, x1), (y0, y1) = vb.viewRange()
        right = x > (x0 + x1) / 2
        values = [v for v, _c in finite if y0 <= v <= y1]
        low = bool(values) and float(np.mean(values)) < (y0 + y1) / 2
        # Towards the middle, and in the half away from the lines; at the bottom when it can be (the legend is
        # at the top).
        self._box.setAnchor((1 if right else 0, 0 if low else 1))
        gap = 14 * vb.viewPixelSize()[0]
        self._box.setPos(x - gap if right else x + gap, y1 if low else y0)
        self._vline.setPos(x)
        for gi in (self._vline, self._box, self._dots):
            gi.show()

    def hide_hover(self) -> None:
        self._hover_x = None
        for gi in (self._vline, self._box, self._dots):
            gi.hide()

    # ------------------------------------------------------------------ cursors

    def set_cursors(self, a: float, b: float) -> None:
        self.cursor_pos = (a, b)
        for line, x in zip(self.cursor_lines, (a, b), strict=True):
            line.blockSignals(True)
            line.setPos(x)
            line.blockSignals(False)

    def _cursor_dragged(self) -> None:
        a, b = (float(line.value()) for line in self.cursor_lines)
        self.cursor_pos = (a, b)
        self.cursorsMoved.emit(a, b)
        self.changed.emit()

    def cursor_text(self, with_time: bool = True) -> str:
        """The two cursors' times and each signal's value at both (HTML)."""
        if self.cursor_pos is None or self.current is None:
            return ""
        a, b = self.cursor_pos
        parts = []
        if with_time:
            dt = abs(b - a)
            parts.append(f"<b>C1</b> {seconds(a)} · <b>C2</b> {seconds(b)} · <b>Δt</b> {seconds(dt)}"
                         + (f" ({1 / dt:.3g} Hz)" if dt > 0 else ""))  # fmt: skip
        values = {name: v for name, v, _c in self.values_at(a)}
        for name, vb, colour in self.values_at(b):
            va = values.get(name, math.nan)
            parts.append(f"<span style='color:{colour}'>●</span> {html.escape(name)}: {number(va)} → {number(vb)} "
                         f"(Δ {number(vb - va)})")  # fmt: skip
        return "<br>".join(parts)


def _fill_step_table(table: QTableWidget, rows: list[tuple[str, str, StepInfo | None]]) -> None:
    table.setRowCount(len(rows))
    for r, (label, note, info) in enumerate(rows):
        for c, text in enumerate([label, note, *step_cells(info)]):
            table.setItem(r, c, QTableWidgetItem(text))
    table.resizeColumnsToContents()


def _step_table() -> QTableWidget:
    table = QTableWidget(0, len(STEP_COLUMNS))
    table.setHorizontalHeaderLabels(list(STEP_COLUMNS))
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setMaximumHeight(150)
    return table


def _fit_button(window: QWidget, fit: Callable[[], object]) -> QPushButton:
    """The Fit button of a Scope window, with its keys (F, ⌘0 / Ctrl+0); double-clicking a plot does the same."""
    button = QPushButton("Fit")
    button.setToolTip("Show all of the data again after zooming (F, ⌘0 / Ctrl+0, or double-click the plot)")
    button.clicked.connect(fit)
    for keys in ("F", "Ctrl+0"):
        QShortcut(QKeySequence(keys), window, fit)
    return button


class ScopeControls(QWidget):
    """The switches over the plots of a Scope window: earlier runs, pin, cursors, target band, step numbers."""

    def __init__(self, sim: SimulationModel, options: ScopeOptions) -> None:
        super().__init__()
        self.sim, self.options = sim, options
        self.earlier = QCheckBox("Earlier runs")
        self.earlier.setToolTip(f"Also draw the {EARLIER} runs before the latest, faded (older: fainter)")
        self.earlier.setChecked(sim.show_earlier)
        self.earlier.toggled.connect(sim.set_show_earlier)
        sim.showEarlierChanged.connect(self._follow_earlier)
        self.pin = QPushButton()
        self.pin.setToolTip("Keep the latest run in every Scope as a dashed line, to compare the next ones with")
        self.pin.clicked.connect(self._pin)
        sim.referenceChanged.connect(self._pin_text)
        sim.resultChanged.connect(self._pin_text)
        self.cursors = QCheckBox("Cursors")
        self.cursors.setToolTip("Two lines to drag: the time between them and each signal's value at both")
        self.cursors.toggled.connect(lambda on: options.set(cursors=on))
        self.band = QCheckBox("Target band")
        self.band.setToolTip("The setpoint after the step, and the band the response settles in")
        self.band.toggled.connect(lambda on: options.set(band=on))
        self.band_pct = QComboBox()
        self.band_pct.addItems([f"±{b:g} %" for b in BANDS])
        self.band_pct.setToolTip("The settling band, in % of the step")
        self.band_pct.currentIndexChanged.connect(lambda i: options.set(band_pct=BANDS[i]))
        self.steps = QCheckBox("Step response")
        self.steps.setToolTip("Overshoot, rise time (10–90 %), settling time and the error left, for each run")
        self.steps.toggled.connect(lambda on: options.set(steps=on))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for w in (self.earlier, self.pin, self.cursors, self.band, self.band_pct, self.steps):
            layout.addWidget(w)
        layout.addStretch(1)
        self._pin_text()

    def _follow_earlier(self, show: bool) -> None:
        self.earlier.blockSignals(True)
        self.earlier.setChecked(show)
        self.earlier.blockSignals(False)

    def _pin_text(self, _value: object = None) -> None:
        self.pin.setText("Unpin" if self.sim.reference is not None else "Pin run")
        self.pin.setEnabled(self.sim.reference is not None or self.sim.run_of(self.sim.result) is not None)

    def _pin(self) -> None:
        if self.sim.reference is not None:
            self.sim.set_reference(None)
        else:
            self.sim.set_reference(self.sim.run_of(self.sim.result))


class ScopeWindow(QWidget):
    """One window per Scope block. Updates live while the simulation runs, and with the result of each run.

    Series colours come from the theme's categorical palette in a fixed order: input 1 is always the first
    colour. A legend is shown when there is more than one series. With *Earlier runs* on, the last few complete
    runs before the latest are drawn too, in the same colours, fainter the older they are (the Tune panel turns it
    on); a pinned run is dashed.
    """

    EARLIER = EARLIER

    def __init__(
        self,
        block: Block,
        sim: SimulationModel,
        parent: QWidget | None = None,
        path: str = "",
        all_scopes: Callable[[], object] | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.block = block
        self.path = path or block.name
        self.sim = sim
        self.setWindowTitle(f"Scope — {self.path}")
        self.resize(800, 520)
        self.options = ScopeOptions()
        self.scope = ScopePlot(self.path, sim, self.options)
        self.plot = self.scope.plot
        self.controls = ScopeControls(sim, self.options)
        self.earlier = self.controls.earlier
        self.readout = QLabel(" ")
        self.readout.setObjectName("muted")
        self.readout.setTextFormat(Qt.TextFormat.RichText)
        self.readout.setWordWrap(True)
        self.markers = QCheckBox("Show samples")
        self.markers.toggled.connect(lambda on: self.options.set(markers=on))
        self.autoscale = _fit_button(self, self.scope.fit)
        self.scope.fitRequested.connect(self.scope.fit)
        self.all_button = QPushButton("All Scopes")
        self.all_button.setToolTip("Every Scope of the model in one window, on one time axis")
        self.all_button.setVisible(all_scopes is not None)
        if all_scopes is not None:
            self.all_button.clicked.connect(all_scopes)

        self.response = QComboBox()
        self.setpoint = QComboBox()
        self.response.setToolTip("The signal whose step response is measured")
        self.setpoint.setToolTip("The setpoint it should follow: its largest jump is the step")
        self.response.activated.connect(self._chosen)
        self.setpoint.activated.connect(self._chosen)
        self.step_table = _step_table()
        self.step_panel = QWidget()
        choose = QHBoxLayout()
        choose.addWidget(QLabel("Response"))
        choose.addWidget(self.response)
        choose.addWidget(QLabel("Setpoint"))
        choose.addWidget(self.setpoint)
        choose.addStretch(1)
        step_layout = QVBoxLayout(self.step_panel)
        step_layout.setContentsMargins(0, 0, 0, 0)
        step_layout.addLayout(choose)
        step_layout.addWidget(self.step_table)
        self.step_panel.hide()

        bar = QHBoxLayout()
        bar.addWidget(self.readout, 1)
        bar.addWidget(self.markers)
        bar.addWidget(self.autoscale)
        bar.addWidget(self.all_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self.controls)
        layout.addWidget(self.scope, 1)
        layout.addLayout(bar)
        layout.addWidget(self.step_panel)

        self.scope.hovered.connect(lambda x: self.scope.hide_hover() if x is None else self.scope.hover_at(x))
        self.scope.changed.connect(self._update_text)
        self.options.changed.connect(self._update_text)
        self._update_text()

    @property
    def _series(self) -> list[tuple[str, np.ndarray]]:
        return self.scope.current.series if self.scope.current is not None else []

    @property
    def _t(self) -> np.ndarray:
        return self.scope.current.t if self.scope.current is not None else np.zeros(0)

    @property
    def _earlier(self) -> list[Trace]:
        return self.scope.earlier

    def refresh(self) -> None:
        self.scope.refresh()

    def _chosen(self) -> None:
        self.scope.response = self.response.currentData() or AUTO
        self.scope.setpoint = self.setpoint.currentData() or AUTO
        self.scope.refresh()

    def _fill_choices(self) -> None:
        names = self.scope.names()
        cur = self.scope.current
        found = self.scope.signals(cur) if cur is not None else (None, None)
        for box, chosen, auto, extra in (
            (self.response, self.scope.response, found[0], []),
            (self.setpoint, self.scope.setpoint, found[1], [("None", NO_SETPOINT)]),
        ):
            items = [(f"Automatic ({auto or 'none'})", AUTO), *extra, *[(n, n) for n in names]]
            if [(box.itemText(i), box.itemData(i)) for i in range(box.count())] != items:
                box.clear()
                for text, data in items:
                    box.addItem(text, data)
            box.setCurrentIndex(max(0, box.findData(chosen)))

    def _update_text(self) -> None:
        scope, colours = self.scope, current_theme().series
        series = self._series
        if not series:
            self.readout.setText("Run the simulation (⌘R / Ctrl+R) to see data.")
        elif self.options.cursors:
            self.readout.setText(scope.cursor_text())
        else:
            hidden = len(series) - len(colours)
            shown = len(scope.earlier) if self.sim.show_earlier else 0
            ref = scope.reference() is not None
            self.readout.setText(
                f"{len(series)} signal(s), {len(self._t)} points"
                + (f" — {hidden} more not shown (max {len(colours)})" if hidden > 0 else "")
                + (f" · faded: {shown} earlier run{'s' if shown != 1 else ''}" if shown else "")
                + (" · dashed: the pinned run" if ref else "")
            )
        self.step_panel.setVisible(self.options.steps)
        if self.options.steps:
            self._fill_choices()
            _fill_step_table(self.step_table, scope.step_rows())


ROWS, COLUMNS, GRID = "Rows", "Side by side", "Grid"


class AllScopesWindow(QWidget):
    """Every Scope of the model in one window: in rows, side by side or in a grid, on one time axis (zoom one and
    all follow), with one hover line through them all and the cursors at the same times in each."""

    def __init__(self, scopes: list[str], sim: SimulationModel, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.sim = sim
        self.setWindowTitle("All Scopes")
        self.resize(1100, 760)
        self.options = ScopeOptions()
        self.plots = [ScopePlot(path, sim, self.options, title=path) for path in scopes]
        for p in self.plots[1:]:
            p.plot.setXLink(self.plots[0].plot)
        for p in self.plots:
            p.hovered.connect(self._hover)
            p.cursorsMoved.connect(self._cursors_moved)
            p.changed.connect(self._update_text)
        self.controls = ScopeControls(sim, self.options)
        self.arrangement = QComboBox()
        self.arrangement.addItems([ROWS, COLUMNS, GRID])
        self.arrangement.setToolTip("How the Scopes are placed")
        self.arrangement.currentTextChanged.connect(self.arrange)
        self.markers = QCheckBox("Show samples")
        self.markers.toggled.connect(lambda on: self.options.set(markers=on))
        self.autoscale = _fit_button(self, self._autoscale)
        for p in self.plots:
            p.fitRequested.connect(self._autoscale)
        self.readout = QLabel(" ")
        self.readout.setObjectName("muted")
        self.readout.setTextFormat(Qt.TextFormat.RichText)
        self.readout.setWordWrap(True)
        self.step_table = _step_table()
        self.step_table.setHorizontalHeaderLabels(["Scope", "Response", *STEP_COLUMNS[2:]])
        self.step_table.hide()
        self.area = QWidget()
        self.grid = QGridLayout(self.area)
        self.grid.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(self.arrangement)
        top.addWidget(self.controls, 1)
        bar = QHBoxLayout()
        bar.addWidget(self.readout, 1)
        bar.addWidget(self.markers)
        bar.addWidget(self.autoscale)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addLayout(top)
        layout.addWidget(self.area, 1)
        layout.addLayout(bar)
        layout.addWidget(self.step_table)
        self.options.changed.connect(self._update_text)
        self.arrange(ROWS)
        self._update_text()

    def arrange(self, how: str) -> None:
        for p in self.plots:
            self.grid.removeWidget(p)
        n = len(self.plots)
        cols = 1 if how == ROWS else n if how == COLUMNS else max(1, math.ceil(math.sqrt(n)))
        rows = math.ceil(n / cols)
        for k, p in enumerate(self.plots):
            self.grid.addWidget(p, k // cols, k % cols)
            p.plot.getAxis("bottom").showLabel(k // cols == rows - 1 or k + cols >= n)  # time: under the last row
        for r in range(self.grid.rowCount()):
            self.grid.setRowStretch(r, 1 if r < rows else 0)
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)

    def _autoscale(self) -> None:
        for p in self.plots:
            p.fit()

    def _hover(self, x: float | None) -> None:
        for p in self.plots:
            if x is None:
                p.hide_hover()
            else:
                p.hover_at(x)

    def _cursors_moved(self, a: float, b: float) -> None:
        for p in self.plots:
            if p.cursor_pos != (a, b):
                p.set_cursors(a, b)
        self._update_text()

    def _update_text(self) -> None:
        if not any(p.current is not None for p in self.plots):
            self.readout.setText("Run the simulation (⌘R / Ctrl+R) to see data.")
        elif self.options.cursors:
            parts = []
            for k, p in enumerate(self.plots):
                text = p.cursor_text(with_time=k == 0)
                if text:
                    parts.append(text if k == 0 else f"<i>{html.escape(p.path)}</i>: " + text.replace("<br>", " · "))
            self.readout.setText("<br>".join(parts))
        else:
            self.readout.setText(f"{len(self.plots)} Scopes · hover over a plot for the values of all of them")
        self.step_table.setVisible(self.options.steps)
        if self.options.steps:
            rows = []
            for p in self.plots:
                response = p.signals(p.current)[0] if p.current is not None else None
                rows.append((p.path, response or "", p.info(p.current)))
            _fill_step_table(self.step_table, rows)
