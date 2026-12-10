"""The menus follow the active part of the application: the model editor or a tool (Data Inspector, ...)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtWidgets import QApplication

from nervus.gui.views.tool_context import EDITOR_ONLY


def _click(qtbot, widget) -> None:  # type: ignore[no-untyped-def]
    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
    QApplication.processEvents()


def test_a_tool_greys_out_the_editor_commands_and_gets_its_menu(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.editor.add_block("math.gain", QPointF(0, 0))
    assert window.tool_context.active is None and not window.tool_menu.menuAction().isVisible()
    assert window.act_cut.isEnabled() and window.act_undo.text() == "&Undo Add Gain"
    window.tool_docking.set_docked(True)
    inspector = window.show_inspector()
    _click(qtbot, inspector.area.viewport())  # a click deep inside the tool, which its parents also see
    assert window.tool_context.active == "inspector"
    assert not any(getattr(window, a).isEnabled() for a in EDITOR_ONLY)
    assert window.tool_menu.menuAction().isVisible() and window.tool_menu.title() == inspector.windowTitle()
    window._fill_tool_menu()
    groups = [a.text() for a in window.tool_menu.actions()]
    assert groups[:2] == ["History", "Plots"] and "Analyse" in groups  # the ribbon's groups
    # Undo acts on the Data Inspector, not on the model
    assert not window.act_undo.isEnabled()
    inspector.add_line(vertical=False, value=1.0, label="limit")
    window._refresh_undo()
    assert window.act_undo.isEnabled() and window.act_undo.text() == "&Undo"
    window.act_undo.trigger()
    assert not inspector.project.lines and window.editor.undo_stack.count() == 1  # the model kept its block
    # back in the editor: as before
    _click(qtbot, window.view.viewport())
    assert window.tool_context.active is None and not window.tool_menu.menuAction().isVisible()
    assert window.act_cut.isEnabled() and window.act_fit.isEnabled() and window.act_undo.text() == "&Undo Add Gain"
    assert not window.act_up.isEnabled()  # at the top level of the model


def test_a_tool_without_its_own_menu_offers_its_buttons(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    calibration = window.show_calibration()
    _click(qtbot, calibration)
    assert window.tool_context.active == "calibration"
    window._fill_tool_menu()
    texts = [a.text() for a in window.tool_menu.actions()]
    assert "Connect" in texts and "A2L file…" in texts
    assert all(any(c.isalnum() for c in t) for t in texts if t)  # no buttons that are only a symbol
    assert window.act_undo.text() == "&Undo" and not window.act_undo.isEnabled()  # its own undo: nothing yet
