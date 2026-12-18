"""The main window: assembles views, connects them to the controllers, and owns the menus and toolbar."""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QPoint, QPointF, QSettings, QSize, Qt
from PySide6.QtGui import QAction, QCloseEvent, QColor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from nervus.core import Block, Connection, Diagram, Link, NervusError
from nervus.core.expressions import format_value, parse_value
from nervus.gui.controllers import (
    CLIPBOARD_MIME,
    CodegenController,
    EditorController,
    FileController,
    SimulationController,
)
from nervus.gui.controllers.test_controller import TestController
from nervus.gui.models import DiagramModel, SimulationModel, SimulationState
from nervus.gui.theme import ThemeManager, ThemeMode, current_theme
from nervus.gui.views.about_dialog import AboutDialog
from nervus.gui.views.advisor_dialog import AdvisorDialog
from nervus.gui.views.can_trace_dialog import CanTraceDialog
from nervus.gui.views.canvas import DiagramScene, DiagramView
from nervus.gui.views.chart_editor import ChartEditor
from nervus.gui.views.codegen_dialog import CodegenDialog
from nervus.gui.views.console_panel import ConsolePanel
from nervus.gui.views.data_inspector import DataInspector
from nervus.gui.views.diagnostics import DiagnosticsPanel
from nervus.gui.views.dictionary_panel import DictionaryPanel
from nervus.gui.views.help_browser import HelpBrowser
from nervus.gui.views.icons import icon
from nervus.gui.views.library import LibraryBrowser
from nervus.gui.views.obd_dialog import ObdRecordDialog
from nervus.gui.views.properties import PropertyPanel
from nervus.gui.views.requirements_panel import LinkRequirementsDialog, RequirementsPanel
from nervus.gui.views.scope_window import AllScopesWindow, ScopeWindow
from nervus.gui.views.settings_dialog import SettingsDialog
from nervus.gui.views.signal_editor import SignalEditor
from nervus.gui.views.sweep_dialog import SweepDialog
from nervus.gui.views.test_manager import TestManagerPanel
from nervus.gui.views.tool_context import EDITOR_ONLY, ToolContext, fill_tool_menu
from nervus.gui.views.tour import EditorTour, editor_stops
from nervus.gui.views.tune_panel import TunePanel, first_params
from nervus.gui.views.usages_dialog import UsagesDialog
from nervus.gui.views.welcome import WelcomeDialog
from nervus.gui.views.workspace_panel import WorkspacePanel
from nervus.io import FILE_EXTENSION

if TYPE_CHECKING:
    from nervus.gui.views.analysis_dialog import AnalysisDialog

FILE_FILTER = f"Nervus models (*{FILE_EXTENSION});;Component libraries (*.nervlib);;All files (*)"
OPEN_FILTER = f"Nervus models and libraries (*{FILE_EXTENSION} *.nervlib);;All files (*)"
LIBRARY_FILTER = "Component libraries (*.nervlib)"


