"""Goto and From in the editor: the From's tag field lists the tags it can see, and a run joins them."""

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QComboBox

from tests.gui.user import User


def test_goto_from_in_the_editor(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    user = User(qtbot, window)
    ed = window.editor
    sine = ed.add_block("sources.sine", QPointF(0, 0))
    goto = ed.add_block("routing.goto", QPointF(150, 0))
    user.set_param(goto, "tag", "rpm")
    user.wire(sine, goto)
    frm = ed.add_block("routing.from", QPointF(0, 150))
    user.select(frm)
    combo = window.properties._editors["tag"]
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == ["rpm"]
    user.set_param(frm, "tag", "rpm")
    user.wire(frm, ed.add_block("sinks.scope", QPointF(150, 150)))
    result = user.run()
    assert np.allclose(result[frm.name], result[sine.name])
