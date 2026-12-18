"""File ▸ New from Template: the built-in templates, and templates of your own."""

from pathlib import Path


def test_new_from_template_and_your_own(window, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window.qsettings.setValue("templates/folder", str(tmp_path / "mine"))
    window._fill_templates_menu()
    titles = [a.text() for a in window.templates_menu.actions() if a.text()]
    assert titles[:4] == ["ECU software with two tasks", "Closed loop: controller and plant",
                          "Test harness for a component", "State machine"]  # fmt: skip
    assert window.new_from_template("closed_loop")
    root = window.diagram_model.root
    assert root.name == "closed_loop" and window.diagram_model.file_path is None and not window.files.is_modified
    assert "Kp" in root.workspace
    path = window.save_as_template("My loop/v2")
    assert path == tmp_path / "mine" / "My_loopv2.nervus" and path.exists()
    assert window.diagram_model.root.source_path is None or "mine" not in str(window.diagram_model.root.source_path)
    window._fill_templates_menu()
    assert "My loopv2" in [a.text() for a in window.templates_menu.actions()]
    assert window.new_from_template_file(path)
    assert window.diagram_model.root.name == "untitled" and "Kp" in window.diagram_model.root.workspace
    assert window.diagram_model.file_path is None
