"""Simulation ▸ Profile Run: where the run spent its time, per block and per subsystem. Double-click a row to show
the block in the editor."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nervus.profiler import Profile


def _item(text: str, number: float | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if number is not None:
        item.setData(Qt.ItemDataRole.UserRole, number)
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


class ProfileDialog(QDialog):
    def __init__(self, profile: Profile, go_to: Callable[[str], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Profile")
        self.resize(760, 520)
        self.profile, self.go_to = profile, go_to
        p = profile
        self.summary = QLabel(f"The run took {1e3 * p.total_seconds:.0f} ms: {100 * p.share(p.block_seconds):.0f} % in "
                              f"the blocks, {100 * p.share(p.engine_seconds):.0f} % in the solver, logging and passing "
                              "signals. Double-click a row to show the block.")  # fmt: skip
        self.summary.setWordWrap(True)
        self.blocks = self._table(["Block", "Type", "ms", "Share", "Calls", "µs per call"])
        for r, b in enumerate(p.blocks):
            self.blocks.insertRow(r)
            values = [_item(b.path), _item(b.label), _item(f"{1e3 * b.seconds:.2f}", b.seconds),
                      _item(f"{100 * p.share(b.seconds):.1f} %", b.seconds), _item(str(b.calls), b.calls),
                      _item(f"{b.microseconds_per_call:.1f}", b.microseconds_per_call)]  # fmt: skip
            for c, item in enumerate(values):
                self.blocks.setItem(r, c, item)
        self.subsystems = self._table(["Subsystem", "ms", "Share"])
        for r, (path, seconds) in enumerate(p.subsystems()):
            self.subsystems.insertRow(r)
            for c, item in enumerate([_item(path), _item(f"{1e3 * seconds:.2f}", seconds),
                                      _item(f"{100 * p.share(seconds):.1f} %", seconds)]):  # fmt: skip
                self.subsystems.setItem(r, c, item)
        tabs = QTabWidget()
        tabs.addTab(self.blocks, "Blocks")
        tabs.addTab(self.subsystems, "Subsystems")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)

    def _table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.cellDoubleClicked.connect(lambda row, _col: self._go(table, row))
        return table

    def _go(self, table: QTableWidget, row: int) -> None:
        item = table.item(row, 0)
        if item is not None:
            self.go_to(item.text())
