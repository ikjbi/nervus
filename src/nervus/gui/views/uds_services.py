"""The Diagnostics window's *Services…*: every service of the ECU's ODX description, sent with its parameters
given by name (a text of a text table, or a number in its unit), and its answer decoded. A service that changes the
ECU (a write, a routine, a reset, clearing codes, an output) is asked about before it is sent."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nervus.core.errors import NervusError


class ServicesDialog(QDialog):
    def __init__(self, window: Any) -> None:
        super().__init__(window)
        self.setWindowTitle("Services")
        self.resize(760, 480)
        self.window_ = window
        self.services = dict(window.odx.services) if window.odx is not None else {}
        self.list = QListWidget()
        for name, service in self.services.items():
            mark = " ⚠" if service.changes_the_ecu else ""
            self.list.addItem(f"{service.title}{mark}")
            self.list.item(self.list.count() - 1).setToolTip(f"{name}: service 0x{(service.sid or 0):02X}"
                                                             + (" (changes the ECU)" if mark else ""))  # fmt: skip
        self.fields: dict[str, QWidget] = {}
        self.form_box = QWidget()
        self.form = QFormLayout(self.form_box)
        self.request = QLabel("")
        self.request.setObjectName("muted")
        self.answer = QLabel("Choose a service.")
        self.answer.setWordWrap(True)
        self.answer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(lambda: self.send())
        right = QVBoxLayout()
        right.addWidget(self.form_box)
        right.addWidget(self.request)
        right.addWidget(self.send_button)
        right.addWidget(self.answer, 1)
        note = QLabel("⚠: the service changes the ECU (it is asked before it is sent). Use them as the workshop "
                      "manual says, with the car standing.")  # fmt: skip
        note.setWordWrap(True)
        note.setObjectName("muted")
        body = QHBoxLayout()
        body.addWidget(self.list, 1)
        body.addLayout(right, 2)
        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addWidget(note)
        self.list.currentRowChanged.connect(lambda _r: self._show())
        if self.services:
            self.list.setCurrentRow(0)

    def current(self) -> Any:
        row = self.list.currentRow()
        return list(self.services.values())[row] if 0 <= row < len(self.services) else None

    def choose(self, name: str) -> None:
        """Show the service called *name* (its short name)."""
        self.list.setCurrentRow(list(self.services).index(name))

    def _show(self) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self.fields = {}
        service = self.current()
        if service is None:
            return
        for value in service.parameters():
            box: QWidget
            if value.choices():
                combo = QComboBox()
                combo.addItems(value.choices())
                combo.currentIndexChanged.connect(lambda _k: self._preview())
                box = combo
            elif "STRING" in value.base or value.base == "A_BYTEFIELD":
                line = QLineEdit()
                line.setPlaceholderText("hex bytes" if value.base == "A_BYTEFIELD" else "text")
                line.textChanged.connect(lambda _t: self._preview())
                box = line
            else:
                spin = QDoubleSpinBox()
                spin.setRange(-1e12, 1e12)
                whole = "FLOAT" not in value.base and value.factor == 1 and (value.denominator or 1) == 1
                spin.setDecimals(0 if whole else 4)  # a count or an rpm: no decimals to fill in
                if value.unit:
                    spin.setSuffix(f" {value.unit}")
                spin.valueChanged.connect(lambda _v: self._preview())
                box = spin
            self.fields[value.name] = box
            self.form.addRow(value.name, box)
        if not service.parameters():
            self.form.addRow(QLabel("No parameters."))
        self.answer.setText("")
        self._preview()

    def values(self) -> dict[str, float | str]:
        out: dict[str, float | str] = {}
        for name, box in self.fields.items():
            if isinstance(box, QComboBox):
                out[name] = box.currentText()
            elif isinstance(box, QLineEdit):
                out[name] = box.text()
            elif isinstance(box, QDoubleSpinBox):
                out[name] = box.value()
        return out

    def set_value(self, name: str, value: float | str) -> None:
        box = self.fields[name]
        if isinstance(box, QComboBox):
            box.setCurrentText(str(value))
        elif isinstance(box, QLineEdit):
            box.setText(str(value))
        elif isinstance(box, QDoubleSpinBox):
            box.setValue(float(value))
        self._preview()

    def _preview(self) -> bytes | None:
        service = self.current()
        try:
            payload = service.request_bytes(self.values()) if service is not None else None
        except NervusError as exc:
            self.request.setText(str(exc))
            return None
        self.request.setText(f"Request: {payload.hex(' ').upper()}" if payload else "")
        return payload

    def send(self, confirm: bool = True) -> list[tuple[str, Any, str]] | None:
        """Send the chosen service with the parameters given; its answer's values (None if it was refused)."""
        service = self.current()
        payload = self._preview()
        if service is None or payload is None:
            return None
        if confirm and service.changes_the_ecu and QMessageBox.question(
                self, "Services", f"{service.title} changes the ECU (request {payload.hex(' ').upper()}).\n\n"
                "Send it?") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return None
        answer = self.window_._call(f"{service.title}: {payload.hex(' ').upper()}", lambda c: c.request(payload))
        if answer is None:
            self.answer.setText(f"Refused: {self.window_.status.text()}")
            return None
        decoded = service.decode(answer)
        shown = [f"{n}: <b>{v:.6g}</b>" if isinstance(v, float) else f"{n}: <b>{v}</b>" for n, v, _u in decoded
                 if v is not None]  # fmt: skip
        units = [u for _n, v, u in decoded if v is not None]
        lines = [f"{s} {u}".rstrip() for s, u in zip(shown, units, strict=True)]
        self.answer.setText(f"Answer {answer.hex(' ').upper()}" + ("<br>" + "<br>".join(lines) if lines else ""))
        return decoded


def show(window: Any) -> ServicesDialog | None:
    if window.odx is None or not window.odx.services:
        window._error("Open the ECU's description first (Description…): its services are listed from it.")
        return None
    dlg = ServicesDialog(window)
    dlg.show()
    return dlg
