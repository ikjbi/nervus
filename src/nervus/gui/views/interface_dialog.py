"""Code ▸ Interface…: the inputs, outputs, rates and parameters of a component (a subsystem, a Model Reference or
the model), to agree on and review; copied or saved as Markdown."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFileDialog, QTextBrowser, QVBoxLayout, QWidget

from nervus.interface import Interface


class InterfaceDialog(QDialog):
    def __init__(self, itf: Interface, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Interface of {itf.name}")
        self.resize(860, 560)
        self.itf = itf
        self.text = QTextBrowser()
        self.text.setMarkdown(itf.markdown())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        copy = buttons.addButton("Copy as Markdown", QDialogButtonBox.ButtonRole.ActionRole)
        copy.clicked.connect(self.copy)
        save = buttons.addButton("Save as Markdown…", QDialogButtonBox.ButtonRole.ActionRole)
        save.clicked.connect(lambda: self.save())
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text, 1)
        layout.addWidget(buttons)

    def copy(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.itf.markdown())

    def save(self, path: str | None = None) -> Path | None:
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save the interface", f"{self.itf.name}_interface.md",
                                                  "Markdown (*.md)")  # fmt: skip
            if not path:
                return None
        p = Path(path)
        p.write_text(self.itf.markdown(), encoding="utf-8")
        return p
