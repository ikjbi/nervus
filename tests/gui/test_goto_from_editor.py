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


def test_data_store_in_the_editor(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    user = User(qtbot, window)
    ed = window.editor
    mem = ed.add_block("routing.data_store_memory", QPointF(0, 0))
    user.set_param(mem, "store", "odometer")
    user.set_param(mem, "sample_time", "0.1")
    plus = ed.add_block("math.sum", QPointF(150, 100))
    read = ed.add_block("routing.data_store_read", QPointF(0, 100))
    user.select(read)
    combo = window.properties._editors["store"]
    assert isinstance(combo, QComboBox) and combo.itemText(0) == "odometer"
    user.set_param(read, "store", "odometer")
    user.wire(read, plus, 1)
    user.wire(ed.add_block("sources.constant", QPointF(0, 200)), plus, 2)
    write = ed.add_block("routing.data_store_write", QPointF(300, 100))
    user.set_param(write, "store", "odometer")
    user.set_param(write, "sample_time", "0.1")
    user.wire(plus, write)
    result = user.run()
    assert result[mem.name][-1] == 100.0  # 10 s at 0.1 s: one added per step
