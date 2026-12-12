"""A user at the editor: types, clicks and drags as a person following a tutorial does, through the widgets.

The tutorial tests (``test_tutorials.py``) use it so a step that works only from Python, or crashes when a value
is typed into a field, fails there and not in the user's hands.
"""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLineEdit,
    QPushButton,
    QToolBar,
    QTreeWidgetItemIterator,
    QWidget,
)

from nervus.core.block import Block
from nervus.gui.models.simulation_model import SimulationState

LEFT = Qt.MouseButton.LeftButton
NO_KEYS = Qt.KeyboardModifier.NoModifier


class User:
    def __init__(self, qtbot: Any, window: Any) -> None:
        self.bot = qtbot
        self.w = window

    # ------------------------------------------------------------------ typing

    def type_into(self, edit: QLineEdit, text: str) -> None:
        """Click into the field, select what is there, type *text* and press Enter."""
        QTest.mouseClick(edit, LEFT)
        edit.selectAll()
        QTest.keyClicks(edit, text)
        QTest.keyClick(edit, Qt.Key.Key_Return)
        if shiboken6.isValid(edit):  # the panel may have rebuilt itself on Enter
            edit.clearFocus()  # leaving the field finishes the edit once more: it must change nothing

    def choose(self, combo: QComboBox, text: str) -> None:
        """Open the list and pick *text*."""
        index = combo.findText(text)
        assert index >= 0, f"{text!r} is not in the list ({[combo.itemText(i) for i in range(combo.count())]})"
        combo.setFocus()
        combo.showPopup()
        view = combo.view()
        view.setCurrentIndex(view.model().index(index, 0))
        QTest.keyClick(view, Qt.Key.Key_Return)

    @staticmethod
    def _double_click_at(widget: QWidget, pos: QPoint) -> None:
        """Press, release, then the double-click: Qt's views act on the second click of the pair."""
        QTest.mouseClick(widget, LEFT, NO_KEYS, pos)
        QTest.mouseDClick(widget, LEFT, NO_KEYS, pos)

    def click(self, button: QAbstractButton) -> None:
        assert button.isEnabled(), f"{button.text()!r} is disabled"
        QTest.mouseClick(button, LEFT)

    def toolbar(self, action: Any) -> None:
        """Press the toolbar button of *action*."""
        for bar in self.w.findChildren(QToolBar):
            button = bar.widgetForAction(action)
            if button is not None and button.isVisible():
                self.click(button)
                return
        action.trigger()  # a menu-only command

    def in_dialog(self, fill: Any, kind: type | None = None, wait: float = 5.0) -> None:
        """Run ``fill(dialog)`` on the next dialog (of class *kind*) when it opens; its own event loop is running
        then. If none shows up within *wait* seconds, every modal dialog is closed, so the test fails instead of
        waiting for ever."""
        import time

        from PySide6.QtWidgets import QDialog

        end = time.monotonic() + wait

        def later() -> None:
            found = [w for w in QApplication.topLevelWidgets()
                     if isinstance(w, kind or QDialog) and w.isVisible()]  # fmt: skip
            if found:
                fill(found[0])
            elif time.monotonic() < end:
                QTimer.singleShot(20, later)
            else:
                for w in QApplication.topLevelWidgets():
                    if isinstance(w, QDialog) and w.isVisible():
                        w.reject()

        QTimer.singleShot(0, later)

    # ------------------------------------------------------------------ the canvas

    def _viewport_point(self, scene_pos: QPointF) -> QPoint:
        self.w.view.ensureVisible(scene_pos.x() - 5, scene_pos.y() - 5, 10, 10, 40, 40)
        return self.w.view.mapFromScene(scene_pos)

    def _item(self, block: Block) -> Any:
        item = self.w.scene._item(block)
        assert item is not None, f"{block.name} is not on the canvas"
        return item

    def block(self, name: str) -> Block:
        return self.w.diagram_model.diagram.block(name)

    def add_block(self, search: str, label: str, name: str) -> Block:
        """Search the library for *search*, double-click the block called *label*, and name it *name*."""
        lib = self.w.library
        lib.search.setFocus()
        lib.search.selectAll()
        QTest.keyClicks(lib.search, search)
        found = None
        it = QTreeWidgetItemIterator(lib.tree)
        while it.value() is not None:
            item = it.value()
            if not item.isHidden() and item.childCount() == 0 and item.text(0) == label:
                found = item
                break
            it += 1
        assert found is not None, f"no {label!r} in the library when searching for {search!r}"
        lib.tree.scrollToItem(found)
        before = {id(b) for b in self.w.diagram_model.diagram.blocks}
        self._double_click_at(lib.tree.viewport(), lib.tree.visualItemRect(found).center())
        added = [b for b in self.w.diagram_model.diagram.blocks if id(b) not in before]
        assert len(added) == 1, f"double-clicking {label!r} added {len(added)} blocks"
        self.select(added[0])
        self.type_into(self.w.properties._editors["__name__"], name)
        assert added[0].name == name
        return added[0]

    def select(self, block: Block) -> None:
        """Click the block (its middle)."""
        item = self._item(block)
        QTest.mouseClick(self.w.view.viewport(), LEFT, NO_KEYS, self._viewport_point(item.sceneBoundingRect().center()))
        assert self.w.scene.selected_blocks() == [block], f"clicking {block.name} did not select it"
        QApplication.processEvents()  # the Properties panel shows the block's fields

    def double_click(self, block: Block) -> None:
        item = self._item(block)
        self._double_click_at(self.w.view.viewport(), self._viewport_point(item.sceneBoundingRect().center()))

    def _drag(self, start: QPointF, end: QPointF) -> None:
        port = self.w.view.viewport()
        a, b = self._viewport_point(start), self._viewport_point(end)
        a = self.w.view.mapFromScene(start)  # ensureVisible for *end* may have scrolled
        QTest.mousePress(port, LEFT, NO_KEYS, a)
        for k in range(1, 6):
            QTest.mouseMove(port, a + (b - a) * (k / 5))
        QTest.mouseRelease(port, LEFT, NO_KEYS, b)

    def move(self, block: Block, x: float, y: float) -> None:
        """Drag the block so its top left corner is at (x, y)."""
        item = self._item(block)
        grab = item.sceneBoundingRect().center()
        self.select(block)
        self._drag(grab, grab + QPointF(x, y) - item.pos())
        assert abs(item.pos().x() - x) <= 20 and abs(item.pos().y() - y) <= 20, f"{block.name} at {item.pos()}"

    def wire(self, src: Block, dst: Block, dst_port: int = 1, src_port: int = 1) -> None:
        """Drag from *src*'s output *src_port* to *dst*'s input *dst_port* (counted from 1, as in the tutorials)."""
        start = self._item(src).out_ports[src_port - 1].scene_anchor()
        end = self._item(dst).in_ports[dst_port - 1].scene_anchor()
        count = len(self.w.diagram_model.diagram.connections)
        self._drag(start, end)
        new = self.w.diagram_model.diagram.connections
        assert len(new) == count + 1, f"dragging {src.name} → {dst.name} input {dst_port} made no wire"
        c = new[-1]
        assert (c.src.name, c.src_port, c.dst.name, c.dst_port) == (src.name, src_port - 1, dst.name, dst_port - 1)

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = NO_KEYS) -> None:
        self.w.view.setFocus()
        QTest.keyClick(self.w.view, key, modifiers)

    # ------------------------------------------------------------------ the panels

    def set_param(self, block: Block, name: str, text: str) -> None:
        """Select the block and type *text* into its parameter *name* in the Properties panel."""
        self.select(block)
        editor: QWidget = self.w.properties._editors[name]
        if isinstance(editor, QComboBox) and not editor.isEditable():
            self.choose(editor, text)
        elif isinstance(editor, QComboBox):
            self.type_into(editor.lineEdit(), text)
        elif isinstance(editor, QLineEdit):
            self.type_into(editor, text)
        else:
            spin = editor
            spin.setFocus()
            spin.selectAll()  # type: ignore[attr-defined]
            QTest.keyClicks(spin, text)
            QTest.keyClick(spin, Qt.Key.Key_Return)
        error = self.w.properties.error
        assert not (error.isVisible() and error.text()), f"{block.name}.{name} = {text!r}: {error.text()}"

    def click_symbol(self, block: Block, name: str, index: int) -> None:
        """Select the block and click the button of input *index* (1-based) of its parameter *name* (Sum's signs):
        it switches to the next allowed character."""
        self.select(block)
        buttons = self.w.properties._editors[name].findChildren(QPushButton)
        QTest.mouseClick(buttons[index - 1], Qt.MouseButton.LeftButton)

    def edit_cell(self, table: Any, row: int, column: int, text: str) -> None:
        """Double-click the cell, type *text* and press Enter."""
        table.scrollToItem(table.item(row, column))
        rect = table.visualItemRect(table.item(row, column))
        self._double_click_at(table.viewport(), rect.center())
        editors = [e for e in table.viewport().findChildren(QLineEdit) if e.isVisible()]
        assert len(editors) == 1, f"double-clicking the cell opened {len(editors)} editors"
        editor = editors[0]
        editor.selectAll()
        QTest.keyClicks(editor, text)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.bot.waitUntil(lambda: table.state() != table.State.EditingState, timeout=2000)  # Qt commits it queued

    def add_variable(self, name: str, value: str, unit: str = "") -> None:
        """Model Workspace tab ▸ Add, then fill in the row."""
        panel = self.w.workspace_panel
        self.w.workspace_dock.show()
        self.w.workspace_dock.raise_()
        self.click(panel.add_button)
        editors = [e for e in panel.table.viewport().findChildren(QLineEdit) if e.isVisible()]
        if editors:  # the new name's cell opens for editing
            QTest.keyClick(editors[0], Qt.Key.Key_Escape)
            self.bot.waitUntil(lambda: panel.table.state() != panel.table.State.EditingState, timeout=2000)
        row = panel.table.currentRow()
        self.edit_cell(panel.table, row, 0, name)
        row = self.variable_row(name)
        self.edit_cell(panel.table, row, 1, value)
        if unit:
            self.edit_cell(panel.table, row, 2, unit)

    def variable_row(self, name: str) -> int:
        table = self.w.workspace_panel.table
        rows = [r for r in range(table.rowCount()) if table.item(r, 0).text() == name]
        assert rows, f"no variable {name} in the Model Workspace"
        return rows[0]

    def set_variable(self, name: str, value: str) -> None:
        self.edit_cell(self.w.workspace_panel.table, self.variable_row(name), 1, value)

    # ------------------------------------------------------------------ running

    def run(self, timeout: int = 60_000) -> Any:
        """Press ▶ and wait for the result."""
        model = self.w.sim_model
        runs = len(model.runs)
        self.toolbar(self.w.act_run)
        self.bot.waitUntil(lambda: (model.state is not SimulationState.RUNNING and len(model.runs) > runs)
                           or model.state is SimulationState.FAILED, timeout=timeout)  # fmt: skip
        assert model.state is SimulationState.FINISHED, f"the run failed: {model.error or self.w.status_label.text()}"
        return model.result
