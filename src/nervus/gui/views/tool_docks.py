"""The tool windows (Data Inspector, Diagnostics, Calibration, CAN Monitor) as tabs docked in the main window, and
named layouts of them (View → Tools in This Window, View → Layouts).

A tool is the same widget either way: docked, it sits in a :class:`ToolDock` (which can be dragged to another side,
tabbed with the others, or floated as its own window again); not docked, it is a window of its own. Closing the
dock closes the tool as closing its window does (the Diagnostics window disconnects, the CAN Monitor stops)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QDockWidget, QMainWindow, QWidget

TOOLS = {
    "inspector": "Data Inspector",
    "uds": "Diagnostics",
    "calibration": "Calibration",
    "can_monitor": "CAN Monitor",
}
"""The tools that can be docked, by the name used in saved layouts."""

DOCKED_KEY = "toolsDocked"
LAYOUTS_KEY = "layouts"


class ToolDock(QDockWidget):
    """A dock that holds one tool window (see the module docs)."""

    def __init__(self, name: str, tool: QWidget, parent: QMainWindow) -> None:
        super().__init__(tool.windowTitle() or TOOLS.get(name, name), parent)
        self.name = name
        self.setObjectName(f"tool-{name}")
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        tool.setWindowFlags(Qt.WindowType.Widget)
        self.setWidget(tool)
        tool.windowTitleChanged.connect(self.setWindowTitle)
        tool.installEventFilter(self)

    def closeEvent(self, event: Any) -> None:
        tool = self.widget()
        if tool is not None and not tool.close():  # the tool may refuse (a flash in progress)
            event.ignore()
            return
        super().closeEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.widget() and event.type() == QEvent.Type.Close:
            QTimer.singleShot(0, self._follow_tool)  # the tool closed itself (or was closed): so does the dock
        return False

    def _follow_tool(self) -> None:
        tool = self.widget()
        if tool is not None and tool.isHidden() and self.isVisible():
            self.hide()

    def release(self) -> QWidget:
        """Take the tool out (it becomes a window of its own again); the dock is deleted."""
        tool = self.widget()
        tool.removeEventFilter(self)
        tool.windowTitleChanged.disconnect(self.setWindowTitle)
        visible = self.isVisible() and not tool.isHidden()
        main = self.parentWidget()
        tool.setParent(main, Qt.WindowType.Window)
        if visible:
            tool.show()
        if isinstance(main, QMainWindow):
            main.removeDockWidget(self)
        self.deleteLater()
        return tool


class ToolDocking:
    """The main window's tools, docked or not, and the saved layouts. *window* is the main window and *settings*
    its QSettings."""

    def __init__(self, window: QMainWindow, settings: Any) -> None:
        self.window, self.settings = window, settings
        self.docks: dict[str, ToolDock] = {}
        self.tools: dict[str, QWidget] = {}

    @property
    def docked(self) -> bool:
        return bool(self.settings.value(DOCKED_KEY, False, type=bool))

    def present(self, name: str, tool: QWidget) -> None:
        """Show a tool: as a tab in the main window when tools are docked, otherwise as its own window."""
        self.tools[name] = tool
        from nervus.gui.views.tool_context import ToolContext

        ToolContext.watch(tool)  # a click anywhere in it makes it the active part (the menus follow)
        if not self.docked:
            tool.show()
            tool.raise_()
            return
        dock = self.docks.get(name)
        if dock is None:
            dock = ToolDock(name, tool, self.window)
            self.docks[name] = dock
            if not self.window.restoreDockWidget(dock):  # placed where it was last time, else tabbed with the others
                others = [d for d in self.docks.values() if d is not dock and not d.isFloating()]
                if others:
                    self.window.tabifyDockWidget(others[0], dock)
                else:
                    self.window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
                    self.window.resizeDocks([dock], [int(self.window.width() * 0.6)], Qt.Orientation.Horizontal)
        tool.show()
        dock.show()
        dock.raise_()

    def set_docked(self, on: bool) -> None:
        """Dock every open tool (or undock them all) and remember the choice."""
        self.settings.setValue(DOCKED_KEY, bool(on))
        if on:
            for name, tool in list(self.tools.items()):
                if name not in self.docks and tool.isVisible():
                    self.present(name, tool)
        else:
            for name in list(self.docks):
                self.docks.pop(name).release()

    def is_open(self, name: str) -> bool:
        tool = self.tools.get(name)
        if tool is None or tool.isHidden():
            return False
        dock = self.docks.get(name)
        return dock is None or not dock.isHidden()

    # ------------------------------------------------------------------ named layouts

    def layout_names(self) -> list[str]:
        layouts = self.settings.value(LAYOUTS_KEY, {}) or {}
        return sorted(layouts) if isinstance(layouts, dict) else []

    def save_layout(self, name: str) -> None:
        """Remember which tools are open, docked or not, and where everything is, under *name*."""
        layouts = dict(self.settings.value(LAYOUTS_KEY, {}) or {})
        layouts[name] = {
            "docked": self.docked,
            "tools": [n for n in TOOLS if self.is_open(n)],
            "state": bytes(self.window.saveState().data()),
            "geometry": bytes(self.window.saveGeometry().data()),
        }
        self.settings.setValue(LAYOUTS_KEY, layouts)

    def delete_layout(self, name: str) -> None:
        layouts = dict(self.settings.value(LAYOUTS_KEY, {}) or {})
        layouts.pop(name, None)
        self.settings.setValue(LAYOUTS_KEY, layouts)

    def layout(self, name: str) -> dict[str, Any] | None:
        layouts = self.settings.value(LAYOUTS_KEY, {}) or {}
        found = layouts.get(name) if isinstance(layouts, dict) else None
        return found if isinstance(found, dict) else None
