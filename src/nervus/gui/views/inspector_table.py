"""The Data Inspector's sample table: the plotted signals of a run, sample by sample, following the cursor."""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

Index = QModelIndex | QPersistentModelIndex


class _Samples(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.t = np.zeros(0)
        self.names: list[str] = []
        self.units: list[str] = []
        self.columns: list[np.ndarray] = []
        self.measured: list[np.ndarray | None] = []
        """For each column: a mask of the samples that were really measured (None: all of them)."""
        self.time_text: Any = lambda t: f"{t:.3f}"

    def set_data(self, t: np.ndarray, names: list[str], units: list[str], columns: list[np.ndarray],
                 measured: list[np.ndarray | None]) -> None:  # fmt: skip
        self.beginResetModel()
        self.t, self.names, self.units, self.columns, self.measured = t, names, units, columns, measured
        self.endResetModel()

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.t)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else 1 + len(self.columns)

    def text(self, row: int, col: int) -> str:
        if col == 0:
            return str(self.time_text(float(self.t[row])))
        v = float(self.columns[col - 1][row])
        return "" if not np.isfinite(v) else f"{v:.6g}"

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.text(index.row(), index.column())
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole and index.column() > 0:
            mask = self.measured[index.column() - 1]
            if mask is not None and not mask[index.row()]:  # filled in between measured samples: muted
                from PySide6.QtGui import QColor

                from nervus.gui.theme import current_theme

                return QColor(current_theme().text_muted)
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Vertical:
            return str(section)
        if section == 0:
            return "time"
        unit = self.units[section - 1]
        return f"{self.names[section - 1]}" + (f" [{unit}]" if unit else "")


class SampleTable(QWidget):
    """The samples of the plotted signals of one run; the cursor's sample is selected, and selecting a row (or
    moving with the arrow keys) puts the cursor there. ⌘C/Ctrl+C copies the selection for a spreadsheet."""

    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.run = QComboBox()
        self.run.currentIndexChanged.connect(lambda _k: self.reload())
        self.model = _Samples()
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.verticalHeader().setDefaultSectionSize(20)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.view.selectionModel().currentRowChanged.connect(self._row_changed)
        copy = QAction("Copy", self.view)
        copy.setShortcut(QKeySequence.StandardKey.Copy)
        copy.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy.triggered.connect(self.copy)
        self.view.addAction(copy)
        self.note = QLabel("Grey values are filled in between measured samples.")
        self.note.setObjectName("muted")
        row = QHBoxLayout()
        row.addWidget(QLabel("Run"))
        row.addWidget(self.run, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.note)
        self._following = False

    def _run(self) -> Any:
        return next((r for r in self.inspector.sim.runs if r.label == self.run.currentText()), None)

    def reload(self) -> None:
        """The plotted signals of the chosen run (the first ticked one to begin with)."""
        insp = self.inspector
        runs = insp.checked_runs()
        keep = self.run.currentText()
        self.run.blockSignals(True)
        self.run.clear()
        self.run.addItems([r.label for r in runs])
        if self.run.findText(keep) >= 0:
            self.run.setCurrentText(keep)
        self.run.blockSignals(False)
        run = self._run()
        if run is None:
            self.model.set_data(np.zeros(0), [], [], [], [])
            return
        raw = np.asarray(run.result.t, dtype=float)
        t = insp.run_t(run)  # shifted, if the run is (to line it up with another)
        names: list[str] = []
        units: list[str] = []
        cols: list[np.ndarray] = []
        measured: list[np.ndarray | None] = []
        for name in dict.fromkeys(insp.project.shown_signals()):
            v = insp.values(run, name)
            if v is None:
                continue
            names.append(name)
            units.append(insp.unit(run, name))
            cols.append(np.asarray(v, dtype=float))
            times = insp.measured_times(run, name)
            if times is None or (len(times) == len(raw) and np.array_equal(times, raw)):
                measured.append(None)
            else:  # the log's own times (a shift moves them all alike)
                mask = np.zeros(len(raw), dtype=bool)
                k = np.clip(np.searchsorted(raw, times), 0, len(raw) - 1)
                mask[k[np.isclose(raw[k], times)]] = True
                measured.append(mask)
        self.model.time_text = insp.time_text
        self.model.set_data(t, names, units, cols, measured)
        self.note.setVisible(any(m is not None for m in measured))
        self.follow(insp.cursor_t)

    def follow(self, t: float | None) -> None:
        """Select the sample at time *t* (the cursor) and scroll to it."""
        if t is None or not len(self.model.t):
            return
        k = int(np.clip(np.searchsorted(self.model.t, t), 0, len(self.model.t) - 1))
        if k > 0 and abs(self.model.t[k - 1] - t) < abs(self.model.t[k] - t):
            k -= 1
        if self.view.currentIndex().row() == k:
            return
        self._following = True
        self.view.setCurrentIndex(self.model.index(k, 0))
        self.view.scrollTo(self.model.index(k, 0), QAbstractItemView.ScrollHint.PositionAtCenter)
        self._following = False

    def _row_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if self._following or not current.isValid():
            return
        self.inspector.move_cursor_to(float(self.model.t[current.row()]))

    def copy(self) -> str:
        """The selected rows (all columns, with a header) as tab-separated text on the clipboard."""
        rows = sorted({ix.row() for ix in self.view.selectionModel().selectedIndexes()})
        if not rows:
            return ""
        cols = range(self.model.columnCount())
        lines = ["\t".join(str(self.model.headerData(c, Qt.Orientation.Horizontal)) for c in cols)]
        lines += ["\t".join(self.model.text(r, c) for c in cols) for r in rows]
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text
