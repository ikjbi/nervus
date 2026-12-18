"""Help ▸ What's New: the release notes of this version, and once after an update those of every release since the
version used before."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextBrowser, QVBoxLayout, QWidget

from nervus.whats_new import RELEASES_URL, Release


class WhatsNewDialog(QDialog):
    def __init__(self, notes: list[Release], heading: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("What's New")
        self.resize(720, 620)
        self.heading = QLabel(heading)
        self.heading.setObjectName("title")
        self.heading.setWordWrap(True)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setMarkdown("\n\n".join(r.markdown() for r in notes) or "No release notes were found.")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        every = buttons.addButton("All Releases…", QDialogButtonBox.ButtonRole.HelpRole)
        every.setToolTip(RELEASES_URL)
        every.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(RELEASES_URL)))
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.text, 1)
        layout.addWidget(buttons)
