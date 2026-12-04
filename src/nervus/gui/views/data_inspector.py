"""Data Inspector: plot and compare signals from simulation runs, measurements and vehicle logs (like Simulink's
SDI), in one plot or several, with reference lines, highlighted zones, notes, two cursors with statistics,
computed signals, x-y plots and new names for signals. How it is shown is saved as a project
(:mod:`nervus.inspector_project`); the logs themselves are never changed.

The mouse wheel (or two fingers on a trackpad) scrolls the page; ⌘/Ctrl + wheel, a pinch, or *Wheel zoom*
zooms the time axis (Shift: the value axis). A sideways swipe moves along the time. A rectangle dragged with the
right button (or ⌥/Alt + drag, for a trackpad) zooms into it; a double-click on an axis shows all of it again."""

from __future__ import annotations

import contextlib
import itertools
import json
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QKeySequence, QNativeGestureEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.models.simulation_model import Run, SimulationModel
from nervus.gui.theme import Theme, ThemeManager, current_theme
from nervus.gui.views.inspector_dialogs import (
    DerivedDialog,
    FindDialog,
    LineDialog,
    PlotSettingsDialog,
    RenameDialog,
    StyleDialog,
    ZoneDialog,
)
from nervus.gui.views.inspector_timeline import Timeline
from nervus.inspector_project import (
    MAX_SIZE,
    MIN_SIZE,
    SUFFIX,
    InspectorProject,
    Note,
    Plot,
    RefLine,
    Source,
    Style,
    Zone,
    amplitude_spectrum,
    binned_mean,
    evaluate,
    time_histogram,
)
from nervus.sim import SimResult
from nervus.units import METRIC, QUANTITIES, UK, US, convert

__all__ = ["DataInspector", "PlotSettingsDialog", "RenameDialog"]

LOG_FILTER = ("Vehicle logs (*.csv *.txt *.asc *.blf *.trc *.log *.gpx *.vbo *.xlsx *.mat *.parquet *.tdms);;"
              "All files (*)")  # fmt: skip
LOAD_FILTER = (
    "Results and logs (*.nervres *.mf4 *.mdf *.dat *.csv *.txt *.asc *.blf *.trc *.log *.gpx *.vbo *.xlsx *.mat "
    "*.parquet *.tdms);;Nervus results (*.nervres);;"
    "MDF measurements (*.mf4 *.mdf *.dat);;" + LOG_FILTER
)
PROJECT_FILTER = f"Data Inspector projects (*{SUFFIX})"
PENS = {"solid": Qt.PenStyle.SolidLine, "dash": Qt.PenStyle.DashLine, "dot": Qt.PenStyle.DotLine,
        "dashdot": Qt.PenStyle.DashDotLine}  # fmt: skip
DASHES = (Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine)
ANTIALIAS_POINTS = 3000
"""Curves with more points are drawn without antialiasing: Qt strokes an antialiased wide line over a long,
noisy curve a few hundred times slower (seconds per curve), and the difference is not visible at that density."""
PLOT_HEIGHT = 220
READABLE = 90
"""Below this many pixels a plot is hard to read: arranging more plots than fit turns scrolling on."""
"""The height of one plot in the tall layout (Scroll), in pixels."""

Series = tuple[int, Run, str, np.ndarray, np.ndarray]
"""(plot, run, shown name, x, y): one curve."""


class _View(pg.ViewBox):  # type: ignore[misc]
    """A plot's view: the wheel zooms the time axis (Shift: the values; both in an x-y plot), and the right-click
    menu adds lines, zones and notes where it was opened."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__()
        self.inspector = inspector
        self.index = 0
        self.xy = False
        self.menu_pos: QPointF | None = None
        self.axes_actions: dict[str, QAction] = {}
        menu = self.menu
        menu.addSeparator()
        for text, fn in (
            ("Fit (show everything)", lambda: inspector.fit()),
            ("Horizontal line here…", lambda: inspector.line_dialog(False, self._at(1), self.index)),
            ("Vertical line here…", lambda: inspector.line_dialog(True, self._at(0), self.index)),
            ("Highlight a zone…", lambda: inspector.zone_dialog(plot=self.index)),
            ("Note here…", lambda: inspector.add_note_dialog(self.index, self.menu_pos)),
            ("Zoom to the selection", lambda: inspector.zoom_to_selection()),
            ("Highlight the selection as a zone", lambda: inspector.selection_as_zone()),
            ("Plot settings…", lambda: inspector.plot_settings(self.index)),
            ("Taller", lambda: inspector.resize_plot(self.index, 1.5)),
            ("Lower", lambda: inspector.resize_plot(self.index, 1 / 1.5)),
            ("Save this plot as a picture…", lambda: inspector._save_image(self.index)),
            ("Move plot up", lambda: inspector.move_plot(self.index, -1)),
            ("Move plot down", lambda: inspector.move_plot(self.index, 1)),
            ("Remove plot", lambda: inspector.remove_plot(self.index)),
        ):
            menu.addAction(text).triggered.connect(fn)
        axes = menu.addMenu("Y axes")
        for key, text in AXES_TEXT.items():
            act = axes.addAction(text)
            act.setCheckable(True)
            act.triggered.connect(lambda _c=False, a=key: inspector.set_axes(a, self.index))
            self.axes_actions[key] = act

    def _at(self, axis: int) -> float | None:
        if self.menu_pos is None:
            return None
        return float(self.menu_pos.x() if axis == 0 else self.menu_pos.y())

    def raiseContextMenu(self, ev: Any) -> None:
        self.menu_pos = self.mapSceneToView(ev.scenePos())
        self.inspector.set_active(self.index)
        plots = self.inspector.project.plots
        current = plots[self.index].axes if self.index < len(plots) else "shared"
        for key, act in self.axes_actions.items():
            act.setChecked(key == current)
            act.setEnabled(not self.xy)
        super().raiseContextMenu(ev)

    def wheelEvent(self, ev: Any, axis: int | None = None) -> None:
        """Zoom only with ⌘/Ctrl held (or *Wheel zoom* on): otherwise the wheel is the page's. This is checked
        here too, where every wheel event that reaches a plot ends up, whatever way it came."""
        if not self.inspector.zooms(ev.modifiers()):
            ev.ignore()
            return
        if axis is None and not self.xy:
            axis = 1 if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0
        super().wheelEvent(ev, axis)

    def mouseDragEvent(self, ev: Any, axis: int | None = None) -> None:
        """A rectangle dragged with the right button (or with ⌥/Alt held, on a trackpad) zooms into it, as in
        INCA's MDA; a right-click without dragging still opens the menu. With *Select* on, dragging marks a
        stretch of time (from where the drag started to where it is)."""
        button = ev.button()
        alt = bool(ev.modifiers() & Qt.KeyboardModifier.AltModifier)
        if axis is None and (button == Qt.MouseButton.RightButton or (button == Qt.MouseButton.LeftButton and alt)):
            ev.accept()
            start = ev.buttonDownPos(button)
            if not ev.isFinish():
                self.updateScaleBox(start, ev.pos())
                return
            self.rbScaleBox.hide()
            if (ev.pos() - start).manhattanLength() > 4:  # a slip of the hand is not a zoom
                self.inspector.zoom_rect(self, self.childGroup.mapRectFromParent(QRectF(start, ev.pos()).normalized()))
            return
        if self.inspector.selecting() and not self.xy and ev.button() == Qt.MouseButton.LeftButton:
            ev.accept()
            x0 = float(self.mapSceneToView(ev.buttonDownScenePos()).x())
            x1 = float(self.mapSceneToView(ev.scenePos()).x())
            self.inspector.set_selection(x0, x1, self.index, final=ev.isFinish())
            return
        super().mouseDragEvent(ev, axis)


TIME_STEPS = (0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900,
              1800, 3600, 7200, 10800, 21600, 43200, 86400)  # fmt: skip
"""Tick steps of a time axis in h:mm:ss, in seconds: whole seconds, minutes and hours, as a clock is read."""
LONG_RUN = 60.0
"""Runs longer than this (in seconds) get their time axis in m:ss or h:mm:ss instead of seconds."""


def elapsed(seconds: float, decimals: int = 0) -> str:
    """A duration as ``m:ss`` or ``h:mm:ss`` (``-0:05`` before the start), with *decimals* on the seconds."""
    sign = "-" if seconds < 0 else ""
    s = abs(seconds)
    s = round(s, decimals)
    h, m = int(s // 3600), int(s % 3600 // 60)
    sec = s - 3600 * h - 60 * m
    secs = f"{sec:0{3 + decimals}.{decimals}f}" if decimals else f"{round(sec):02d}"
    return f"{sign}{h}:{m:02d}:{secs}" if h else f"{sign}{m}:{secs}"


class _SideWindow(QWidget):
    """The map or the dashboard in a window of its own; closing it docks it beside the plots again."""

    def __init__(self, inspector: DataInspector, key: str, page: QWidget) -> None:
        super().__init__(inspector, Qt.WindowType.Window)
        self.inspector, self.key = inspector, key
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        page.show()

    def closeEvent(self, event: Any) -> None:
        if self.key in self.inspector._floating:
            event.ignore()
            self.inspector.dock_side(self.key)
            return
        super().closeEvent(event)


AXES_TEXT = {"shared": "One shared (and the right axis)", "unit": "One per unit", "signal": "One per signal"}
"""A plot's y axes (:attr:`Plot.axes`), as the menus name them."""
AXIS_WIDTH = 46
"""The width of each y axis when a plot has several side by side, in pixels (its label comes on top)."""


class _Axis(pg.AxisItem):  # type: ignore[misc]
    """An axis that shows all of its range again when double-clicked (*on_double*, else its view fits)."""

    def __init__(self, orientation: str) -> None:
        super().__init__(orientation)
        self.on_double: Callable[[], None] | None = None
        self.enableAutoSIPrefix(False)

    def mouseClickEvent(self, event: Any) -> None:
        if event.double() and event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            if self.on_double is not None:
                self.on_double()
            elif self.linkedView() is not None:
                self.linkedView().enableAutoRange(y=True)
            return
        super().mouseClickEvent(event)


class _TimeAxis(_Axis):
    """A time axis. ``mode``: ``"seconds"`` (plain numbers), ``"elapsed"`` (the time into the run as m:ss or
    h:mm:ss) or ``"clock"`` (the time of day, 17:04:52, with *start* the clock time of t = 0). In the last two the
    ticks fall on whole seconds, minutes or hours."""

    def __init__(self, orientation: str = "bottom") -> None:
        super().__init__(orientation)
        self.mode = "seconds"
        self.start: float = 0.0

    def tickSpacing(self, min_val: float, max_val: float, size: float) -> list[tuple[float, float]]:
        if self.mode == "seconds":
            return list(super().tickSpacing(min_val, max_val, size))
        span = max(max_val - min_val, 1e-9)
        ticks = max(2.0, size / 90)  # about one label per 90 pixels
        major = next((s for s in TIME_STEPS if span / s <= ticks), TIME_STEPS[-1])
        k = TIME_STEPS.index(major)
        minor = TIME_STEPS[max(0, k - 2)]
        offset = (-self.start) % major if self.mode == "clock" else 0.0
        return [(major, offset), (minor, (-self.start) % minor if self.mode == "clock" else 0.0)]

    def tickStrings(self, values: list[float], scale: float, spacing: float) -> list[str]:
        if self.mode == "seconds":
            return list(super().tickStrings(values, scale, spacing))
        decimals = 0 if spacing >= 1 else 1 if spacing >= 0.1 else 2 if spacing >= 0.01 else 3
        if self.mode == "clock":
            return [clock(self.start + v, decimals > 0) for v in values]
        return [elapsed(v, decimals) for v in values]


