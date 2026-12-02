"""Bookmarks beside the Data Inspector's plots: saved views (a time range, and the signals of each plot) to come
back to, and every note of the plots in one table. Double-click a row to go there; names and notes are edited in
the table. They are kept in the project (*Save*)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.inspector_project import Bookmark


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    m, s = divmod(abs(seconds), 60)
    return f"{sign}{int(m)}:{s:04.1f}"


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    return table


class BookmarkPanel(QWidget):
    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self._filling = False
        add = QPushButton("Bookmark this view")
        add.setToolTip("Keep the time range shown now (and the plots, if ticked) under a name")
        add.clicked.connect(lambda: self.add())
        self.with_plots = QCheckBox("with the plots")
        self.with_plots.setChecked(True)
        self.with_plots.setToolTip("Going back to the bookmark also shows the signals that are plotted now")
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove_selected)
        self.marks = _table(["Name", "From", "To", "Note"])
        self.marks.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed)  # fmt: skip
        self.marks.cellDoubleClicked.connect(lambda row, col: self.go_to(row) if col in (1, 2) else None)
        self.marks.itemChanged.connect(self._edited)
        go = QPushButton("Go to")
        go.clicked.connect(lambda: self.go_to(self.marks.currentRow()))
        self.notes = _table(["Time", "Plot", "Note"])
        self.notes.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.notes.cellDoubleClicked.connect(lambda row, _col: self.go_to_note(row))
        top = QHBoxLayout()
        top.addWidget(add)
        top.addWidget(self.with_plots)
        top.addStretch(1)
        top.addWidget(go)
        top.addWidget(self.remove_button)
        hint = QLabel("Double-click a time to go there; double-click a name or note to change it.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.marks, 3)
        layout.addWidget(hint)
        layout.addWidget(QLabel("Notes in the plots"))
        layout.addWidget(self.notes, 2)
        self.reload()

    # ------------------------------------------------------------------ bookmarks

    def add(self, name: str = "", note: str = "") -> Bookmark | None:
        """Bookmark the time range shown now (see the module docs)."""
        insp = self.inspector
        span = insp.visible_range()
        if span is None:
            insp.summary.setText("Nothing plotted to bookmark yet.")
            return None
        marks = insp.project.bookmarks
        plots = [list(p.signals) for p in insp.project.plots] if self.with_plots.isChecked() else None
        mark = Bookmark(name or f"Bookmark {len(marks) + 1}", float(span[0]), float(span[1]), plots, note)
        marks.append(mark)
        insp.changed()
        self.reload()
        return mark

    def go_to(self, row: int) -> bool:
        marks = self.inspector.project.bookmarks
        if not 0 <= row < len(marks):
            return False
        mark = marks[row]
        if mark.plots:
            self._show_plots(mark.plots)
        self.inspector.show_time(mark.start, mark.end)
        self.inspector.summary.setText(f"{mark.name}: {_clock(mark.start)} to {_clock(mark.end)}")
        return True

    def _show_plots(self, signals: list[list[str]]) -> None:
        """The bookmark's signals in the plots there are now: their lines, zones, notes and settings stay. A plot
        more is added; a plot too many goes, unless it has lines, zones or notes (then it is left empty)."""
        from nervus.inspector_project import Plot

        plots = self.inspector.project.plots
        for k, names in enumerate(signals):
            if k < len(plots):
                plots[k].signals = list(names)
                plots[k].right = [n for n in plots[k].right if n in names]
            else:
                plots.append(Plot(list(names)))
        extra = plots[len(signals) :]
        del plots[len(signals) :]
        for plot in extra:
            if plot.lines or plot.zones or plot.notes:
                plot.signals, plot.right = [], []
                plots.append(plot)
        self.inspector.active = 0
        self.inspector._runs_changed()

    def remove_selected(self) -> None:
        rows = sorted({i.row() for i in self.marks.selectedIndexes()}, reverse=True)
        for row in rows:
            del self.inspector.project.bookmarks[row]
        if rows:
            self.inspector.changed()
            self.reload()

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._filling:
            return
        marks = self.inspector.project.bookmarks
        if item.row() < len(marks) and item.column() in (0, 3):
            mark = marks[item.row()]
            if item.column() == 0:
                mark.name = item.text().strip() or mark.name
            else:
                mark.note = item.text()
            self.inspector.changed()

    # ------------------------------------------------------------------ notes

    def note_rows(self) -> list[tuple[float, int, str]]:
        """Every note of the plots: (time, plot number from 1, text), in time order."""
        return sorted((n.x, k + 1, n.text) for k, p in enumerate(self.inspector.project.plots) for n in p.notes)

    def go_to_note(self, row: int) -> bool:
        """Show the note's time in the middle, keeping the width of the view."""
        rows = self.note_rows()
        if not 0 <= row < len(rows):
            return False
        t = rows[row][0]
        span = self.inspector.visible_range()
        half = (span[1] - span[0]) / 2 if span is not None else 10.0
        self.inspector.show_time(t - half, t + half)
        return True

    # ------------------------------------------------------------------ the tables

    def reload(self) -> None:
        self._filling = True
        try:
            marks = self.inspector.project.bookmarks
            self.marks.setRowCount(len(marks))
            for row, mark in enumerate(marks):
                cells = [mark.name, _clock(mark.start), _clock(mark.end), mark.note]
                for col, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    if col in (1, 2):
                        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                        item.setToolTip("Double-click to go there")
                    self.marks.setItem(row, col, item)
            notes = self.note_rows()
            self.notes.setRowCount(len(notes))
            for row, (t, plot, text) in enumerate(notes):
                for col, value in enumerate((_clock(t), str(plot), text)):
                    self.notes.setItem(row, col, QTableWidgetItem(value))
        finally:
            self._filling = False
