"""Tools → Diagnostics (UDS): a workshop tester for an ECU on CAN, or for the simulated ECU of a model.

Read the trouble codes with their status and clear them, read the ECU's identification and any data identifier,
change the diagnostic session, unlock with seed and key, write data, and program a HEX or S-record image through
the ECU's bootloader. Every request and its answer go into the log."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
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

from nervus.core.errors import NervusError
from nervus.gui.theme import current_theme
from nervus.gui.threads import delete_when_finished
from nervus.uds import DEFAULT, DIDS, EXTENDED, PROGRAMMING, SESSIONS, UdsClient, UdsError

CAN_SOURCE, SIMULATED = "CAN interface (python-can)", "Simulated ECU of a model (OBD Responder)"
DOIP_SOURCE = "Ethernet (DoIP)"
KLINE_SOURCE = "K-line (KKL cable)"
UDS, KWP = "UDS", "KWP2000"


def _serial_ports() -> list[str]:
    """The serial ports there are (USB cables first), for the K-line."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    ports = [p.device for p in list_ports.comports()]
    return sorted(ports, key=lambda d: ("usb" not in d.lower(), d))


MASKS = (("Every stored code", 0xFF), ("Confirmed", 0x08), ("Pending", 0x04), ("Failing now", 0x01))


def flash_history() -> Any:
    """The history of flashes: backups, images and the log, in ``Documents/Nervus/flash``."""
    from PySide6.QtCore import QStandardPaths

    from nervus.flashing import FlashHistory

    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
    return FlashHistory(Path(docs) / "Nervus" / "flash")


