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

from nervus.drives import COLUMNS, Drive, extra_columns, monthly, row, scan, value, write_csv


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
    def __init__(self, open_drive: Any = None, parent: QWidget | None = None, computed: Any = None,
                 report: Any = None) -> None:  # fmt: skip
        super().__init__(parent)
        self.computed_from = computed
        """A function giving the Data Inspector's computed signals [(name, expression, unit)], or None."""
        self.report = report
        """A function writing the Data Inspector's report of one drive: report(log path, pdf path)."""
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
        from PySide6.QtWidgets import QCheckBox

        self.use_computed = QCheckBox("Computed signals")
        self.use_computed.setToolTip("Work out the Data Inspector's computed signals for every drive, so they can be "
                                     "named under Also (fuel cost, time over a limit, …)")  # fmt: skip
        self.use_computed.setEnabled(computed is not None)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: a file name, a date (2026-09), …")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        trend = QPushButton("Trend…")
        trend.setToolTip("A column against the date: every drive and the mean of each month")
        trend.clicked.connect(lambda: self.show_trend())
        reports = QPushButton("Reports…")
        reports.setToolTip("The Data Inspector's report (its plots, statistics and map) of every drive, as PDF files "
                           "in a folder")  # fmt: skip
        reports.setEnabled(report is not None)
        reports.clicked.connect(self._reports)
        top = QHBoxLayout()
        top.addWidget(QLabel("Folder"))
        top.addWidget(self.folder, 2)
        top.addWidget(browse)
        top.addWidget(QLabel("Also"))
        top.addWidget(self.extra, 2)
        top.addWidget(self.use_computed)
        top.addWidget(scan_btn)
        second = QHBoxLayout()
        second.addWidget(self.search, 1)
        for b in (trend, reports, save):
            second.addWidget(b)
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
        layout.addLayout(second)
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

        computed = self.computed_from() if self.use_computed.isChecked() and self.computed_from is not None else []
        self.drives = scan(folder, wanted, progress, computed=computed)
        self._fill()
        self._filter(self.search.text())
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

    def _filter(self, text: str) -> int:
        """Hide the rows without every word of *text* (in the date, the file name or the reason it failed)."""
        words = text.lower().split()
        shown = 0
        for r in range(self.table.rowCount()):
            texts = []
            for c in (0, 1):
                item = self.table.item(r, c)
                if item is not None:
                    texts += [item.text(), item.toolTip()]
            cells, tip = " ".join(texts), ""
            hit = all(w in (cells + " " + tip).lower() for w in words)
            self.table.setRowHidden(r, not hit)
            shown += hit
        return shown

    def columns(self) -> list[str]:
        return [*COLUMNS[2:], *extra_columns(self.drives)]

    def show_trend(self, column: str | None = None) -> QDialog:
        """A column against the date: a dot for every drive, a line through each month's mean."""
        import pyqtgraph as pg
        from PySide6.QtWidgets import QComboBox

        from nervus.gui.theme import current_theme

        dlg = QDialog(self)
        dlg.setWindowTitle("Trend")
        dlg.resize(900, 520)
        box = QComboBox()
        box.addItems(self.columns())
        box.setCurrentText(column or ("consumption [L/100 km]" if any(
            d.fuel_l == d.fuel_l for d in self.drives) else "distance [km]"))  # fmt: skip
        view = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        view.setBackground(current_theme().plot_surface)
        view.showGrid(x=True, y=True, alpha=0.3)
        note = QLabel("")
        note.setObjectName("muted")

        def draw() -> None:
            from datetime import datetime

            name = box.currentText()
            view.clear()
            good = [d for d in self.drives if not d.error and value(d, name) == value(d, name)]
            t = current_theme()
            xs = [d.date.timestamp() for d in good]
            ys = [value(d, name) for d in good]
            view.addItem(pg.ScatterPlotItem(xs, ys, size=8, brush=pg.mkBrush(t.series[0]), pen=None))
            months = monthly(good, name)
            if months:
                mx = [datetime.strptime(m + "-15", "%Y-%m-%d").timestamp() for m, _v, _n in months]
                view.plot(mx, [v for _m, v, _n in months], pen=pg.mkPen(t.series[1], width=2), symbol="s",
                          symbolSize=7, symbolBrush=t.series[1])  # fmt: skip
            view.setLabel("left", name)
            note.setText(f"{len(good)} drives; the line is the mean of each month"
                         + (" (weighted by the distance)" if name in ("consumption [L/100 km]",
                                                                    "average speed [km/h]") else ""))  # fmt: skip

        box.currentIndexChanged.connect(lambda _i: draw())
        layout = QVBoxLayout(dlg)
        layout.addWidget(box)
        layout.addWidget(view, 1)
        layout.addWidget(note)
        draw()
        dlg.show()
        self.trend = dlg
        self.trend_view = view
        return dlg

    def write_reports(self, folder: str) -> list[str]:
        """The Data Inspector's report of every drive shown (not filtered away), as PDFs in *folder*."""
        if self.report is None:
            return []
        out = []
        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        rows = [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]
        for k, r in enumerate(rows):
            item = self.table.item(r, 1)
            if item is None or item.toolTip():
                continue  # a file that could not be read
            path = str(item.data(Qt.ItemDataRole.UserRole))
            self.summary.setText(f"Report {k + 1} of {len(rows)}…")
            QApplication.processEvents()
            pdf = target / (Path(path).stem + ".pdf")
            if str(pdf) in out:  # drive.csv and drive.mf4: one report each, not one over the other
                pdf = target / (Path(path).name + ".pdf")
            if self.report(path, str(pdf)):
                out.append(str(pdf))
        self.summary.setText(f"{len(out)} reports in {target}")
        return out

    def _reports(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "A folder for the reports", self.folder.text())
        if folder:
            self.write_reports(folder)

    def open_row(self, r: int) -> bool:
        item = self.table.item(r, 1)
        if item is None or not callable(self.open_drive):
            return False
        return bool(self.open_drive(str(item.data(Qt.ItemDataRole.UserRole))))

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the drives", "drives.csv", "CSV (*.csv)")
        if path:
            write_csv(self.drives, path)
