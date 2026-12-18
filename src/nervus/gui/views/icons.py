"""Icons for the toolbar, the menus and the block library: Lucide icons (https://lucide.dev, ISC licence, the SVG
files in ``gui/resources/icons``), tinted in the colour of their category for the current theme.

Colour says what a command belongs to, as an accent beside its text (the text keeps the normal colours):

============ ================================================================
neutral      files, editing, the view, help
simulation   running a model, its settings, the signal blocks (blue)
inspector    the Data Inspector and Scopes (teal)
analysis     linear analysis, sweeps, the Model Advisor (orange)
obd          OBD-II, UDS, drive logs, CAN and diagnostics (dark green)
calibration  calibration over XCP/CCP, A2L files (amber)
simulink     Simulink import and Stateflow (purple)
code         C code, FMUs, boards (slate)
physical     electrical, rotational, hydraulic and thermal networks (rose)
============ ================================================================

Green and red stay for Run and Stop (and for errors), so OBD/CAN is a darker green than Run.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from nervus.gui.theme import current_theme

FOLDER = Path(__file__).resolve().parents[1] / "resources" / "icons"

CATEGORY_COLORS: dict[str, tuple[str, str]] = {
    "simulation": ("#2563eb", "#60a5fa"),
    "inspector": ("#0e7490", "#22d3ee"),
    "analysis": ("#c2410c", "#fb923c"),
    "obd": ("#166534", "#4ade80"),
    "calibration": ("#b45309", "#fbbf24"),
    "simulink": ("#7c3aed", "#a78bfa"),
    "code": ("#475569", "#94a3b8"),
    "physical": ("#be185d", "#f472b6"),
}
"""Category → (colour in the light theme, colour in the dark theme)."""

ICONS: dict[str, tuple[str, str]] = {
    # the toolbar
    "run": ("play", "run"),
    "stop": ("square", "stop"),
    "settings": ("settings", ""),
    "new": ("file-plus", ""),
    "open": ("folder-open", ""),
    "save": ("save", ""),
    "undo": ("undo-2", ""),
    "redo": ("redo-2", ""),
    "fit": ("scan", ""),
    "help": ("circle-help", ""),
    # File
    "examples": ("book-open", ""),
    "templates": ("layout-template", ""),
    "recent": ("history", ""),
    "save_as": ("save-all", ""),
    "import_simulink": ("import", "simulink"),
    "import_spice": ("file-input", "physical"),
    "export_spice": ("file-output", "physical"),
    "add_library": ("library", ""),
    "refresh_links": ("refresh-cw", ""),
    "quit": ("log-out", ""),
    # Edit
    "cut": ("scissors", ""),
    "copy": ("copy", ""),
    "paste": ("clipboard-paste", ""),
    "delete": ("trash-2", ""),
    "select_all": ("square-dashed-mouse-pointer", ""),
    "create_subsystem": ("group", ""),
    "flip": ("flip-horizontal-2", ""),
    "rotate": ("rotate-cw", ""),
    "reset_size": ("scaling", ""),
    "save_to_library": ("bookmark-plus", ""),
    "layout": ("network", ""),
    # View
    "zoom_in": ("zoom-in", ""),
    "zoom_out": ("zoom-out", ""),
    "up": ("arrow-up", ""),
    "trace": ("waypoints", ""),
    "clear_trace": ("eraser", ""),
    "types": ("type", ""),
    "widths": ("arrow-left-right", ""),
    "rates": ("palette", ""),
    "library": ("library", ""),
    "properties": ("sliders-horizontal", ""),
    "diagnostics": ("stethoscope", ""),
    "workspace": ("variable", ""),
    "dictionary": ("book-a", ""),
    "tests": ("flask-conical", "simulation"),
    "requirements": ("list-checks", ""),
    "console": ("terminal", ""),
    "tune": ("sliders-vertical", "simulation"),
    "dock_tools": ("app-window", ""),
    "layouts": ("layout-dashboard", ""),
    "preferences": ("settings", ""),
    "theme": ("sun-moon", ""),
    # Simulation
    "run_tests": ("flask-conical", "simulation"),
    "inspector": ("chart-line", "inspector"),
    "all_scopes": ("layout-panel-top", "inspector"),
    "sim_settings": ("timer", "simulation"),
    # Analysis
    "analysis": ("activity", "analysis"),
    "sweep": ("chart-scatter", "analysis"),
    "advisor": ("lightbulb", "analysis"),
    # Tools
    "calibration": ("gauge", "calibration"),
    "obd": ("car", "obd"),
    "uds": ("wrench", "obd"),
    "open_log": ("scroll-text", "obd"),
    "drives": ("map", "obd"),
    "can_monitor": ("network", "obd"),
    "can_trace": ("list", "obd"),
    # Code
    "codegen": ("code", "code"),
    "export_fmu": ("package", "code"),
    "board": ("cpu", "code"),
    # Help
    "welcome": ("house", ""),
    "tour": ("compass", ""),
    "search_help": ("search", ""),
    "block_help": ("info", ""),
    "palette": ("command", ""),
    "whats_new": ("sparkles", ""),
    "profile": ("gauge", ""),
    "interface": ("plug", "code"),
    "updates": ("download", ""),
    "crash_log": ("bug", ""),
    "about": ("info", ""),
}
"""Icon name → (Lucide file, category; "" = neutral)."""

LIBRARY_CATEGORIES: dict[str, tuple[str, str]] = {
    "Sources": ("audio-waveform", "simulation"),
    "Sinks": ("monitor", "simulation"),
    "Continuous": ("spline", "simulation"),
    "Discrete": ("chart-no-axes-column", "simulation"),
    "Math Operations": ("calculator", "simulation"),
    "Logic and Bit Operations": ("binary", "simulation"),
    "Lookup Tables": ("table", "simulation"),
    "Signal Routing": ("split", "simulation"),
    "Signal Attributes": ("tag", "simulation"),
    "Discontinuities": ("minimize-2", "simulation"),
    "Control": ("crosshair", "simulation"),
    "Sensors & Actuators": ("radar", "simulation"),
    "Ports & Subsystems": ("boxes", "simulation"),
    "State Machines": ("workflow", "simulink"),
    "User-Defined": ("code", "code"),
    "CAN": ("network", "obd"),
    "Diagnostics": ("stethoscope", "obd"),
    "Electrical": ("zap", "physical"),
    "Automotive Electrics": ("car-front", "physical"),
    "Semiconductors": ("cpu", "physical"),
    "Rotational": ("cog", "physical"),
    "Hydraulic": ("droplets", "physical"),
    "Thermal": ("thermometer", "physical"),
}
"""Block library category → (Lucide file, category of its colour)."""


def category_color(category: str) -> QColor:
    """The colour of *category* in the current theme ("" and unknown: the secondary text colour)."""
    t = current_theme()
    if category == "run":
        return QColor("#1baf7a")
    if category == "stop":
        return t.color("error")
    pair = CATEGORY_COLORS.get(category)
    if pair is None:
        return t.color("text_secondary")
    return QColor(pair[1] if t.name == "dark" else pair[0])


@cache
def _svg(file: str) -> str:
    return (FOLDER / f"{file}.svg").read_text(encoding="utf-8")


def lucide(file: str, color: QColor) -> QIcon:
    """The Lucide icon *file* drawn in *color*, sharp at the usual sizes."""
    svg = _svg(file).replace("currentColor", color.name())
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    out = QIcon()
    for size in (16, 20, 24, 32, 48, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
        out.addPixmap(pm)
    return out


def icon(name: str) -> QIcon:
    """The icon *name* (a key of :data:`ICONS`) in its category's colour for the current theme."""
    file, category = ICONS[name]
    return lucide(file, category_color(category))


def library_icon(category: str) -> QIcon | None:
    """The icon of a block library category (None for one without)."""
    if category not in LIBRARY_CATEGORIES:
        return None
    file, cat = LIBRARY_CATEGORIES[category]
    return lucide(file, category_color(cat))
