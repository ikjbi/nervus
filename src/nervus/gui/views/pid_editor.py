"""The manufacturer PID editor of the OBD recorder: requests, ECU addresses and formulas, as Torque defines them."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.theme import current_theme
from nervus.obd_custom import CustomPid, export_torque_csv, load_pids, save_pids

COLUMNS = ("Name", "Request", "ECU (header)", "Formula", "Unit", "Min", "Max", "Description")
FILES = "PID lists (*.nervpid *.csv);;Nervus PIDs (*.nervpid);;Torque custom PIDs (*.csv)"


def _request_text(p: CustomPid) -> str:
    return f"{p.mode:02X} {p.pid:0{2 * p.pid_bytes}X}"


class CustomPidDialog(QDialog):
    """Edit the manufacturer PIDs: one row each. *Test* reads the selected one from the car (when connected)."""

    def __init__(self, pids: list[CustomPid], read: Callable[[CustomPid], float | None] | None = None,
                 parent: QWidget | None = None) -> None:  # fmt: skip
        super().__init__(parent)
        self.setWindowTitle("Manufacturer PIDs")
        self.resize(940, 460)
        self.read = read
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(list(COLUMNS))
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tips = {
            1: "Mode and identifier, in hex: 22 1310 (read data by identifier), 21 05 (older cars)",
            2: "The ECU's CAN identifier: 7E0 the engine, 7E1 the gearbox, ...; empty: every emissions ECU (7DF)",
            3: "The value from the answer's data bytes A, B, C, …: (A*256+B)/10, A-40, signed(A), {A:7} (a bit)",
        }
        for col, tip in tips.items():
            item = self.table.horizontalHeaderItem(col)
            if item is not None:
                item.setToolTip(tip)
        for p in pids:
            self._add_row(p)
        self.message = QLabel("Manufacturer PIDs are read like the standard ones (mode 22 or 21). Their requests and "
                              "formulas differ for every make: check a value against the car before trusting it.")  # fmt: skip
        self.message.setWordWrap(True)
        add = QPushButton("+ PID")
        add.clicked.connect(lambda: self._add_row(CustomPid(self._free_name(), 0x22, 0x0000, "A")))
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        open_button = QPushButton("Import…")
        open_button.setToolTip("A Torque custom PID file (.csv) or a Nervus PID list (.nervpid)")
        open_button.clicked.connect(self._import)
        save_button = QPushButton("Export…")
        save_button.clicked.connect(self._export)
        self.test_button = QPushButton("Test")
        self.test_button.setToolTip("Read the selected PID from the car once")
        self.test_button.setEnabled(read is not None)
        self.test_button.clicked.connect(lambda: self.test())
        row = QHBoxLayout()
        for b in (add, remove, open_button, save_button, self.test_button):
            row.addWidget(b)
        row.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.message)
        layout.addWidget(box)

    def _free_name(self) -> str:
        names = {p.name for p in self._rows(strict=False)}
        k = 1
        while f"pid_{k}" in names:
            k += 1
        return f"pid_{k}"

    def _add_row(self, p: CustomPid) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, text in enumerate((p.name, _request_text(p), p.header, p.formula, p.unit, f"{p.lo:g}", f"{p.hi:g}",
                                  p.description)):  # fmt: skip
            self.table.setItem(r, c, QTableWidgetItem(text))

    def _remove(self) -> None:
        for r in sorted({ix.row() for ix in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def _row(self, r: int) -> CustomPid:
        def cell(c: int) -> str:
            item = self.table.item(r, c)
            return item.text().strip() if item is not None else ""

        code = cell(1).replace(" ", "").lower().removeprefix("0x")
        try:
            mode, pid = int(code[:2], 16), int(code[2:] or "x", 16)
        except ValueError as exc:
            raise ValueError(f"row {r + 1}: the request {cell(1)!r} is not hex such as 22 1310") from exc

        def number(c: int, default: float) -> float:
            try:
                return float(cell(c).replace(",", ".")) if cell(c) else default
            except ValueError as exc:
                raise ValueError(f"row {r + 1}: {COLUMNS[c]} is not a number") from exc

        try:
            return CustomPid(cell(0), mode, pid, cell(3), cell(4), cell(2).upper().removeprefix("0X"), number(5, 0.0),
                             number(6, 100.0), cell(7))  # fmt: skip
        except ValueError as exc:
            raise ValueError(f"row {r + 1}: {exc}") from exc

    def _rows(self, strict: bool = True) -> list[CustomPid]:
        out = []
        for r in range(self.table.rowCount()):
            try:
                out.append(self._row(r))
            except ValueError:
                if strict:
                    raise
        return out

    def pids(self) -> list[CustomPid]:
        """The PIDs in the table (raises ValueError, naming the row, for one that is not right)."""
        pids = self._rows()
        names = [p.name for p in pids]
        dup = next((n for n in names if names.count(n) > 1), None)
        if dup:
            raise ValueError(f"the name {dup!r} is used twice")
        return pids

    def _say(self, text: str, error: bool = False) -> None:
        color = current_theme().error if error else current_theme().text
        self.message.setText(f"<span style='color:{color}'>{text}</span>")

    def _accept(self) -> None:
        try:
            self.pids()
        except ValueError as exc:
            self._say(str(exc), error=True)
            return
        self.accept()

    def test(self, row: int | None = None) -> float | None:
        """Read the selected PID (or *row*) once and show the value."""
        r = self.table.currentRow() if row is None else row
        if self.read is None or r < 0:
            return None
        try:
            p = self._row(r)
            value = self.read(p)
        except Exception as exc:  # a wrong row, or the link failed
            self._say(str(exc), error=True)
            return None
        self._say(f"{p.name}: no answer (not supported by that ECU, or the wrong header)" if value is None
                  else f"{p.name} = {value:g} {p.unit}")  # fmt: skip
        return value

    def import_file(self, path: str) -> int:
        found = load_pids(path)
        names = {p.name for p in self._rows(strict=False)}
        for p in found:
            if p.name not in names:
                self._add_row(p)
        self._say(f"{len(found)} PIDs in {path.rsplit('/', 1)[-1]}")
        return len(found)

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import PIDs", "", FILES)
        if path:
            try:
                self.import_file(path)
            except (OSError, ValueError) as exc:
                self._say(str(exc), error=True)

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export PIDs", "my_car.nervpid", FILES)
        if not path:
            return
        try:
            pids = self.pids()
            out = export_torque_csv(pids, path) if path.lower().endswith(".csv") else save_pids(pids, path)
        except (OSError, ValueError) as exc:
            self._say(str(exc), error=True)
            return
        self._say(f"Saved {out}")
