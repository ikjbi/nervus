"""The Data Inspector's widgets and helpers: its plot views and axes, the plot area, the time formats, and
the base of its parts (:mod:`data_inspector` and the ``inspector_*`` mixins)."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QDragEnterEvent, QDragMoveEvent, QDropEvent, QNativeGestureEvent, QWheelEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLayout,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.models.simulation_model import Run
from nervus.inspector_project import (
    SUFFIX,
    InspectorProject,
)

if TYPE_CHECKING:
    from nervus.gui.views.data_inspector import DataInspector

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


SIGNALS_MIME = "application/x-nervus-signals"
"""Signals dragged from the signal list: their names, one per line."""


class _SignalList(QListWidget):
    """The signal list. Signals can be dragged onto a plot (several with ⇧ or ⌘/Ctrl held)."""

    def __init__(self) -> None:
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

    def mimeTypes(self) -> list[str]:
        return [SIGNALS_MIME, "text/plain"]

    def mimeData(self, items: Any) -> QMimeData:
        names = [str(i.data(Qt.ItemDataRole.UserRole)) for i in items if isinstance(i, QListWidgetItem)]
        data = QMimeData()
        data.setData(SIGNALS_MIME, "\n".join(names).encode("utf-8"))
        data.setText(", ".join(names))
        return data


def dropped_signals(mime: QMimeData) -> list[str]:
    if not mime.hasFormat(SIGNALS_MIME):
        return []
    return [n for n in bytes(mime.data(SIGNALS_MIME).data()).decode("utf-8").split("\n") if n]


class _PlotArea(pg.GraphicsLayoutWidget):  # type: ignore[misc]
    """The plots. The wheel scrolls the page; it zooms with ⌘/Ctrl held or *wheel_zooms* on. A sideways swipe
    pans along the time; a pinch zooms."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__()
        self.inspector = inspector
        self.wheel_zooms = False
        self.grabGesture(Qt.GestureType.PinchGesture)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, ev: QDragEnterEvent) -> None:
        if dropped_signals(ev.mimeData()):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dragMoveEvent(self, ev: QDragMoveEvent) -> None:
        if dropped_signals(ev.mimeData()):
            ev.acceptProposedAction()
            self.inspector.drag_over(self.mapToScene(ev.position().toPoint()))
        else:
            ev.ignore()

    def dropEvent(self, ev: QDropEvent) -> None:
        names = dropped_signals(ev.mimeData())
        if not names:
            ev.ignore()
            return
        ev.acceptProposedAction()
        pos = ev.position().toPoint()
        self.inspector.signals_dropped(names, self.mapToScene(pos), self.mapToGlobal(pos))

    def leaveEvent(self, ev: QEvent) -> None:
        self.inspector.hide_hover()
        super().leaveEvent(ev)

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


def _literal(text: str) -> str:
    """A text shown as it is by pyqtgraph's labels (which are format strings: ``{Speed} > 50`` would fail)."""
    return text.replace("{", "{{").replace("}", "}}")


def _same_file(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return a == b


_PartBase: Any = QWidget if TYPE_CHECKING else object


class InspectorPart(_PartBase):  # type: ignore[misc]
    """A part of the Data Inspector (a mixin of :class:`DataInspector`, which is a QWidget): its methods use the
    inspector's attributes and each other's. For the type checker the attributes that several parts set are
    declared here; the rest it takes as they come."""

    if TYPE_CHECKING:
        project: InspectorProject
        active: int
        cursor_t: float | None
        cursor_b: float | None
        project_path: str | None
        selection: tuple[float, float] | None
        _state: str
        _restoring: bool
        _renames_version: int
        _derived_cache: dict[tuple[int, str], np.ndarray | None]
        _selection_items: list[Any]
        _markers: list[Any]
        _drawn: dict[Any, Any]

        def __getattr__(self, name: str) -> Any: ...
