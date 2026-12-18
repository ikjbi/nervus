"""Buses in the editor: Choose… lists the names on the bus, and the ticked ones become the selector's outputs."""

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QListWidget, QPushButton

from tests.gui.user import User


def test_choose_the_elements_of_a_bus(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    user = User(qtbot, window)
    ed = window.editor
    bus = ed.add_block("routing.bus_creator", QPointF(150, 0))
    user.set_param(bus, "elements", "rpm, speed, coolant_temp")
    for k in range(3):
        user.wire(ed.add_block("sources.constant", QPointF(0, 60 * k)), bus, k + 1)
    sel = ed.add_block("routing.bus_selector", QPointF(300, 0))
    user.wire(bus, sel)
    user.select(sel)
    seen: list[str] = []

    def tick() -> None:
        dialog = QApplication.activeModalWidget()
        listing = dialog.findChild(QListWidget)
        seen.extend(listing.item(k).text() for k in range(listing.count()))
        for k in (0, 2):
            listing.item(k).setCheckState(Qt.CheckState.Checked)
        listing.item(seen.index("rpm")).setCheckState(Qt.CheckState.Checked)
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()

    QTimer.singleShot(200, tick)
    choose = next(b for b in window.properties._editors["elements"].findChildren(QPushButton) if b.text() == "Choose…")
    choose.click()
    assert seen == ["rpm", "speed", "coolant_temp"]
    assert sel.params["elements"] == "rpm, coolant_temp"
    assert sel.num_outputs() == 2
