"""The DBC editor: the messages of a CAN bus and their signals in two tables, saved as a DBC file (see
:func:`nervus.can.dbc_text`). Value tables and multiplexing of an opened file are kept as they are."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.can import CanMessage, CanSignal, load_dbc, write_dbc
from nervus.gui.theme import current_theme

MSG_COLUMNS = ("ID (hex)", "Name", "Bytes", "Cycle [ms]", "Sender")
SIG_COLUMNS = ("Name", "Start bit", "Bits", "Byte order", "Signed", "Factor", "Offset", "Min", "Max", "Unit", "Comment")


class DbcEditor(QDialog):
    """Edit messages and signals; *Save…* writes a DBC file, *Use* gives the messages to *apply* (the monitor)."""

    def __init__(self, messages: list[CanMessage], apply: object = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("DBC editor")
        self.resize(1100, 560)
        self.apply = apply
        self.messages: list[CanMessage] = sorted(messages, key=lambda m: (m.is_extended, m.frame_id))
        self.msg_table = QTableWidget(0, len(MSG_COLUMNS))
        self.msg_table.setHorizontalHeaderLabels(list(MSG_COLUMNS))
        self.msg_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.msg_table.verticalHeader().setVisible(False)
        self.msg_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.msg_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sig_table = QTableWidget(0, len(SIG_COLUMNS))
        self.sig_table.setHorizontalHeaderLabels(list(SIG_COLUMNS))
        self.sig_table.horizontalHeader().setSectionResizeMode(10, QHeaderView.ResizeMode.Stretch)
        self.sig_table.verticalHeader().setVisible(False)
        start_item = self.sig_table.horizontalHeaderItem(1)
        if start_item is not None:
            start_item.setToolTip("As in a DBC file: Intel the least significant bit, Motorola the most significant "
                                  "(bit 7 of byte 0 is 7, bit 0 of byte 1 is 8)")  # fmt: skip
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self._current = -1
        self.msg_table.currentCellChanged.connect(lambda r, _c, _pr, _pc: self._select(r))
        buttons = QHBoxLayout()
        for text, fn in (("+ Message", self.add_message), ("− Message", self.remove_message),
                         ("+ Signal", self.add_signal), ("− Signal", self.remove_signal), ("Open…", self._open),
                         ("Save…", self._save), ("Use in the monitor", self.use)):  # fmt: skip
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, f=fn: f())
            buttons.addWidget(b)
        buttons.addStretch(1)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.msg_table)
        split.addWidget(self.sig_table)
        split.setSizes([220, 300])
        layout = QVBoxLayout(self)
        layout.addLayout(buttons)
        layout.addWidget(split, 1)
        layout.addWidget(self.message)
        self._fill_messages()

    # tables -------------------------------------------------------------------------------------------------

    def _fill_messages(self) -> None:
        self.msg_table.blockSignals(True)
        self.msg_table.setRowCount(len(self.messages))
        for r, m in enumerate(self.messages):
            ident = f"{m.frame_id:08X}" if m.is_extended else f"{m.frame_id:03X}"
            for c, text in enumerate((ident, m.name, str(m.length),
                                      f"{m.cycle_time * 1000:g}" if m.cycle_time else "", m.sender)):  # fmt: skip
                self.msg_table.setItem(r, c, QTableWidgetItem(text))
        row = max(0, min(self._current, len(self.messages) - 1)) if self.messages else -1
        if row >= 0:
            self.msg_table.setCurrentCell(row, 0)
        self.msg_table.blockSignals(False)
        # always, not through currentCellChanged: that does not fire when the row stays the same (after removing
        # the first message, or opening a file), and the signal table would show the old message
        self._select(row)

    def _select(self, row: int) -> None:
        if self._current >= 0 and self._current != row and self._current < len(self.messages):
            try:
                self._store(self._current)
            except ValueError as exc:
                # stay on the message, so it can be fixed: moving on would refill the signal table and lose its edits
                self._say(str(exc), error=True)
                self.msg_table.blockSignals(True)
                self.msg_table.setCurrentCell(self._current, 0)
                self.msg_table.blockSignals(False)
                return
        self._current = row
        self.sig_table.setRowCount(0)
        if not 0 <= row < len(self.messages):
            return
        for s in self.messages[row].signals:
            self._add_signal_row(s)

    def _add_signal_row(self, s: CanSignal) -> None:
        r = self.sig_table.rowCount()
        self.sig_table.insertRow(r)
        texts = (s.name, str(s.start), str(s.length), "", "", f"{s.factor:.12g}", f"{s.offset:.12g}",
                 "" if s.minimum is None else f"{s.minimum:g}", "" if s.maximum is None else f"{s.maximum:g}",
                 s.unit, s.comment)  # fmt: skip
        for c, text in enumerate(texts):
            if c in (3, 4):
                continue
            self.sig_table.setItem(r, c, QTableWidgetItem(text))
        order = QComboBox()
        order.addItems(["Intel", "Motorola"])
        order.setCurrentIndex(0 if s.little_endian else 1)
        self.sig_table.setCellWidget(r, 3, order)
        signed = QTableWidgetItem("")
        signed.setFlags(signed.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        signed.setCheckState(Qt.CheckState.Checked if s.signed else Qt.CheckState.Unchecked)
        self.sig_table.setItem(r, 4, signed)
        self.sig_table.item(r, 0).setData(Qt.ItemDataRole.UserRole, s)  # type: ignore[union-attr]

    def _cell(self, table: QTableWidget, r: int, c: int) -> str:
        item = table.item(r, c)
        return item.text().strip() if item is not None else ""

    def _store(self, row: int) -> None:
        """The tables' contents back into message *row* (raises ValueError, naming the place, if wrong)."""
        t = self.msg_table
        try:
            ident = int(self._cell(t, row, 0).lower().removeprefix("0x"), 16)
            length = int(self._cell(t, row, 2))
            cycle = float(self._cell(t, row, 3)) / 1000 if self._cell(t, row, 3) else None
        except ValueError as exc:
            raise ValueError(f"message {row + 1}: the ID (hex), bytes and cycle must be numbers") from exc
        name = self._cell(t, row, 1)
        if not name.replace("_", "").isalnum():
            raise ValueError(f"message {row + 1}: a name of letters, digits and _")
        extended = len(self._cell(t, row, 0).lower().removeprefix("0x")) > 3 or ident > 0x7FF
        signals = []
        for r in range(self.sig_table.rowCount()):
            old = self.sig_table.item(r, 0).data(Qt.ItemDataRole.UserRole) if self.sig_table.item(r, 0) else None  # type: ignore[union-attr]
            try:
                start, bits = int(self._cell(self.sig_table, r, 1)), int(self._cell(self.sig_table, r, 2))
                factor = float(self._cell(self.sig_table, r, 5) or 1)
                offset = float(self._cell(self.sig_table, r, 6) or 0)
                lo = float(self._cell(self.sig_table, r, 7)) if self._cell(self.sig_table, r, 7) else None
                hi = float(self._cell(self.sig_table, r, 8)) if self._cell(self.sig_table, r, 8) else None
            except ValueError as exc:
                raise ValueError(f"{name}, signal {r + 1}: start, bits, factor and offset must be numbers") from exc
            sname = self._cell(self.sig_table, r, 0)
            if not sname.replace("_", "").isalnum():
                raise ValueError(f"{name}, signal {r + 1}: a name of letters, digits and _")
            if not 0 < bits <= 64 or not 0 <= start < 8 * length or factor == 0:
                raise ValueError(f"{name}.{sname}: the bits must lie in the message's {length} bytes")
            order = self.sig_table.cellWidget(r, 3)
            little = isinstance(order, QComboBox) and order.currentIndex() == 0
            sign_item = self.sig_table.item(r, 4)
            signed = sign_item is not None and sign_item.checkState() == Qt.CheckState.Checked
            base = old if isinstance(old, CanSignal) else CanSignal(sname, 0, 8, True, False, 1.0, 0.0)
            new = replace(base, name=sname, start=start, length=bits, little_endian=little, signed=signed,
                          factor=factor, offset=offset, minimum=lo, maximum=hi, unit=self._cell(self.sig_table, r, 9),
                          comment=self._cell(self.sig_table, r, 10))  # fmt: skip
            if not all(0 <= b < 8 * length for b in new.bits()):
                raise ValueError(f"{name}.{sname}: the bits must lie in the message's {length} bytes")
            signals.append(new)
        names = [s.name for s in signals]
        dup = next((n for n in names if names.count(n) > 1), None)
        if dup:
            raise ValueError(f"{name}: the signal name {dup!r} is used twice")
        self.messages[row] = replace(self.messages[row], name=name, frame_id=ident, length=length,
                                     signals=tuple(signals), cycle_time=cycle, sender=self._cell(t, row, 4),
                                     is_extended=extended, is_fd=length > 8)  # fmt: skip

    def _say(self, text: str, error: bool = False) -> None:
        color = current_theme().error if error else current_theme().text
        self.message.setText(f"<span style='color:{color}'>{text}</span>")

    # editing ------------------------------------------------------------------------------------------------

    def add_message(self, message: CanMessage | None = None) -> CanMessage:
        if self._current >= 0:
            self._store(self._current)
        used = {m.frame_id for m in self.messages}
        ident = next(i for i in range(0x100, 0x800) if i not in used)
        m = message or CanMessage(f"MSG_{ident:X}", ident, 8, ())
        self.messages.append(m)
        self._current = len(self.messages) - 1
        self._fill_messages()
        return m

    def remove_message(self) -> None:
        r = self.msg_table.currentRow()
        if 0 <= r < len(self.messages):
            del self.messages[r]
            self._current = -1
            self._fill_messages()

    def add_signal(self) -> None:
        if not 0 <= self._current < len(self.messages):
            self._say("Add or select a message first.", error=True)
            return
        n = self.sig_table.rowCount() + 1
        self._add_signal_row(CanSignal(f"Signal{n}", 0, 8, True, False, 1.0, 0.0))

    def remove_signal(self) -> None:
        r = self.sig_table.currentRow()
        if r >= 0:
            self.sig_table.removeRow(r)

    def edited(self) -> list[CanMessage]:
        """The messages as edited (raises ValueError, naming the place, if something is wrong)."""
        if 0 <= self._current < len(self.messages):
            self._store(self._current)
        return list(self.messages)

    def save(self, path: str) -> str:
        out = write_dbc(self.edited(), path)
        self._say(f"Saved {out}")
        return str(out)

    def open_file(self, path: str) -> None:
        self.messages = sorted(load_dbc(path).values(), key=lambda m: (m.is_extended, m.frame_id))
        self._current = -1
        self._fill_messages()
        self._say(f"{len(self.messages)} messages from {Path(path).name}")

    def use(self) -> bool:
        try:
            messages = self.edited()
        except ValueError as exc:
            self._say(str(exc), error=True)
            return False
        if callable(self.apply):
            self.apply(messages)
        self._say(f"The monitor decodes with these {len(messages)} messages now.")
        return True

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open DBC", "", "DBC files (*.dbc)")
        if path:
            try:
                self.open_file(path)
            except Exception as exc:  # cantools could not read it
                self._say(str(exc), error=True)

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save DBC", "bus.dbc", "DBC files (*.dbc)")
        if path:
            try:
                self.save(path)
            except ValueError as exc:
                self._say(str(exc), error=True)
