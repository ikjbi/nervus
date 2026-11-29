"""Tools → Diagnostics (UDS): a workshop tester for an ECU on CAN, or for the simulated ECU of a model.

Read the trouble codes with their status and clear them, read the ECU's identification and any data identifier,
change the diagnostic session, unlock with seed and key, write data, and program a HEX or S-record image through
the ECU's bootloader. Every request and its answer go into the log."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.theme import current_theme
from nervus.uds import DIDS, EXTENDED, PROGRAMMING, SESSIONS, UdsClient, UdsError

CAN_SOURCE, SIMULATED = "CAN interface (python-can)", "Simulated ECU of a model (OBD Responder)"
MASKS = (("Every stored code", 0xFF), ("Confirmed", 0x08), ("Pending", 0x04), ("Failing now", 0x01))


class _Flasher(QObject):
    progress = Signal(int, int)
    done = Signal(object)  # the segments written, or an error message

    def __init__(self, client: UdsClient, image: Any, key: Any, level: int) -> None:
        super().__init__()
        self.client, self.image, self.key, self.level = client, image, key, level

    @Slot()
    def run(self) -> None:
        try:
            self.done.emit(self.client.flash(self.image, self.key, self.level, self.progress.emit))
        except Exception as exc:  # a refusal of the ECU, or the link went away: reported
            self.done.emit(str(exc) or type(exc).__name__)


class UdsWindow(QWidget):
    """The Diagnostics (UDS) window. ``connect_ecu()`` opens the chosen source; the tabs then work on it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Diagnostics (UDS)")
        self.resize(900, 640)
        self.client: UdsClient | None = None
        self.server: Any = None
        self._bus: Any = None
        self._stop_server: Any = None
        self.seed_key: Any = None
        self.lock = threading.Lock()

        # ---- connection
        self.source = QComboBox()
        self.source.addItems([CAN_SOURCE, SIMULATED])
        self.interface = QComboBox()
        self.interface.setEditable(True)
        self.interface.addItems(["pcan", "kvaser", "vector", "socketcan", "slcan", "virtual"])
        self.channel = QLineEdit("PCAN_USBBUS1")
        self.bitrate = QSpinBox()
        self.bitrate.setRange(10_000, 1_000_000)
        self.bitrate.setSingleStep(125_000)
        self.bitrate.setValue(500_000)
        self.tx = QLineEdit("7E0")
        self.rx = QLineEdit("7E8")
        for w, tip in ((self.tx, "Where the tester sends (hex): 7E0 is the engine ECU"),
                       (self.rx, "Where the ECU answers (hex): 7E8 for the engine ECU")):  # fmt: skip
            w.setMaximumWidth(70)
            w.setToolTip(tip)
        self.ecu_name = QLineEdit("ecu")
        self.ecu_name.setToolTip("The name of the OBD Responder's ECU in the model (run the model first)")
        can_page, sim_page = QWidget(), QWidget()
        cl = QHBoxLayout(can_page)
        cl.setContentsMargins(0, 0, 0, 0)
        fields: list[tuple[str, QWidget]] = [("Interface", self.interface), ("Channel", self.channel),
                                             ("Bit rate", self.bitrate), ("Request", self.tx), ("Answer", self.rx)]  # fmt: skip
        for label, field_widget in fields:
            cl.addWidget(QLabel(label))
            cl.addWidget(field_widget)
        sl = QHBoxLayout(sim_page)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(QLabel("ECU name"))
        sl.addWidget(self.ecu_name)
        sl.addStretch(1)
        pages = QStackedWidget()
        pages.addWidget(can_page)
        pages.addWidget(sim_page)
        self.source.currentIndexChanged.connect(pages.setCurrentIndex)
        self.connect_button = QPushButton("Connect")
        self.connect_button.clicked.connect(self.toggle_connection)
        key_button = QPushButton("Seed && key…")
        key_button.setToolTip("A Python file defining key(seed) -> bytes, from the ECU's supplier")
        key_button.clicked.connect(self._choose_key)
        self.status = QLabel(
            "Not connected. Reading is safe; clearing codes, writing data and flashing change the ECU."
        )
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")

        # ---- trouble codes
        self.mask_box = QComboBox()
        for text, mask in MASKS:
            self.mask_box.addItem(text, mask)
        read_codes = QPushButton("Read trouble codes")
        read_codes.clicked.connect(self.read_codes)
        clear_codes = QPushButton("Clear…")
        clear_codes.clicked.connect(lambda: self.clear_codes())
        self.codes = QTableWidget(0, 3)
        self.codes.setHorizontalHeaderLabels(["Code", "Status", "Description"])
        for col, mode in ((0, QHeaderView.ResizeMode.ResizeToContents), (1, QHeaderView.ResizeMode.ResizeToContents),
                          (2, QHeaderView.ResizeMode.Stretch)):  # fmt: skip
            self.codes.horizontalHeader().setSectionResizeMode(col, mode)
        self.codes.verticalHeader().setVisible(False)
        codes_page = QWidget()
        v = QVBoxLayout(codes_page)
        row = QHBoxLayout()
        for button in (read_codes, self.mask_box, clear_codes):
            row.addWidget(button)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self.codes, 1)

        # ---- data
        read_id = QPushButton("Read identification")
        read_id.clicked.connect(self.read_identification)
        self.did = QLineEdit("F190")
        self.did.setMaximumWidth(80)
        self.did.setToolTip("A data identifier in hex: F190 the VIN, F195 the software version, F40C engine speed")
        read_did = QPushButton("Read")
        read_did.clicked.connect(lambda: self.read_data(self.did.text()))
        write_did = QPushButton("Write…")
        write_did.clicked.connect(self._write_data)
        self.session = QComboBox()
        for k, name in SESSIONS.items():
            self.session.addItem(f"{name.capitalize()} session", k)
        set_session = QPushButton("Change session")
        set_session.clicked.connect(lambda: self.change_session(int(self.session.currentData())))
        unlock = QPushButton("Unlock")
        unlock.setToolTip("Security access with the seed-and-key file")
        unlock.clicked.connect(lambda: self.unlock())
        self.data = QTableWidget(0, 3)
        self.data.setHorizontalHeaderLabels(["Identifier", "Name", "Value"])
        self.data.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.data.verticalHeader().setVisible(False)
        data_page = QWidget()
        v = QVBoxLayout(data_page)
        row = QHBoxLayout()
        left: list[QWidget] = [read_id, QLabel("Identifier"), self.did, read_did, write_did]
        right: list[QWidget] = [self.session, set_session, unlock]
        for item in left:
            row.addWidget(item)
        row.addStretch(1)
        for item in right:
            row.addWidget(item)
        v.addLayout(row)
        v.addWidget(self.data, 1)

        # ---- flash
        self.image_path = QLineEdit()
        self.image_path.setPlaceholderText("a memory image: .hex, .s19, .s28, .s37")
        choose = QPushButton("Image…")
        choose.clicked.connect(self._choose_image)
        self.level = QSpinBox()
        self.level.setRange(1, 0x7F)
        self.level.setSingleStep(2)
        self.level.setValue(0x11)
        self.level.setDisplayIntegerBase(16)
        self.level.setPrefix("0x")
        self.level.setToolTip("The security access level of programming (an odd number; 0x11 for many bootloaders)")
        self.flash_button = QPushButton("Flash…")
        self.flash_button.setObjectName("primary")
        self.flash_button.clicked.connect(lambda: self.flash())
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.image_info = QLabel(" ")
        self.image_info.setWordWrap(True)
        flash_page = QWidget()
        f = QFormLayout(flash_page)
        row = QHBoxLayout()
        row.addWidget(self.image_path, 1)
        row.addWidget(choose)
        f.addRow("Image", row)
        f.addRow("Security level", self.level)
        f.addRow("", self.image_info)
        f.addRow("", self.flash_button)
        f.addRow("Progress", self.progress)
        f.addRow("", QLabel("<small>Programming: the programming session, security access, then for every segment "
                            "erase, download and check (CRC-32), the dependency check and a reset.</small>"))  # fmt: skip

        self.log = QListWidget()
        tabs = QTabWidget()
        tabs.addTab(codes_page, "Trouble codes")
        tabs.addTab(data_page, "Data and sessions")
        tabs.addTab(flash_page, "Flash")
        tabs.addTab(self.log, "Log")
        self.tabs = tabs

        top = QHBoxLayout()
        top.addWidget(QLabel("Source"))
        top.addWidget(self.source)
        top.addWidget(pages, 1)
        top.addWidget(key_button)
        top.addWidget(self.connect_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(tabs, 1)

    # ------------------------------------------------------------------ connection

    def toggle_connection(self) -> None:
        if self.client is None:
            self.connect_ecu()
        else:
            self.disconnect_ecu()

    def connect_ecu(self, client: UdsClient | None = None) -> bool:
        """Open the chosen source (or use *client*)."""
        self.disconnect_ecu()
        try:
            self.client = client or self._open()
        except Exception as exc:  # no interface, no python-can, a wrong channel
            self._error(f"Could not connect: {exc}")
            self.disconnect_ecu()
            return False
        self.connect_button.setText("Disconnect")
        self.status.setText("Connected. Reading is safe; clearing codes, writing data and flashing change the ECU.")
        self._log("connected")
        return True

    def _open(self) -> UdsClient:
        from nervus.uds import CanTransport, DirectTransport

        if self.source.currentText() == SIMULATED:
            from nervus.datasets import MemoryImage
            from nervus.obd_sim import ecu
            from nervus.uds import UdsServer

            self.server = UdsServer(ecu(self.ecu_name.text().strip() or "ecu"),
                                    dids={0xF195: b"Nervus simulated ECU", 0xF187: b"NV-0001"},
                                    flash_memory=MemoryImage([(0x8000, b"\xff" * 0x10000), (0x80000, b"\xff" * 0x1000)]),
                                    seed_key=self.seed_key)  # fmt: skip
            return UdsClient(DirectTransport(self.server))
        import can

        kwargs: dict[str, Any] = {"interface": self.interface.currentText().strip(), "channel": self.channel.text()}
        if kwargs["interface"] != "virtual":
            kwargs["bitrate"] = self.bitrate.value()
        self._bus = can.Bus(**kwargs)
        return UdsClient(CanTransport(self._bus, int(self.tx.text(), 16), int(self.rx.text(), 16)))

    def disconnect_ecu(self) -> None:
        if self._bus is not None:
            self._bus.shutdown()
            self._bus = None
        if self.client is not None:
            self._log("disconnected")
        self.client = None
        self.server = None
        self.connect_button.setText("Connect")

    def closeEvent(self, event: Any) -> None:
        self.disconnect_ecu()
        super().closeEvent(event)

    def _choose_key(self) -> None:
        from nervus.gui.views.calibration import load_seed_key

        path, _ = QFileDialog.getOpenFileName(self, "Seed and key", "", "Python (*.py)")
        if path:
            try:
                self.seed_key = load_seed_key(path)
            except (OSError, ValueError, SyntaxError) as exc:
                self._error(str(exc))
                return
            self._log(f"seed and key from {Path(path).name}")

    # ------------------------------------------------------------------ services

    def _call(self, what: str, fn: Any) -> Any:
        """Run one service; a refusal goes into the status line and the log."""
        if self.client is None:
            self._error("Connect first.")
            return None
        try:
            with self.lock:
                out = fn(self.client)
        except (UdsError, OSError, ValueError) as exc:
            self._error(f"{what}: {exc}")
            return None
        self._log(what)
        return out

    def read_codes(self) -> list[Any]:
        mask = int(self.mask_box.currentData())
        codes = self._call("read trouble codes", lambda c: c.dtcs(mask)) or []
        self.codes.setRowCount(len(codes))
        for r, d in enumerate(codes):
            text = str(d)
            description = text.split("  ", 1)[1] if "  " in text else ""
            for col, value in enumerate((d.code, ", ".join(d.flags) or "no fault", description)):
                self.codes.setItem(r, col, QTableWidgetItem(value))
        self.status.setText(f"{len(codes)} trouble codes.")
        return codes

    def clear_codes(self, confirm: bool = True) -> bool:
        if confirm and QMessageBox.question(self, "Clear trouble codes", "Clear every trouble code of the ECU? "
                                            "The readiness monitors start again.") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return False

        def clear(c: UdsClient) -> bool:
            c.session(EXTENDED)
            c.clear_dtcs()
            return True

        if self._call("clear trouble codes", clear):
            self.read_codes()
            return True
        return False

    def _show_data(self, did: int, value: bytes) -> None:
        from nervus.uds import _show

        r = self.data.rowCount()
        self.data.insertRow(r)
        for col, text in enumerate((f"{did:04X}", DIDS.get(did, ""), _show(value))):
            self.data.setItem(r, col, QTableWidgetItem(text))

    def read_identification(self) -> int:
        self.data.setRowCount(0)
        found = 0
        for did in (0xF190, 0xF187, 0xF188, 0xF189, 0xF191, 0xF195, 0xF18C):
            value = self._call(f"read {did:04X}", lambda c, d=did: c.read_did(d))
            if value is not None:
                self._show_data(did, value)
                found += 1
        return found

    def read_data(self, text: str) -> bytes | None:
        try:
            did = int(text.strip(), 16)
        except ValueError:
            self._error(f"{text!r} is not a hexadecimal identifier")
            return None
        value = self._call(f"read {did:04X}", lambda c: c.read_did(did))
        if value is not None:
            self._show_data(did, value)
        return value

    def write_data(self, did: int, data: bytes) -> bool:
        return bool(self._call(f"write {did:04X} = {data.hex(' ')}", lambda c: c.write_did(did, data) or True))

    def _write_data(self) -> None:
        text, ok = QInputDialog.getText(self, "Write data", f"Bytes for {self.did.text()} (hex, e.g. 03 52):")
        if ok and text.strip():
            try:
                self.write_data(int(self.did.text(), 16), bytes.fromhex(text))
            except ValueError as exc:
                self._error(str(exc))

    def change_session(self, kind: int) -> bool:
        return self._call(f"{SESSIONS.get(kind, kind)} session", lambda c: c.session(kind)) is not None

    def unlock(self, level: int = 0x01) -> bool:
        if self.seed_key is None:
            self._error("Choose the seed-and-key file first (Seed & key…).")
            return False
        return self._call("unlocked", lambda c: c.unlock(self.seed_key, level) or True) is not None

    # ------------------------------------------------------------------ flashing

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Memory image", "", "Memory images (*.hex *.ihex *.s19 *.s28 "
                                              "*.s37 *.srec *.mot);;All files (*)")  # fmt: skip
        if path:
            self.image_path.setText(path)
            self._describe_image(path)

    def _describe_image(self, path: str) -> Any:
        from nervus.datasets import DataSetError, MemoryImage

        try:
            image = MemoryImage.load(path)
        except (OSError, DataSetError) as exc:
            self.image_info.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
            return None
        self.image_info.setText(", ".join(f"0x{a:X}: {len(d)} bytes" for a, d in image.segments))
        return image

    def flash(self, confirm: bool = True, wait: bool = False) -> bool:
        """Program the chosen image (in a thread; *wait* blocks until it is done)."""
        if self.client is None:
            self._error("Connect first.")
            return False
        image = self._describe_image(self.image_path.text())
        if image is None:
            return False
        if confirm and QMessageBox.question(
            self, "Flash", f"Program {Path(self.image_path.text()).name} ({image.size} bytes) into the ECU? The ECU "
            "is reset afterwards. Do this on a bench, never in a vehicle on the road.") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return False
        self.flash_button.setEnabled(False)
        self.progress.setValue(0)
        self._log(f"flashing {Path(self.image_path.text()).name}")
        thread = QThread(self)
        worker = _Flasher(self.client, image, self.seed_key, self.level.value())
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._flash_progress)
        worker.done.connect(self._flashed)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)  # thread-safe; also while the GUI waits
        thread.finished.connect(worker.deleteLater)
        self._flashing = (thread, worker)
        thread.start()
        if wait:
            thread.wait(60_000)
        return True

    @Slot(int, int)
    def _flash_progress(self, done: int, total: int) -> None:
        self.progress.setValue(int(100 * done / max(1, total)))

    @Slot(object)
    def _flashed(self, result: Any) -> None:
        self.flash_button.setEnabled(True)
        if isinstance(result, str):
            self._error(f"flashing failed: {result}")
            return
        self.progress.setValue(100)
        text = "programmed " + ", ".join(f"0x{a:X} ({n} bytes)" for a, n in result) + "; the ECU was reset"
        self.status.setText(text[0].upper() + text[1:] + ".")
        self._log(text)

    # ------------------------------------------------------------------ messages

    def _log(self, text: str) -> None:
        import time

        self.log.addItem(f"{time.strftime('%H:%M:%S')}  {text}")
        self.log.scrollToBottom()

    def _error(self, text: str) -> None:
        self.status.setText(f"<span style='color:{current_theme().error}'>{text}</span>")
        self._log(text)


__all__ = ["PROGRAMMING", "UdsWindow"]
