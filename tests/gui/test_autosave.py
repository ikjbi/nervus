"""Autosave: unsaved changes are kept in a copy and offered back after Nervus closed without saving them."""

from pathlib import Path

from PySide6.QtCore import QPointF

from nervus.blocks import Gain
from nervus.core import Diagram
from nervus.gui.controllers.autosave import left_behind
from nervus.io import save


def crash(window) -> None:  # type: ignore[no-untyped-def]
    """As if the process ended: the copy stays, its lock is free."""
    window.autosave.timer.stop()
    window.autosave._lock.unlock()


def second_window(qtbot, qsettings):  # type: ignore[no-untyped-def]
    from nervus.gui.views.main_window import MainWindow

    w = MainWindow(qsettings)
    qtbot.addWidget(w)
    return w


def test_a_copy_while_unsaved_and_gone_when_saved(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    a = window.autosave
    assert a.write_now() is None  # nothing unsaved: nothing to keep
    window.editor.add_block("math.gain", QPointF(0, 0))
    assert a.write_now() == a.copy and a.copy.exists()
    assert left_behind(a.folder) == []  # this window is still open: not offered to another Nervus
    window.files.save_as(tmp_path / "m.nervus")
    assert not a.copy.exists()


def test_restored_after_a_crash(window, qtbot, qsettings, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    d = Diagram("engine")
    d.add(Gain(), name="k")
    save(d, tmp_path / "engine.nervus")
    window.files.open(tmp_path / "engine.nervus")
    window.editor.add_block("math.gain", QPointF(100, 0))
    window.autosave.write_now()
    crash(window)
    other = second_window(qtbot, qsettings)
    asked: list[str] = []
    assert other.offer_recovery(lambda r: asked.append(f"{r.title} {r.original}") or "restore")
    assert asked == [f"engine.nervus {(tmp_path / 'engine.nervus').resolve()}"]
    assert len(other.diagram_model.root.blocks) == 2
    assert other.files.is_modified and other.diagram_model.file_path == (tmp_path / "engine.nervus").resolve()
    assert other.diagram_model.root.source_path == str((tmp_path / "engine.nervus").resolve())
    assert not window.autosave.copy.exists()  # taken over by the window that restored it
    assert other.autosave.copy.exists()
    other.files.save()
    assert not other.autosave.copy.exists() and left_behind(other.autosave.folder) == []
    other.editor.undo_stack.setClean()


def test_later_keeps_it_and_discard_deletes_it(window, qtbot, qsettings) -> None:  # type: ignore[no-untyped-def]
    window.editor.add_block("math.gain", QPointF(0, 0))
    window.autosave.write_now()
    crash(window)
    other = second_window(qtbot, qsettings)
    assert not other.offer_recovery(lambda r: "later")
    assert [r.title for r in left_behind(other.autosave.folder)] == ["untitled"]
    assert not other.offer_recovery(lambda r: "discard")
    assert left_behind(other.autosave.folder) == []


def test_closing_normally_leaves_nothing_and_off_writes_nothing(window, qsettings) -> None:  # type: ignore[no-untyped-def]
    window.editor.add_block("math.gain", QPointF(0, 0))
    window.autosave.write_now()
    qsettings.setValue("autosave/minutes", 0)
    window.autosave.apply_settings()
    assert not window.autosave.timer.isActive() and not window.autosave.copy.exists()
    qsettings.setValue("autosave/minutes", 2)
    window.autosave.apply_settings()
    assert window.autosave.timer.interval() == 120_000
    window.autosave.write_now()
    window.autosave.finish()
    assert left_behind(window.autosave.folder) == []
