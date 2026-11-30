"""The drive library: every log in a folder summed up in a table (see :mod:`nervus.drives`); double-click a drive to
open it in the Data Inspector, *Save CSV…* for a spreadsheet."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.drives import COLUMNS, Drive, extra_columns, row, scan, write_csv


class _Number(QTableWidgetItem):
    """Sorts by its number, not its text (empty cells last)."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        try:
            self.value = float(text)
        except ValueError:
            self.value = math.inf
        if text and self.value != math.inf:
            self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, _Number):
            return self.value < other.value
        return super().__lt__(other)


def default_folder() -> str:
    from nervus.gui.views.obd_dialog import recording_path

    return str(QSettings().value("drives/folder", str(Path(recording_path()).parent)))


class DriveLibrary(QDialog):
    def __init__(self, open_drive: Any = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Drive library")
        self.resize(1000, 520)
        self.open_drive = open_drive
        self.drives: list[Drive] = []
        self.folder = QLineEdit(default_folder())
        browse = QPushButton("Folder…")
        browse.clicked.connect(self._browse)
        self.extra = QLineEdit(str(QSettings().value("drives/extra", "Coolant temperature, Engine speed")))
        self.extra.setToolTip("Signals (standard names, comma separated) whose mean and highest value get a column")
        scan_btn = QPushButton("Scan")
        scan_btn.setDefault(True)
        scan_btn.clicked.connect(lambda: self.scan())
        save = QPushButton("Save CSV…")
        save.clicked.connect(self._save)
        top = QHBoxLayout()
        top.addWidget(QLabel("Folder"))
        top.addWidget(self.folder, 2)
        top.addWidget(browse)
        top.addWidget(QLabel("Also"))
        top.addWidget(self.extra, 2)
        top.addWidget(scan_btn)
        top.addWidget(save)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Folder of drives", self.folder.text())
        if path:
            self.folder.setText(path)
            self.scan()

    def scan(self) -> list[Drive]:
        folder = self.folder.text().strip()
        wanted = [w.strip() for w in self.extra.text().split(",") if w.strip()]
        QSettings().setValue("drives/folder", folder)
        QSettings().setValue("drives/extra", self.extra.text())
        if not Path(folder).expanduser().is_dir():
            self.summary.setText("No such folder.")
            self.drives = []
            self._fill()
            return []

        def progress(done: int, total: int) -> None:
            self.summary.setText(f"Reading {done} of {total}…")
            QApplication.processEvents()

        self.drives = scan(folder, wanted, progress)
        self._fill()
        return self.drives

    def _fill(self) -> None:
        cols = extra_columns(self.drives)
        headers = [*COLUMNS, *cols]
        self.table.setSortingEnabled(False)
        self.table.clear()
        self.table.setColumnCount(len(headers))
        # the unit (or mean/max) on a second line, so the columns are as wide as their numbers
        self.table.setHorizontalHeaderLabels([h.replace(" [", "\n[").replace(" mean", "\nmean").replace(" max", "\nmax")
                                              for h in headers])  # fmt: skip
        self.table.setRowCount(len(self.drives))
        for r, d in enumerate(self.drives):
            for c, text in enumerate(row(d, cols)):
                item = QTableWidgetItem(text) if c < 2 else _Number(text)
                if c == 1:
                    item.setData(Qt.ItemDataRole.UserRole, str(d.path))
                    if d.error:
                        item.setToolTip(d.error)
                        item.setForeground(Qt.GlobalColor.gray)
                self.table.setItem(r, c, item)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        good = [d for d in self.drives if not d.error]
        km = sum(d.distance_km for d in good if math.isfinite(d.distance_km))
        fuel = sum(d.fuel_l for d in good if math.isfinite(d.fuel_l))
        hours = sum(d.duration for d in good) / 3600
        text = f"{len(good)} drives, {hours:.1f} h, {km:.0f} km"
        if fuel > 0 and km > 0:
            text += f", {fuel:.1f} L ({100 * fuel / km:.1f} L/100 km)"
        bad = len(self.drives) - len(good)
        if bad:
            text += f"; {bad} files could not be read (grey, their reason as a tooltip)"
        self.summary.setText(text + ". Double-click a drive to open it in the Data Inspector.")

    def open_row(self, r: int) -> bool:
        item = self.table.item(r, 1)
        if item is None or not callable(self.open_drive):
            return False
        return bool(self.open_drive(str(item.data(Qt.ItemDataRole.UserRole))))

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the drives", "drives.csv", "CSV (*.csv)")
        if path:
            write_csv(self.drives, path)
