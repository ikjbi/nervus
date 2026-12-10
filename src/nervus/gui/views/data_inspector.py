"""Data Inspector: plot and compare signals from simulation runs, measurements and vehicle logs (like Simulink's
SDI), in one plot or several, with reference lines, highlighted zones, notes, two cursors with statistics,
computed signals, x-y plots and new names for signals. How it is shown is saved as a project
(:mod:`nervus.inspector_project`); the logs themselves are never changed.

The mouse wheel (or two fingers on a trackpad) scrolls the page; ⌘/Ctrl + wheel, a pinch, or *Wheel zoom*
zooms the time axis (Shift: the value axis). A sideways swipe moves along the time. A rectangle dragged with the
right button (or ⌥/Alt + drag, for a trackpad) zooms into it; a double-click on an axis shows all of it again.

The window is one class, :class:`DataInspector`, made of parts, each in a module of its own:

====================== ==============================================================================
``data_inspector``     the window: its layout, the toolbar, the wheel and the selection
``inspector_widgets``  the plot views and axes, the plot area, time formats, constants
``inspector_data``     runs, their signals and values, and the signals' names
``inspector_layout``   the plots: adding and arranging them, fitting, zooming, scrolling
``inspector_marks``    lines, zones and notes; the cursors and the statistics
``inspector_drawing``  drawing the plots, undo and redo, the y axes and the timeline
``inspector_side``     beside the plots: the map, dashboard, table, video, bookmarks
``inspector_files``    loading and saving files, and projects
====================== ==============================================================================

The dialogs and side panels have their modules too (``inspector_dialogs``, ``inspector_map``, ``inspector_video``,
``inspector_orders``, ...)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.models.simulation_model import SimulationModel
from nervus.gui.theme import ThemeManager, current_theme
from nervus.gui.views.inspector_dialogs import (
    PlotSettingsDialog,
    RenameDialog,
)
from nervus.gui.views.inspector_runs import RunsDelegate, RunsHeader
from nervus.gui.views.inspector_timeline import Timeline
from nervus.inspector_project import (
    SUFFIX,
    InspectorProject,
    Zone,
)
from nervus.units import METRIC

__all__ = ["DataInspector", "PlotSettingsDialog", "RenameDialog", "clock", "elapsed", "on_times", "value_at"]

from nervus.gui.views.inspector_data import _RunsMixin
from nervus.gui.views.inspector_drawing import _DrawingMixin
from nervus.gui.views.inspector_files import _FilesMixin
from nervus.gui.views.inspector_hover import _HoverMixin
from nervus.gui.views.inspector_layout import _PlotsMixin
from nervus.gui.views.inspector_marks import _MarksMixin
from nervus.gui.views.inspector_side import _SideMixin
from nervus.gui.views.inspector_widgets import (
    PLOT_HEIGHT,
    STAT_KEYS,
    STAT_TITLES,
    _Axis,
    _FlowLayout,
    _PlotArea,
    _SignalList,
    _TimeAxis,
    clock,
    elapsed,
    on_times,
    value_at,
)


class DataInspector(_RunsMixin, _PlotsMixin, _MarksMixin, _HoverMixin, _DrawingMixin, _SideMixin, _FilesMixin, QWidget):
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
        self.runs.setItemDelegate(RunsDelegate(self.runs, lambda: current_theme().text_secondary))  # date, size...
        self.runs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # names elide instead
        self.runs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.runs.customContextMenuRequested.connect(self._run_menu)
        self.signals = _SignalList()  # drag signals onto a plot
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
        self.runs_header = RunsHeader(self.runs, lambda: current_theme().text_secondary)
        lv.addWidget(self.runs_header)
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
        self.area.scene().sigMouseMoved.connect(self._hover_moved)  # the values under the mouse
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

    def fill_context_menu(self, menu: QMenu) -> None:
        """The ribbon as a menu (the main window's menu while the Data Inspector is active): a submenu per group."""
        for title, widgets in self._ribbon_groups:
            sub = menu.addMenu(title)
            for w in widgets:
                if not isinstance(w, QToolButton):
                    continue
                if w.defaultAction() is not None:
                    sub.addAction(w.defaultAction())
                if w.menu() is not None:
                    w.menu().setTitle(w.text().replace(" ▾", "") if w.defaultAction() is None else
                                      f"{w.defaultAction().text()} options")  # fmt: skip
                    sub.addMenu(w.menu())

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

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
        self._ribbon_groups = groups  # the main window's "Data Inspector" menu shows the same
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