def sampling_text(times: np.ndarray) -> str:
    """How often a logged value was measured: ``measured 412 times, 2.1 per second; longest gap 3.5 s``."""
    times = np.asarray(times, dtype=float)
    if len(times) < 2:
        return f"measured {len(times)} time{'s' if len(times) != 1 else ''}"
    gaps = np.diff(times)
    rate = (len(times) - 1) / max(float(times[-1] - times[0]), 1e-9)
    return f"measured {len(times)} times, {rate:.2g} per second; longest gap {float(np.max(gaps)):.3g} s"


def on_times(t: np.ndarray, tr: np.ndarray, yr: np.ndarray) -> np.ndarray:
    """A run's values *yr* (at its times *tr*) at the times *t* of another run: interpolated between its samples
    (gaps skipped), NaN outside its time (no value is made up there)."""
    t, tr, yr = (np.asarray(v, dtype=float) for v in (t, tr, yr))
    ok = np.isfinite(yr) & np.isfinite(tr)
    if not ok.any():
        return np.full(len(t), np.nan)
    out = np.interp(t, tr[ok], yr[ok])
    out[(t < tr[ok][0]) | (t > tr[ok][-1])] = np.nan
    return out


def clock(seconds: float, fraction: bool = False) -> str:
    """A time of day from seconds after midnight: ``17:04:52`` (``17:04:52.3`` with *fraction*)."""
    s = seconds % 86400
    h, m = int(s // 3600), int(s % 3600 // 60)
    return f"{h:02d}:{m:02d}:{s % 60:04.1f}" if fraction else f"{h:02d}:{m:02d}:{int(s % 60):02d}"


class _PlotArea(pg.GraphicsLayoutWidget):  # type: ignore[misc]
    """The plots. The wheel scrolls the page; it zooms with ⌘/Ctrl held or *wheel_zooms* on. A sideways swipe
    pans along the time; a pinch zooms."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__()
        self.inspector = inspector
        self.wheel_zooms = False
        self.grabGesture(Qt.GestureType.PinchGesture)

    def wheelEvent(self, ev: QWheelEvent) -> None:
        """Vertical wheel: the page scrolls; with ⌘/Ctrl, the time zooms. Horizontal wheel (a second wheel, or a
        sideways swipe): the time moves, with or without ⌘/Ctrl."""
        d = ev.angleDelta()
        if abs(d.x()) > abs(d.y()):
            self.inspector.pan(-d.x() / 1200.0)
            ev.accept()
            return
        if self.inspector.zooms(ev.modifiers()):
            super().wheelEvent(ev)
            return
        ev.ignore()  # to the scroll area: the page scrolls

    def event(self, ev: QEvent) -> bool:
        if (
            ev.type() == QEvent.Type.NativeGesture
            and isinstance(ev, QNativeGestureEvent)
            and ev.gestureType() == Qt.NativeGestureType.ZoomNativeGesture  # a pinch on a trackpad
        ):
            self.inspector.zoom(1.0 / (1.0 + ev.value()), self.mapToScene(ev.position().toPoint()))
            return True
        return super().event(ev)


class _FlowLayout(QLayout):
    """Widgets in a row that wraps onto the next line when there is no room (Qt's flow layout example)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 4) -> None:
        super().__init__(parent)
        self._items: list[Any] = []
        self.setContentsMargins(0, 0, 0, 2)
        self.setSpacing(spacing)

    def addItem(self, item: Any) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, k: int) -> Any:
        return self._items[k] if 0 <= k < len(self._items) else None

    def takeAt(self, k: int) -> Any:
        return self._items.pop(k) if 0 <= k < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect: QRect, move: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() and line > 0:
                x, y, line = rect.x(), y + line + gap, 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + gap
            line = max(line, hint.height())
        return y + line - rect.y()


GAP = 30.0
"""Samples further apart than this (seconds) are a gap in the log: no value is made up between them."""


def value_at(t: np.ndarray, y: np.ndarray, at: float) -> float:
    """A signal's value at time *at*, between its own samples (a log samples each signal at its own times, NaN
    between); NaN before its first sample, after its last, and in a gap longer than :data:`GAP`."""
    ok = np.isfinite(y)
    if not ok.any():
        return math.nan
    ts, ys = np.asarray(t, float)[ok], np.asarray(y, float)[ok]
    k = int(np.searchsorted(ts, at, side="right"))
    if k == 0 or (k == len(ts) and at > ts[-1]):
        return float(ys[-1]) if k == len(ts) and at == ts[-1] else math.nan
    if k == len(ts):
        return float(ys[-1])
    if ts[k] - ts[k - 1] > GAP:
        return math.nan
    return float(np.interp(at, ts[k - 1 : k + 1], ys[k - 1 : k + 1]))


STAT_KEYS = ("A", "B", "delta", "min", "max", "mean", "std", "median", "p5", "p95")
STAT_TITLES = ("A", "B", "B − A", "Min", "Max", "Mean", "Std", "Median", "P5", "P95")


BIG_FILE = 50 * 1024 * 1024
"""Files at least this large show a busy bar while they are opened."""


class DataInspector(QWidget):
    """Runs on the left (tick to show), their signals under them (tick to plot, search, rename, style, compute),
    the plots on the right. A ticked signal goes to the *active* plot (click a plot to make it active). With
    *Difference* on, every run is plotted relative to the first ticked run. A series keeps its colour when others
    are hidden."""

    projectChanged = Signal()

    def __init__(self, sim: SimulationModel, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.sim = sim
        self.project = InspectorProject()
        self.active = 0
        self.cursor_t: float | None = None
        self.cursor_b: float | None = None
        self.project_path: str | None = None
        self.plot_items: list[pg.PlotItem] = []
        self._cursors: list[pg.InfiniteLine] = []
        self._click_pos: dict[int, QPointF] = {}
        self._drawn: dict[int, list[Any]] = {}  # id(line or zone) -> its items in the plots
        self._derived_cache: dict[tuple[int, str], np.ndarray | None] = {}
        self.qsettings: QSettings | None = getattr(parent, "qsettings", None)
        self.preferred_units: dict[str, str] = {
            q: str(self.qsettings.value(f"inspector/units/{q}", unit)) if self.qsettings is not None else unit
            for q, unit in METRIC.items()
        }
        """The unit each quantity is shown in (:mod:`nervus.units`)."""
        self._unit_actions: dict[str, list[QAction]] = {}
        self._restoring_layout = False
        self._names_cache: dict[tuple[int, int], dict[str, str]] = {}
        self._renames_version = 0
        self.tall = False
        self._right_views: dict[int, Any] = {}
        self._axis_boxes: dict[int, tuple[Any, list[tuple[pg.ViewBox, _Axis, Any]]]] = {}
        """Plot item -> the box of its y axes side by side and its more axes (view, axis, follower)."""
        self.selection: tuple[float, float] | None = None
        """The selected stretch of time (Select tool), or None."""
        self.selection_plot = 0
        self._selection_items: list[Any] = []
        self._markers: list[Any] = []
        self.plot_height = PLOT_HEIGHT
        self.setWindowTitle("Data Inspector")
        self.resize(1280, 780)

        # ---- left: runs and signals
        self.runs = QListWidget()
        self.runs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.runs.customContextMenuRequested.connect(self._run_menu)
        self.signals = QListWidget()
        self.signals.setSortingEnabled(True)
        self.signals.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed
                                     | QAbstractItemView.EditTrigger.DoubleClicked)  # fmt: skip
        self.signals.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.signals.customContextMenuRequested.connect(self._signal_menu)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Search signals…")
        self.filter.setClearButtonEnabled(True)
        self.diff = QCheckBox("Difference to first run")
        self.summary = QLabel(" ")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        load = QPushButton("Load…")
        save = QPushButton("Save run…")
        export = QPushButton("Export…")
        clear = QPushButton("Clear")
        all_on = QPushButton("All")
        all_off = QPushButton("None")
        rename = QPushButton("Rename…")
        compute = QPushButton("Compute…")
        for b, tip in (
            (load, "Load a saved result, an MDF4 measurement or a vehicle log (CSV, CAN log)"),
            (save, "Save the last ticked run as .nervres"),
            (export, "Export the last ticked run as CSV, MAT or MDF4"),
            (all_on, "Plot every signal in the list (only those the search finds), in the active plot"),
            (all_off, "Hide every signal in the list (only those the search finds)"),
            (rename, "Search and replace in the signal names. Only the project changes, never the files. "
                     "Double-click a signal (or F2) to rename one."),
            (compute, "A new signal computed from others: {Engine RPM} / {Speed}, ddt({Speed}), smooth(x, 2), …"),
        ):  # fmt: skip
            b.setToolTip(tip)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("<b>Runs</b>"))
        lv.addWidget(self.runs, 1)
        row = QHBoxLayout()
        for b in (load, save, export, clear):
            row.addWidget(b)
        lv.addLayout(row)
        lv.addWidget(QLabel("<b>Signals</b>"))
        lv.addWidget(self.filter)
        lv.addWidget(self.signals, 3)
        row = QHBoxLayout()
        for b in (all_on, all_off, rename, compute):
            row.addWidget(b)
        lv.addLayout(row)
        lv.addWidget(self.diff)

        # ---- right: tools, plots, statistics
        self.tools: dict[str, QAction] = {}
        for key, text, tip, checkable in (
            ("undo", "↶ Undo", "Undo (⌘Z / Ctrl+Z): the last change of plots, lines, zones, names, styles", False),
            ("redo", "↷ Redo", "Redo (⇧⌘Z / Ctrl+Y)", False),
            ("add", "+ Plot", "Add an empty plot below and make it active: signals you tick go there", False),
            ("remove", "− Plot", "Remove the active plot (its signals are hidden)", False),
            ("up", "▲", "Move the active plot up", False),
            ("down", "▼", "Move the active plot down", False),
            ("one", "All in one plot", "Every plotted signal in one plot", False),
            ("split", "One plot per signal", "Split: one plot per signal", False),
            ("unit", "One plot per unit", "One plot per unit (rpm, km/h, °C, …)", False),
            ("distance", "Against the distance", "Every plot against the distance driven (computed from the vehicle "
                                                 "speed), to compare drives of the same road place by place", False),
            ("tall", "Scroll: every plot its own height", "Give every plot its own height and scroll down to the "
                                                          "others, instead of squeezing them into the window", True),
            ("fit", "Fit", "Show everything in every plot (F); after zooming in or out", False),
            ("zoombox", "Zoom box", "Drag a rectangle to zoom into it (otherwise dragging pans). Without it: drag "
                                    "with the right button, or on a trackpad ⌥ + drag or a two-finger click-drag; "
                                    "double-click an axis to show all of it again", True),
            ("select", "Select", "Drag across a plot to select a stretch of time: statistics and histograms then "
                                 "use it; zoom to it, highlight it or export it (Esc clears it)", True),
            ("select_all", "Select in every plot", "The selection marks every plot, not only the one dragged in",
             True),
            ("clock", "Time of day", "The time of day (17:04:52) above the plots, for logs that have it; the axis "
                                     "below keeps the time into the run", True),
            ("samples", "Samples", "Dots where a log's values were really measured; between them the line is "
                                   "filled in (a scanner reads one value after the other)", True),
            ("timeline", "Timeline", "The whole time in a strip under the plots, with the time shown as a window: "
                                     "drag it to move along, its edges to zoom; double-click to show everything",
             True),
            ("wheel", "Wheel zoom", "The plain mouse wheel zooms the time axis. Off: the wheel scrolls the page, and "
                                    "⌘/Ctrl + wheel or a pinch zooms", True),
            ("xy", "X–Y…", "Draw the active plot against another signal (fuel consumption against speed): a line, "
                           "points coloured by a third signal, or the mean in ranges of the x signal", False),
            ("spectrum", "Spectrum", "The active plot as a spectrum: the amplitude of each frequency (an FFT of the "
                                     "selection, between the cursors, or all): vibration, oscillation, noise", True),
            ("performance", "Performance…", "The best 0–100 km/h, 80–120 km/h, quarter mile, 100–0 km/h braking and "
                                            "the strongest acceleration in the drive", False),
            ("histogram", "Histogram", "The active plot as a histogram: how long each signal was at each value "
                                       "(in the selection, between the cursors, or all)", True),
            ("normalize", "Normalise", "Scale the signals of the active plot from 0 to 1 to compare their shapes", True),
            ("settings", "Settings…", "Title, axis labels, y range, x-y plot, and the lines, zones and notes", False),
            ("hline", "Horizontal line…", "A line at a value (a limit, a target): text, style, colour, which plots",
             False),
            ("vline", "Vertical line…", "A line at a time (an event): text, style, colour, which plots", False),
            ("zone", "Zone…", "Highlight a stretch of time or a band of values, in one plot or every plot", False),
            ("note", "Note…", "A text in the active plot, where it was last clicked", False),
            ("cursor", "Cursor", "A time cursor: the value of every plotted signal at that time", True),
            ("cursor2", "Cursor B", "A second cursor: the difference between the two, and statistics between them",
             True),
            ("stats", "Statistics", "Min, max, mean, at the cursors, of every plotted signal (in the selection, "
                                    "between the cursors, or in the visible time)", True),
            ("find", "Find…", "Where a condition holds ({Vehicle speed} > 50): the stretches of time, to zoom to or "
                              "to highlight as zones", False),
            ("dashboard", "Dashboard", "The values at the cursor as gauges, bars and numbers: move the cursor to "
                                       "replay the drive", False),
            ("opmap", "Operating map…", "A table over two signals (engine speed × load): in each cell the mean of a "
                                        "third, or the time spent there; into a calibration map", False),
            ("orders", "Order analysis…", "How strongly a vibration or sound shakes at each engine order over a "
                                          "run-up: a map of engine speed × order", False),
            ("table", "Table", "The plotted signals sample by sample, following the cursor (copy them to a "
                               "spreadsheet); ← → step the cursor sample by sample", False),
            ("video", "Video", "A video of the drive (a dashcam, a phone) beside the plots, in step with the cursor",
             False),
            ("bookmarks", "Bookmarks", "Saved views (a time range and the plots) to come back to, and every note in a "
                                       "table", False),
            ("map", "Map", "The GPS route on a map, coloured by a signal (speed, fuel consumption, gear), with a "
                            "trip summary", False),
            ("open", "Open…", f"Open a Data Inspector project ({SUFFIX}): its logs, names and plots", False),
            ("saveproj", "Save…", "Save the logs, names, plots, lines, zones and labels as a project (not the data)",
             False),
            ("image", "Picture…", "Save the plots as a picture (PNG, SVG or PDF); right-click a plot for that plot alone",
             False),
            ("report", "Report (PDF)…", "A printable report: the trip summary and map (if the run has a GPS "
                                        "route), the plots and their statistics", False),
            ("csv", "Visible data as CSV…", "Save the plotted signals in the visible time range as CSV", False),
            ("csv_selection", "Selection as CSV…", "Save the plotted signals in the selection as CSV", False),
            ("zoom_selection", "Zoom to the selection", "Show the selected time in every plot", False),
            ("zone_selection", "Highlight the selection as a zone", "A zone over the selected time", False),
            ("clear_selection", "Clear the selection", "Esc", False),
        ):  # fmt: skip
            act = QAction(text, self)
            act.setToolTip(tip)
            act.setCheckable(checkable)
            self.tools[key] = act
        self.plot_height_box = QSpinBox()
        self.plot_height_box.setRange(80, 2000)
        self.plot_height_box.setSingleStep(20)
        self.plot_height_box.setValue(PLOT_HEIGHT)
        self.plot_height_box.setSuffix(" px per plot")
        self.plot_height_box.setToolTip("The height of each plot; changing it turns scrolling on (every plot its own "
                                        "height, the others below)")  # fmt: skip
        ribbon = self._ribbon()
        pg.setConfigOptions(antialias=True)
        self.area = _PlotArea(self)
        self.area.scene().sigMouseClicked.connect(self._scene_clicked)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidget(self.area)
        self.stats = QTableWidget(0, 2 + len(STAT_KEYS))
        self.stats.setHorizontalHeaderLabels(["Signal", "Unit", *STAT_TITLES])
        for c, tip in ((9, "Half the time the value was below this"), (10, "5 % of the time below this"),
                       (11, "95 % of the time below this")):  # fmt: skip
            item = self.stats.horizontalHeaderItem(c)
            if item is not None:
                item.setToolTip(tip)
        self.stats.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.stats.verticalHeader().setVisible(False)
        self.stats.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.stats.setVisible(False)
        self.stats.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        copy = QAction("Copy the table (for a spreadsheet)", self.stats)
        copy.setShortcut(QKeySequence.StandardKey.Copy)
        copy.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy.triggered.connect(self.copy_stats)
        self.stats.addAction(copy)
        self.setAcceptDrops(True)
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._state = ""
        self._restoring = False
        self.timeline = Timeline(self, _TimeAxis("bottom"))
        self.timeline.getPlotItem().getAxis("bottom").on_double = self.fit_time
        plots = QWidget()
        pv = QVBoxLayout(plots)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        pv.addWidget(self.scroll_area, 1)
        pv.addWidget(self.timeline)
        plots_and_stats = QSplitter(Qt.Orientation.Vertical)
        plots_and_stats.addWidget(plots)
        plots_and_stats.addWidget(self.stats)
        plots_and_stats.setStretchFactor(0, 1)
        plots_and_stats.setSizes([600, 180])
        # beside the plots: the map and the dashboard, as tabs (each can have a window of its own)
        self.side = QTabWidget()
        self.side.setDocumentMode(True)
        self.side.setTabsClosable(True)
        self.side.tabCloseRequested.connect(lambda i: self.close_side(self._side_key(self.side.widget(i))))
        self.side.currentChanged.connect(lambda _i: self._save_layout())
        pop = QToolButton()
        pop.setText("⧉")
        pop.setAutoRaise(True)
        pop.setToolTip("Open this tab in a window of its own (close the window to dock it here again)")
        pop.clicked.connect(lambda: self.float_side(self._side_key(self.side.currentWidget())))
        self.side.setCornerWidget(pop)
        self.side.setVisible(False)
        self._side_pages: dict[str, QWidget] = {}
        self._floating: dict[str, QWidget] = {}
        self.center = QSplitter()
        self.center.setChildrenCollapsible(False)
        self.center.addWidget(plots_and_stats)
        self.center.addWidget(self.side)
        self.center.setStretchFactor(0, 3)
        self.center.setStretchFactor(1, 2)
        self.center.splitterMoved.connect(lambda *_a: self._save_layout())
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        rv.addWidget(ribbon)
        rv.addWidget(self.center, 1)
        rv.addWidget(self.summary)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 980])
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)

        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(120)
        self._stats_timer.timeout.connect(self._update_stats)

        self.runs.itemChanged.connect(lambda _i: self._runs_changed())
        self.signals.itemChanged.connect(self._signal_changed)
        self.filter.textChanged.connect(self._apply_filter)
        self.diff.toggled.connect(self._diff_toggled)
        load.clicked.connect(self._load)
        save.clicked.connect(self._save)
        export.clicked.connect(self._export)
        clear.clicked.connect(sim.clear_runs)
        all_on.clicked.connect(lambda: self.check_all(True))
        all_off.clicked.connect(lambda: self.check_all(False))
        rename.clicked.connect(self.rename_dialog)
        compute.clicked.connect(lambda: self.derived_dialog())
        a = self.tools
        a["add"].triggered.connect(self.add_plot)
        a["remove"].triggered.connect(lambda: self.remove_plot())
        a["up"].triggered.connect(lambda: self.move_plot(self.active, -1))
        a["down"].triggered.connect(lambda: self.move_plot(self.active, 1))
        a["one"].triggered.connect(lambda: self._relayout(self.project.one_plot))
        a["split"].triggered.connect(lambda: self._relayout(self.project.split))
        a["unit"].triggered.connect(lambda: self._relayout(lambda: self.project.group(self._units())))
        a["distance"].triggered.connect(lambda: self.against_distance())
        a["fit"].triggered.connect(self.fit)
        a["zoombox"].toggled.connect(self.set_zoom_box)
        a["select"].toggled.connect(self.set_select_mode)
        a["select_all"].toggled.connect(lambda on: self._selection_scope(on))
        a["wheel"].toggled.connect(self.set_wheel_zoom)
        a["clock"].toggled.connect(lambda _on: self.refresh())
        a["samples"].toggled.connect(lambda _on: self.refresh())
        a["timeline"].toggled.connect(self.show_timeline)
        timeline = self.qsettings is None or str(self.qsettings.value("inspector/timeline", "true")) == "true"
        a["timeline"].setChecked(timeline)
        self.timeline.setVisible(timeline)
        a["tall"].toggled.connect(self.set_tall)
        a["normalize"].toggled.connect(self.set_normalized)
        a["histogram"].toggled.connect(lambda on: self.set_histogram(30 if on else 0))
        a["spectrum"].toggled.connect(lambda on: self.set_spectrum(on))
        a["performance"].triggered.connect(lambda: self.performance_dialog())
        a["xy"].triggered.connect(lambda: self.xy_dialog())
        self.plot_height_box.valueChanged.connect(self._set_plot_height)
        a["hline"].triggered.connect(lambda: self.line_dialog(False))
        a["vline"].triggered.connect(lambda: self.line_dialog(True))
        a["zone"].triggered.connect(lambda: self.zone_dialog())
        a["note"].triggered.connect(lambda: self.add_note_dialog(self.active, self._click_pos.get(self.active)))
        a["settings"].triggered.connect(lambda: self.plot_settings())
        a["cursor"].toggled.connect(self.set_cursor)
        a["cursor2"].toggled.connect(self.set_cursor_b)
        a["stats"].toggled.connect(self.show_stats)
        a["image"].triggered.connect(lambda: self._save_image())
        a["report"].triggered.connect(self._save_report)
        a["csv"].triggered.connect(self._export_view)
        a["csv_selection"].triggered.connect(lambda: self._export_view(selection=True))
        a["zoom_selection"].triggered.connect(self.zoom_to_selection)
        a["zone_selection"].triggered.connect(lambda: self.selection_as_zone())
        a["clear_selection"].triggered.connect(self.clear_selection)
        a["undo"].triggered.connect(self.undo)
        a["redo"].triggered.connect(self.redo)
        a["find"].triggered.connect(lambda: self.find_dialog())
        a["map"].triggered.connect(lambda: self.map_window())
        a["dashboard"].triggered.connect(lambda: self.dashboard_panel())
        a["table"].triggered.connect(lambda: self.table_panel())
        a["video"].triggered.connect(lambda: self.video_panel())
        a["bookmarks"].triggered.connect(lambda: self.bookmark_panel())
        a["opmap"].triggered.connect(lambda: self.operating_map())
        a["orders"].triggered.connect(lambda: self.order_analysis())
        a["open"].triggered.connect(self._open_project)
        a["saveproj"].triggered.connect(self._save_project)
        esc = QAction(self)
        esc.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        esc.triggered.connect(self.clear_selection)
        self.addAction(esc)
        for keys, fn in (
            (QKeySequence.StandardKey.Find, lambda: self.filter.setFocus()),
            (QKeySequence("F"), self.fit),
            (QKeySequence.StandardKey.Undo, self.undo),
            (QKeySequence.StandardKey.Redo, self.redo),
            (QKeySequence(Qt.Key.Key_Right), lambda: self.step_cursor(1)),
            (QKeySequence(Qt.Key.Key_Left), lambda: self.step_cursor(-1)),
            (QKeySequence("Shift+Right"), lambda: self.step_cursor(10)),
            (QKeySequence("Shift+Left"), lambda: self.step_cursor(-10)),
        ):
            act = QAction(self)
            act.setShortcut(keys)
            if isinstance(keys, QKeySequence) and keys.toString() in ("F", "Right", "Left", "Shift+Right",
                                                                     "Shift+Left"):  # fmt: skip
                # only in the plots: F is typed in the search and in names, the arrows move in lists
                act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                self.scroll_area.addAction(act)
            else:
                self.addAction(act)
            act.triggered.connect(fn)
        sim.runsChanged.connect(self.rebuild_runs)
        ThemeManager.instance().themeChanged.connect(self._apply_theme)
        self._apply_theme(current_theme())
        self.rebuild_runs()
        self._restore_layout()  # the map or dashboard beside the plots, if they were there the last time

    # ------------------------------------------------------------------ the toolbar

    def _ribbon(self) -> QWidget:
        """The tools in groups, each with its name under it: History, Plots, View, Plot type, Annotate, Analyse,
        Project. Rarer tools are in the menus of the buttons with an arrow."""
        a = self.tools

        def button(key: str, menu: QMenu | None = None) -> QToolButton:
            b = QToolButton()
            b.setDefaultAction(a[key])
            b.setAutoRaise(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            if menu is not None:
                b.setMenu(menu)
                b.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            return b

        def menu_button(text: str, tip: str, items: list[Any]) -> QToolButton:
            menu = items[0] if len(items) == 1 and isinstance(items[0], QMenu) else QMenu(self)
            for item in items if menu is not items[0] else []:
                if item is None:
                    menu.addSeparator()
                elif isinstance(item, QAction):
                    menu.addAction(item)
                else:
                    menu.addAction(a[item])
            b = QToolButton()
            b.setText(text + " ▾")
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setMenu(menu)
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            return b

        # plain menu items: a spin box inside a menu does not take clicks on macOS (the menu closes)
        height = QMenu("Height of each plot", self)
        height.setToolTip("Choosing a height turns scrolling on: every plot that tall, the others below")
        height.aboutToShow.connect(lambda: self._fill_height_menu(height))
        select_menu = QMenu(self)
        for key in ("select_all", None, "zoom_selection", "zone_selection", "csv_selection", None, "clear_selection"):
            select_menu.addSeparator() if key is None else select_menu.addAction(a[key])
        groups: list[tuple[str, list[QWidget]]] = [
            ("History", [button("undo"), button("redo")]),
            ("Plots", [button("add"), button("remove"), button("up"), button("down"),
                       menu_button("Arrange", "Put the signals into plots, and the plots' heights",
                                   ["one", "split", "unit", "distance", None, "tall", height.menuAction()])]),
            ("View", [button("fit"), button("zoombox"), button("select", select_menu), button("bookmarks"),
                      menu_button("Show", "The time of day above the plots, the measured samples, and whether the "
                                  "plain wheel zooms", ["clock", "samples", "timeline", "wheel"]),
                      menu_button("Units", "Show speeds, temperatures, distances, consumption and pressures in "
                                  "other units (km/h or mph, °C or °F, L/100 km or mpg)", [self._units_menu()])]),
            ("Plot type", [button("xy"), button("histogram"), button("spectrum"), button("normalize"),
                           button("settings")]),
            ("Annotate", [menu_button("Line", "A horizontal line (a value) or a vertical line (a time)",
                                      ["hline", "vline"]), button("zone"), button("note")]),
            ("Analyse", [button("cursor"), button("cursor2"), button("stats"),
                         menu_button("Find", "Where a condition holds, the performance runs, the operating map, "
                                     "the engine orders", ["find", "performance", "opmap", "orders"]),
                         button("map"), button("dashboard"), button("table"), button("video")]),
            ("Project", [button("open"), button("saveproj"),
                         menu_button("Export", "The plots as a picture, or the data as CSV",
                                     ["image", "report", "csv", "csv_selection"])]),
        ]  # fmt: skip
        bar = QWidget()
        bar.setObjectName("ribbon")
        bar.setStyleSheet(
            'QToolButton { padding: 1px 4px; } QToolButton[popupMode="2"]::menu-indicator { image: none; }'
        )
        row = _FlowLayout(bar)  # groups wrap onto a second line in a narrow window
        for title, widgets in groups:
            group = QFrame()
            group.setFrameShape(QFrame.Shape.StyledPanel)
            gv = QVBoxLayout(group)
            gv.setContentsMargins(1, 0, 1, 0)
            gv.setSpacing(0)
            buttons = QHBoxLayout()
            buttons.setSpacing(0)
            for w in widgets:
                buttons.addWidget(w)
            gv.addLayout(buttons)
            caption = QLabel(title)
            caption.setObjectName("muted")
            caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            font = caption.font()
            font.setPointSizeF(font.pointSizeF() * 0.8)
            caption.setFont(font)
            gv.addWidget(caption)
            row.addWidget(group)
        return bar

    # ------------------------------------------------------------------ the wheel and the selection

    def zooms(self, modifiers: Any) -> bool:
        """Whether a wheel event zooms: with ⌘/Ctrl held, or with *Wheel zoom* on."""
        held = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        return bool(self.area.wheel_zooms or modifiers & held)

    def selecting(self) -> bool:
        return self.tools["select"].isChecked()

    def set_select_mode(self, on: bool) -> None:
        """Dragging in a plot selects a stretch of time (instead of panning)."""
        if on and self.tools["zoombox"].isChecked():
            self.tools["zoombox"].setChecked(False)
        if self.tools["select"].isChecked() != on:
            self.tools["select"].setChecked(on)

    def _selection_scope(self, every: bool) -> None:
        self._draw_selection()

    def set_selection(self, start: float, end: float, plot: int | None = None, final: bool = True) -> None:
        """Select the time from *start* to *end* (in plot *plot*, or every plot with *Select in every plot*)."""
        a, b = sorted((float(start), float(end)))
        self.selection = (a, b)
        if plot is not None:
            self.selection_plot = plot
        self._draw_selection()
        self.summary.setText(self._selection_text())
        if final:
            self._stats_timer.start()
            if any(p.histogram for p in self.project.plots):
                self.refresh()

    def clear_selection(self) -> None:
        if self.selection is None:
            self._draw_selection()  # nothing selected: no selection shading may be left either
            if self.project.zones:
                self.summary.setText("Nothing is selected. A shaded stretch is a zone: double-click it to change or "
                                     "remove it.")  # fmt: skip
            return
        self.selection = None
        self._draw_selection()
        self.summary.setText("")
        self.refresh()

    def _selection_text(self) -> str:
        if self.selection is None:
            return ""
        a, b = self.selection
        return (f"Selected: {self.time_text(a)} to {self.time_text(b)} ({self.time_text(b - a)}). Statistics and "
                "histograms use it; Esc clears it.")  # fmt: skip

    def _draw_selection(self) -> None:
        if getattr(self, "_map", None) is not None:  # the selected stretch on the map's route too
            self._map.show_selection()
        for region, item in self._selection_items:
            item.removeItem(region)
        self._selection_items = []
        for item in self.plot_items:  # any left over (from plots drawn again meanwhile)
            for region in [i for i in item.items if getattr(i, "is_selection", False)]:
                item.removeItem(region)
        if self.selection is None:
            return
        t = current_theme()
        fill = QColor(t.accent)
        fill.setAlpha(55)
        every = self.tools["select_all"].isChecked()
        for k, (item, plot) in enumerate(zip(self.plot_items, self.project.plots, strict=False)):
            if not plot.over_time or (not every and k != self.selection_plot):
                continue
            region = pg.LinearRegionItem(values=self.selection, brush=pg.mkBrush(fill),
                                         pen=pg.mkPen(t.accent, width=1.5), movable=True)  # fmt: skip
            region.setZValue(-5)
            region.is_selection = True
            region.sigRegionChangeFinished.connect(lambda r: self.set_selection(*r.getRegion()))
            item.addItem(region, ignoreBounds=True)
            self._selection_items.append((region, item))

    def zoom_to_selection(self) -> None:
        if self.selection is not None:
            a, b = self.selection
            margin = (b - a) * 0.05
            self.show_time(a - margin, b + margin)

    def selection_as_zone(self, label: str = "") -> Zone | None:
        """The selection as a zone, in the plot it was made in (every plot with *Select in every plot*)."""
        if self.selection is None:
            return None
        every = self.tools["select_all"].isChecked()
        zone = self.add_zone(True, *self.selection, label, plot=None if every else self.selection_plot)
        self.clear_selection()  # the selection is the zone now (else the two look like one)
        self.summary.setText("The selection is a zone now: double-click it to change or remove it.")
        return zone

    # ------------------------------------------------------------------ runs

    def rebuild_runs(self) -> None:
        checked = set(self.checked_run_labels())
        self.runs.blockSignals(True)
        self.runs.clear()
        for k, run in enumerate(self.sim.runs):
            item = QListWidgetItem(run.label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            last = k == len(self.sim.runs) - 1
            item.setCheckState(
                Qt.CheckState.Checked if (run.label in checked or (not checked and last)) else Qt.CheckState.Unchecked
            )
            stats = run.result.stats
            tip = (run.path or "") + f"\n{len(run.result.t)} points" + (f", {stats.solver}" if stats else "")
            off = self.project.offsets.get(run.label, 0.0)
            if off:
                tip += f"\nshown {abs(off):g} s {'later' if off > 0 else 'earlier'} (right-click to change)"
                font = item.font()
                font.setItalic(True)
                item.setFont(font)
            item.setToolTip(tip)
            self.runs.addItem(item)
        self.runs.blockSignals(False)
        alive = {id(r.result) for r in self.sim.runs}
        self._derived_cache = {k: v for k, v in self._derived_cache.items() if k[0] in alive}
        self._runs_changed()

    def _run_menu(self, pos: QPoint) -> None:
        item = self.runs.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            label = item.text()
            menu.addAction("Shift in time…").triggered.connect(lambda: self._ask_shift(label))
            if self.project.offsets.get(label):
                menu.addAction("Take the shift away").triggered.connect(lambda: self.shift_run(label, 0.0))
        if item is not None:
            menu.addAction("Split into trips").triggered.connect(lambda: self.split_run(item.text()))
        menu.addAction("Align the ticked runs on…").triggered.connect(self._ask_align)
        menu.exec(self.runs.mapToGlobal(pos))

    def split_run(self, label: str, gap: float = 60.0, standstill: float = 300.0) -> list[str]:
        """Split a long log into its trips (at gaps of more than *gap* s and standstills longer than *standstill*
        s): each becomes a run of its own. Returns their labels."""
        from nervus.inspector_project import split_trips

        run = next((r for r in self.sim.runs if r.label == label), None)
        if run is None:
            return []
        speed_name = next((n for n in self.shown_names(run) if self.unit(run, n, raw=True) == "km/h"
                           and "gps" not in n.lower()), None)  # fmt: skip
        speed = self.values(run, speed_name, raw=True) if speed_name else None
        trips = split_trips(run.result.t, speed, gap, standstill)
        if len(trips) < 2:
            self.summary.setText(f"{label}: one trip (no gap of more than {gap:g} s, no standstill of more than "
                                 f"{standstill / 60:g} min).")  # fmt: skip
            return []
        labels = []
        for k, (a, b) in enumerate(trips, 1):
            part = run.result.part(a, b)
            labels.append(f"{label} trip {k}")
            self.sim.add_run(part, labels[-1])
        self.summary.setText(f"{label}: {len(trips)} trips, each a run of its own.")
        return labels

    def split_laps(self, label: str, lat_name: str, lon_name: str, lat0: float, lon0: float,
                   radius: float = 25.0) -> list[str]:  # fmt: skip
        """Split a run into laps where it passes a point (*lat0*, *lon0*: a start and finish line, within *radius*
        metres): each lap becomes a run of its own, and the lap times are listed (the best marked). The stretches
        before the first and after the last pass are left out. Returns the laps' labels."""
        from nervus.inspector_project import lap_passes

        run = self._run(label)
        lat, lon = (self.values(run, lat_name, raw=True), self.values(run, lon_name, raw=True)) if run else (None, None)
        if run is None or lat is None or lon is None:
            return []
        t = np.asarray(run.result.t, dtype=float)
        passes = lap_passes(t, lat, lon, lat0, lon0, radius)
        if len(passes) < 2:
            self.summary.setText(f"{label}: the route passes that point {len(passes)} time(s): no whole lap.")
            return []
        times = [float(t[b] - t[a]) for a, b in itertools.pairwise(passes)]
        best = int(np.argmin(times))
        labels = []
        for n, (a, b) in enumerate(itertools.pairwise(passes), 1):
            labels.append(f"{label} lap {n}")
            self.sim.add_run(run.result.part(a, b + 1), labels[-1])

        def clock(s: float) -> str:
            return f"{int(s // 60)}:{s % 60:04.1f}"

        shown = ", ".join(f"lap {n} {clock(x)}{' (best)' if n - 1 == best else ''}" for n, x in enumerate(times, 1))
        self.summary.setText(f"{label}: {len(times)} laps, each a run of its own: {shown}.")
        return labels

    def _ask_shift(self, label: str) -> None:
        value, ok = QInputDialog.getDouble(self, "Shift in time", f"Show {label} this many seconds later (negative: "
                                           "earlier):", self.project.offsets.get(label, 0.0), -1e7, 1e7, 3)  # fmt: skip
        if ok:
            self.shift_run(label, value)

    def _ask_align(self) -> None:
        text, ok = QInputDialog.getText(self, "Align the runs", "Line the ticked runs up where this first holds "
                                        "(as in the first ticked run):", text="{Speed} > 5")  # fmt: skip
        if ok and text.strip():
            try:
                shifts = self.align_runs(text.strip())
            except ValueError as exc:
                self.summary.setText(str(exc))
                return
            self.summary.setText("Shifted: " + ", ".join(f"{k} {v:+.3g} s" for k, v in shifts.items()))

    def checked_runs(self) -> list[Run]:
        labels = set(self.checked_run_labels())
        return [r for r in self.sim.runs if r.label in labels]

    def checked_run_labels(self) -> list[str]:
        return [
            self.runs.item(i).text()
            for i in range(self.runs.count())
            if self.runs.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _run(self, label: str) -> Run | None:
        return next((r for r in self.sim.runs if r.label == label), None)

    def _unique_label(self, label: str) -> str:
        taken = {r.label for r in self.sim.runs}
        out, k = label, 2
        while out in taken:
            out, k = f"{label} ({k})", k + 1
        return out

    # ------------------------------------------------------------------ signals and their values

    def file_names(self, run: Run) -> dict[str, str]:
        """{shown name: name in the run} for the signals in a run's file (renamed ones under their new names)."""
        key = (id(run), self._renames_version)
        names = self._names_cache.get(key)
        if names is None:
            names = {self.project.shown_name(run.label, n): n for n in run.result.names()}
            if len(self._names_cache) > 200:
                self._names_cache.clear()
            self._names_cache[key] = names
        return names

    def shown_names(self, run: Run) -> dict[str, str]:
        """{shown name: name in the run} for every signal of a run, computed signals included (as themselves)."""
        names = dict(self.file_names(run))
        for d in self.project.derived:
            if d.name not in names and self._derived(run, d) is not None:
                names[d.name] = d.name
        return names

    def file_signal_names(self) -> set[str]:
        return {n for r in self.sim.runs for n in self.file_names(r)}

    def all_signal_names(self) -> list[str]:
        """Every signal name of the ticked runs (for choosing one)."""
        return sorted({n for r in self.checked_runs() for n in self.shown_names(r)})

    def invalidate(self) -> None:
        """Forget computed signals (after an expression or a name changed)."""
        self._derived_cache.clear()
        self._renames_version += 1

    def _derived(self, run: Run, d: Any) -> np.ndarray | None:
        key = (id(run.result), d.name + "\0" + d.expression)
        if key not in self._derived_cache:
            self._derived_cache[key] = None  # also stops a signal that uses itself
            with contextlib.suppress(ValueError, TypeError, IndexError):  # not computable for this run
                self._derived_cache[key] = evaluate(d.expression, run.result.t,
                                                    lambda n: self.values(run, n, raw=True))  # fmt: skip
        return self._derived_cache[key]

    def values(self, run: Run, shown: str, raw: bool = False) -> np.ndarray | None:
        """The values of a signal (by its shown name) in a run, or None. They are in the unit chosen under
        *Units* (mph instead of km/h, say); with *raw*, in the unit of the file (computed signals use those)."""
        names = self.file_names(run)
        y: np.ndarray | None
        if shown in names:
            y = np.asarray(run.result[names[shown]], dtype=float)
            y = y[:, 0] if y.ndim > 1 else y
        else:
            d = self.project.derived_named(shown)
            y = self._derived(run, d) if d is not None else None
        if y is None or raw:
            return y
        return convert(y, self.unit(run, shown, raw=True), self.preferred_units)[0]

    def unit(self, run: Run, shown: str, raw: bool = False) -> str:
        """The unit a signal is shown in (with *raw*: its unit in the file)."""
        names = self.file_names(run)
        if shown in names:
            unit = run.result.unit(names[shown])
        else:
            d = self.project.derived_named(shown)
            unit = d.unit if d is not None else ""
        return unit if raw or not unit else convert(np.zeros(0), unit, self.preferred_units)[1]

    def set_unit(self, which: str, unit: str) -> None:
        """Show a quantity (``"speed"``) in another unit (``"mph"``); remembered for the next time."""
        if unit not in QUANTITIES.get(which, {}):
            raise ValueError(f"no unit {unit!r} for {which}")
        self.preferred_units[which] = unit
        if self.qsettings is not None:
            self.qsettings.setValue(f"inspector/units/{which}", unit)
        for action in self._unit_actions.get(which, []):
            action.setChecked(action.data() == unit)
        self._runs_changed()
        self.refresh()
        if getattr(self, "_map", None) is not None:
            self._map.reload()

    def set_units(self, system: Mapping[str, str]) -> None:
        """Every quantity in one system's units (:data:`nervus.units.METRIC`, ``US`` or ``UK``)."""
        for which, unit in system.items():
            self.preferred_units[which] = unit
            if self.qsettings is not None:
                self.qsettings.setValue(f"inspector/units/{which}", unit)
            for action in self._unit_actions.get(which, []):
                action.setChecked(action.data() == unit)
        self._runs_changed()
        self.refresh()
        if getattr(self, "_map", None) is not None:
            self._map.reload()

    def _units_menu(self) -> QMenu:
        menu = QMenu(self)
        for title, system in (("Metric", METRIC), ("US", US), ("UK", UK)):
            menu.addAction(title).triggered.connect(lambda _c=False, s=system: self.set_units(s))
        menu.addSeparator()
        for which, units in QUANTITIES.items():
            sub = menu.addMenu(which.capitalize())
            group = QActionGroup(sub)
            for unit in units:
                action = sub.addAction(unit)
                action.setCheckable(True)
                action.setData(unit)
                action.setChecked(self.preferred_units.get(which) == unit)
                group.addAction(action)
                action.triggered.connect(lambda _c=False, w=which, u=unit: self.set_unit(w, u))
                self._unit_actions.setdefault(which, []).append(action)
        return menu

    def derived_runs(self, expression: str) -> tuple[list[str], list[str]]:
        """The ticked runs a computed signal can be computed for, and the errors of the others."""
        ok, errors = [], []
        for run in self.checked_runs():
            try:
                evaluate(expression, run.result.t, lambda n, r=run: self.values(r, n, raw=True))  # type: ignore[misc]
            except (ValueError, TypeError, IndexError) as exc:
                errors.append(f"{run.label}: {exc}")
            else:
                ok.append(run.label)
        return ok, errors

    def checked_signals(self) -> list[str]:
        return [
            self.signals.item(i).text()
            for i in range(self.signals.count())
            if self.signals.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _runs_changed(self) -> None:
        units: dict[str, str] = {}
        originals: dict[str, set[str]] = {}
        for run in self.checked_runs():
            for shown, name in self.shown_names(run).items():
                originals.setdefault(shown, set()).add(name)
                if shown not in units and self.unit(run, shown):
                    units[shown] = self.unit(run, shown)
        plotted = set(self.project.shown_signals())
        self.signals.blockSignals(True)
        self.signals.clear()
        for shown in sorted(originals):
            item = QListWidgetItem(shown)
            item.setData(Qt.ItemDataRole.UserRole, shown)
            tip = [units[shown]] if shown in units else []
            d = self.project.derived_named(shown)
            if d is not None:
                tip.append("= " + d.expression)
                item.setForeground(QColor(current_theme().accent))
            renamed = sorted(n for n in originals[shown] if n != shown)
            if renamed and d is None:
                tip.append("in the file: " + ", ".join(renamed))
            for run in self.checked_runs()[:1]:
                times = self.measured_times(run, shown) if shown in self.shown_names(run) else None
                if times is not None:
                    tip.append(sampling_text(times))
            item.setToolTip("\n".join(tip))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(Qt.CheckState.Checked if shown in plotted else Qt.CheckState.Unchecked)
            self.signals.addItem(item)
        self.signals.blockSignals(False)
        self._apply_filter()
        self.refresh()

    def _apply_filter(self) -> None:
        words = self.filter.text().lower().split()
        for i in range(self.signals.count()):
            item = self.signals.item(i)
            text = (item.text() + " " + item.toolTip()).lower()
            item.setHidden(not all(w in text for w in words))

    def visible_signals(self) -> list[str]:
        return [self.signals.item(i).text() for i in range(self.signals.count()) if not self.signals.item(i).isHidden()]

    def _signal_changed(self, item: QListWidgetItem) -> None:
        old = str(item.data(Qt.ItemDataRole.UserRole))
        if item.text() != old:  # edited: a new name (after Qt has finished with the item)
            new = item.text().strip()
            QTimer.singleShot(0, lambda: self._finish_rename(old, new))
            return
        checked = item.checkState() == Qt.CheckState.Checked
        if checked and self.project.plot_of(old) is None:
            self.project.add_signal(old, min(self.active, len(self.project.plots) - 1))
        elif not checked:
            self.project.remove_signal(old)
            self.active = min(self.active, len(self.project.plots) - 1)
        self.refresh()

    def _finish_rename(self, old: str, new: str) -> None:
        if not new or new == old or not self.rename_signal(old, new):
            self._runs_changed()

    def check_all(self, on: bool) -> None:
        """Plot (or hide) every signal the search shows."""
        for name in self.visible_signals():
            if on and self.project.plot_of(name) is None:
                self.project.add_signal(name, min(self.active, len(self.project.plots) - 1))
            elif not on:
                self.project.remove_signal(name)
        self.active = min(self.active, len(self.project.plots) - 1)
        self._runs_changed()

    def select(self, runs: list[str], signals: list[str]) -> None:
        """Tick the given runs and plot the given signals in one plot (used by the Test Manager and tests)."""
        self.runs.blockSignals(True)
        for i in range(self.runs.count()):
            item = self.runs.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.text() in runs else Qt.CheckState.Unchecked)
        self.runs.blockSignals(False)
        self.project.plots = [Plot(list(signals))]
        self.active = 0
        self._runs_changed()

    def plot_signals(self, plots: list[list[str]]) -> None:
        """Show these signals in these plots (one list per plot)."""
        self.project.plots = [Plot(list(s)) for s in plots] or [Plot()]
        self.active = 0
        self._runs_changed()

    def _signal_menu(self, pos: Any) -> None:
        item = self.signals.itemAt(pos)
        if item is None:
            return
        name = item.text()
        menu = QMenu(self)
        move = menu.addMenu("Plot in")
        for k in range(len(self.project.plots)):
            act = move.addAction(f"Plot {k + 1}" + (" (active)" if k == self.active else ""))
            act.triggered.connect(lambda _c=False, k=k: self.move_signal(name, k))
        move.addSeparator()
        move.addAction("New plot").triggered.connect(lambda: self.move_signal(name, len(self.project.plots)))
        if self.project.plot_of(name) is not None:
            menu.addAction("Hide").triggered.connect(lambda: self._set_checked(name, False))
        where = self.project.plot_of(name)
        if where is not None and len(self.project.plots[where].signals) > 1:
            on_right = name in self.project.plots[where].right
            act = menu.addAction("On the right axis")
            act.setCheckable(True)
            act.setChecked(on_right)
            act.triggered.connect(lambda on: self.set_right_axis(name, on))
        menu.addAction("Style…").triggered.connect(lambda: self.style_dialog(name))
        menu.addAction("Rename…").triggered.connect(lambda: self.signals.editItem(item))
        d = self.project.derived_named(name)
        if d is not None:
            menu.addAction("Edit computed signal…").triggered.connect(lambda: self.derived_dialog(d))
            menu.addAction("Delete computed signal").triggered.connect(lambda: self.remove_derived(name))
        menu.addAction("Use as x axis of the active plot").triggered.connect(lambda: self.set_x_signal(name))
        menu.exec(self.signals.mapToGlobal(pos))

    def move_signal(self, name: str, plot: int) -> None:
        self.project.add_signal(name, plot)
        target = self.project.plots[plot]
        self.project.plots = [p for p in self.project.plots if p.signals or p is target]
        self.active = self.project.plots.index(target)
        self._runs_changed()

    def _set_checked(self, name: str, on: bool) -> None:
        items = self.signals.findItems(name, Qt.MatchFlag.MatchExactly)
        if items:
            items[0].setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def set_x_signal(self, name: str, index: int | None = None) -> None:
        """Draw plot *index* (the active one) against signal *name* ('' : against time)."""
        self.project.plots[self.active if index is None else index].x_signal = name
        self.changed()

    # ------------------------------------------------------------------ names

    def rename_signal(self, shown: str, new: str) -> bool:
        """Show a signal under a new name in every ticked run that has it (the files do not change)."""
        d = self.project.derived_named(shown)
        if d is not None:
            if new in self.file_signal_names() or self.project.derived_named(new) is not None:
                QMessageBox.warning(self, "Rename", f"There is already a signal named {new!r}.")
                return False
            d.name = new
            self.project._follow(shown, new)
            self.invalidate()
            self.names_changed()
            return True
        runs = [r for r in self.checked_runs() if shown in self.file_names(r)]
        for run in runs:
            if (new in self.shown_names(run) and new != shown) or self.project.derived_named(new) is not None:
                QMessageBox.warning(self, "Rename", f"{run.label} already has a signal named {new!r}.")
                return False
        for run in runs:
            self.project.rename(run.label, self.file_names(run)[shown], new)
        self.invalidate()
        self.names_changed()
        return True

    def standard_names(self) -> dict[str, dict[str, str]]:
        """Show the ticked runs' values under standard names (*Fordonshastighet*, *Speed (OBD)* → *Vehicle speed*;
        :mod:`nervus.signal_names`), where the run has no value of that name yet. Returns what was renamed."""
        from nervus.signal_names import standard_name

        changes: dict[str, dict[str, str]] = {}
        for run in self.checked_runs():
            taken = set(self.shown_names(run))
            for shown in sorted(self.file_names(run)):
                std = standard_name(shown, self.unit(run, shown, raw=True))
                if std is None or std == shown or std in taken:
                    continue
                changes.setdefault(run.label, {})[shown] = std
                taken.add(std)
        if changes:
            self.apply_renames(changes)
        n = sum(len(m) for m in changes.values())
        self.summary.setText(f"{n} values shown under their standard names." if n else
                             "No value needed another name (or the standard name was taken).")  # fmt: skip
        return changes

    def apply_renames(self, changes: dict[str, dict[str, str]]) -> None:
        """{run label: {shown name: new name}}."""
        for label, mapping in changes.items():
            run = self._run(label)
            if run is None:
                continue
            names = self.file_names(run)
            for shown, new in mapping.items():
                if shown in names:
                    self.project.rename(label, names[shown], new)
        self.invalidate()
        self.names_changed()

    def names_changed(self) -> None:
        self.invalidate()
        self._runs_changed()
        self.projectChanged.emit()

    _names_changed = names_changed  # the name used before

    def rename_dialog(self) -> RenameDialog:
        dlg = RenameDialog(self)
        dlg.show()
        return dlg

    def style_dialog(self, signal: str) -> StyleDialog:
        dlg = StyleDialog(self, signal)
        dlg.show()
        return dlg

    def derived_dialog(self, derived: Any = None) -> DerivedDialog:
        dlg = DerivedDialog(self, derived)
        dlg.show()
        return dlg

    def add_derived(self, name: str, expression: str, unit: str = "", plot: bool = True) -> bool:
        """Add a computed signal (and plot it in the active plot). False if it cannot be computed for any ticked
        run. Without a *unit*, it is worked out from the units of the signals it uses."""
        from nervus.inspector_project import Derived, expression_unit

        if not self.derived_runs(expression)[0]:
            return False
        if not unit:
            runs = self.checked_runs() or list(self.sim.runs)

            def unit_of(n: str) -> str:
                return next((str(self.unit(r, n)) for r in runs if n in self.shown_names(r)), "")

            unit = expression_unit(expression, unit_of)[0]
        self.project.derived.append(Derived(name, expression, unit))
        if plot and self.project.plot_of(name) is None:
            self.project.add_signal(name, min(self.active, len(self.project.plots) - 1))
        self.names_changed()
        return True

    def remove_derived(self, name: str) -> None:
        self.project.derived = [d for d in self.project.derived if d.name != name]
        self.project.remove_signal(name)
        self.names_changed()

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
        from PySide6.QtWidgets import QInputDialog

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

    # ------------------------------------------------------------------ lines, zones, notes

    def add_line(self, vertical: bool, value: float | None = None, label: str = "", plot: int | None = -1,
                 style: str = "dash", color: str = "", width: float = 1.5) -> RefLine:  # fmt: skip
        """A reference line at a value (horizontal) or a time (vertical). *plot*: its plot, ``None`` for every
        plot, -1 (the default) for every plot if vertical, the active plot if horizontal. Without a value it goes
        where the plot was last clicked, or in the middle."""
        if value is None:
            value = self._here(vertical)
        target = (None if vertical else self.active) if plot == -1 else plot
        line = self.project.add_line(RefLine(vertical, float(value), label, style, color, width), target)
        self.changed()
        return line

    def add_zone(self, vertical: bool, start: float, end: float, label: str = "", plot: int | None = None,
                 color: str = "", opacity: float = 0.15) -> Zone:  # fmt: skip
        """A highlighted zone: of time (*vertical*) or of values; in one plot, or every plot (``None``)."""
        zone = self.project.add_zone(Zone(vertical, float(start), float(end), label, color, opacity), plot)
        self.changed()
        return zone

    def add_note(self, x: float, y: float, text: str, plot: int | None = None) -> Note:
        note = Note(float(x), float(y), text)
        self.project.plots[self.active if plot is None else plot].notes.append(note)
        self.changed()
        return note

    def _here(self, vertical: bool, plot: int | None = None) -> float:
        k = self.active if plot is None else plot
        pos = self._click_pos.get(k)
        if pos is not None:
            value = pos.x() if vertical else pos.y()
        elif self.plot_items:
            (x0, x1), (y0, y1) = self.plot_items[min(k, len(self.plot_items) - 1)].vb.viewRange()
            value = (x0 + x1) / 2 if vertical else (y0 + y1) / 2
        else:
            value = 0.0
        return float(f"{value:.4g}")

    def line_dialog(self, vertical: bool, value: float | None = None, plot: int | None = None,
                    line: RefLine | None = None) -> LineDialog:  # fmt: skip
        k = self.active if plot is None else plot
        if line is not None:
            dlg = LineDialog(self, line, k, any(x is line for x in self.project.lines), new=False)
        else:
            v = self._here(vertical, k) if value is None else float(f"{value:.4g}")
            dlg = LineDialog(self, RefLine(vertical, v), k, every=vertical)
        dlg.show()
        return dlg

    def zone_dialog(self, vertical: bool = True, plot: int | None = None, zone: Zone | None = None) -> ZoneDialog:
        """A new zone: between the cursors if both are shown, else the middle third of the view."""
        k = self.active if plot is None else plot
        if zone is not None:
            dlg = ZoneDialog(self, zone, k, any(x is zone for x in self.project.zones), new=False)
        else:
            if vertical and self.cursor_t is not None and self.cursor_b is not None:
                a, b = sorted((self.cursor_t, self.cursor_b))
            elif self.plot_items:
                r = self.plot_items[min(k, len(self.plot_items) - 1)].vb.viewRange()[0 if vertical else 1]
                a, b = r[0] + (r[1] - r[0]) / 3, r[0] + 2 * (r[1] - r[0]) / 3
            else:
                a, b = 0.0, 1.0
            dlg = ZoneDialog(self, Zone(vertical, float(f"{a:.4g}"), float(f"{b:.4g}")), k, every=vertical)
        dlg.show()
        return dlg

    def add_note_dialog(self, plot: int, pos: QPointF | None) -> None:
        if pos is None:
            (x0, x1), (y0, y1) = self.plot_items[plot].vb.viewRange() if self.plot_items else ((0, 1), (0, 1))
            pos = QPointF((x0 + x1) / 2, (y0 + y1) / 2)
        text, ok = QInputDialog.getText(self, "Note", "Text of the note:")
        if ok and text.strip():
            self.add_note(pos.x(), pos.y(), text.strip(), plot)

    def plot_settings(self, index: int | None = None) -> PlotSettingsDialog:
        dlg = PlotSettingsDialog(self, self.active if index is None else index)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ cursors and statistics

    def set_cursor(self, on: bool) -> None:
        if on and self.cursor_t is None:
            self.cursor_t = self._view_point(0.5)
        elif not on:
            self.cursor_t = None
            if self.cursor_b is not None:
                self.set_cursor_b(False)
                return
        if self.tools["cursor"].isChecked() != on:
            self.tools["cursor"].setChecked(on)
        self.refresh()

    def set_cursor_b(self, on: bool) -> None:
        """A second cursor (B): the difference to A, and statistics between them."""
        if on:
            if self.cursor_t is None:
                self.cursor_t = self._view_point(0.35)
            if self.cursor_b is None:
                self.cursor_b = self._view_point(0.65)
        else:
            self.cursor_b = None
        for key, state in (("cursor", self.cursor_t is not None), ("cursor2", on)):
            b = self.tools[key]
            if b.isChecked() != state:
                b.blockSignals(True)
                b.setChecked(state)
                b.blockSignals(False)
        self.refresh()

    def _view_point(self, fraction: float) -> float:
        plots = self._time_plots()
        (x0, x1), _ = plots[0].vb.viewRange() if plots else ((0, 1), (0, 1))
        return x0 + (x1 - x0) * fraction

    def _move_cursor(self, line: pg.InfiniteLine) -> None:
        value = float(line.value())
        if getattr(line, "cursor", "A") == "A":
            self.cursor_t = value
        else:
            self.cursor_b = value
        for other in self._cursors:
            if other is not line and getattr(other, "cursor", "A") == getattr(line, "cursor", "A"):
                other.blockSignals(True)
                other.setValue(value)
                other.blockSignals(False)
        self._update_markers()
        if getattr(self, "_map", None) is not None:
            self._map.update_cursor()
        self._update_dashboard()
        self._update_table()
        self.summary.setText(self._cursor_text())
        self._stats_timer.start()

    def cursor_values(self, at: float | None = None) -> dict[str, float]:
        """The value of every plotted series at the cursor (or at time *at*)."""
        out: dict[str, float] = {}
        t0 = self.cursor_t if at is None else at
        if t0 is None:
            return out
        for _p, run, shown, _x, _y in self._series():
            t, y = self.run_t(run), self.values(run, shown)
            if y is not None and len(t):
                out[self._series_name(run, shown)] = value_at(t, y, t0)
        return out

    def overlay_values(self, at: float, most: int = 8) -> list[tuple[str, str, str]]:
        """The plotted signals' values at time *at*, to draw on the video: (name, value and unit, colour), the
        first *most* of them; ``–`` where a value was not logged."""
        out: list[tuple[str, str, str]] = []
        colors = getattr(self, "series_colors", {})
        fallback = current_theme().text_secondary
        for plot in self.project.plots:
            if not plot.over_time:
                continue
            for shown in plot.signals:
                for run in self.checked_runs():
                    y = self.values(run, shown)
                    if y is None or len(out) >= most:
                        continue
                    v = value_at(self.run_t(run), y, at)
                    unit = self.unit(run, shown)
                    text = "–" if not math.isfinite(v) else f"{v:.4g}" if abs(v) < 1e4 else f"{v:.0f}"
                    out.append((self._series_name(run, shown), text + (f" {unit}" if unit and text != "–" else ""),
                                colors.get(shown, fallback)))  # fmt: skip
        return out

    def _series_name(self, run: Run, shown: str) -> str:
        """A signal's name, with its run's when several runs are shown."""
        return f"{run.label}: {shown}" if len(self.checked_runs()) > 1 else shown

    def _cursor_text(self) -> str:
        if self.cursor_t is None:
            return ""
        vals = self.cursor_values()
        units = {self._series_name(r, s): self.unit(r, s) for _p, r, s, _x, _y in self._series()}
        parts = [f"{k} = {v:.4g}{(' ' + units[k]) if units.get(k) else ''}" for k, v in vals.items() if np.isfinite(v)]
        missing = [k for k, v in vals.items() if not np.isfinite(v)]
        if len(missing) == 1:
            parts.append(f"{missing[0]}: not logged here")
        elif missing:
            parts.append(f"{len(missing)} signals not logged here")
        start = self.start_of_day()
        when = f" ({clock(start + self.cursor_t, True)})" if start is not None else ""
        text = f"t = {self.time_text(self.cursor_t)}{when} — " + ", ".join(parts)
        if self.cursor_b is not None:
            text = f"A: t = {self.time_text(self.cursor_t)}, B: t = {self.time_text(self.cursor_b)}, Δt = " \
                   f"{self.time_text(self.cursor_b - self.cursor_t)} — " + ", ".join(parts)  # fmt: skip
        return text

    def time_text(self, t: float) -> str:
        """A time as the axis shows it: ``7:00.0`` in a long run, ``4.250 s`` in a short one."""
        axis = self.plot_items[0].getAxis("bottom") if self.plot_items else None
        if axis is not None and getattr(axis, "mode", "seconds") == "elapsed":
            return elapsed(t, 1)
        return f"{t:.3f} s"

    def copy_stats(self) -> str:
        """The statistics as tab-separated text on the clipboard (pastes into a spreadsheet)."""
        from PySide6.QtWidgets import QApplication

        header = ["Signal", "Unit", *(h.replace("−", "-") for h in STAT_TITLES)]
        lines = ["\t".join(header)]
        for row in self.statistics():
            lines.append(
                "\t".join([row["signal"], row["unit"]] + ["" if row[k] is None else f"{row[k]:.6g}" for k in STAT_KEYS])
            )
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:
        """Logs, results and measurements dropped on the window are loaded; a project is opened."""
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if not path:
                continue
            if path.lower().endswith(SUFFIX):
                try:
                    missing = self.open_project(path)
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "Open project", str(exc))
                    continue
                if missing:
                    QMessageBox.warning(self, "Open project", "These files could not be read:\n" + "\n".join(missing))
            else:
                self.load_file(path)
        event.acceptProposedAction()

    def show_stats(self, on: bool) -> None:
        self.stats.setVisible(on)
        if self.tools["stats"].isChecked() != on:
            self.tools["stats"].setChecked(on)
        self._update_stats()

    def statistics(self) -> list[dict[str, Any]]:
        """For every plotted series: unit, values at the cursors and min/max/mean/std between the cursors (both
        shown) or in the visible time."""
        if self.selection is not None:
            lo, hi = self.selection
        elif self.cursor_t is not None and self.cursor_b is not None:
            lo, hi = sorted((self.cursor_t, self.cursor_b))
        elif self._time_plots():
            lo, hi = self._time_plots()[0].vb.viewRange()[0]
        else:
            lo, hi = -np.inf, np.inf
        rows = []
        seen = set()
        for _p, run, shown, _x, _y in self._series():
            name = self._series_name(run, shown)
            if name in seen:
                continue
            seen.add(name)
            t, y = self.run_t(run), self.values(run, shown)
            if y is None:
                continue
            m = (t >= lo) & (t <= hi) & np.isfinite(y)
            part = y[m]
            row: dict[str, Any] = {"signal": name, "unit": self.unit(run, shown), "range": (lo, hi)}
            for key, at in (("A", self.cursor_t), ("B", self.cursor_b)):
                row[key] = float(np.interp(at, t, y)) if at is not None and len(t) else None
            row["delta"] = row["B"] - row["A"] if row["A"] is not None and row["B"] is not None else None
            if part.size:
                p5, median, p95 = (float(v) for v in np.percentile(part, [5, 50, 95]))
                row.update(min=float(part.min()), max=float(part.max()), mean=float(part.mean()),
                           std=float(part.std()), median=median, p5=p5, p95=p95)  # fmt: skip
            else:
                row.update(min=None, max=None, mean=None, std=None, median=None, p5=None, p95=None)
            rows.append(row)
        return rows

    def _update_stats(self) -> None:
        if not self.stats.isVisible():
            return
        rows = self.statistics()
        self.stats.setRowCount(len(rows))
        for r, row in enumerate(rows):
            cells = [row["signal"], row["unit"]] + ["" if row[k] is None else f"{row[k]:.5g}" for k in STAT_KEYS]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c >= 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.stats.setItem(r, c, item)
        if rows:
            lo, hi = rows[0]["range"]
            where = ("in the selection" if self.selection is not None else
                     "between the cursors" if self.cursor_b is not None else "in the visible time")  # fmt: skip
            self.stats.setToolTip(f"Min, max, mean and std {where}: {lo:.3f} s to {hi:.3f} s")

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
                    curve = pg.PlotDataItem(xs, y, **{k: v for k, v in kwargs.items() if k != "name"})
                    extras[group_names.index(group) - 1][0].addItem(curve)
                    legend.addItem(curve, label)
                elif shown in plot.right and not multi:  # against the second y axis
                    curve = pg.PlotDataItem(xs, y, **{k: v for k, v in kwargs.items() if k != "name"})
                    self._right_view(item).addItem(curve)
                    legend.addItem(curve, label + " (right)")
                    right_units.add(unit)
                else:
                    item.plot(xs, y, **kwargs)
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
        t = np.asarray(run.result.t, dtype=float)
        at = np.array([self.cursor_t])
        values: dict[str, float] = {}
        for name in dash.dashboard.signals():
            v = self.values(run, name)
            if v is not None and len(t):
                values[name] = float(on_times(at, t, v)[0])
        dash.set_values(values)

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
        return ("Tick signals to plot them in the active plot (click a plot to make it active). Right-click a "
                "signal or a plot for more. Right-drag (trackpad: ⌥ + drag) zooms into a rectangle, ⌘/Ctrl + scroll "
                "zooms the time, double-click an axis or F fits.")  # fmt: skip

    def _diff_toggled(self, on: bool) -> None:
        self.project.difference = on
        self.refresh()

    # ------------------------------------------------------------------ files

    def _selected_run(self) -> Run | None:
        runs = self.checked_runs()
        return runs[-1] if runs else None

    def _load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load result or log", "", LOAD_FILTER)
        if path:
            self.load_file(path)

    def open_log(self) -> None:
        """Ask for a vehicle log (a scanner app's CSV or a CAN log) and add it."""
        path, _ = QFileDialog.getOpenFileName(self, "Open vehicle log", "", LOG_FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path: str, dbc: str | None = None, label: str | None = None) -> bool:
        """Add a saved result (.nervres), a measurement file (MDF4, e.g. from INCA, CANape or a logger) or a
        vehicle log (CSV from an OBD-II scanner app, or a CAN log: for a CAN log Nervus asks for a DBC file, and
        without one decodes its OBD-II answers). Two files of the same name get labels ``drive.csv`` and
        ``drive.csv (2)``."""
        from nervus import logs

        busy = None
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        if size >= BIG_FILE:  # a busy bar while a large file is opened
            from PySide6.QtWidgets import QProgressDialog

            busy = QProgressDialog(f"Opening {Path(path).name} ({size / 1e6:.0f} MB)…", "", 0, 0, self)
            busy.setCancelButton(None)
            busy.setWindowTitle("Data Inspector")
            busy.setMinimumDuration(0)
            busy.show()
            QApplication.processEvents()
        try:
            lower = path.lower()
            if lower.endswith((".mf4", ".mdf", ".dat")):
                from nervus.mdf import read_mdf

                result = read_mdf(path)
            elif lower.endswith(".nervres"):
                result = SimResult.load(path)
            else:
                if dbc is None and logs.is_can_log(path):
                    dbc, _ = QFileDialog.getOpenFileName(
                        self, "DBC file to decode the CAN log (Cancel: OBD-II answers only)", "", "DBC (*.dbc)"
                    )
                elif dbc is None and lower.endswith(".csv"):
                    from nervus.lin import is_frame_log

                    if is_frame_log(path):  # a log of bus frames (time, id, data): LIN, with its LDF file
                        dbc, _ = QFileDialog.getOpenFileName(self, "LDF file to decode the LIN log", "", "LDF (*.ldf)")
                        if not dbc:
                            if busy is not None:
                                busy.close()
                            return False
                result = logs.read_log(path, dbc=dbc or None, gaps=True)  # not logged: not drawn
        except Exception as exc:  # unreadable or foreign files: show why
            if busy is not None:
                busy.close()
            QMessageBox.warning(self, "Load result", f"Could not read {path}:\n{exc}")
            return False
        if busy is not None:
            busy.close()
        run = self.sim.add_run(result, self._unique_label(label or Path(path).name))
        run.path, run.dbc = str(Path(path).resolve()), dbc or None
        return True

    def _save(self) -> None:
        run = self._selected_run()
        if run is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save result", run.label.replace(":", ""), "Nervus results (*.nervres)"
        )
        if path:
            run.result.save(path)

    def _export(self) -> None:
        run = self._selected_run()
        if run is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export result", run.label.replace(":", ""), "CSV (*.csv);;MATLAB (*.mat);;MDF4 (*.mf4)"
        )
        if path.endswith(".mat"):
            run.result.to_mat(path)
        elif path.endswith(".mf4"):
            from nervus.mdf import write_mdf

            write_mdf(run.result, path)
        elif path:
            run.result.to_csv(path if path.endswith(".csv") else path + ".csv")

    def export_view(self, path: str, selection: bool = False) -> str:
        """The plotted signals in the visible time range (or the selection) as CSV (every run on the time base of
        the first)."""
        import csv

        runs = self.checked_runs()
        plotted = list(dict.fromkeys(self.project.shown_signals()))
        if not runs:
            raise ValueError("no run is ticked")
        base = self.run_t(runs[0])
        plots = self._time_plots()
        lo, hi = plots[0].vb.viewRange()[0] if plots else (-np.inf, np.inf)
        if selection:
            if self.selection is None:
                raise ValueError("nothing is selected: drag across a plot with Select on")
            lo, hi = self.selection
        m = (base >= lo) & (base <= hi)
        columns: list[tuple[str, np.ndarray]] = [("time [s]", base[m])]
        for run in runs:
            for shown in plotted:
                y = self.values(run, shown)
                if y is None:
                    continue
                unit = self.unit(run, shown)
                name = self._series_name(run, shown) + (f" [{unit}]" if unit else "")
                columns.append((name, np.interp(base[m], self.run_t(run), y)))
        if not path.lower().endswith(".csv"):
            path += ".csv"
        from nervus.gui.views.preferences import csv_format

        sep, mark = csv_format(self.qsettings)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, delimiter=sep)
            w.writerow([c[0] for c in columns])
            for k in range(int(m.sum())):
                w.writerow([f"{c[1][k]:.6g}".replace(".", mark) for c in columns])
        return path

    def _export_view(self, selection: bool = False) -> None:
        title = "Export the selected data" if selection else "Export the visible data"
        path, _ = QFileDialog.getSaveFileName(self, title, "selection.csv" if selection else "view.csv", "CSV (*.csv)")
        if path:
            try:
                self.export_view(path, selection)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Export view", str(exc))

    def save_image(self, path: str, plot: int | None = None) -> str:
        """The plots (or only plot *plot*) as a picture: PNG, SVG or PDF (for documents: they stay sharp)."""
        from PySide6.QtCore import QRect, QRectF
        from PySide6.QtGui import QPainter

        if plot is not None and 0 <= plot < len(self.plot_items):
            box = self.area.mapFromScene(self.plot_items[plot].sceneBoundingRect()).boundingRect()
            source = box.intersected(self.area.viewport().rect())
        else:
            source = self.area.viewport().rect()
        size = source.size()
        lower = path.lower()
        if lower.endswith(".svg"):
            from PySide6.QtSvg import QSvgGenerator

            svg = QSvgGenerator()
            svg.setFileName(path)
            svg.setSize(size)
            svg.setViewBox(QRect(0, 0, size.width(), size.height()))
            svg.setTitle("Nervus Data Inspector")
            painter = QPainter(svg)
            self.area.render(painter, QRectF(0, 0, size.width(), size.height()), source)
            painter.end()
        elif lower.endswith(".pdf"):
            from PySide6.QtCore import QMarginsF, QSizeF
            from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter

            pdf = QPdfWriter(path)
            pdf.setResolution(96)
            pdf.setPageSize(QPageSize(QSizeF(size.width(), size.height()), QPageSize.Unit.Point))
            pdf.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
            painter = QPainter(pdf)
            target = QRectF(0, 0, pdf.width(), pdf.height())
            self.area.render(painter, target, source)
            painter.end()
        else:
            if not lower.endswith((".png", ".jpg", ".jpeg")):
                path += ".png"
            self.area.viewport().grab(source).save(path)
        return path

    def _save_image(self, plot: int | None = None) -> None:
        name = "plot.png" if plot is not None else "plots.png"
        path, _ = QFileDialog.getSaveFileName(self, "Save as a picture", name, "PNG (*.png);;SVG (*.svg);;PDF (*.pdf)")
        if path:
            self.save_image(path, plot)

    def save_report(self, path: str, title: str = "Drive report") -> str:
        """A PDF report of the plots and statistics, with the trip and its map when the Map window shows one."""
        from nervus.gui.views.inspector_report import write_report

        m = getattr(self, "_map", None)
        return write_report(self, path, title, m if m is not None and self.side_open("map") else None)

    def _save_report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save a report", "report.pdf", "PDF (*.pdf)")
        if path:
            self.summary.setText(f"Saved {self.save_report(path)}" + (
                "" if self.side_open("map")
                else " (open the Map first to have the trip and the map in it)"))  # fmt: skip

    # ------------------------------------------------------------------ projects

    def save_project(self, path: str) -> Path:
        """Save the logs (by their paths), names, plots, lines, zones and labels. Runs that are not files
        (simulations) are saved as .nervres files in a folder next to the project."""
        target = Path(path)
        if target.suffix != SUFFIX:
            target = target.with_suffix(SUFFIX)
        sources = []
        for run in self.sim.runs:
            if run.path is None:
                folder = target.with_name(target.stem + "_runs")
                folder.mkdir(exist_ok=True)
                safe = "".join(c if c.isalnum() or c in "-_ ." else "_" for c in run.label)
                run.path = str(run.result.save(folder / f"{safe}.nervres"))
            sources.append(Source(run.label, run.path, run.dbc))
        self.project.sources = sources
        self.project.shown_runs = self.checked_run_labels()
        saved = self.project.save(target)
        self.project_path = str(saved)
        self.setWindowTitle(f"Data Inspector — {saved.name}")
        return saved

    def open_project(self, path: str) -> list[str]:
        """Load a project's files and show them as it says. Returns the files that could not be read. A run that
        is already open is used if it was loaded from the same file; a different run with the project's label is
        renamed out of the way."""
        project = InspectorProject.load(path)
        missing = []
        for s in project.sources:
            same = next((r for r in self.sim.runs if r.path and s.path and _same_file(r.path, s.path)), None)
            if same is not None:
                same.label = s.label if self._run(s.label) in (None, same) else same.label
                if same.label == s.label:
                    continue
            other = self._run(s.label)
            if other is not None:
                other.label = self._unique_label(s.label)
            if not Path(s.path).exists() or not self.load_file(s.path, s.dbc, s.label):
                missing.append(s.path)
        self.project = project
        self.invalidate()
        self.active = 0
        self.project_path = str(path)
        self.setWindowTitle(f"Data Inspector — {Path(path).name}")
        self.rebuild_runs()
        self.runs.blockSignals(True)
        for i in range(self.runs.count()):
            item = self.runs.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.text() in project.shown_runs else Qt.CheckState.Unchecked)
        self.runs.blockSignals(False)
        self._runs_changed()
        return missing

    def _save_project(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Data Inspector project", self.project_path or
                                              f"analysis{SUFFIX}", PROJECT_FILTER)  # fmt: skip
        if path:
            self.save_project(path)

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open Data Inspector project", "", PROJECT_FILTER)
        if not path:
            return
        try:
            missing = self.open_project(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return
        if missing:
            QMessageBox.warning(self, "Open project", "These files could not be read:\n" + "\n".join(missing))


def _literal(text: str) -> str:
    """A text shown as it is by pyqtgraph's labels (which are format strings: ``{Speed} > 50`` would fail)."""
    return text.replace("{", "{{").replace("}", "}}")


def _same_file(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return a == b
