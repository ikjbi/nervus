"""Typing parameter values into the Properties panel, as in Tutorial 1."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFormLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QWidget

from nervus.core import Variable


def _field(panel, label: str, kind: type = QLineEdit):  # type: ignore[no-untyped-def]
    for form in panel.findChildren(QFormLayout):
        for r in range(form.rowCount()):
            lab = form.itemAt(r, QFormLayout.ItemRole.LabelRole)
            fld = form.itemAt(r, QFormLayout.ItemRole.FieldRole)
            if lab is None or fld is None or not isinstance(lab.widget(), QLabel):
                continue
            if lab.widget().text().split("[")[0].strip().rstrip(":") == label and isinstance(fld.widget(), kind):
                return fld.widget()
    return None


def test_pid_gains_from_the_workspace(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Enter in a field applies the value and rebuilds the panel; that used to crash the editor (the panel touched
    the field it had just deleted)."""
    root = window.diagram_model.root
    root.workspace.add(Variable("Kp", 300.0))
    root.workspace.add(Variable("Ki", 0.0))
    block = window.editor.add_block("control.pid", QPointF(0, 0))
    window.scene.select_blocks([block.name])
    for name, value in (("P", "Kp"), ("I", "Ki")):
        edit = _field(window.properties, name)
        assert edit is not None, [w.text() for w in window.properties.findChildren(QLabel)]
        edit.setFocus()
        edit.selectAll()
        QTest.keyClicks(edit, value)
        QTest.keyClick(edit, Qt.Key.Key_Return)
        qtbot.wait(10)
        assert block.param_source(name) == value
    assert window.properties.error.text() == ""


def test_field_help_says_what_to_write(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Clicking into a field shows what can be written in it; the tooltip says the same."""
    block = window.editor.add_block("math.sum", QPointF(0, 0))
    window.scene.select_blocks([block.name])
    edit = _field(window.properties, "signs", QWidget).findChild(QSpinBox)
    assert edit is not None and "+-" in edit.toolTip()
    window.activateWindow()
    edit.setFocus()
    qtbot.waitUntil(lambda: "subtracts the second" in window.properties.field_help.text(), timeout=2000)
    gain = window.editor.add_block("math.gain", QPointF(0, 100))
    window.scene.select_blocks([gain.name])
    edit = _field(window.properties, "gain")
    assert edit is not None and "workspace variable" in edit.toolTip()  # the general help for numbers


def test_sum_signs_by_count_and_buttons(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Sum's signs: the number of inputs in a box, and a button per input that switches between + and -."""
    block = window.editor.add_block("math.sum", QPointF(0, 0))
    window.scene.select_blocks([block.name])

    def editor():  # type: ignore[no-untyped-def]
        return _field(window.properties, "signs", QWidget)

    editor().findChild(QSpinBox).setValue(3)
    qtbot.waitUntil(lambda: block.params["signs"] == "+++")
    assert block.num_inputs() == 3
    buttons = editor().findChildren(QPushButton)
    assert [b.text() for b in buttons] == ["+", "+", "+"]
    buttons[1].click()
    qtbot.waitUntil(lambda: block.params["signs"] == "+-+")
    assert [b.text() for b in editor().findChildren(QPushButton)] == ["+", "\u2212", "+"]
    editor().findChild(QSpinBox).setValue(2)
    qtbot.waitUntil(lambda: block.params["signs"] == "+-")
    window.editor.undo_stack.undo()  # each click is one step to undo
    assert block.params["signs"] == "+-+"


def test_sum_signs_with_spacing_stay_text(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Signs with | (spacing between the ports) are kept as written: the field is text then."""
    block = window.editor.add_block("math.sum", QPointF(0, 0))
    block.params["signs"] = "|+-"
    window.scene.select_blocks([block.name])
    assert _field(window.properties, "signs") is not None