class _Flasher(QObject):
    progress = Signal(int, int)
    done = Signal(object)  # a FlashResult, or an error message

    def __init__(
        self, client: UdsClient, image: Any, key: Any, level: int, name: str, lock: threading.Lock | None = None
    ) -> None:
        super().__init__()
        self.client, self.image, self.key, self.level, self.name = client, image, key, level, name
        self.lock = lock or threading.Lock()
        """The window's lock on the connection, held for the whole flash: no other request goes in between."""

    @Slot()
    def run(self) -> None:
        from nervus.flashing import flash_safely

        try:
            with self.lock:
                self.done.emit(flash_safely(self.client, self.image, flash_history(), self.key, self.level,
                                            self.progress.emit, name=self.name))  # fmt: skip
        except Exception as exc:  # the link went away before anything was flashed: reported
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
        self._doip: Any = None
        self._kline: Any = None
        self.kline_serial: Any = None
        """A serial port object to use for the K-line instead of the port named (a simulated cable, say)."""
        self.odx: Any = None
        """The ECU's description (a nervus.odx.OdxDatabase), once loaded."""
        self._stop_server: Any = None
        self.seed_key: Any = None
        self.session_kind = DEFAULT
        self.keep_alive = QTimer(self)
        self.keep_alive.setInterval(2000)
        self.keep_alive.timeout.connect(self._tester_present)
        self.lock = threading.Lock()
        self._flashing: tuple[QThread, _Flasher] | None = None
        """The flash's thread and worker while a flash runs."""

        # ---- connection
        self.source = QComboBox()
        self.source.addItems([CAN_SOURCE, SIMULATED, DOIP_SOURCE, KLINE_SOURCE])
        self.protocol = QComboBox()
        self.protocol.addItems([UDS, KWP])
        self.protocol.setToolTip("UDS (ISO 14229) for ECUs from about 2008; KWP2000 (ISO 14230) for older ones. "
                                 "Flashing is over UDS.")  # fmt: skip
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
        self.doip_host = QLineEdit("")
        self.doip_host.setPlaceholderText("the car's address, or Find")
        self.doip_target = QLineEdit("1001")
        self.doip_target.setMaximumWidth(70)
        self.doip_target.setToolTip("The ECU's logical address (hex): the gateway's, or the ECU's behind it")
        self.doip_tester = QLineEdit("0E00")
        self.doip_tester.setMaximumWidth(70)
        self.doip_tester.setToolTip("The tester's own logical address (hex): 0E00 to 0E7F for external testers")
        find = QPushButton("Find")
        find.setToolTip("Ask the network which cars answer (a vehicle identification broadcast)")
        find.clicked.connect(lambda: self.find_vehicles())
        from nervus.doip import TlsOptions

        self.doip_tls_options = TlsOptions()
        self.doip_tls = QCheckBox("TLS")
        self.doip_tls.setToolTip("Over TLS (port 3496), as newer cars want (ISO 13400-2:2019): their certificate is "
                                 "checked against the maker's CA; choose it with Certificates…")  # fmt: skip
        certs = QPushButton("Certificates…")
        certs.setToolTip("The maker's CA certificate, and the tester's own certificate and key if the car asks")
        certs.clicked.connect(lambda: self.choose_certificates())
        doip_page = QWidget()
        dl = QHBoxLayout(doip_page)
        dl.setContentsMargins(0, 0, 0, 0)
        doip_fields: list[tuple[str, QWidget]] = [("Address", self.doip_host), ("", find),
                                                  ("ECU", self.doip_target), ("Tester", self.doip_tester),
                                                  ("", self.doip_tls), ("", certs)]  # fmt: skip
        for label, widget in doip_fields:
            if label:
                dl.addWidget(QLabel(label))
            dl.addWidget(widget)
        self.kline_port = QComboBox()
        self.kline_port.setEditable(True)
        self.kline_port.setToolTip("The cable's serial port (/dev/cu.usbserial-… on a Mac, COM3 on Windows)")
        self.kline_port.addItems(_serial_ports())
        self.kline_address = QLineEdit("01")
        self.kline_address.setMaximumWidth(50)
        self.kline_address.setToolTip("The ECU's K-line address (hex): 01 or 10 for the engine on many cars; the "
                                      "maker chose it")  # fmt: skip
        self.kline_init = QComboBox()
        self.kline_init.addItems(["fast", "slow (5 baud)"])
        self.kline_init.setToolTip("How the ECU is woken: fast for most KWP2000 ECUs, slow (5 baud) for older ones")
        kline_page = QWidget()
        kl = QHBoxLayout(kline_page)
        kl.setContentsMargins(0, 0, 0, 0)
        for label, widget in (("Port", self.kline_port), ("ECU", self.kline_address), ("Init", self.kline_init)):
            kl.addWidget(QLabel(label))
            kl.addWidget(widget)
        kl.addStretch(1)
        pages = QStackedWidget()
        pages.addWidget(can_page)
        pages.addWidget(sim_page)
        pages.addWidget(doip_page)
        pages.addWidget(kline_page)
        self.source.currentTextChanged.connect(
            lambda text: self.protocol.setCurrentText(KWP) if text == KLINE_SOURCE else None)  # fmt: skip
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
        snapshot = QPushButton("Snapshot")
        snapshot.setToolTip("The selected code's snapshot (freeze frame): the values when it was set (UDS)")
        snapshot.clicked.connect(lambda: self.read_snapshot())
        self.codes = QTableWidget(0, 3)
        self.codes.setHorizontalHeaderLabels(["Code", "Status", "Description"])
        for col, mode in ((0, QHeaderView.ResizeMode.ResizeToContents), (1, QHeaderView.ResizeMode.ResizeToContents),
                          (2, QHeaderView.ResizeMode.Stretch)):  # fmt: skip
            self.codes.horizontalHeader().setSectionResizeMode(col, mode)
        self.codes.verticalHeader().setVisible(False)
        codes_page = QWidget()
        v = QVBoxLayout(codes_page)
        row = QHBoxLayout()
        for button in (read_codes, self.mask_box, clear_codes, snapshot):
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
        self.unlock_level = QSpinBox()
        self.unlock_level.setRange(1, 0x7F)
        self.unlock_level.setSingleStep(2)
        self.unlock_level.setDisplayIntegerBase(16)
        self.unlock_level.setPrefix("level 0x")
        self.unlock_level.setToolTip("The security level to unlock (odd: 1 for most extended-session work; the "
                                     "seed-and-key file gets the level too, if it takes one)")  # fmt: skip
        unlock = QPushButton("Unlock")
        unlock.setToolTip("Security access with the seed-and-key file")
        unlock.clicked.connect(lambda: self.unlock(self.unlock_level.value()))
        every = QPushButton("All ECUs…")
        every.setToolTip("Ask every ECU on the bus (7E0-7E7) for its identification and codes, and save it as a PDF")
        every.clicked.connect(self._scan_all)
        describe = QPushButton("Description…")
        describe.setToolTip("The ECU's ODX file or PDX package: data and trouble codes by name, values decoded")
        describe.clicked.connect(self._choose_odx)
        read_all = QPushButton("Read all described")
        read_all.setToolTip("Read every data identifier the description has")
        read_all.clicked.connect(lambda: self.read_described())
        services = QPushButton("Services…")
        services.setToolTip("Every service of the ECU's description, sent with its parameters by name, the answer "
                            "decoded (routines with options, writing values)")  # fmt: skip
        services.clicked.connect(lambda: self.show_services())
        control = QPushButton("Control…")
        control.setToolTip("Input/output control (0x2F) of the identifier: set an actuator (a fan, a lamp, a valve) "
                           "to a value, hold it, or give it back to the ECU. Only with the car standing.")  # fmt: skip
        control.clicked.connect(self._io_control)
        self.data = QTableWidget(0, 3)
        self.data.setHorizontalHeaderLabels(["Identifier", "Name", "Value"])
        self.data.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.data.verticalHeader().setVisible(False)
        data_page = QWidget()
        v = QVBoxLayout(data_page)
        row = QHBoxLayout()
        report = QPushButton("Report (PDF)…")
        report.setToolTip("The ECU's identification and its trouble codes, as a PDF")
        report.clicked.connect(self._save_report)
        left: list[QWidget] = [read_id, report, every, describe, read_all, services, QLabel("Identifier"), self.did,
                               read_did, write_did, control]  # fmt: skip
        right: list[QWidget] = [self.session, set_session, self.unlock_level, unlock]
        for item in left:
            row.addWidget(item)
        row.addStretch(1)
        for item in right:
            row.addWidget(item)
        v.addLayout(row)
        v.addWidget(self.data, 1)

        # ---- flash
        self.image_path = QLineEdit()
        self.image_path.setPlaceholderText(
            "a memory image (.hex, .s19, .s28, .s37) or a flash container (.pdx, .odx-f)"
        )
        self.flash_session: str | None = None
        """The session of a flash container to flash (None: asked when the container is chosen)."""
        self.container_session: Any = None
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
        self.last_good_button = QPushButton("The last software that worked…")
        self.last_good_button.setToolTip("Flash the image of the last flash of this ECU that worked (from the "
                                         "history in Documents/Nervus/flash)")  # fmt: skip
        self.last_good_button.clicked.connect(lambda: self.flash_last_good())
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
        buttons = QHBoxLayout()
        buttons.addWidget(self.flash_button)
        buttons.addWidget(self.last_good_button)
        buttons.addStretch(1)
        f.addRow("", buttons)
        f.addRow("Progress", self.progress)
        f.addRow("", QLabel("<small>Programming: the ECU's identification is read and, if its bootloader allows, the "
                            "memory about to be overwritten is backed up. Then the programming session, security "
                            "access, and for every segment erase, download and check (CRC-32), the dependency "
                            "check and a reset. If it fails, the backup is flashed back. Every flash is logged in "
                            "Documents/Nervus/flash.</small>"))  # fmt: skip

        self.log = QListWidget()
        tabs = QTabWidget()
        tabs.addTab(codes_page, "Trouble codes")
        tabs.addTab(data_page, "Data and sessions")
        tabs.addTab(flash_page, "Flash")
        tabs.addTab(self._routines_page(), "Routines")
        tabs.addTab(self.log, "Log")
        self.tabs = tabs

        top = QHBoxLayout()
        top.addWidget(QLabel("Source"))
        top.addWidget(self.source)
        top.addWidget(self.protocol)
        top.addWidget(pages, 1)
        top.addWidget(key_button)
        top.addWidget(self.connect_button)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(tabs, 1)

    # ------------------------------------------------------------------ connection

    @property
    def is_flashing(self) -> bool:
        return self._flashing is not None

    def _refuse_while_flashing(self, what: str) -> bool:
        """True (and says so) while a flash runs: nothing else may use the connection then."""
        if self.is_flashing:
            self._error(f"{what}: wait until the flash has finished (it must not be interrupted).")
            return True
        return False

    def toggle_connection(self) -> None:
        if self._refuse_while_flashing("Disconnect"):
            return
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
        if self._kline is not None:  # the K-line ends the communication after 5 quiet seconds, in any session
            self.keep_alive.start()
        self.status.setText("Connected. Reading is safe; clearing codes, writing data and flashing change the ECU.")
        self._log("connected")
        return True

    def _open(self) -> UdsClient:
        from nervus.uds import CanTransport, DirectTransport

        kwp = self.protocol.currentText() == KWP
        if self.source.currentText() == SIMULATED and kwp:
            from nervus.kwp import KwpClient, KwpServer
            from nervus.obd_sim import ecu

            self.server = KwpServer(ecu(self.ecu_name.text().strip() or "ecu"), {0x87: b"NV-0001"})
            return KwpClient(DirectTransport(self.server))  # type: ignore[return-value]
        if self.source.currentText() == SIMULATED:
            from nervus.datasets import MemoryImage
            from nervus.obd_sim import ecu
            from nervus.uds import UdsServer

            self.server = UdsServer(ecu(self.ecu_name.text().strip() or "ecu"),
                                    dids={0xF195: b"Nervus simulated ECU", 0xF187: b"NV-0001"},
                                    outputs={0xD001: b"\x00", 0xD002: b"\x00\x00"},  # a fan (on/off), a valve (%)
                                    routines={0x0203: lambda _data: b"\x00"},  # a throttle learn: done
                                    flash_memory=MemoryImage([(0x8000, b"\xff" * 0x10000), (0x80000, b"\xff" * 0x1000)]),
                                    seed_key=self.seed_key)  # fmt: skip
            return UdsClient(DirectTransport(self.server))
        if self.source.currentText() == DOIP_SOURCE:
            from nervus.doip import PORT, TLS_PORT, DoipTransport

            host, _, port = self.doip_host.text().strip().partition(":")
            if not host:
                raise ValueError("the car's address is empty: write it, or press Find")
            tls = self.doip_tls_options if self.doip_tls.isChecked() else None
            self._doip = DoipTransport(host, int(self.doip_target.text(), 16), int(self.doip_tester.text(), 16),
                                       int(port) if port else (TLS_PORT if tls else PORT), tls=tls)  # fmt: skip
            self._log(f"DoIP: {self._doip.secure}")
            if kwp:
                raise ValueError("KWP2000 does not run over Ethernet; choose UDS")
            return UdsClient(self._doip)
        if self.source.currentText() == KLINE_SOURCE:
            from nervus.kline import KLineTransport
            from nervus.kwp import KwpClient

            if not kwp:
                raise ValueError("the K-line speaks KWP2000; choose it as the protocol")
            cable: Any = self.kline_serial or self.kline_port.currentText().strip()
            if not cable:
                raise ValueError("choose the cable's serial port")
            self._kline = KLineTransport(cable, int(self.kline_address.text(), 16),
                                         init="slow" if self.kline_init.currentIndex() else "fast")  # fmt: skip
            self._log(f"K-line: ECU 0x{self._kline.target:02X} woke up, key bytes {self._kline.key_bytes.hex(' ')}")
            return KwpClient(self._kline)  # type: ignore[return-value]
        import can

        kwargs: dict[str, Any] = {"interface": self.interface.currentText().strip(), "channel": self.channel.text()}
        if kwargs["interface"] != "virtual":
            kwargs["bitrate"] = self.bitrate.value()
        self._bus = can.Bus(**kwargs)
        transport = CanTransport(self._bus, int(self.tx.text(), 16), int(self.rx.text(), 16))
        if kwp:
            from nervus.kwp import KwpClient

            return KwpClient(transport)  # type: ignore[return-value]
        return UdsClient(transport)

    def choose_certificates(self, ca: str | None = None, cert: str = "", key: str = "") -> None:
        """The maker's CA certificate (asked for if not given), and the tester's certificate and key if the car
        asks for one; TLS is turned on."""
        if ca is None:
            ca, _ = QFileDialog.getOpenFileName(self, "The maker's CA certificate (PEM)", "",
                                                "Certificates (*.pem *.crt *.cer);;All files (*)")  # fmt: skip
            if not ca:
                return
            if QMessageBox.question(self, "Certificates", "Does the car ask for the tester's own certificate?") \
                    == QMessageBox.StandardButton.Yes:  # fmt: skip
                cert, _ = QFileDialog.getOpenFileName(self, "The tester's certificate (PEM)", "",
                                                      "Certificates (*.pem *.crt *.cer);;All files (*)")  # fmt: skip
                key, _ = QFileDialog.getOpenFileName(self, "The tester's private key (PEM)", "",
                                                     "Keys (*.pem *.key);;All files (*)")  # fmt: skip
        self.doip_tls_options.ca, self.doip_tls_options.cert, self.doip_tls_options.key = ca, cert, key
        self.doip_tls.setChecked(True)
        self.doip_tls.setToolTip(f"Over TLS: CA {Path(ca).name}" + (f", tester {Path(cert).name}" if cert else ""))

    def find_vehicles(
        self, timeout: float = 1.0, broadcast: str = "255.255.255.255", port: int | None = None
    ) -> list[Any]:
        """Ask the network for DoIP vehicles; the first fills in the address and the ECU."""
        from nervus.doip import PORT, discover

        try:
            found = discover(timeout, broadcast, port or PORT)
        except OSError as exc:
            self._error(f"Could not ask the network: {exc}")
            return []
        if not found:
            self._error("No car answered. Is the Ethernet cable in, the ignition on, and the computer's address set "
                        "(the car's network is often 169.254.x.x)?")  # fmt: skip
            return []
        v = found[0]
        self.doip_host.setText(v.ip if port in (None, PORT) else f"{v.ip}:{port}")
        self.doip_target.setText(f"{v.address:04X}")
        self.status.setText(", ".join(f"{x.vin or '(no VIN)'} at {x.ip}, address {x.address:04X}" for x in found))
        return found

    def disconnect_ecu(self) -> None:
        if self.is_flashing:  # closing the link now would stop programming halfway
            self._refuse_while_flashing("Disconnect")
            return
        doip, self._doip = self._doip, None
        if doip is not None:
            doip.close()
        kline, self._kline = self._kline, None
        if kline is not None:
            kline.close()
        if self._bus is not None:
            self._bus.shutdown()
            self._bus = None
        if self.client is not None:
            self._log("disconnected")
        self.client = None
        self.server = None
        self.keep_alive.stop()
        self.connect_button.setText("Connect")

    def closeEvent(self, event: Any) -> None:
        if self._refuse_while_flashing("Close"):
            event.ignore()
            return
        self.disconnect_ecu()
        super().closeEvent(event)

    def _choose_key(self) -> None:
        from nervus.gui.views.calibration import SEED_KEY_FILTER, load_seed_key

        path, _ = QFileDialog.getOpenFileName(self, "Seed and key", "", SEED_KEY_FILTER)
        if path:
            try:
                self.seed_key = load_seed_key(path, self, self.unlock_level.value())
            except (OSError, ValueError, SyntaxError, NervusError) as exc:
                self._error(str(exc))
                return
            self._log(f"seed and key from {Path(path).name}")

    # ------------------------------------------------------------------ services

    def _call(self, what: str, fn: Any) -> Any:
        """Run one service; a refusal goes into the status line and the log."""
        if self.client is None:
            self._error("Connect first.")
            return None
        if self._refuse_while_flashing(what):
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
        answer = self._call("read trouble codes", lambda c: c.dtcs(mask))
        if answer is None:  # refused or failed: the status line says why, and the table keeps what it had
            return []
        codes = list(answer)
        self._codes = codes
        self.codes.setRowCount(len(codes))
        for r, d in enumerate(codes):
            text = str(d)
            description = text.split("  ", 1)[1] if "  " in text else ""
            if self.odx is not None and self.odx.dtc_text(d.raw):
                description = self.odx.dtc_text(d.raw)
            for col, value in enumerate((d.code, ", ".join(d.flags) or "no fault", description)):
                self.codes.setItem(r, col, QTableWidgetItem(value))
        self.status.setText(f"{len(codes)} trouble codes.")
        return codes

    def read_snapshot(self, row: int | None = None) -> dict[str, tuple[float, str]] | None:
        """The snapshot (freeze frame) of the selected code (or *row*), shown in the status line."""
        from nervus.uds import snapshot_values

        r = self.codes.currentRow() if row is None else row
        codes = getattr(self, "_codes", [])
        if not 0 <= r < len(codes) or not callable(getattr(self.client, "snapshot", None)):
            self._error("Read the codes and select one (snapshots are read over UDS).")
            return None
        records = self._call(f"snapshot of {codes[r].code}", lambda c: c.snapshot(codes[r]))
        if records is None:
            return None
        values: dict[str, tuple[float, str]] = {}
        for _n, raw in records:
            values.update(snapshot_values(raw))
        text = ", ".join(f"{k} = {v:g} {u}".strip() for k, (v, u) in values.items()) or "no values Nervus decodes"
        self.status.setText(f"Snapshot of {codes[r].code}: {text}")
        self._log(f"snapshot of {codes[r].code}: {text}")
        return values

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
        described = self.odx.dids.get(did) if self.odx is not None else None
        name = described.name if described is not None else DIDS.get(did, "")
        shown = (described.text(value) or _show(value)) if described is not None and described.values else _show(value)
        for col, text in enumerate((f"{did:04X}", name, shown)):
            self.data.setItem(r, col, QTableWidgetItem(text))

    # ------------------------------------------------------------------ routines

    def _routines_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        self.routine_table = QTableWidget(0, 4)
        self.routine_table.setHorizontalHeaderLabels(["Routine", "Identifier (hex)", "Start data (hex)", "Note"])
        self.routine_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.routine_table.verticalHeader().setVisible(False)
        row = QHBoxLayout()
        for text, tip, fn in (
            ("Start", "Start the selected routine (in the extended session, usually after Unlock)", lambda: self.run_routine(0x01)),
            ("Stop", "Stop it", lambda: self.run_routine(0x02)),
            ("Result", "Ask for its result", lambda: self.run_routine(0x03)),
            ("+", "Add a routine", lambda: self.add_routine()),
            ("−", "Remove the selected routine", self._remove_routine),
            ("From the description", "The routines of the ECU's ODX description", lambda: self.routines_from_odx()),
            ("Open…", "Open a routine library (JSON)", self._open_routines),
            ("Save…", "Save the list as a routine library (JSON), for the next time", self._save_routines),
        ):  # fmt: skip
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, f=fn: f())
            row.addWidget(b)
        row.addStretch(1)
        self.routine_result = QLabel("A library of the ECU's routines: bleed the brakes, learn the throttle, reset "
                                     "adaptations. Only with the car standing, as the workshop manual says.")  # fmt: skip
        self.routine_result.setWordWrap(True)
        v.addLayout(row)
        v.addWidget(self.routine_table, 1)
        v.addWidget(self.routine_result)
        return page

    def routines(self) -> list[Any]:
        from nervus.routines import Routine

        out = []
        for r in range(self.routine_table.rowCount()):
            cells = []
            for c in range(4):
                item = self.routine_table.item(r, c)
                cells.append(item.text().strip() if item is not None else "")
            try:
                rid = int(cells[1].lower().removeprefix("0x"), 16)
            except ValueError:
                continue
            out.append(Routine(cells[0] or f"Routine {rid:04X}", rid, cells[2], cells[3]))
        return out

    def add_routine(self, routine: Any = None) -> None:
        from nervus.routines import Routine

        r = routine or Routine("New routine", 0x0200)
        k = self.routine_table.rowCount()
        self.routine_table.insertRow(k)
        for c, text in enumerate((r.name, f"{r.rid:04X}", r.data, r.note)):
            self.routine_table.setItem(k, c, QTableWidgetItem(text))

    def set_routines(self, routines: list[Any]) -> None:
        self.routine_table.setRowCount(0)
        for r in routines:
            self.add_routine(r)

    def _remove_routine(self) -> None:
        r = self.routine_table.currentRow()
        if r >= 0:
            self.routine_table.removeRow(r)

    def routines_from_odx(self) -> int:
        from nervus.routines import Routine

        if self.odx is None or not self.odx.routines:
            self._error("The description (Description… on the data tab) has no routines.")
            return 0
        known = {r.rid for r in self.routines()}
        new = [Routine(name, rid) for rid, name in sorted(self.odx.routines.items()) if rid not in known]
        for r in new:
            self.add_routine(r)
        return len(new)

    def run_routine(self, control: int = 0x01, row: int | None = None) -> bytes | None:
        """Start (1), stop (2) or ask the result of (3) the selected routine (or *row*); its answer data."""
        r = self.routine_table.currentRow() if row is None else row
        routines = self.routines()
        if not 0 <= r < len(routines):
            self._error("Select a routine first.")
            return None
        routine = routines[r]
        what = {1: "start", 2: "stop", 3: "result of"}.get(control, "control")
        try:
            data = routine.data_bytes() if control == 0x01 else b""
        except NervusError as exc:
            self._error(str(exc))
            return None
        out = self._call(f"{what} {routine.name} ({routine.rid:04X})", lambda c: c.routine(routine.rid, control, data))
        if out is not None:
            self.routine_result.setText(f"{routine.name}: {what} — answer {out.hex(' ').upper() or '(no data)'}")
        return out

    def _open_routines(self) -> None:
        from nervus.routines import load_routines

        path, _ = QFileDialog.getOpenFileName(self, "Routine library", "", "Routine libraries (*.json)")
        if path:
            try:
                self.set_routines(load_routines(path))
            except NervusError as exc:
                self._error(str(exc))

    def _save_routines(self) -> None:
        from nervus.routines import save_routines

        path, _ = QFileDialog.getSaveFileName(self, "Save the routine library", "routines.json", "JSON (*.json)")
        if path:
            self.status.setText(f"Saved {save_routines(self.routines(), path)}")

    def load_odx(self, path: str) -> bool:
        from nervus.odx import OdxError, load_odx

        try:
            self.odx = load_odx(path)
        except (OdxError, OSError) as exc:
            self._error(f"Description: {exc}")
            return False
        self.status.setText(f"{Path(path).name}: {self.odx.name or 'ECU'}, {len(self.odx.dids)} data identifiers, "
                            f"{len(self.odx.dtcs)} trouble codes")  # fmt: skip
        self._log(f"description {Path(path).name}")
        return True

    def _choose_odx(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "The ECU's description", "",
                                              "ODX (*.odx *.odx-d *.pdx);;All files (*)")  # fmt: skip
        if path:
            self.load_odx(path)

    def read_described(self) -> int:
        """Read every data identifier of the description (ODX); how many answered."""
        if self.odx is None or not self.odx.dids:
            self._error("Load the ECU's description (Description…) first.")
            return 0
        self.data.setRowCount(0)
        found = 0
        for did in sorted(self.odx.dids):
            value = self._call(f"read {did:04X}", lambda c, d=did: c.read_did(d))
            if value is not None:
                self._show_data(did, value)
                found += 1
        return found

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

    def show_services(self) -> Any:
        """The services of the ECU's description, with their parameters (see :mod:`uds_services`)."""
        from nervus.gui.views.uds_services import show

        return show(self)

    def write_data(self, did: int, data: bytes) -> bool:
        return bool(self._call(f"write {did:04X} = {data.hex(' ')}", lambda c: c.write_did(did, data) or True))

    def _write_data(self) -> None:
        text, ok = QInputDialog.getText(self, "Write data", f"Bytes for {self.did.text()} (hex, e.g. 03 52):")
        if ok and text.strip():
            try:
                self.write_data(int(self.did.text(), 16), bytes.fromhex(text))
            except ValueError as exc:
                self._error(str(exc))

    def io_control(self, did: int, parameter: int, state: bytes = b"") -> bytes | None:
        """Input/output control of *did*; the state the ECU reports (shown with the data), or None."""
        from nervus.uds import IO_PARAMETERS

        what = f"control {did:04X}: {IO_PARAMETERS.get(parameter, hex(parameter))}" + (
            f" {state.hex(' ')}" if state else "")  # fmt: skip
        out = self._call(what, lambda c: c.io_control(did, parameter, state))
        if out is not None:
            self._show_data(did, out)
        return out

    def _io_control(self) -> None:
        from nervus.uds import ADJUST, IO_PARAMETERS

        try:
            did = int(self.did.text(), 16)
        except ValueError:
            self._error(f"{self.did.text()!r} is not a hexadecimal identifier")
            return
        choices = [IO_PARAMETERS[k] for k in sorted(IO_PARAMETERS, reverse=True)]
        choice, ok = QInputDialog.getItem(self, "Input/output control", f"{did:04X}:", choices, 0, False)
        if not ok:
            return
        parameter = next(k for k, v in IO_PARAMETERS.items() if v == choice)
        state = b""
        if parameter == ADJUST:
            text, ok = QInputDialog.getText(self, "Input/output control", f"The value for {did:04X} (hex bytes):")
            if not ok:
                return
            try:
                state = bytes.fromhex(text)
            except ValueError as exc:
                self._error(str(exc))
                return
        self.io_control(did, parameter, state)

    def change_session(self, kind: int) -> bool:
        """Change the diagnostic session; outside the default one, a tester present every 2 s keeps it open (an
        ECU falls back to the default session after a few seconds of silence)."""
        ok = self._call(f"{SESSIONS.get(kind, kind)} session", lambda c: c.session(kind)) is not None
        if ok:
            self.session_kind = kind
            if kind == DEFAULT and self._kline is None:
                self.keep_alive.stop()
            else:
                self.keep_alive.start()
        return ok

    def _tester_present(self) -> None:
        if self.client is None:
            self.keep_alive.stop()
            return
        if not self.lock.acquire(blocking=False):  # a flash (or a service) is talking to the ECU: that keeps it awake
            return
        try:
            self.client.tester_present()
        except Exception as exc:  # the ECU went away: stop asking, say so
            self.keep_alive.stop()
            self._error(f"tester present: {exc}")
        finally:
            self.lock.release()

    def report_html(self) -> str:
        """The ECU's identification and trouble codes, as HTML (for the PDF report)."""
        import html
        from datetime import datetime

        from nervus.uds import _show

        rows = []
        for did in (0xF190, 0xF187, 0xF188, 0xF189, 0xF18A, 0xF18C, 0xF191, 0xF195, 0xF197):
            value = self._call(f"read {did:04X}", lambda c, d=did: c.read_did(d))
            if value is not None:
                rows.append(f"<tr><td>{did:04X}</td><td>{html.escape(DIDS.get(did, ''))}</td>"
                            f"<td>{html.escape(_show(value))}</td></tr>")  # fmt: skip
        codes = self._call("read trouble codes", lambda c: c.dtcs(0xFF)) or []
        code_rows = "".join(f"<tr><td><b>{html.escape(d.code)}</b></td><td>{html.escape(', '.join(d.flags))}</td>"
                            f"<td>{html.escape(str(d).split('  ', 1)[-1])}</td></tr>" for d in codes)  # fmt: skip
        protocol = getattr(self.client, "protocol", "UDS")
        return (f"<h1>ECU report</h1><p style='color:#666'>{datetime.now():%Y-%m-%d %H:%M} · {protocol} · "
                f"Nervus</p><h2>Identification</h2><table cellpadding='3'>{''.join(rows)}</table>"
                f"<h2>Trouble codes ({len(codes)})</h2>"
                + (f"<table cellpadding='3'>{code_rows}</table>" if codes else "<p>None.</p>"))  # fmt: skip

    def scan_all(self, pairs: list[tuple[int, int]] | None = None, timeout: float = 0.2) -> list[Any]:
        """Every ECU that answers on the CAN bus (connected with a CAN interface): listed with the data, kept for
        :meth:`save_scan_report`."""
        from nervus.flashing import scan_ecus

        if self._bus is None:
            self._error("Connect with a CAN interface first: the scan asks every ECU on that bus.")
            return []
        if self._refuse_while_flashing("Scan"):
            return []
        with self.lock:
            self.scanned = scan_ecus(self._bus, pairs, timeout)
        self.data.setRowCount(0)
        for e in self.scanned:
            r = self.data.rowCount()
            self.data.insertRow(r)
            summary = ", ".join(f"{k} {v}" for k, v in list(e.identification.items())[:3]) or "answers"
            codes = f"; {len(e.codes)} codes" if e.codes else ""
            for col, text in enumerate((f"{e.request_id:03X}", e.name, summary + codes)):
                self.data.setItem(r, col, QTableWidgetItem(text))
        self.status.setText(f"{len(self.scanned)} ECUs answered.")
        self._log(f"scan: {len(self.scanned)} ECUs")
        return list(self.scanned)

    def save_scan_report(self, path: str) -> str:
        from nervus.flashing import scan_report_html

        return self._write_pdf(path, scan_report_html(getattr(self, "scanned", [])))

    def _scan_all(self) -> None:
        if not self.scan_all():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save the report of every ECU", "ecus.pdf", "PDF (*.pdf)")
        if path:
            self.status.setText(f"Saved {self.save_scan_report(path)}")

    def save_report(self, path: str) -> str:
        return self._write_pdf(path, self.report_html())

    def _write_pdf(self, path: str, html_text: str, title: str = "ECU report") -> str:
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        doc = QTextDocument()
        doc.setDefaultStyleSheet("body { font-family: Helvetica, Arial; font-size: 10pt; }")
        doc.setHtml(html_text)
        writer = QPdfWriter(path)
        writer.setTitle(title)
        writer.setResolution(150)
        writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                         QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))  # fmt: skip
        doc.print_(writer)
        self._log(f"report saved: {path}")
        return path

    def _save_report(self) -> None:
        if self.client is None:
            self._error("Connect first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save the report", "ecu-report.pdf", "PDF (*.pdf)")
        if path:
            self.save_report(path)

    def unlock(self, level: int = 0x01) -> bool:
        if self.seed_key is None:
            self._error("Choose the seed-and-key file first (Seed & key…).")
            return False
        if hasattr(self.seed_key, "level"):  # a library computes the key for a level
            self.seed_key.level = level
        return self._call("unlocked", lambda c: c.unlock(self.seed_key, level) or True) is not None

    # ------------------------------------------------------------------ flashing

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Memory image", "", "Memory images and flash containers (*.hex "
                                              "*.ihex *.s19 *.s28 *.s37 *.srec *.mot *.pdx *.odx-f);;All files (*)")  # fmt: skip
        if path:
            self.image_path.setText(path)
            self.flash_session = None
            self._describe_image(path)

    def _container_session(self, path: str) -> Any:
        """The session of a flash container (.pdx, .odx-f) to flash: :attr:`flash_session`, the only one, or the
        one chosen from a list (remembered); None if cancelled."""
        from nervus.odx_flash import load_flash_container

        container = load_flash_container(path)
        names = [s.name for s in container.sessions]
        if self.flash_session not in names:
            if len(names) == 1:
                self.flash_session = names[0]
            else:
                labels = [f"{s.name}" + (" (cannot be flashed)" if s.problems else "") for s in container.sessions]
                label, ok = QInputDialog.getItem(self, "Flash container", "Which session to flash?", labels, 0, False)
                if not ok:
                    return None
                self.flash_session = names[labels.index(label)]
        return container.session(self.flash_session)

    def _describe_image(self, path: str) -> Any:
        from nervus.datasets import DataSetError, MemoryImage
        from nervus.odx_flash import describe

        self.container_session = None
        try:
            if path.lower().endswith((".pdx", ".odx-f")):
                session = self._container_session(path)
                if session is None:
                    return None
                self.container_session = session
                info = describe(session).replace("\n", "<br>")
                if session.problems:
                    self.image_info.setText(f"<span style='color:{current_theme().error}'>{info}</span>")
                    return None
                image = session.image()
                self.image_info.setText(
                    info + "<br>" + ", ".join(f"0x{a:X}: {len(d)} bytes" for a, d in image.segments)
                )
                return image
            image = MemoryImage.load(path)
        except (OSError, DataSetError, NervusError) as exc:
            self.image_info.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
            return None
        self.image_info.setText(", ".join(f"0x{a:X}: {len(d)} bytes" for a, d in image.segments))
        return image

    def flash(self, confirm: bool = True, wait: bool = False, path: str | None = None) -> bool:
        """Program the chosen image (or *path*) in a thread, after showing what is in the ECU now and what will
        be; *wait* blocks until it is done."""
        from nervus.flashing import identification, image_crc

        if self.client is None:
            self._error("Connect first.")
            return False
        if self._refuse_while_flashing("Flash"):
            return False
        path = path or self.image_path.text()
        image = self._describe_image(path)
        if image is None:
            return False
        if confirm:
            now = identification(self.client)
            ident = "\n".join(f"  {k}: {v}" for k, v in now.items()) or "  (the ECU does not say)"
            session = getattr(self, "container_session", None)
            if session is not None:
                from nervus.odx_flash import missing_idents

                missing = missing_idents(session, now)
                if missing:
                    ident += ("\n\n  ! The container expects " + ", ".join(missing) + ", which the ECU does not "
                              "report: it may be software for another ECU.")  # fmt: skip
            segs = ", ".join(f"0x{a:X} ({len(d)} bytes)" for a, d in image.segments)
            text = (f"In the ECU now:\n{ident}\n\nTo be flashed: {Path(path).name}\n  {segs}\n  CRC-32 "
                    f"{image_crc(image)}\n\nThe memory is backed up first if the ECU allows it, and flashed back "
                    "if programming fails. The ECU is reset afterwards. Do this on a bench, never in a vehicle on the "
                    "road.\n\nFlash?")  # fmt: skip
            if QMessageBox.question(self, "Flash", text) != QMessageBox.StandardButton.Yes:
                return False
        self.flash_button.setEnabled(False)
        self.connect_button.setEnabled(False)  # the link stays open until the flash is done
        self.progress.setValue(0)
        self._log(f"flashing {Path(path).name}")
        thread = QThread(self)
        worker = _Flasher(self.client, image, self.seed_key, self.level.value(), Path(path).stem, self.lock)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._flash_progress)
        worker.done.connect(self._flashed)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)  # thread-safe; also while the GUI waits
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._flashing = (thread, worker)
        thread.start()
        if wait:
            thread.wait(60_000)
            QCoreApplication.sendPostedEvents(self)  # the result (queued from the thread) is taken in now
        return True

    @Slot(int, int)
    def _flash_progress(self, done: int, total: int) -> None:
        self.progress.setValue(int(100 * done / max(1, total)))

    @Slot(object)
    def _flashed(self, result: Any) -> None:
        self._flashing = None
        self.flash_button.setEnabled(True)
        self.connect_button.setEnabled(True)
        self.last_result = result
        if isinstance(result, str):
            self._error(f"flashing failed: {result}")
            return
        if not result.ok:
            self._error(result.message)
            return
        self.progress.setValue(100)
        backup = f"; the software from before is kept in {result.backup}" if result.backup else ""
        text = f"{result.message}; the ECU was reset{backup}"
        self.status.setText(text[0].upper() + text[1:] + ".")
        self._log(text)

    def flash_last_good(self, confirm: bool = True, wait: bool = False) -> bool:
        """Flash the image of the last flash of this ECU that worked (from the history)."""
        from nervus.flashing import UNKNOWN_ECU, ecu_name, identification

        if self.client is None:
            self._error("Connect first.")
            return False
        if self._refuse_while_flashing("Flash"):
            return False
        ecu = ecu_name(identification(self.client))
        good = flash_history().last_good(ecu)
        if good is None and ecu == UNKNOWN_ECU:
            self._error("The ECU gives no serial or part number, so no earlier flash can be matched to it. Choose "
                        "the image yourself with Flash….")  # fmt: skip
            return False
        if good is None:
            self._error("No flash of this ECU that worked is in the history (Documents/Nervus/flash).")
            return False
        return self.flash(confirm, wait, str(good))

    # ------------------------------------------------------------------ messages

    def _log(self, text: str) -> None:
        import time

        self.log.addItem(f"{time.strftime('%H:%M:%S')}  {text}")
        self.log.scrollToBottom()

    def _error(self, text: str) -> None:
        self.status.setText(f"<span style='color:{current_theme().error}'>{text}</span>")
        self._log(text)


__all__ = ["PROGRAMMING", "UdsWindow"]
