"""The command palette (⌘K / Ctrl+K): type a few letters of any menu command and press Enter to run it, or search
the help for them (the last line)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QMenu, QVBoxLayout, QWidget


def menu_actions(menus: list[QMenu], path: str = "") -> list[tuple[str, QAction]]:
    """Every enabled command of these menus (and their submenus), as ("Tools ▸ CAN Monitor…", action)."""
    out: list[tuple[str, QAction]] = []
    for menu in menus:
        title = menu.title().replace("&", "")
        prefix = f"{path}{title} ▸ " if title else path
        for action in menu.actions():
            if action.isSeparator():
                continue
            sub = action.menu()
            if isinstance(sub, QMenu):
                out += menu_actions([sub], prefix)
            elif action.text():
                out.append((prefix + action.text().replace("&", ""), action))
    return out


def matches(text: str, query: str) -> bool:
    """Every word of the query is in the text (in any order, ignoring case): "can mon" finds "CAN Monitor…"."""
    low = text.lower()
    return all(word in low for word in query.lower().split())


class CommandPalette(QDialog):
    HELP = "help:"
    """Data of a help result: the query follows."""

    def __init__(self, actions: list[tuple[str, QAction]], parent: QWidget | None = None,
                 help_search: Callable[[str], Any] | None = None) -> None:  # fmt: skip
        """*help_search(query)* opens the help on a query: the list then ends with "Search the help for …"."""
        super().__init__(parent, Qt.WindowType.Popup)
        self.actions_ = actions
        self.help_search = help_search
        self.resize(560, 380)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Type a command: record, inspector, can monitor, preferences …")
        self.list = QListWidget()
        layout = QVBoxLayout(self)
        layout.addWidget(self.query)
        layout.addWidget(self.list, 1)
        self.query.textChanged.connect(self.filter)
        self.list.itemActivated.connect(lambda _i: self.run())
        self.query.installEventFilter(self)
        self.filter("")

    def filter(self, text: str) -> None:
        self.list.clear()
        for title, action in self.actions_:
            if action.isEnabled() and matches(title, text):
                item = QListWidgetItem(title + (f"    {action.shortcut().toString()}" if not action.shortcut().isEmpty()
                                                 else ""))  # fmt: skip
                item.setData(Qt.ItemDataRole.UserRole, title)
                self.list.addItem(item)
        if self.help_search is not None and text.strip():
            item = QListWidgetItem(f"🔍 Search the help for “{text.strip()}”")
            item.setData(Qt.ItemDataRole.UserRole, self.HELP + text.strip())
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj: object, event: object) -> bool:
        if obj is self.query and isinstance(event, QKeyEvent) and event.type() == QKeyEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if event.key() == Qt.Key.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run()
                return True
        return super().eventFilter(obj, event)  # type: ignore[arg-type]

    def run(self) -> str:
        """Run the selected command; returns its title."""
        item = self.list.currentItem()
        if item is None:
            return ""
        title = str(item.data(Qt.ItemDataRole.UserRole))
        if title.startswith(self.HELP) and self.help_search is not None:
            self.accept()
            self.help_search(title.removeprefix(self.HELP))
            return title
        action = next(a for t, a in self.actions_ if t == title)
        self.accept()
        action.trigger()
        return title
