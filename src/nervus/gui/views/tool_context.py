"""Which part of the application the user works in: the model editor, or one of the tools (Data Inspector,
Diagnostics, Calibration, CAN Monitor), docked or in a window of its own.

The main window follows it (:meth:`MainWindow._context_changed`): while a tool is active, the commands that only
act on the model editor (cut and paste of blocks, rotating, zooming the canvas, ...) are greyed out, Undo and Redo
act on the tool (where it has them), and a menu named after the tool offers its commands. The commands are disabled,
not hidden, so the menus keep their place.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractButton, QApplication, QDockWidget, QGroupBox, QMenu, QWidget

EDITOR_ONLY = (
    "act_cut", "act_copy", "act_paste", "act_delete", "act_select_all", "act_create_subsystem", "act_flip",
    "act_rotate", "act_reset_size", "act_save_to_library", "act_layout", "act_zoom_in", "act_zoom_out", "act_fit",
    "act_up", "act_types", "act_widths", "act_rates",
)  # fmt: skip
"""The main window's commands that act on the model editor only."""


class ToolContext(QObject):
    """Follows the active part of the application: ``None`` for the model editor, else a tool's name (see
    :data:`nervus.gui.views.tool_docks.TOOLS`). It follows the keyboard focus, which a click moves: a tool takes
    the focus itself when a click lands on a part of it that does not (see :meth:`watch`). A click in another window
    (a Scope, a dialog) leaves it as it is.

    No application-wide event filter: that would run Python for every event of the application."""

    changed = Signal(object)  # str | None
    acted = Signal()
    """While a tool is active, every moment or so: its undo state may have changed."""

    def __init__(self, window: Any) -> None:
        super().__init__(window)
        self.window = window
        self.active: str | None = None
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        app.focusChanged.connect(self._focus_changed)  # a method of this object: disconnected when it goes
        window.tabifiedDockWidgetActivated.connect(self.follow)
        self._poll = QTimer(self)
        self._poll.setInterval(400)
        self._poll.timeout.connect(self.acted)

    @staticmethod
    def watch(tool: QWidget) -> None:
        """Let *tool* take the focus on a click (Qt gives it to the nearest parent of the widget clicked that takes
        focus): a click on a label or a button (which take none on macOS) then makes the tool active too."""
        if tool.focusPolicy() == Qt.FocusPolicy.NoFocus:
            tool.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def _focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        self.follow(new)

    def tool(self) -> QWidget | None:
        """The active tool's widget (None in the editor)."""
        return None if self.active is None else self.window.tool_docking.tools.get(self.active)

    def part_of(self, widget: QWidget | None) -> tuple[bool, str | None]:
        """(whether *widget* belongs to the editor or a tool, which tool or None for the editor)."""
        tools = {id(t): name for name, t in self.window.tool_docking.tools.items()}
        w = widget
        while w is not None:
            if id(w) in tools:
                return True, tools[id(w)]
            if isinstance(w, QDockWidget) and getattr(w, "name", None) in self.window.tool_docking.tools:
                return True, w.name  # type: ignore[attr-defined]  # a tool's dock (its title bar or tab)
            if w is self.window:
                return True, None
            w = w.parentWidget()
        return False, None

    def follow(self, widget: QWidget | None) -> None:
        known, name = self.part_of(widget)
        if known and name != self.active:
            self.active = name
            if name is None:
                self._poll.stop()
            else:
                self._poll.start()
            self.changed.emit(name)


def fill_tool_menu(menu: QMenu, tool: QWidget) -> None:
    """The commands of *tool* in *menu*: its own (``fill_context_menu``), else its buttons as they are now (in their
    boxes' sections, top to bottom), each doing what clicking the button does."""
    menu.clear()
    own = getattr(tool, "fill_context_menu", None)
    if callable(own):
        own(menu)
        return
    buttons = [b for b in tool.findChildren(QAbstractButton)
               if b.isVisibleTo(tool) and b.window() is tool.window() and any(c.isalnum() for c in b.text())
               and (not b.isCheckable() or _is_toggle(b))]  # fmt: skip
    buttons.sort(key=lambda b: (b.mapTo(tool, b.rect().topLeft()).y() // 24, b.mapTo(tool, b.rect().topLeft()).x()))
    section = None
    for b in buttons:
        box = _box_of(b, tool)
        if box is not None and box.title() != section:
            section = box.title()
            menu.addSection(section.replace("&&", "&"))
        text = b.text().replace("&&", "&").replace(" ▾", "").strip()
        sub = b.menu() if hasattr(b, "menu") else None
        if sub is not None:
            sub.setTitle(text)
            menu.addMenu(sub)
            continue
        act = menu.addAction(text, b.click)
        act.setEnabled(b.isEnabled())
        act.setToolTip(b.toolTip())


def _is_toggle(b: QAbstractButton) -> bool:
    """A checkable push button that is a command (Record, Send periodically), not a check box or radio button."""
    from PySide6.QtWidgets import QPushButton

    return isinstance(b, QPushButton)


def _box_of(widget: QWidget, tool: QWidget) -> QGroupBox | None:
    w = widget.parentWidget()
    while w is not None and w is not tool:
        if isinstance(w, QGroupBox) and w.title():
            return w
        w = w.parentWidget()
    return None
