"""A Model Reference in the editor: choosing its model file gives it its ports, and it runs."""

import sys
from pathlib import Path

from PySide6.QtCore import QPointF

from tests.gui.user import User

sys.path.insert(0, str(Path(__file__).parent.parent))
from test_model_reference import component


def test_model_reference_in_the_editor(window, qtbot, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QFileDialog, QPushButton

    user = User(qtbot, window)
    path = component(tmp_path)
    window.diagram_model.root.source_path = str(tmp_path / "top.nervus")
    ref = window.editor.add_block("ports.model_reference", QPointF(150, 0))
    user.select(ref)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    browse = window.properties._editors["model_file"].findChild(QPushButton)
    browse.click()
    assert ref.params["model_file"] == "controller.nervus"  # relative to the model's folder
    assert (ref.num_inputs(), ref.num_outputs()) == (1, 2)
    user.wire(window.editor.add_block("sources.sine", QPointF(0, 0)), ref)
    user.wire(ref, window.editor.add_block("sinks.scope", QPointF(350, 0)))
    result = user.run()
    assert abs(result[f"{ref.name}/k"][-1] - 3 * result[f"{ref.name}/u"][-1]) < 1e-12
