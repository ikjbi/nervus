"""Code ▸ Interface…: of the selected subsystem, else of the model; copied and saved as Markdown."""

from pathlib import Path

from PySide6.QtWidgets import QApplication


def test_interface_of_a_subsystem(window, qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert window.new_from_template("ecu_tasks")
    window.scene.select_blocks(["ecu"])
    dialog = window.show_interface()
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Interface of ecu" and "throttle" in dialog.text.toPlainText()
    dialog.copy()
    assert QApplication.clipboard().text().startswith("## Interface of ecu")
    path = dialog.save(str(tmp_path / "ecu.md"))
    assert path is not None and "| Kp |" in path.read_text(encoding="utf-8")
    window.scene.clearSelection()
    whole = window.show_interface()
    qtbot.addWidget(whole)
    assert whole.windowTitle() == "Interface of ecu_tasks"
    menu = window.context_menu(window.diagram_model.root.block("ecu"))
    assert "Interface…" in [a.text().replace("&", "") for a in menu.actions()]