_MENU_ICONS = {
    "act_save_as": "save_as", "act_import_simulink": "import_simulink", "act_import_spice": "import_spice",
    "act_export_spice": "export_spice", "act_add_library": "add_library", "act_refresh_links": "refresh_links",
    "act_quit": "quit", "act_cut": "cut", "act_copy": "copy", "act_paste": "paste", "act_delete": "delete",
    "act_select_all": "select_all", "act_create_subsystem": "create_subsystem", "act_flip": "flip",
    "act_rotate": "rotate", "act_reset_size": "reset_size", "act_save_to_library": "save_to_library",
    "act_layout": "layout", "act_zoom_in": "zoom_in", "act_zoom_out": "zoom_out", "act_up": "up", "act_trace": "trace", "act_clear_trace": "clear_trace",
    "act_types": "types", "act_widths": "widths", "act_rates": "rates", "act_dock_tools": "dock_tools",
    "act_preferences": "preferences", "act_run_tests": "run_tests", "act_inspector": "inspector",
    "act_settings": "sim_settings", "act_analysis": "analysis", "act_sweep": "sweep", "act_advisor": "advisor",
    "act_calibration": "calibration", "act_obd": "obd", "act_uds": "uds", "act_open_log": "open_log",
    "act_drives": "drives", "act_can_monitor": "can_monitor", "act_can_trace": "can_trace", "act_codegen": "codegen",
    "act_export_fmu": "export_fmu", "act_board": "board", "act_welcome": "welcome", "act_tour": "tour",
    "act_help": "help", "act_search_help": "search_help", "act_block_help": "block_help", "act_palette": "palette",
    "act_updates": "updates", "act_interface": "interface", "act_profile": "profile", "act_whats_new": "whats_new", "act_crash_log": "crash_log", "act_about": "about",
}  # fmt: skip
"""Menu commands → their icon (:data:`nervus.gui.views.icons.ICONS`), in the colour of their category."""


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self.qsettings = settings or QSettings("Nervus", "Nervus")

        # Models
        self.diagram_model = DiagramModel(parent=self)
        self.sim_model = SimulationModel(self)
        # Controllers
        self.editor = EditorController(self.diagram_model, self)
        self.files = FileController(self.diagram_model, self.editor, self.qsettings, self)
        self.files.trust = self._ask_trust
        from nervus.gui.controllers.autosave import Autosave

        self.autosave = Autosave(self.files, self.qsettings, self)
        self.simulation = SimulationController(self.diagram_model, self.sim_model, self.editor, self)
        self.codegen = CodegenController(self.diagram_model, self)
        self.tests = TestController(self.diagram_model, self.sim_model, self.editor, self)
        # Views
        self.scene = DiagramScene(self.diagram_model, self.editor, self)
        self.view = DiagramView(self.scene)
        self.library = LibraryBrowser()
        self.properties = PropertyPanel(self.diagram_model, self.editor)
        self.diagnostics = DiagnosticsPanel(self.diagram_model, self.sim_model)
        self.workspace_panel = WorkspacePanel(self.diagram_model, self.editor)
        self.test_panel = TestManagerPanel(self.diagram_model, self.editor, self.tests)
        self.console = ConsolePanel(self.diagram_model, self.editor, self.sim_model, self)
        self.dictionary_panel = DictionaryPanel(self.diagram_model, self.editor)
        self.requirements_panel = RequirementsPanel(self.diagram_model, self.editor, self.tests)
        self._inspector: DataInspector | None = None
        self.scopes: dict[int, ScopeWindow] = {}
        self.all_scopes: AllScopesWindow | None = None
        from PySide6.QtCore import QTimer

        self._types_timer = QTimer(self)
        self._types_timer.setSingleShot(True)
        self._types_timer.setInterval(300)
        self._types_timer.timeout.connect(self.refresh_types)
        self._help: HelpBrowser | None = None
        self._trace: Any = None
        """The traced signal (:class:`nervus.trace.Trace`), or None."""
        self._trace_start: Connection | None = None
        self._welcome: WelcomeDialog | None = None
        self._tour: EditorTour | None = None
        from nervus.gui.views.tool_docks import ToolDocking

        self.tool_docking = ToolDocking(self, self.qsettings)

        self.breadcrumb = QWidget()
        self.breadcrumb_layout = QHBoxLayout(self.breadcrumb)
        self.breadcrumb_layout.setContentsMargins(8, 4, 8, 4)
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        central_layout.addWidget(self.breadcrumb)
        central_layout.addWidget(self.view, 1)
        self.setCentralWidget(central)
        self._docks()
        self._actions()
        self._menus()
        self._toolbar()
        self._editor_enabled: dict[str, bool] = {}
        """While a tool is active: whether each editor-only command was enabled (to give it back after)."""
        self.tool_context = ToolContext(self)
        self.tool_context.changed.connect(self._context_changed)
        self.tool_context.acted.connect(self._refresh_undo)
        self._refresh_undo()
        self._statusbar()
        self._wire()
        self._update_title()
        self._rebuild_breadcrumb()
        self.resize(1280, 800)
        self._restore_layout()
        self._load_libraries()

    # ------------------------------------------------------------------ construction

    def _dock(self, title: str, widget: QWidget, area: Qt.DockWidgetArea, name: str) -> QDockWidget:
        dock = QDockWidget(title, self)
        dock.setObjectName(name)
        dock.setWidget(widget)
        dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.addDockWidget(area, dock)
        return dock

    def _docks(self) -> None:
        self.library_dock = self._dock("Library", self.library, Qt.DockWidgetArea.LeftDockWidgetArea, "library")
        self.properties_dock = self._dock(
            "Properties", self.properties, Qt.DockWidgetArea.RightDockWidgetArea, "properties"
        )
        self.diagnostics_dock = self._dock(
            "Diagnostics", self.diagnostics, Qt.DockWidgetArea.BottomDockWidgetArea, "diagnostics"
        )
        self.workspace_dock = self._dock(
            "Model Workspace", self.workspace_panel, Qt.DockWidgetArea.BottomDockWidgetArea, "workspace"
        )
        self.tests_dock = self._dock("Test Manager", self.test_panel, Qt.DockWidgetArea.BottomDockWidgetArea, "tests")
        self.console_dock = self._dock("Console", self.console, Qt.DockWidgetArea.BottomDockWidgetArea, "console")
        self.dictionary_dock = self._dock(
            "Data Dictionary", self.dictionary_panel, Qt.DockWidgetArea.BottomDockWidgetArea, "dictionary"
        )
        self.tabifyDockWidget(self.diagnostics_dock, self.workspace_dock)
        self.tabifyDockWidget(self.workspace_dock, self.tests_dock)
        self.requirements_dock = self._dock(
            "Requirements", self.requirements_panel, Qt.DockWidgetArea.BottomDockWidgetArea, "requirements"
        )
        self.tabifyDockWidget(self.workspace_dock, self.dictionary_dock)
        self.tabifyDockWidget(self.tests_dock, self.requirements_dock)
        self.tabifyDockWidget(self.tests_dock, self.console_dock)
        self.tune_panel = TunePanel(
            self.diagram_model,
            self.editor,
            self.sim_model,
            self.run_simulation,
            self.simulation.stop,
            lambda: self.scene.selected_blocks(),
        )
        self.tune_dock = self._dock("Tune", self.tune_panel, Qt.DockWidgetArea.RightDockWidgetArea, "tune")
        self.tune_dock.hide()
        self.diagnostics_dock.raise_()
        self.resizeDocks([self.library_dock, self.properties_dock], [230, 300], Qt.Orientation.Horizontal)
        self.resizeDocks([self.diagnostics_dock], [130], Qt.Orientation.Vertical)

    def _action(
        self,
        text: str,
        slot: Callable[[], object],
        shortcut: QKeySequence | QKeySequence.StandardKey | Qt.Key | str | None = None,
        tip: str = "",
        icon_name: str | None = None,
    ) -> QAction:
        a = QAction(text, self)
        if shortcut is not None:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setStatusTip(tip)
            a.setToolTip(
                f"{tip} ({a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})" if shortcut else tip
            )
        if icon_name:
            a.setIcon(icon(icon_name))
            a.setProperty("icon_name", icon_name)
        # Drop the 'checked' argument of triggered(): several slots take an optional path, which it would fill.
        a.triggered.connect(lambda _checked=False, s=slot: s())
        return a

    def _actions(self) -> None:
        K = QKeySequence.StandardKey
        self.act_new = self._action("&New", self.new_file, K.New, "New model", "new")
        self.act_open = self._action("&Open…", self.open_file, K.Open, "Open a model", "open")
        self.act_save = self._action("&Save", self.save_file, K.Save, "Save the model", "save")
        self.act_save_as = self._action("Save &As…", self.save_file_as, K.SaveAs, "Save under a new name")
        self.act_import_simulink = self._action(
            "Import Simulink Model…",
            self.import_simulink,
            None,
            "Open a Simulink .slx or .mdl model (the common blocks are translated; a report lists the rest)",
        )
        self.act_import_spice = self._action(
            "Import SPICE Netlist…", self.import_spice, None, "Open a .cir/.net netlist (e.g. from LTspice)"
        )
        self.act_export_spice = self._action(
            "Export SPICE Netlist…", self.export_spice, None, "Write the circuit of this model as a netlist"
        )
        self.act_quit = self._action("&Quit", self.close, K.Quit)
        # Undo and Redo act on the model, or on the active tool where it has its own (see tool_context)
        self.act_undo = self._action("&Undo", self.undo, K.Undo, icon_name="undo")
        self.act_redo = self._action("&Redo", self.redo, None, icon_name="redo")
        self.act_redo.setShortcuts([QKeySequence(K.Redo), QKeySequence("Ctrl+Y")])
        stack = self.editor.undo_stack
        for signal in (stack.canUndoChanged, stack.canRedoChanged, stack.undoTextChanged, stack.redoTextChanged):
            signal.connect(lambda *_a: self._refresh_undo())
        self.act_cut = self._action("Cu&t", self.cut, K.Cut)
        self.act_copy = self._action("&Copy", self.copy, K.Copy)
        self.act_paste = self._action("&Paste", self.paste, K.Paste)
        self.act_delete = self._action("&Delete", self.delete_selection, None, "Delete selection")
        self.act_delete.setShortcuts([QKeySequence(Qt.Key.Key_Delete), QKeySequence(Qt.Key.Key_Backspace)])
        self.act_select_all = self._action("Select &All", self.select_all, K.SelectAll)
        self.act_create_subsystem = self._action(
            "Create &Subsystem from Selection", self.create_subsystem, "Ctrl+G", "Group the selected blocks"
        )
        self.act_add_library = self._action(
            "Add Component &Library…",
            self.add_library,
            None,
            "Show the components of a .nervlib file in the Library panel",
        )
        self.act_refresh_links = self._action(
            "&Update Library Links",
            self.refresh_links,
            None,
            "Update linked subsystems from their libraries, and Model References from their model files",
        )
        self.act_save_to_library = self._action(
            "Save Subsystem to Li&brary…",
            self.save_to_library,
            None,
            "Add the selected subsystem to a component library",
        )
        self.act_flip = self._action(
            "&Flip Block", self.flip_selection, "Ctrl+Shift+F", "Swap the inputs and outputs sides (for feedback paths)"
        )
        self.act_rotate = self._action(
            "&Rotate Block", self.rotate_selection, "Ctrl+Shift+R", "Turn blocks a quarter turn (vertical signal flow)"
        )
        self.act_reset_size = self._action(
            "Reset Block &Size", self.reset_size_selection, None, "Back to the natural size after resizing"
        )
        self.act_types = self._action("Show &Data Types", self.refresh_types, None, "Label wires with their data type")
        self.act_types.setCheckable(True)
        self.act_widths = self._action(
            "Show Signal &Widths", self.refresh_types, None, "Label vector wires with their width and draw them thicker"
        )
        self.act_widths.setCheckable(True)
        self.act_rates = self._action(
            "Sample &Time Colours", self.refresh_types, None, "Colour blocks and wires by their sample time"
        )
        self.act_rates.setCheckable(True)
        self.act_up = self._action("&Up to Parent", self.diagram_model.up, "Ctrl+Up", "Leave this subsystem")
        self.act_trace = self._action("T&race Signal", self.trace_selected, "Ctrl+Shift+T",
                                      "Highlight where the selected line's signal comes from and goes, through "
                                      "subsystems, Goto/From, buses and data stores")  # fmt: skip
        self.act_clear_trace = self._action("C&lear Signal Trace", self.clear_trace, None, "Remove the highlight")
        self.act_clear_trace.setEnabled(False)
        self.act_layout = self._action(
            "Auto &Layout", self.auto_layout, "Ctrl+Shift+L", "Arrange the blocks of this diagram left to right"
        )
        self.act_zoom_in = self._action("Zoom &In", self.view.zoom_in, K.ZoomIn)
        self.act_zoom_out = self._action("Zoom &Out", self.view.zoom_out, K.ZoomOut)
        self.act_fit = self._action("&Fit to Window", self.view.fit, "Ctrl+0", "Show the whole diagram", "fit")
        self.act_run = self._action("&Run", self.run_simulation, "Ctrl+R", "Run the simulation", "run")
        self.act_run.setShortcuts([QKeySequence("Ctrl+R"), QKeySequence(Qt.Key.Key_F5)])
        self.act_stop = self._action("&Stop", self.simulation.stop, "Ctrl+.", "Stop the simulation", "stop")
        self.act_stop.setEnabled(False)
        self.act_profile = self._action("&Profile Run", self.profile_run, None,
                                        "Run the model and show the time each block and subsystem takes", "profile")  # fmt: skip
        self.act_inspector = self._action(
            "&Data Inspector", self.show_inspector, "Ctrl+I", "Compare signals from several runs"
        )
        self.act_run_tests = self._action("Run All &Tests", self.test_panel.run_all, "Ctrl+T", "Run every test case")
        self.act_settings = self._action(
            "Simulation &Settings…", self.edit_settings, "Ctrl+E", "Solver and time span", "settings"
        )
        self.act_preferences = self._action(
            "&Preferences…", self.show_preferences, "Ctrl+,", "The theme, the units, the time axis and CSV numbers"
        )
        self.act_preferences.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.act_palette = self._action("Find a &Command…", self.show_palette, "Ctrl+K",
                                        "Type a few letters of any menu command and press Enter")  # fmt: skip
        self.act_updates = self._action("Check for &Updates…", self.check_updates, None,
                                        "Ask PyPI whether a newer Nervus is out (only when you choose this)")  # fmt: skip
        self.act_crash_log = self._action("Show the &Crash Log", self.show_crash_log, None,
                                          "Errors are written there: attach it to a bug report")  # fmt: skip
        self.act_interface = self._action("&Interface…", self.show_interface, None,
                                          "The inputs, outputs, rates and parameters of the selected subsystem or "
                                          "Model Reference (or of the model)", "interface")  # fmt: skip
        self.act_codegen = self._action(
            "Generate &C Code…",
            self.generate_code,
            "Ctrl+B",
            "Generate C code for the selected subsystem, or for the whole model",
        )
        self.act_export_fmu = self._action(
            "Export &FMU…",
            self.export_fmu,
            None,
            "Export the selected subsystem, or the whole model, as an FMI 2.0 co-simulation FMU",
        )
        self.act_uds = self._action(
            "&Diagnostics (UDS)…",
            self.show_uds,
            None,
            "Trouble codes, data and flashing of an ECU over UDS on CAN, or of a model's simulated ECU",
        )
        self.act_obd = self._action(
            "Record from &OBD-II…", self.show_obd, None, "Read live data from a car through its OBD-II port"
        )
        self.act_calibration = self._action(
            "&Calibration…",
            self.show_calibration,
            None,
            "Measure and calibrate an ECU over XCP (CAN, UDP, TCP), or the generated code of this model as a virtual ECU",
        )
        self.act_board = self._action(
            "&Board Project…",
            self.show_board_project,
            None,
            "The generated code as a project for a development board (STM32 Nucleo, ESP32), built and flashed",
        )
        self.act_open_log = self._action(
            "Open &Vehicle Log…",
            lambda: self.show_inspector().open_log(),
            None,
            "Look at a log from an OBD-II scanner app or a CAN logger (CSV, ASC, BLF, TRC, candump) in the Data Inspector",
        )
        self.act_can_trace = self._action(
            "CAN Bus &Trace…", self.show_can_trace, None, "Frames on the simulated CAN buses of the last run"
        )
        self.act_drives = self._action(
            "&Drive Library…",
            self.show_drive_library,
            None,
            "Every log in a folder summed up: distance, speeds, fuel and any signal, across drives",
        )
        self.act_can_monitor = self._action(
            "CAN &Monitor…",
            self.show_can_monitor,
            None,
            "A real CAN bus live: every identifier, DBC signals, sending, replaying and recording",
        )
        self.act_sweep = self._action(
            "Parameter &Sweep / Monte Carlo…",
            self.show_sweep,
            "Ctrl+Shift+W",
            "Run the model many times with different workspace values",
        )
        self.act_analysis = self._action(
            "&Linear Analysis…", self.show_analysis, "Ctrl+L", "Linearize the model; Bode plot, margins, step response"
        )
        self.act_advisor = self._action(
            "Model &Advisor…", self.show_advisor, "Ctrl+Shift+A", "Check the model for risky modelling practices"
        )
        self.act_help = self._action("Nervus &Help", self.show_help, "Ctrl+?", "Open the help", "help")
        self.act_search_help = self._action("&Search Help…", self.search_help, None,
                                            "Search every page of the help: a window, a word, a setting")  # fmt: skip
        self.act_welcome = self._action(
            "&Welcome…", self.show_welcome, None, "Start here: the first tutorial, examples and recent models"
        )
        self.act_tour = self._action("Editor &Tour", self.start_tour, None, "A one-minute tour of the editor")
        self.act_block_help = self._action("Help for Selected &Block", self.show_block_help, Qt.Key.Key_F1)
        self.act_about = self._action("&About Nervus", self.about)
        self.act_whats_new = self._action("&What's New", self.show_whats_new, None,
                                          "What changed in this version of Nervus", "whats_new")  # fmt: skip

    def _menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addAction(self.act_new)
        self.templates_menu = m.addMenu("New from &Template")
        self.templates_menu.aboutToShow.connect(self._fill_templates_menu)
        self._fill_templates_menu()
        m.addAction(self.act_open)
        self.examples_menu = m.addMenu("Open &Example")
        self._build_examples_menu()
        self.recent_menu = m.addMenu("Open &Recent")
        m.addSeparator()
        m.addActions([self.act_save, self.act_save_as])
        m.addSeparator()
        m.addActions([self.act_import_simulink, self.act_import_spice, self.act_export_spice])
        m.addSeparator()
        m.addActions([self.act_add_library, self.act_refresh_links])
        m.addSeparator()
        m.addAction(self.act_quit)
        m = mb.addMenu("&Edit")
        m.addActions([self.act_undo, self.act_redo])
        m.addSeparator()
        m.addActions([self.act_cut, self.act_copy, self.act_paste, self.act_delete])
        m.addSeparator()
        m.addAction(self.act_select_all)
        m.addSeparator()
        m.addAction(self.act_create_subsystem)
        m.addAction(self.act_flip)
        m.addAction(self.act_rotate)
        m.addAction(self.act_reset_size)
        m.addAction(self.act_save_to_library)
        m.addAction(self.act_layout)
        m = mb.addMenu("&View")
        m.addActions([self.act_zoom_in, self.act_zoom_out, self.act_fit])
        m.addAction(self.act_up)
        m.addActions([self.act_trace, self.act_clear_trace])
        m.addAction(self.act_types)
        m.addAction(self.act_widths)
        m.addAction(self.act_rates)
        m.addSeparator()
        for dock in (
            self.library_dock,
            self.properties_dock,
            self.diagnostics_dock,
            self.workspace_dock,
            self.dictionary_dock,
            self.tests_dock,
            self.requirements_dock,
            self.console_dock,
            self.tune_dock,
        ):
            m.addAction(dock.toggleViewAction())
        m.addSeparator()
        self.act_dock_tools = m.addAction("Tools in This &Window")
        self.act_dock_tools.setCheckable(True)
        self.act_dock_tools.setChecked(self.tool_docking.docked)
        self.act_dock_tools.setStatusTip("The Data Inspector, Diagnostics, Calibration and CAN Monitor as tabs in this "
                                         "window instead of windows of their own")  # fmt: skip
        self.act_dock_tools.toggled.connect(self.tool_docking.set_docked)
        self.layouts_menu = m.addMenu("&Layouts")
        self.layouts_menu.aboutToShow.connect(self._fill_layouts_menu)
        m.addSeparator()
        m.addAction(self.act_preferences)
        theme_menu = m.addMenu("&Theme")
        for mode, label in ((ThemeMode.SYSTEM, "Follow System"), (ThemeMode.LIGHT, "Light"), (ThemeMode.DARK, "Dark")):
            a = theme_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(ThemeManager.instance().mode is mode)
            a.triggered.connect(lambda _c=False, md=mode: self.set_theme(md))
            a.setData(mode.value)
        self.theme_menu = theme_menu
        m = mb.addMenu("&Simulation")
        m.addActions([self.act_run, self.act_stop, self.act_profile])
        m.addSeparator()
        m.addActions([self.act_run_tests, self.act_inspector])
        all_scopes = m.addAction("&All Scopes in One Window", self.show_all_scopes)
        all_scopes.setStatusTip("Every Scope of the model in one window, on one time axis")
        self._set_icon(all_scopes, "all_scopes")
        tune = m.addAction("&Tune Parameters", self.show_tune)
        tune.setStatusTip("Sliders for gains and variables: let go of one and the model runs again")
        self._set_icon(tune, "tune")
        m.addSeparator()
        m.addAction(self.act_settings)
        m = mb.addMenu("&Analysis")
        m.addAction(self.act_analysis)
        m.addAction(self.act_sweep)
        m.addAction(self.act_advisor)
        m = mb.addMenu("&Tools")
        m.addAction(self.act_calibration)
        m.addSeparator()
        m.addAction(self.act_obd)
        m.addAction(self.act_uds)
        m.addAction(self.act_open_log)
        m.addAction(self.act_drives)
        m.addAction(self.act_can_monitor)
        m.addAction(self.act_can_trace)
        m = mb.addMenu("&Code")
        m.addAction(self.act_interface)
        m.addAction(self.act_codegen)
        m.addAction(self.act_export_fmu)
        m.addAction(self.act_board)
        self.window_menu = mb.addMenu("&Window")  # every open window: one that went behind or off is a click away
        self.window_menu.aboutToShow.connect(self._fill_window_menu)
        self.tool_menu = QMenu("Tool", self)  # the active tool's commands, shown while a tool is active
        mb.insertMenu(self.window_menu.menuAction(), self.tool_menu)
        self.tool_menu.menuAction().setVisible(False)
        self.tool_menu.aboutToShow.connect(self._fill_tool_menu)
        m = mb.addMenu("&Help")
        m.addActions([self.act_welcome, self.act_tour])
        m.addSeparator()
        m.addActions([self.act_help, self.act_search_help, self.act_block_help, self.act_palette])
        m.addSeparator()
        m.addActions([self.act_whats_new, self.act_updates, self.act_crash_log])
        m.addSeparator()
        m.addAction(self.act_about)
        self._rebuild_recent(self.files.recent_files())
        for attr, name in _MENU_ICONS.items():
            a = getattr(self, attr)
            if not a.property("icon_name"):  # the toolbar's own icons stay
                self._set_icon(a, name)
        for menu, name in ((self.examples_menu, "examples"), (self.templates_menu, "templates"), (self.recent_menu, "recent"),
                           (self.layouts_menu, "layouts"), (self.theme_menu, "theme")):  # fmt: skip
            self._set_icon(menu.menuAction(), name)
        for dock, name in ((self.library_dock, "library"), (self.properties_dock, "properties"),
                           (self.diagnostics_dock, "diagnostics"), (self.workspace_dock, "workspace"),
                           (self.dictionary_dock, "dictionary"), (self.tests_dock, "tests"),
                           (self.requirements_dock, "requirements"), (self.console_dock, "console"),
                           (self.tune_dock, "tune")):  # fmt: skip
            self._set_icon(dock.toggleViewAction(), name)

    @staticmethod
    def _set_icon(action: QAction, name: str) -> None:
        """Give *action* the icon *name* (see :mod:`nervus.gui.views.icons`); it follows the theme."""
        action.setIcon(icon(name))
        action.setProperty("icon_name", name)

    def _toolbar(self) -> None:
        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        tb.setIconSize(QSize(22, 22))  # Lucide icons fill their box: a little smaller than the style's default
        self.addToolBar(tb)
        tb.addActions([self.act_new, self.act_open, self.act_save])
        tb.addSeparator()
        tb.addActions([self.act_undo, self.act_redo])
        tb.addSeparator()
        tb.addAction(self.act_fit)
        tb.addSeparator()
        tb.addAction(self.act_run)
        tb.addAction(self.act_stop)
        stop_label = QLabel("  Stop time ")
        stop_label.setObjectName("muted")
        tb.addWidget(stop_label)
        self.stop_time = QLineEdit()
        self.stop_time.setFixedWidth(80)
        self.stop_time.setToolTip("Simulation stop time in seconds")
        self.stop_time.editingFinished.connect(self._stop_time_edited)
        tb.addWidget(self.stop_time)
        self.solver_label = QLabel()
        self.solver_label.setObjectName("muted")
        tb.addWidget(self.solver_label)
        tb.addAction(self.act_settings)
        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().horizontalPolicy().Expanding, spacer.sizePolicy().verticalPolicy())
        tb.addWidget(spacer)
        self.help_search = QLineEdit()  # always in sight: "PID", "trigger", "seed key" opens the help on it
        self.help_search.setPlaceholderText("🔍 Search help: PID, CAN…")
        self.help_search.setClearButtonEnabled(True)
        self.help_search.setFixedWidth(200)
        self.help_search.setToolTip("Search the help, the tutorials and every block's page (Enter)")
        self.help_search.returnPressed.connect(lambda: self.search_help(self.help_search.text().strip()))
        tb.addWidget(self.help_search)
        tb.addAction(self.act_help)
        self.toolbar = tb
        self._sync_settings_widgets()

    def _statusbar(self) -> None:
        sb = self.statusBar()
        self.status_label = QLabel("Ready")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFixedWidth(180)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.rates_legend = QLabel()
        self.rates_legend.setTextFormat(Qt.TextFormat.RichText)
        self.rates_legend.hide()
        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("muted")
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.progress)
        sb.addPermanentWidget(self.rates_legend)
        sb.addPermanentWidget(self.zoom_label)

    def _wire(self) -> None:
        # Only one of the simulation, the Test Manager and a parameter sweep may use the model's blocks at a time.
        self._sweeps: list[SweepDialog] = []
        self.simulation.busy_reason = lambda: self.model_busy("run")
        self.tests.busy_reason = lambda: self.model_busy("tests")
        self.tests.started.connect(self._model_use_changed)
        self.tests.finished.connect(self._model_use_changed)
        self.library.addRequested.connect(self._add_from_library)
        self.library.librariesChanged.connect(self._store_libraries)
        self.library.openLibraryRequested.connect(self._open_path)
        self.files.saved.connect(self._saved)
        self.library.helpRequested.connect(self.show_help_for_type)
        self.properties.helpRequested.connect(self.show_help_for_type)
        self.properties.editMaskRequested.connect(self.edit_mask)
        self.properties.editVariantsRequested.connect(self.edit_variants)
        self.scene.selectedBlocksChanged.connect(self.properties.show_blocks)
        self.scene.blockActivated.connect(self._block_activated)
        self.scene.contextMenuRequested.connect(self._show_context_menu)
        self.diagnostics.blocksActivated.connect(self._highlight)
        self.diagnostics.errorBlocksChanged.connect(self.scene.mark_errors)
        self.editor.errorOccurred.connect(self._editor_error)
        self.editor.undo_stack.cleanChanged.connect(lambda _c: self._update_title())
        self.diagram_model.filePathChanged.connect(lambda _p: self._update_title())
        self.diagram_model.settingsChanged.connect(self._sync_settings_widgets)
        self.diagram_model.diagramReset.connect(self._on_reset)
        self.sim_model.liveResult.connect(self._show_display_values)
        self.simulation.profiled.connect(self._show_profile)
        self.sim_model.resultChanged.connect(self._show_display_values)
        for changed in (self.diagram_model.connectionAdded, self.diagram_model.connectionRemoved,
                        self.diagram_model.paramsChanged, self.diagram_model.blockRemoved,
                        self.diagram_model.diagramReset):  # fmt: skip
            changed.connect(lambda *_a: self._retrace())
        self.diagram_model.currentChanged.connect(self._on_current_changed)
        self.diagram_model.changed.connect(lambda: self._annotations_on() and self._types_timer.start())
        self.diagram_model.blockRenamed.connect(self._on_renamed)
        self.diagram_model.nameChanged.connect(lambda _n: self._rebuild_breadcrumb())
        self.diagram_model.blockRemoved.connect(self._close_scope_of)
        self.files.errorOccurred.connect(lambda msg: QMessageBox.warning(self, "Nervus", msg))
        self.codegen.errorOccurred.connect(self._codegen_error)
        self.files.recentFilesChanged.connect(self._rebuild_recent)
        self.workspace_panel.statusMessage.connect(self.status_label.setText)
        self.workspace_panel.usagesRequested.connect(self.show_usages)
        self.test_panel.statusMessage.connect(self.status_label.setText)
        self.console.statusMessage.connect(self.status_label.setText)
        self.dictionary_panel.statusMessage.connect(self.status_label.setText)
        self.requirements_panel.statusMessage.connect(self.status_label.setText)
        self.requirements_panel.blockActivated.connect(lambda path: self._highlight((path,)))
        self.dictionary_panel.blockActivated.connect(lambda path: self._highlight((path,)))
        self.test_panel.openResult.connect(self._open_test_result)
        self.sim_model.stateChanged.connect(self._sim_state_changed)
        self.sim_model.progressChanged.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self.view.zoomChanged.connect(lambda z: self.zoom_label.setText(f"{z * 100:.0f}%"))
        ThemeManager.instance().themeChanged.connect(self._refresh_icons)

    def show_inspector(self) -> DataInspector:
        if self._inspector is None:
            self._inspector = DataInspector(self.sim_model, self)
        self.tool_docking.present("inspector", self._inspector)
        return self._inspector

    def show_advisor(self) -> AdvisorDialog:
        dlg = AdvisorDialog(self.diagram_model.root, self)
        dlg.blocksActivated.connect(self._highlight)
        dlg.show()
        return dlg

    def show_obd(self) -> ObdRecordDialog:
        dlg = ObdRecordDialog(self.sim_model, self)
        dlg.show()
        return dlg

    def _ask_trust(self, path: Path, blocks: list[str]) -> bool:
        """Ask before a model from a file may run its code: Python Function blocks and FMUs (asked once per file)."""
        listed = "\n".join(f"  • {b}" for b in blocks[:8]) + ("\n  • …" if len(blocks) > 8 else "")
        box = QMessageBox(QMessageBox.Icon.Warning, "Code in this model",
                          f"{path.name} has blocks that run code (Python Function blocks or FMUs):\n\n{listed}\n\n"
                          "Their code runs with all the rights "
                          "of your user account when you simulate the model, like a program. Trust it only if you know "
                          "where the model comes from. If you do not, the model opens and can be read and edited, "
                          "but these blocks do not run.", parent=self)  # fmt: skip
        trust = box.addButton("Trust and run its code", QMessageBox.ButtonRole.AcceptRole)
        refuse = box.addButton("Do not run it", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(refuse)
        box.exec()
        return box.clickedButton() is trust

    def show_uds(self) -> Any:
        from nervus.gui.views.uds_dialog import UdsWindow

        if getattr(self, "_uds", None) is None:
            self._uds = UdsWindow(self)
        self.tool_docking.present("uds", self._uds)
        return self._uds

    def show_board_project(self) -> Any:
        from nervus.gui.views.board_dialog import BoardDialog

        dlg = BoardDialog(self.diagram_model.diagram, self)
        dlg.show()
        return dlg

    def show_calibration(self) -> Any:
        from nervus.gui.views.calibration import CalibrationWindow

        if getattr(self, "_calibration", None) is None:
            self._calibration = CalibrationWindow(self, self)
        self.tool_docking.present("calibration", self._calibration)
        return self._calibration

    def report_of_drive(self, path: str, pdf: str) -> bool:
        """The Data Inspector's report (its plots, statistics and map, as they are set up) of one log, as a PDF; the
        log is shown alone for it and taken away again."""
        insp = self.show_inspector()
        before = {r.label: r for r in self.sim_model.runs}
        ticked = set(insp.checked_run_labels())
        if not insp.load_file(path):
            return False
        run = next((r for r in self.sim_model.runs if r.label not in before), None)
        if run is None:
            return False
        try:
            for i in range(insp.runs.count()):
                item = insp.runs.item(i)
                item.setCheckState(Qt.CheckState.Checked if item.text() == run.label else Qt.CheckState.Unchecked)
            insp.save_report(pdf, f"Drive {Path(path).stem}")
            return True
        finally:
            self.sim_model.remove_run(run)
            for i in range(insp.runs.count()):
                item = insp.runs.item(i)
                item.setCheckState(Qt.CheckState.Checked if item.text() in ticked else Qt.CheckState.Unchecked)

    def _fill_layouts_menu(self) -> None:
        m = self.layouts_menu
        m.clear()
        m.addAction("&Save Layout…", self._ask_save_layout)
        names = self.tool_docking.layout_names()
        if names:
            m.addSeparator()
            for name in names:
                m.addAction(name).triggered.connect(partial(self.apply_layout, name))
            remove = m.addMenu("&Delete")
            for name in names:
                remove.addAction(name).triggered.connect(partial(self.tool_docking.delete_layout, name))

    def _ask_save_layout(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "Save Layout", "A name for this layout (the open tools, docked or not, "
                                        "and where everything is):", text="Analysis")  # fmt: skip
        if ok and name.strip():
            self.save_layout(name.strip())

    def save_layout(self, name: str) -> None:
        """Remember the open tools and where everything is under *name* (View → Layouts)."""
        self.tool_docking.save_layout(name)
        self.statusBar().showMessage(f"Layout {name!r} saved", 4000)

    def apply_layout(self, name: str) -> bool:
        """Back to a saved layout: its tools opened (docked or not, as they were) and everything where it was."""
        from PySide6.QtCore import QByteArray

        found = self.tool_docking.layout(name)
        if found is None:
            return False
        self.act_dock_tools.setChecked(bool(found.get("docked")))
        shown = {"inspector": self.show_inspector, "uds": self.show_uds, "calibration": self.show_calibration,
                 "can_monitor": self.show_can_monitor}  # fmt: skip
        for tool in found.get("tools", []):
            if tool in shown:
                shown[tool]()
        for tool, widget in self.tool_docking.tools.items():
            if tool not in found.get("tools", []) and self.tool_docking.is_open(tool):
                dock = self.tool_docking.docks.get(tool)
                (dock or widget).close()
        if found.get("geometry"):
            self.restoreGeometry(QByteArray(found["geometry"]))
        if found.get("state"):
            self.restoreState(QByteArray(found["state"]))
        self.statusBar().showMessage(f"Layout {name!r}", 4000)
        return True

    def show_drive_library(self) -> Any:
        from nervus.gui.views.drive_library import DriveLibrary

        dlg = DriveLibrary(lambda path: self.show_inspector().load_file(path), self,
                           lambda: [(d.name, d.expression, d.unit) for d in self.show_inspector().project.derived],
                           self.report_of_drive)  # fmt: skip
        dlg.show()
        return dlg

    def show_can_monitor(self) -> Any:
        from nervus.gui.views.can_monitor import CanMonitorWindow

        if getattr(self, "_can_monitor", None) is None:
            self._can_monitor = CanMonitorWindow(self)
        self.tool_docking.present("can_monitor", self._can_monitor)
        return self._can_monitor

    def show_can_trace(self) -> CanTraceDialog:
        dlg = CanTraceDialog(self.diagram_model.root, self)
        dlg.show()
        return dlg

    def show_sweep(self) -> SweepDialog:
        dlg = SweepDialog(self.diagram_model.root, self.editor, self)
        dlg.busy_reason = lambda: self.model_busy("sweep")
        dlg.runningChanged.connect(self._model_use_changed)
        dlg.destroyed.connect(lambda _o=None, d=dlg: self._sweeps.remove(d) if d in self._sweeps else None)
        self._sweeps.append(dlg)
        dlg.show()
        return dlg

    def _sweep_running(self) -> bool:
        return any(isValid(d) and d.is_running for d in self._sweeps)

    def model_busy(self, asking: str) -> str:
        """Why *asking* ("run", "tests" or "sweep") cannot use the model now, or "" if it can."""
        if asking != "tests" and self.tests.is_running:
            return "The Test Manager is running tests on this model: wait for them, or stop them, first."
        if asking != "sweep" and self._sweep_running():
            return "A parameter sweep is running on this model: wait for it, or stop it, first."
        if asking != "run" and self.simulation.is_running:
            return "A simulation is running: wait for it, or stop it, first."
        return ""

    def show_analysis(self) -> AnalysisDialog:
        from nervus.gui.views.analysis_dialog import AnalysisDialog  # scipy.signal: loaded when it is needed

        dlg = AnalysisDialog(self.diagram_model.root, self, self.editor)
        dlg.show()
        return dlg

    def _annotations_on(self) -> bool:
        return self.act_types.isChecked() or self.act_widths.isChecked() or self.act_rates.isChecked()

    def refresh_types(self) -> None:
        """Compile the model and annotate the canvas: data types and widths on wires, sample-time colours
        (View → Show Data Types / Show Signal Widths / Sample Time Colours)."""
        self.rates_legend.setVisible(self.act_rates.isChecked())
        if not self._annotations_on():
            self.scene.set_type_labels({})
            return
        from nervus.gui.controllers.annotations import signal_annotations

        try:
            ann = signal_annotations(
                self.diagram_model,
                types=self.act_types.isChecked(),
                widths=self.act_widths.isChecked(),
                rates=self.act_rates.isChecked(),
            )
        except NervusError:
            self.status_label.setText("Annotations are shown once the model compiles (see Diagnostics).")
            return
        legend = sample_time_colors(ann.rates)
        legend["continuous"] = current_theme().wire  # the normal wire colour
        colors = {path: QColor(legend[key]) for path, key in ann.rate_of.items() if key in legend}
        self._colour_subsystems(colors)
        self.scene.set_type_labels(ann.labels, ann.wide, colors)
        self.rates_legend.setText(
            "  ".join(f'<span style="color:{legend[key]}">■</span> {name}' for name, key in ann.legend) + "  "
        )

    def _colour_subsystems(self, colors: dict[str, QColor]) -> None:
        """A subsystem whose blocks all run at one rate gets that colour; with several rates, none."""
        by_parent: dict[str, set[str]] = {}
        for path, c in colors.items():
            parts = path.split("/")
            for k in range(1, len(parts)):
                by_parent.setdefault("/".join(parts[:k]), set()).add(c.name())
        for parent, names in by_parent.items():
            if len(names) == 1 and parent not in colors:
                colors[parent] = QColor(next(iter(names)))

    def _open_test_result(self, name: str) -> None:
        res = self.tests.results.get(name)
        if res is None or res.result is None:
            self.status_label.setText(f"Run '{name}' first.")
            return
        inspector = self.show_inspector()
        signals = sorted({c.signal for c in res.case.checks})
        inspector.select([f"test: {name}"], signals)

    # ------------------------------------------------------------------ code generation

    def generate_code(self) -> CodegenDialog | None:
        target = self.codegen.target_for(self.scene.selected_blocks())
        code = self.codegen.generate(target)
        if code is None:
            return None
        dlg = CodegenDialog(self.codegen, target, code, self)
        dlg.show()
        self.status_label.setText(f"Generated C code for {code.name}")
        return dlg

    def export_fmu(self, path: str | None = None) -> Path | None:
        target = self.codegen.target_for(self.scene.selected_blocks())
        if path is None:
            name = getattr(target, "name", "") or self.diagram_model.root.name
            path, _ = QFileDialog.getSaveFileName(self, "Export FMU", f"{name}.fmu", "FMU (*.fmu)")
            if not path:
                return None
        out = self.codegen.export_fmu(target, path)
        if out is not None:
            self.status_label.setText(f"Exported {out.name} (FMI 2.0 co-simulation)")
        return out

    def _codegen_error(self, message: str, blocks: tuple[str, ...]) -> None:
        self.sim_model.set_error(message, blocks)
        self.status_label.setText("Code generation failed — see Diagnostics.")
        self.diagnostics_dock.show()
        self.diagnostics_dock.raise_()

    # ------------------------------------------------------------------ helpers

    def _update_title(self) -> None:
        self.setWindowTitle(f"{self.diagram_model.title}[*] — Nervus")
        self.setWindowModified(self.files.is_modified)

    def _rebuild_breadcrumb(self) -> None:
        while self.breadcrumb_layout.count():
            item = self.breadcrumb_layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        crumbs = self.diagram_model.breadcrumbs()
        for k, (label, diagram) in enumerate(crumbs):
            if k:
                sep = QLabel("›")
                sep.setObjectName("muted")
                self.breadcrumb_layout.addWidget(sep)
            button = QToolButton()
            button.setText(label)
            button.setEnabled(k < len(crumbs) - 1)
            button.clicked.connect(lambda _c=False, d=diagram: self.diagram_model.show(d))
            self.breadcrumb_layout.addWidget(button)
        self.breadcrumb_layout.addStretch(1)
        self.act_up.setEnabled(len(crumbs) > 1 and getattr(self, "tool_context", None) is not None
                               and self.tool_context.active is None)  # fmt: skip

    # ------------------------------------------------------------------ the active part: the editor or a tool

    def _context_changed(self, name: str | None) -> None:
        """A tool became active (or the editor again): grey out the commands that act on the editor only, show the
        tool's menu, and point Undo and Redo at it."""
        for attr in EDITOR_ONLY:
            action = getattr(self, attr)
            if name is None:
                action.setEnabled(self._editor_enabled.pop(attr, True))
            else:
                self._editor_enabled.setdefault(attr, action.isEnabled())
                action.setEnabled(False)
        if name is None:
            self._rebuild_breadcrumb()  # Up: enabled inside a subsystem
        tool = self.tool_context.tool()
        self.tool_menu.menuAction().setVisible(tool is not None)
        if tool is not None:
            from nervus.gui.views.tool_docks import TOOLS

            self.tool_menu.setTitle(tool.windowTitle() or TOOLS.get(name or "", "Tool"))
        self._refresh_undo()

    def _fill_tool_menu(self) -> None:
        tool = self.tool_context.tool()
        if tool is not None:
            fill_tool_menu(self.tool_menu, tool)

    def undo(self) -> None:
        tool = self.tool_context.tool()
        if tool is None:
            self.editor.undo_stack.undo()
        elif callable(getattr(tool, "undo", None)):
            tool.undo()  # type: ignore[attr-defined]
        self._refresh_undo()

    def redo(self) -> None:
        tool = self.tool_context.tool()
        if tool is None:
            self.editor.undo_stack.redo()
        elif callable(getattr(tool, "redo", None)):
            tool.redo()  # type: ignore[attr-defined]
        self._refresh_undo()

    def _refresh_undo(self) -> None:
        """Undo and Redo: the model's last change, or whether the active tool can undo (its ``can_undo``)."""
        context = getattr(self, "tool_context", None)
        tool = context.tool() if context is not None else None
        if tool is None:
            try:
                stack = self.editor.undo_stack
                self.act_undo.setText(f"&Undo {stack.undoText()}".strip())
                self.act_undo.setEnabled(stack.canUndo())
                self.act_redo.setText(f"&Redo {stack.redoText()}".strip())
                self.act_redo.setEnabled(stack.canRedo())
            except RuntimeError:  # the window is closing: the stack's last signals come after it is gone
                pass
            return
        for action, what in ((self.act_undo, "undo"), (self.act_redo, "redo")):
            can = getattr(tool, f"can_{what}", None)
            action.setText(f"&{what.capitalize()}")
            action.setEnabled(bool(callable(can) and can()))

    def _on_current_changed(self, _diagram: object) -> None:
        self._rebuild_breadcrumb()
        self.properties.show_blocks([])
        self.view.fit()
        if self._annotations_on():
            self.refresh_types()

    def _on_renamed(self, block: Block, _old: str) -> None:
        if getattr(block, "system", None) is not None:
            self._rebuild_breadcrumb()

    def _sync_settings_widgets(self) -> None:
        s = self.diagram_model.root.settings
        self.stop_time.setText(format_value(s.t_final))
        self.solver_label.setText(f"  {s.solver}" + (f", h={format_value(s.step)}" if s.step else "") + "  ")

    def _stop_time_edited(self) -> None:
        s = self.diagram_model.root.settings
        try:
            value = parse_value(self.stop_time.text())
            if not isinstance(value, float):
                raise ValueError
        except ValueError:
            self._sync_settings_widgets()
            self.status_label.setText("Stop time must be a number.")
            return
        if value != s.t_final:
            new = type(s)(**{**s.to_dict(), "t_final": value})
            if not self.editor.set_settings(new):
                self._sync_settings_widgets()

    def _refresh_icons(self, _theme: object = None) -> None:
        for a in self.findChildren(QAction):
            name = a.property("icon_name")
            if name:
                a.setIcon(icon(name))
        self.library.refresh_icons()

    def _rebuild_recent(self, files: list[Path]) -> None:
        self.recent_menu.clear()
        for p in files:
            a = self.recent_menu.addAction(p.name)
            a.setToolTip(str(p))
            a.triggered.connect(lambda _c=False, path=p: self._open_path(path))
        if files:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("Clear Menu", self.files.clear_recent)
        self.recent_menu.setEnabled(bool(files))

    def _on_reset(self) -> None:
        for w in self.scopes.values():
            w.close()
            w.deleteLater()  # else it stays connected to the results and redraws for a model that is gone
        self.scopes.clear()
        self._close_all_scopes()
        warnings = self.diagram_model.root.link_warnings
        if warnings:
            self.status_label.setText(
                f"Library links: {warnings[0]}" + (f" (+{len(warnings) - 1} more)" if len(warnings) > 1 else "")
            )
        self._sync_settings_widgets()
        self._rebuild_breadcrumb()
        self.view.fit()

    def _editor_error(self, message: str) -> None:
        self.status_label.setText(message)
        self.properties.show_controller_error(message)

    def show_usages(self, name: str) -> UsagesDialog:
        """Where a workspace variable is used (Model Workspace → Find Usages)."""
        dlg = UsagesDialog(self.diagram_model.root, name, self)
        dlg.blockActivated.connect(lambda path: self._highlight((path,)))
        dlg.show()
        return dlg

    def _highlight(self, names: tuple[str, ...]) -> None:
        # Open the subsystem that contains the first block, then select it.
        if names and "/" in names[0]:
            target = self._diagram_of_path(names[0])
            if target is not None:
                self.diagram_model.show(target)
        elif names:
            self.diagram_model.show(self.diagram_model.root)
        self.scene.select_blocks(names)
        items = [i for i in self.scene.blocks.values()
                 if i.block.name in names or self.diagram_model.path_of(i.block) in names]  # fmt: skip
        if items:
            self.view.centerOn(items[0])

    # ------------------------------------------------------------------ file actions

    def _confirm_discard(self) -> bool:
        if not self.files.is_modified:
            return True
        r = QMessageBox.question(
            self,
            "Unsaved changes",
            f"Save changes to {self.diagram_model.title}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        if r == QMessageBox.StandardButton.Save:
            return self.save_file()
        return r == QMessageBox.StandardButton.Discard

    def new_file(self) -> None:
        if self._confirm_discard():
            self.files.new()

    # ------------------------------------------------------------------ templates

    def templates_folder(self) -> Path:
        """Where your own templates are (Save as Template…): the setting ``templates/folder``, else ``templates``
        in Nervus's application data folder."""
        from PySide6.QtCore import QStandardPaths

        chosen = str(self.qsettings.value("templates/folder", "") or "")
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation) or str(Path.home())
        return Path(chosen) if chosen else Path(base) / "templates"

    def _fill_templates_menu(self) -> None:
        from nervus.templates import TEMPLATES, user_templates

        menu = self.templates_menu
        menu.clear()
        menu.setToolTipsVisible(True)
        for t in TEMPLATES:
            act = menu.addAction(t.title, partial(self.new_from_template, t.key))
            act.setToolTip(t.description)
        mine = user_templates(self.templates_folder())
        if mine:
            menu.addSeparator()
            for p in mine:
                act = menu.addAction(p.stem.replace("_", " "), partial(self.new_from_template_file, p))
                act.setToolTip(str(p))
        menu.addSeparator()
        menu.addAction("Save as Template…", self.save_as_template)
        menu.addAction("Open Templates Folder", self.open_templates_folder)

    def new_from_template(self, key: str) -> bool:
        """A new, unsaved model from a built-in template."""
        from nervus.templates import new_from_template

        if not self._confirm_discard():
            return False
        self.files.new()
        self.diagram_model.set_diagram(new_from_template(key), None)
        self.editor.undo_stack.setClean()
        self.view.fit()
        self.status_label.setText(f"A new model from the template {key!r}: File ▸ Save As to keep it")
        return True

    def new_from_template_file(self, path: Path) -> bool:
        """A new, unsaved model: a copy of one of your templates."""
        from nervus.io import load

        if not self._confirm_discard():
            return False
        try:
            diagram = load(path)
        except (OSError, NervusError) as exc:
            QMessageBox.warning(self, "New from Template", f"Cannot read the template {path.name}:\n{exc}")
            return False
        self.files.check_trust(diagram, path)
        self.diagram_model.set_diagram(diagram, None)
        self.diagram_model.set_name("untitled")  # a new model: Save As names it after its file
        self.editor.undo_stack.setClean()
        self.view.fit()
        self.status_label.setText(f"A new model from your template {path.stem}: File ▸ Save As to keep it")
        return True

    def save_as_template(self, name: str | None = None) -> Path | None:
        """Keep a copy of the model as a template of your own (File ▸ New from Template lists it)."""
        from nervus.io import dumps

        if name is None:
            name, ok = QInputDialog.getText(self, "Save as Template", "Name of the template:",
                                            text=self.diagram_model.root.name)  # fmt: skip
            if not ok:
                return None
        stem = re.sub(r"[^\w\- ]", "", name).strip().replace(" ", "_")
        if not stem:
            return None
        folder = self.templates_folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{stem}.nervus"
            path.write_text(dumps(self.diagram_model.root), encoding="utf-8")  # a copy: the model keeps its own file
        except OSError as exc:
            QMessageBox.warning(self, "Save as Template", f"Could not save the template:\n{exc}")
            return None
        self.status_label.setText(f"Saved the template {stem}: File ▸ New from Template lists it")
        return path

    def open_templates_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        folder = self.templates_folder()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _build_examples_menu(self) -> None:
        """The example models, grouped like the tutorials (each tutorial's models under its topic)."""
        from nervus.examples import examples_dir
        from nervus.tutorials import CATEGORIES, ordered

        folder = examples_dir()
        tutorials = ordered()
        for category, _desc, _subs in CATEGORIES:
            items = [(t, m) for t in tutorials if t.category == category for m in t.models if (folder / m).exists()]
            if not items:
                continue
            sub = self.examples_menu.addMenu(category)
            for t, model in items:
                act = sub.addAction(f"{t.title} ({model})")
                act.setToolTip(f"Open examples/{model}, the model of the tutorial {t.title!r}")
                act.triggered.connect(lambda _=False, p=folder / model: self.open_example(p))
        self.examples_menu.addSeparator()
        self.examples_menu.addAction("All examples…", self._open_example_dialog)

    def open_example(self, path: Path) -> None:
        if path.suffix == ".nervplot":  # a Data Inspector project (a logged drive): opens in the Data Inspector
            missing = self.show_inspector().open_project(str(path))
            if missing:
                QMessageBox.warning(self, "Open example", "These files could not be read:\n" + "\n".join(missing))
            return
        if not self._confirm_discard():
            return
        self.files.open(path)
        if "site-packages" in path.parts or "dist-packages" in path.parts:
            self.status_label.setText(
                "An example from the installed Nervus: use File ▸ Save As to keep your changes in a folder of your own"
            )

    def _open_example_dialog(self) -> None:
        from nervus.examples import examples_dir

        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open example", str(examples_dir()), OPEN_FILTER)
        if path:
            self.files.open(path)

    def open_file(self) -> None:
        if not self._confirm_discard():
            return
        start = str(self.diagram_model.file_path.parent) if self.diagram_model.file_path else ""
        path, _ = QFileDialog.getOpenFileName(self, "Open model", start, OPEN_FILTER)
        if path:
            self.files.open(path)

    def _open_path(self, path: Path) -> None:
        if self._confirm_discard():
            self.files.open(path)

    def save_file(self) -> bool:
        if self.files.save():
            self.status_label.setText(f"Saved {self.diagram_model.title}")
            return True
        return self.save_file_as() if self.diagram_model.file_path is None else False

    def offer_recovery(self, ask: Any = None) -> bool:
        """After Nervus closed without saving (a crash, a power cut): offer the autosaved copies back, newest first.
        *ask(recovered) -> "restore" | "discard" | "later"* replaces the question (for tests). True if one was
        restored."""
        from nervus.gui.controllers.autosave import left_behind

        for found in left_behind(self.autosave.folder):
            answer = (ask or self._ask_recovery)(found)
            if answer == "discard":
                found.discard()
            elif answer == "restore":
                return self.restore(found)
        return False

    def _ask_recovery(self, found: Any) -> str:
        where = f"Its file, {found.original}, has" if found.original else "It was never saved, and has"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Restore unsaved changes")
        box.setText(f"Nervus closed before {found.title} was saved.")
        box.setInformativeText(f"The autosave from {found.when} has the changes. {where} only what was saved "
                               "before. Restore the changes?")  # fmt: skip
        restore = box.addButton("Restore", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(restore)
        box.exec()
        return "restore" if box.clickedButton() is restore else "discard" if box.clickedButton() is discard else "later"

    def restore(self, found: Any) -> bool:
        """Show an autosaved copy as the model, unsaved (File ▸ Save writes it to the model's own file)."""
        if not self._confirm_discard():
            return False
        try:
            diagram = found.model()
        except (OSError, NervusError) as exc:
            QMessageBox.warning(self, "Restore unsaved changes", f"The autosave cannot be read:\n{exc}")
            return False
        self.files.check_trust(diagram, found.original or found.copy)
        self.diagram_model.set_diagram(diagram, found.original)
        self.editor.undo_stack.resetClean()  # changes not saved yet
        found.discard()
        self.autosave.write_now()  # this window's own copy from now on
        self.status_label.setText(f"Restored {found.title} from the autosave of {found.when}: save it to keep it")
        return True

    def import_simulink(self, path: str | None = None, show_report: bool = True) -> bool:
        """Open a Simulink .slx or .mdl model as a new (unsaved) model, and show what was not translated."""
        if path is None:
            if not self._confirm_discard():
                return False
            path, _ = QFileDialog.getOpenFileName(self, "Import Simulink model", "", "Simulink models (*.slx *.mdl)")
            if not path:
                return False
        model = self.files.import_simulink(path)
        if model is None:
            return False
        report = str(model.meta.get("simulink_report", ""))
        self.status_label.setText(f"Imported {Path(path).name}: {report.splitlines()[0] if report else ''}")
        if show_report and "\n" in report:
            QMessageBox.information(self, "Simulink import", report)
        return True

    def import_spice(self, path: str | None = None) -> bool:
        """Open a SPICE netlist as a new (unsaved) model."""
        if path is None:
            if not self._confirm_discard():
                return False
            path, _ = QFileDialog.getOpenFileName(
                self, "Import SPICE netlist", "", "SPICE netlists (*.cir *.net *.sp *.txt);;All files (*)"
            )
            if not path:
                return False
        model = self.files.import_spice(path)
        if model is None:
            return False
        skipped = model.meta.get("spice_skipped")
        self.status_label.setText(
            f"Imported {Path(path).name}" + (f" — not supported, left out: {', '.join(skipped)}" if skipped else "")
        )
        return True

    def export_spice(self, path: str | None = None) -> bool:
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export SPICE netlist", "circuit.cir", "SPICE netlists (*.cir)")
            if not path:
                return False
        if not self.files.export_spice(path):
            return False
        self.status_label.setText(f"Wrote {path}")
        return True

    def save_file_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save model", self.diagram_model.title, FILE_FILTER)
        if not path:
            return False
        ok = self.files.save_as(path)
        if ok:
            self.status_label.setText(f"Saved {self.diagram_model.title}")
        return ok

    # ------------------------------------------------------------------ edit actions

    # ------------------------------------------------------------------ component libraries

    def _load_libraries(self) -> None:
        stored = self.qsettings.value("libraries", [])
        for p in stored if isinstance(stored, list) else [stored] if stored else []:
            self.library.add_library(str(p))

    def _store_libraries(self, paths: list[Path]) -> None:
        self.qsettings.setValue("libraries", [str(p) for p in paths])

    def add_library(self) -> None:
        start = str(self.diagram_model.file_path.parent) if self.diagram_model.file_path else ""
        path, _ = QFileDialog.getOpenFileName(self, "Add component library", start, LIBRARY_FILTER)
        if path:
            error = self.library.add_library(path)
            self.status_label.setText(error or f"Added library {Path(path).name}")

    def refresh_links(self) -> None:
        from nervus.library import linked_subsystems

        if not linked_subsystems(self.diagram_model.root):
            self.status_label.setText("This model has no linked library subsystems.")
            return
        warnings = self.editor.refresh_links()  # one undo step; the model stays modified until saved
        if warnings is not None:
            self.status_label.setText(warnings[0] if warnings else "Library links updated.")

    def save_to_library(self) -> None:
        blocks = [b for b in self.scene.selected_blocks() if hasattr(b, "system")]
        if len(blocks) != 1:
            self.status_label.setText("Select one subsystem to save it to a library.")
            return
        start = str(self.diagram_model.file_path.parent) if self.diagram_model.file_path else ""
        path, _ = QFileDialog.getSaveFileName(
            self, "Save to component library", start, LIBRARY_FILTER, options=QFileDialog.Option.DontConfirmOverwrite
        )
        if path and self.editor.save_to_library(blocks[0], path):
            lib = Path(path) if Path(path).suffix else Path(path).with_suffix(".nervlib")
            self.library.add_library(lib)
            self.status_label.setText(f"Saved {blocks[0].name} to {lib.name} and linked it")

    def _saved(self, path: Path) -> None:
        if path.suffix == ".nervlib":
            self.library.reload_libraries()  # an edited library: show its new components

    def _add_from_library(self, type_id: str) -> None:
        pos = self.view.view_center_scene() - QPointF(35, 23)
        # Offset successive blocks so they don't stack exactly on top of each other.
        n = len(self.diagram_model.diagram)
        pos += QPointF((n % 5) * 20, (n % 5) * 20)
        block = self.editor.add_block(type_id, pos)
        if block is not None:
            self.scene.select_blocks([block.name])

    def delete_selection(self) -> None:
        if self.view.hasFocus() or self.scene.selectedItems():
            self.editor.delete(
                self.scene.selected_blocks(), [*self.scene.selected_connections(), *self.scene.selected_links()]
            )

    def copy(self) -> None:
        blocks = self.scene.selected_blocks()
        if blocks:
            from PySide6.QtCore import QMimeData

            mime = QMimeData()
            text = self.editor.copy_to_text(blocks)
            mime.setData(CLIPBOARD_MIME, text.encode())
            mime.setText(text)
            QGuiApplication.clipboard().setMimeData(mime)

    def cut(self) -> None:
        self.copy()
        self.editor.delete(self.scene.selected_blocks(), [])

    def paste(self) -> None:
        mime = QGuiApplication.clipboard().mimeData()
        if mime is None or not mime.hasFormat(CLIPBOARD_MIME):
            return
        created = self.editor.paste_from_text(bytes(mime.data(CLIPBOARD_MIME).data()).decode())
        self.scene.select_blocks([b.name for b in created])

    def _diagram_of_path(self, path: str) -> Diagram | None:
        d: Diagram = self.diagram_model.root
        for part in path.split("/")[:-1]:
            if part not in d:
                return None
            system = getattr(d.block(part), "system", None)
            if not isinstance(system, Diagram):
                return None
            d = system
        return d

    def edit_mask(self, subsystem: Block) -> None:
        from nervus.gui.views.mask_dialog import MaskDialog

        dlg = MaskDialog(subsystem, self)
        if dlg.exec():
            self.editor.set_mask(subsystem, dlg.variables(), dlg.icon.text(), dlg.description.text())

    def edit_variants(self, subsystem: Block) -> None:
        from nervus.gui.views.variant_dialog import VariantDialog

        dlg = VariantDialog(subsystem, self)
        if dlg.exec():
            self.editor.set_variants(subsystem, dlg.rows(), dlg.active.currentText())

    def auto_layout(self) -> None:
        self.editor.auto_layout()
        self.view.fit()

    def create_subsystem(self) -> None:
        blocks = self.scene.selected_blocks()
        if not blocks:
            self.status_label.setText("Select the blocks to group first.")
            return
        sub = self.editor.create_subsystem(blocks)
        if sub is not None:
            self.scene.select_blocks([sub.name])

    def select_all(self) -> None:
        for item in self.scene.blocks.values():
            item.setSelected(True)

    def show_palette(self) -> Any:
        from nervus.gui.views.command_palette import CommandPalette, menu_actions

        menus = [a.menu() for a in self.menuBar().actions() if a.menu() is not None]
        dlg = CommandPalette([(t, a) for t, a in menu_actions(menus) if a is not self.act_palette], self,  # type: ignore[arg-type]
                             help_search=self.search_help)  # fmt: skip
        dlg.move(self.mapToGlobal(self.rect().center()) - dlg.rect().center())
        dlg.show()
        dlg.query.setFocus()
        return dlg

    def check_updates(self, fetch: Any = None) -> str:
        from nervus.gui.support import newer_version

        _latest, message = newer_version(fetch=fetch)
        self.status_label.setText(message)
        if fetch is None:
            QMessageBox.information(self, "Check for updates", message)
        return message

    def show_whats_new(self, after_update_from: str = "") -> Any:
        """The release notes: of this version (Help ▸ What's New), or of every release since *after_update_from*."""
        from nervus import __version__
        from nervus.gui.views.whats_new_dialog import WhatsNewDialog
        from nervus.whats_new import changelog_text, current_notes, news_since, releases

        notes = releases(changelog_text())
        if after_update_from:
            shown = news_since(after_update_from, __version__, notes)
            heading = f"Nervus was updated from {after_update_from} to {__version__}. What changed:"
        else:
            shown = current_notes(__version__, notes)
            heading = f"What's new in Nervus {__version__}"
        dialog = WhatsNewDialog(shown, heading, self)
        dialog.show()
        return dialog

    def news_after_update(self) -> Any:
        """At the start: the notes of the releases since the version used last time, once (nothing on the very
        first start: the welcome window is shown then). Returns the window, or None."""
        from nervus import __version__
        from nervus.whats_new import version_key

        seen = str(self.qsettings.value("whats_new/seen", "") or "")
        self.qsettings.setValue("whats_new/seen", __version__)
        if not seen or version_key(__version__) <= version_key(seen):
            return None
        return self.show_whats_new(after_update_from=seen)

    def show_crash_log(self) -> str:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from nervus.gui.support import crash_log, log_folder

        path = crash_log()
        if not path.exists():
            self.status_label.setText(f"No errors so far (they would be written to {path}).")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_folder())))
        return str(path)

    def show_preferences(self) -> Any:
        from nervus.gui.views.preferences import PreferencesDialog

        dlg = PreferencesDialog(self)
        dlg.open()
        return dlg

    def set_theme(self, mode: ThemeMode) -> None:
        ThemeManager.instance().set_mode(mode)
        self.qsettings.setValue("theme", mode.value)
        for a in self.theme_menu.actions():
            a.setChecked(a.data() == mode.value)

    # ------------------------------------------------------------------ simulation

    def run_simulation(self) -> None:
        reason = self.simulation.busy_reason()
        if reason:
            self.status_label.setText(reason)
            return
        self.status_label.setText("Compiling…")
        if not self.simulation.run():
            self.status_label.setText("The model has errors — see Diagnostics.")
            self.diagnostics_dock.show()

    def _model_use_changed(self, *_args: object) -> None:
        """While the Test Manager or a parameter sweep runs, nothing else may simulate (or change) the same
        blocks."""
        reason = self.model_busy("run")
        busy = bool(reason) and not self.simulation.is_running
        self.act_run.setEnabled(not busy and not self.simulation.is_running)
        self.act_profile.setEnabled(self.act_run.isEnabled())
        self.tune_panel.setEnabled(not busy)
        self.tune_panel.setToolTip(reason if busy else "")

    def edit_settings(self) -> None:
        dlg = SettingsDialog(self.diagram_model.root.settings, self)
        if dlg.exec() and dlg.result_settings is not None:
            self.editor.set_settings(dlg.result_settings)

    def _sim_state_changed(self, state: SimulationState) -> None:
        running = state is SimulationState.RUNNING
        self.act_run.setEnabled(not running and not self.model_busy("run"))
        self.act_profile.setEnabled(self.act_run.isEnabled())
        self.act_stop.setEnabled(running)
        self.progress.setVisible(running)
        self.stop_time.setEnabled(not running)
        # Loading another model mid-run would hand the old run's result to the new model.
        for act in (self.act_new, self.act_open, self.act_import_simulink, self.act_import_spice):
            act.setEnabled(not running)
        self.examples_menu.setEnabled(not running)
        self.recent_menu.setEnabled(not running and bool(self.files.recent_files()))
        if running:
            self.status_label.setText("Simulating…")
            self._open_scopes()  # at the start, so they plot live
        elif state in (SimulationState.FINISHED, SimulationState.STOPPED):
            res = self.sim_model.result
            info = ""
            if res is not None and res.stats is not None:
                info = f" — {res.stats.n_points} points in {res.stats.wall_time:.2f} s ({res.stats.solver})"
                if res.stats.zero_crossings:
                    info += f", {res.stats.zero_crossings} zero crossings"
            self.status_label.setText(("Stopped" if state is SimulationState.STOPPED else "Finished") + info)
            if res is not None and res.stats is not None and res.stats.warnings:
                self.sim_model.set_error("Warning: " + "; ".join(res.stats.warnings), ())
                self.diagnostics_dock.show()
            self._open_scopes()
        elif state is SimulationState.FAILED:
            self.status_label.setText("Simulation failed — see Diagnostics.")
            self.diagnostics_dock.show()

    def show_all_scopes(self) -> AllScopesWindow | None:
        """Every Scope of the model in one window (made anew, so it has the Scopes the model has now)."""
        paths = [path for path, b in self.diagram_model.root.walk() if b.type_id == "sinks.scope"]
        if not paths:
            self.status_label.setText("The model has no Scope blocks.")
            return None
        self._close_all_scopes()
        self.all_scopes = AllScopesWindow(paths, self.sim_model, self)
        self.all_scopes.show()
        self.all_scopes.raise_()
        return self.all_scopes

    def _close_all_scopes(self) -> None:
        if self.all_scopes is not None:
            self.all_scopes.close()
            self.all_scopes.deleteLater()
            self.all_scopes = None

    def show_tune(self) -> None:
        self.tune_dock.show()
        self.tune_dock.raise_()

    def tune_block(self, block: Block) -> None:
        """Show the Tune panel with sliders for *block* (a PID's P, I and D)."""
        self.show_tune()
        self.tune_panel.add_block(block)

    def _open_scopes(self) -> None:
        """Open every scope the first time a model runs, like Simulink's 'open at simulation start'."""
        if self.scopes:
            return
        for _path, b in self.diagram_model.root.walk():
            if b.type_id == "sinks.scope":
                self.open_scope(b)

    def _close_scope_of(self, block: Block) -> None:
        win = self.scopes.get(id(block))
        if win is not None and win.block is block:
            win.close()

    def open_scope(self, block: Block) -> ScopeWindow:
        win = self.scopes.get(id(block))
        if win is None:
            win = ScopeWindow(
                block, self.sim_model, self, self.diagram_model.path_of(block), all_scopes=self.show_all_scopes
            )
            self.scopes[id(block)] = win
        win.show()
        win.raise_()
        return win

    # ------------------------------------------------------------------ context menus

    def _show_context_menu(self, target: object, screen_pos: QPoint) -> None:
        self.context_menu(target).exec(screen_pos)

    def context_menu(self, target: object) -> QMenu:
        """The right-click menu for a block, a wire (Connection) or the empty canvas (None)."""
        menu = QMenu(self)
        if isinstance(target, Block):
            blocks = self.scene.selected_blocks()
            if len(blocks) <= 1:
                is_sub = getattr(target, "system", None) is not None
                if is_sub:
                    menu.addAction("Open Subsystem", lambda: self.diagram_model.enter(target))
                elif target.type_id == "sinks.scope":
                    menu.addAction("Open Scope", lambda: self.open_scope(target))
                if not is_sub and first_params(self.diagram_model, target):
                    menu.addAction("Tune", lambda: self.tune_block(target))
                menu.addAction("Rename…", lambda: self.rename_block(target))
                menu.addAction("Requirements…", lambda: self.link_requirements(target))
                menu.addAction(self.act_block_help)
                if is_sub:
                    menu.addSeparator()
                    if getattr(target, "library_link", None) is None:
                        menu.addAction("Edit Mask…", lambda: self.edit_mask(target))
                        menu.addAction("Variants…", lambda: self.edit_variants(target))
                    else:
                        menu.addAction("Break Library Link", lambda: self.editor.break_link(target))
                    menu.addAction(self.act_save_to_library)
                    menu.addAction(self.act_interface)
                    menu.addAction(self.act_codegen)
            menu.addSeparator()
            menu.addActions([self.act_cut, self.act_copy, self.act_delete])
            menu.addAction(self.act_flip)
            menu.addAction(self.act_rotate)
            if any("size" in b.meta for b in self.scene.selected_blocks()):
                menu.addAction(self.act_reset_size)
            menu.addAction(self.act_create_subsystem)
        elif isinstance(target, Link):  # a physical link
            link = target
            menu.addAction("Delete Link", lambda: self.editor.delete([], [link]))
        elif isinstance(target, Connection):  # a wire
            wire = target
            menu.addAction("Trace Signal", lambda: self.trace_signal(wire))
            trace = self._trace if self._trace is not None and self._trace.has_line(wire) else None
            if trace is not None:
                for title, ends in (("Go to Source", trace.sources), ("Go to Destination", trace.destinations)):
                    if len(ends) == 1:
                        menu.addAction(f"{title}: {ends[0].path}", partial(self.go_to_block, ends[0].path))
                    elif ends:
                        sub = menu.addMenu(title)
                        for e in ends:
                            sub.addAction(str(e), partial(self.go_to_block, e.path))
                menu.addAction(self.act_clear_trace)
            menu.addSeparator()
            menu.addAction("Name Signal…", lambda: self.name_signal(wire))
            menu.addAction("Delete Wire", lambda: self.editor.delete([], [wire]))
            if wire.meta.get("points"):
                menu.addAction(
                    "Reset Route",
                    lambda: self.editor.set_wire_points([(wire, wire.meta.get("points"), None)], "Reset route"),
                )
        else:
            menu.addAction(self.act_paste)
            menu.addAction(self.act_select_all)
            menu.addSeparator()
            menu.addActions([self.act_layout, self.act_fit])
            if self.diagram_model.diagram.parent is not None:
                menu.addAction(self.act_up)
        return menu

    def show_interface(self, target: Any = None) -> Any:
        """The interface of *target*: by default the selected subsystem or Model Reference, else the model."""
        from nervus.gui.views.interface_dialog import InterfaceDialog
        from nervus.interface import interface

        if target is None:
            subs = [b for b in self.scene.selected_blocks() if getattr(b, "system", None) is not None]
            target = subs[0] if subs else self.diagram_model.root
        dialog = InterfaceDialog(interface(target), self)
        dialog.show()
        return dialog

    def profile_run(self) -> bool:
        """Run the model and show where the time goes (Simulation ▸ Profile Run)."""
        started = self.simulation.run(profile=True)
        if started:
            self.status_label.setText("Profiling: the blocks are timed while the model runs (a normal, not "
                                      "accelerated run)")  # fmt: skip
        return started

    def _show_profile(self, profile: Any) -> Any:
        from nervus.gui.views.profile_dialog import ProfileDialog

        dialog = ProfileDialog(profile, self.go_to_block, self)
        dialog.show()
        self._profile_dialog = dialog
        return dialog

    def _show_display_values(self, result: Any) -> None:
        """Display blocks show the newest value of their input (while the simulation runs, and after)."""
        if result is None:
            return
        changed = False
        for path, b in self.diagram_model.root.walk():
            if b.type_id != "sinks.display":
                continue
            try:
                values = result.inputs(path)[0]
            except (KeyError, IndexError):
                continue
            if len(values):
                b.shown = b.text(values[-1])  # type: ignore[attr-defined]
                changed = True
        if changed:
            for item in self.scene.blocks.values():
                if item.block.type_id == "sinks.display":
                    item.update()

    # ------------------------------------------------------------------ signal tracing

    def trace_signal(self, wire: Connection) -> Any:
        """Highlight the signal on *wire*: its lines and the blocks it passes, in every subsystem (View ▸ Trace
        Signal). Returns the :class:`nervus.trace.Trace`."""
        from nervus.trace import trace_signal

        self._trace_start = wire
        self._trace = trace_signal(wire)
        self.scene.set_trace(self._trace)
        self.act_clear_trace.setEnabled(True)
        self.status_label.setText(f"Signal trace: {self._trace.summary()} (View ▸ Clear Signal Trace removes it)")
        return self._trace

    def trace_selected(self) -> None:
        wires = self.scene.selected_connections()
        if not wires:
            self.status_label.setText("Select a line first, then View ▸ Trace Signal (or right-click the line)")
            return
        self.trace_signal(wires[0])

    def clear_trace(self) -> None:
        self._trace = self._trace_start = None
        self.scene.set_trace(None)
        self.act_clear_trace.setEnabled(False)

    def _retrace(self) -> None:
        """The model changed: trace again from the same line (gone: no trace)."""
        start = self._trace_start
        if start is None:
            return
        d = start.src.diagram
        if d is None or not any(c is start for c in d.connections) or d.root is not self.diagram_model.root:
            self.clear_trace()
            return
        from nervus.trace import trace_signal

        self._trace = trace_signal(start)
        self.scene.set_trace(self._trace)

    def go_to_block(self, path: str) -> None:
        """Show the subsystem a block is in and select it (Go to Source / Destination of a traced signal)."""
        self._highlight((path,))

    def link_requirements(self, block: Block, ids: list[str] | None = None) -> bool:
        """Choose the requirements a block implements (right-click ▸ Requirements…)."""
        if ids is None:
            reqs = self.diagram_model.root.requirements
            dlg = LinkRequirementsDialog(block, list(reqs), {r.id: r.title for r in reqs.items}, self)
            if dlg.exec() != LinkRequirementsDialog.DialogCode.Accepted:
                return False
            ids = dlg.chosen()
        return self.editor.link_requirements(block, ids)

    def name_signal(self, wire: Connection, name: str | None = None) -> bool:
        """Name the signal on a wire (its source output); offers the data dictionary's names."""
        from nervus.core.dictionary import signal_names

        if name is None:
            current = signal_names(wire.src).get(wire.src_port, "")
            choices = [current, *[n for n in self.diagram_model.root.signals if n != current]]
            name, ok = QInputDialog.getItem(
                self, "Name Signal", f"Signal name of {wire.src.name} output {wire.src_port + 1}\n"
                "(a data dictionary object of that name sets its type, unit and range; empty: no name):",
                choices, 0, True,
            )  # fmt: skip
            if not ok:
                return False
        return self.editor.name_signal(wire.src, wire.src_port, name)

    def flip_selection(self) -> None:
        self.editor.flip_blocks(self.scene.selected_blocks())

    def rotate_selection(self) -> None:
        self.editor.rotate_blocks(self.scene.selected_blocks())

    def reset_size_selection(self) -> None:
        for b in self.scene.selected_blocks():
            size = b.meta.get("size")
            if size is not None:
                self.editor.resize_block(b, list(size), None)

    def rename_block(self, block: Block) -> None:
        name, ok = QInputDialog.getText(self, "Rename block", "New name:", text=block.name)
        if ok and name.strip() and name.strip() != block.name:
            self.editor.rename(block, name.strip())

    def _block_activated(self, block: Block) -> None:
        if getattr(block, "system", None) is not None:
            self.diagram_model.enter(block)
        elif block.LOGS_INPUTS and block.type_id == "sinks.scope":
            self.open_scope(block)
        elif block.type_id == "charts.state_chart":
            self.open_chart_editor(block)
        elif block.type_id == "sources.signal_builder":
            self.open_signal_editor(block)
        else:
            self.properties_dock.show()
            self.properties_dock.raise_()

    def open_signal_editor(self, block: Block) -> SignalEditor:
        editor = SignalEditor(block, self.editor, self)
        editor.show()
        return editor

    def open_chart_editor(self, block: Block) -> ChartEditor:
        editor = ChartEditor(block, self.editor, self)
        editor.show()
        return editor

    # ------------------------------------------------------------------ help

    def search_help(self, query: str = "") -> HelpBrowser:
        """The Help window with the search field ready (and *query* searched)."""
        browser = self._help_browser()
        if query:
            browser.search.setText(query)
        browser.focus_search()
        return browser

    def _help_browser(self) -> HelpBrowser:
        if self._help is None:
            self._help = HelpBrowser(self)
        self._help.show()
        self._help.raise_()
        return self._help

    # ------------------------------------------------------------------ onboarding

    def open_windows(self) -> list[QWidget]:
        """Nervus's open windows: this one first, then the others (help, Welcome, Data Inspector, ...), also those
        that belong to this one (Qt's top-level widgets leave them out)."""
        others = [w for w in QApplication.allWidgets() if w is not self and w.isWindow() and w.isVisible()
                  and w.windowTitle()
                  and w.windowType() not in (Qt.WindowType.Popup, Qt.WindowType.ToolTip, Qt.WindowType.SplashScreen)]  # fmt: skip
        return [self, *sorted(others, key=lambda w: w.windowTitle().lower())]

    def bring_back(self, window: QWidget) -> None:
        """A window to the front, un-minimised and on a screen (dragged off one, or hidden by window tiling)."""
        if window.isMinimized():
            window.showNormal()
        window.show()
        screen = window.screen() or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            frame = window.frameGeometry()
            if not area.intersects(frame):  # off every screen: back to the middle of this one
                window.move(area.center() - frame.center() + frame.topLeft())
        window.raise_()
        window.activateWindow()

    def bring_all_to_front(self) -> None:
        for w in reversed(self.open_windows()):  # this window last: on top
            self.bring_back(w)

    def _fill_window_menu(self) -> None:
        m = self.window_menu
        m.clear()
        m.addAction("Minimise", self.showMinimized)
        m.addAction("Bring All to Front", self.bring_all_to_front)
        m.addSeparator()
        active = QApplication.activeWindow()
        for w in self.open_windows():
            act = m.addAction(w.windowTitle().replace("[*]", ""))
            act.triggered.connect(lambda _c=False, w=w: self.bring_back(w))
            act.setCheckable(True)
            act.setChecked(w is active)

    def show_welcome(self) -> WelcomeDialog:
        """The start window (non-modal, so the editor stays usable behind it); the one already open, if it is."""
        if self._welcome is not None:
            try:
                self.bring_back(self._welcome)
                return self._welcome
            except RuntimeError:  # closed: deleted with WA_DeleteOnClose
                self._welcome = None
        dlg = WelcomeDialog(self.qsettings, self.files.recent_files(), self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.firstModelRequested.connect(self.start_first_tutorial)
        dlg.tourRequested.connect(self.start_tour)
        dlg.newModelRequested.connect(self.new_file)
        dlg.openRequested.connect(self.open_file)
        dlg.exampleRequested.connect(self.open_example_with_tutorial)
        dlg.recentRequested.connect(self._open_path)
        dlg.tutorialsRequested.connect(lambda: self._help_browser().show_page("page:tutorials"))
        dlg.driveRequested.connect(self.show_obd)
        dlg.logRequested.connect(lambda: self.show_inspector().open_log())
        dlg.canRequested.connect(self.show_can_monitor)
        dlg.ecuRequested.connect(self.show_calibration)
        dlg.destroyed.connect(lambda _o=None: setattr(self, "_welcome", None))
        dlg.show()
        self._welcome = dlg
        return dlg

    def start_tour(self) -> EditorTour:
        tour = EditorTour(self, editor_stops(self))
        tour.start()
        self._tour = tour
        return tour

    def start_first_tutorial(self) -> None:
        """An empty model, with the first tutorial open beside it."""
        if not self._confirm_discard():
            return
        self.files.new()
        self._help_browser().show_page("page:tutorial_first_model")
        self.status_label.setText("Follow the tutorial in the help window: start by adding the 8 blocks of step 1.")

    def open_example_with_tutorial(self, model: Path, help_page: str) -> None:
        self.open_example(model)
        if model.suffix == ".nervplot" or (
            self.diagram_model.file_path is not None and self.diagram_model.file_path.resolve() == model.resolve()
        ):
            self._help_browser().show_page(f"page:{help_page}")

    def show_help(self) -> None:
        self._help_browser().show_page("page:getting_started")

    def show_help_for_type(self, type_id: str) -> None:
        self._help_browser().show_block(type_id)

    def show_block_help(self) -> None:
        blocks = self.scene.selected_blocks()
        type_id = blocks[0].type_id if blocks else self.library.selected_type()
        if type_id and self.library.selected_is_component() and not blocks:
            type_id = "ports.subsystem"
        if type_id:
            self.show_help_for_type(type_id)
        else:
            self.show_help()

    def about(self) -> AboutDialog:
        dlg = AboutDialog(self)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ lifecycle

    def _restore_layout(self) -> None:
        geo = self.qsettings.value("geometry")
        state = self.qsettings.value("windowState")
        if geo is not None:
            self.restoreGeometry(geo)
        if state is not None:
            self.restoreState(state)

    def close_tools(self) -> bool:
        """Close the windows that talk to a car, an ECU or a bus (each disconnects, stops sending and closes its
        recording). False if one refuses: a flash running in the Diagnostics window must not be cut off."""
        from nervus.gui.views.obd_dialog import ObdRecordDialog

        tools: list[QWidget] = [t for t in (getattr(self, n, None) for n in ("_uds", "_calibration", "_can_monitor"))
                                if t is not None]  # fmt: skip
        tools += self.findChildren(ObdRecordDialog)
        for tool in tools:
            try:
                if not tool.close():
                    tool.show()
                    tool.raise_()
                    return False
            except RuntimeError:  # deleted already
                continue
        return True

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        if not self.close_tools():  # quitting would cut off what it is doing (a flash, say)
            self.status_label.setText("A tool window is busy (a flash?): Nervus stays open until it has finished.")
            event.ignore()
            return
        self.autosave.finish()  # saved or discarded: nothing to offer at the next start
        self.simulation.stop()
        self.simulation.wait(5000)
        self.tests.stop()
        self.tests.wait(5000)
        self.qsettings.setValue("geometry", self.saveGeometry())
        self.qsettings.setValue("windowState", self.saveState())
        for w in self.scopes.values():
            w.close()
        self._close_all_scopes()
        event.accept()


def sample_time_colors(rates: list[Any]) -> dict[Any, str]:
    """Colour per sample time for View → Sample Time Colours: discrete rates fastest first, then continuous
    (the normal wire colour, so not listed) and constant."""
    series = current_theme().series
    order = (1, 2, 0, 3, 5, 6, 7)  # orange, green, blue, amber, ...
    colors: dict[Any, str] = {r: series[order[k % len(order)]] for k, r in enumerate(rates)}
    colors["constant"] = series[4]
    return colors
