"""View → Tools in This Window and View → Layouts: the tool windows as tabs in the main window."""

from __future__ import annotations


def test_tools_docked_as_tabs_and_back(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.tool_docks import ToolDock

    window.show()
    insp = window.show_inspector()
    assert insp.isWindow() and not window.tool_docking.docks  # a window of its own to begin with
    window.act_dock_tools.setChecked(True)
    dock = window.tool_docking.docks["inspector"]
    assert isinstance(dock, ToolDock) and dock.widget() is insp and not insp.isWindow() and dock.isVisible()
    uds = window.show_uds()
    assert window.tabifiedDockWidgets(dock) == [window.tool_docking.docks["uds"]]  # tabbed with the inspector
    uds.close()  # closing the tool closes its tab
    window.tool_docking.docks["uds"]._follow_tool()
    assert window.tool_docking.docks["uds"].isHidden() and not window.tool_docking.is_open("uds")
    assert window.show_uds() is uds and window.tool_docking.is_open("uds")  # and it comes back in its tab
    window.act_dock_tools.setChecked(False)
    assert not window.tool_docking.docks and insp.isWindow() and insp.isVisible() and uds.isWindow()
    window.qsettings.sync()
    assert window.qsettings.value("toolsDocked", type=bool) is False
    uds.close()


def test_named_layouts(window) -> None:  # type: ignore[no-untyped-def]
    window.show()
    window.act_dock_tools.setChecked(True)
    window.show_inspector()
    window.show_can_monitor()
    window.save_layout("Logs")
    assert window.tool_docking.layout_names() == ["Logs"]
    assert window.tool_docking.layout("Logs")["tools"] == ["inspector", "can_monitor"]
    window.tool_docking.docks["can_monitor"].close()
    window.show_calibration()
    assert window.apply_layout("Logs")
    assert window.tool_docking.is_open("can_monitor") and not window.tool_docking.is_open("calibration")
    window._fill_layouts_menu()
    chosen = next(a for a in window.layouts_menu.actions() if a.text() == "Logs")
    window.show_calibration()
    chosen.trigger()  # the menu goes back to the layout too
    assert not window.tool_docking.is_open("calibration")
    window.tool_docking.delete_layout("Logs")
    assert window.tool_docking.layout_names() == [] and not window.apply_layout("Logs")
    window.act_dock_tools.setChecked(False)
