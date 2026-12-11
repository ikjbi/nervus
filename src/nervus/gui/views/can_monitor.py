"""Tools → CAN Monitor: a real CAN bus live (like PCAN-View or SavvyCAN): every identifier with its data, the
changed bytes and the cycle time; a trace; DBC signals in plots and a dashboard; frames sent once or periodically;
a log replayed onto the bus; and the bus recorded to BLF, ASC or MF4. It only listens until you allow sending."""

from __future__ import annotations

import contextlib
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nervus.can import pack
from nervus.can_monitor import (
    RECORD_SUFFIXES,
    BusMonitor,
    IsoTp,
    Transmit,
    bus_state,
    describe_frame,
    parse_data,
    parse_filter,
    replay,
)
from nervus.gui.theme import current_theme
from nervus.gui.threads import delete_when_finished
from nervus.gui.views.dashboard import DashboardWidget
from nervus.j1939 import J1939

INTERFACES = ("socketcan", "pcan", "kvaser", "vector", "slcan", "gs_usb", "ixxat", "elm327", "virtual", "practice")
PRACTICE = "practice"
"""A made-up car on a simulated bus, with controls to drive it (the CAN sniffing tutorial)."""
ASK_PIDS = (0x0C, 0x0D)
"""Engine speed and speed: what an OBD adapter asks the car while listening, as a reference for the Reverse tab."""
ELM = "elm327"
"""An ELM327 or OBDLink adapter as a listener (its monitor mode); the channel says how it is reached."""
AUTO = "Auto (ask the car)"
"""An OBD adapter asks the car its bit rate (one OBD request); other interfaces need it chosen."""
BITRATES = ("125 kbit/s", "250 kbit/s", "500 kbit/s", "1 Mbit/s")


def parse_bitrate(text: str) -> int | None:
    """Bit/s from ``500 kbit/s``, ``500k``, ``1 Mbit/s`` or ``500000``; None for Auto (or nothing readable)."""
    t = text.strip().lower().replace(" ", "").removesuffix("/s").removesuffix("bit").removesuffix("bps")
    factor = 1
    if t.endswith("k"):
        t, factor = t[:-1], 1000
    elif t.endswith("m"):
        t, factor = t[:-1], 1_000_000
    try:
        value = float(t) * factor
    except ValueError:
        return None
    return int(value) if value > 0 else None


def bitrate_text(bitrate: int) -> str:
    return f"{bitrate / 1e6:g} Mbit/s" if bitrate >= 1_000_000 else f"{bitrate / 1000:g} kbit/s"


BYTES = 8
"""Data byte columns in the monitor (CAN FD frames show their first 8 bytes there, all in the trace)."""
CHANGED = 1.0
"""A byte that changed within this many seconds is highlighted."""
PLOT_SPAN = 30.0
"""Seconds of history in the signal plot."""
RECORD_FILTER = "Vector BLF (*.blf);;Vector ASC (*.asc);;candump log (*.log);;CSV (*.csv);;MDF4 (*.mf4)"


class CanMonitorWindow(QWidget):
    """The CAN Monitor (see the module docs)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("CAN Monitor")
        self.resize(1200, 760)
        self.bus: Any = None
        self.notifier: Any = None
        self.reader: Any = None
        self.logger: Any = None
        self.record_path = ""
        self.monitor = BusMonitor()
        self.dbc_path = ""
        self.t0: float | None = None
        self._keep = parse_filter("")
        self._row_of: dict[tuple[int, bool], int] = {}
        self._trace_lines: list[str] = []
        self._isotp = IsoTp()
        self._tasks: list[Any] = []
        self._replay_stop = threading.Event()
        self._replay: threading.Thread | None = None
        self._send_confirmed = False
        self.ask = True
        """Ask before the first frame is sent (tests and scripts set it False)."""
        self.handlers: list[tuple[int | None, Any]] = []
        """Scripts: (identifier or None for every frame, function of the received python-can message)."""

        # connection -------------------------------------------------------------------------------------
        self.interface = QComboBox()
        self.interface.setEditable(True)
        self.interface.addItems(INTERFACES)
        self.interface.currentTextChanged.connect(self._interface_changed)
        self.channel = QLineEdit("can0")
        self.channel.setToolTip("can0 (SocketCAN), PCAN_USBBUS1 (PEAK), 0 (Kvaser, Vector), /dev/ttyACM0 (slcan); "
                                "elm327: a serial port, ble:vLinker or wifi:192.168.0.10:35000")  # fmt: skip
        self.bitrate = QComboBox()
        self.bitrate.setEditable(True)
        self.bitrate.addItems(BITRATES)
        self.bitrate.setCurrentText("500 kbit/s")
        self.bitrate.setMinimumContentsLength(16)  # "Auto (ask the car)" and "500 kbit/s" in full
        self.bitrate.setToolTip("Cars since 2008: 500 kbit/s on the OBD port's CAN; trucks (J1939): 250 kbit/s. With an "
                                "OBD adapter (elm327), Auto asks the car: the adapter sends one OBD request, as any "
                                "scan tool does, and the status line says what it found.")  # fmt: skip
        self.find_btn = QPushButton("Find…")
        self.find_btn.setToolTip("List the adapters on this computer: Bluetooth LE OBD adapters and serial ports for "
                                 "elm327, the channels python-can finds for the others")  # fmt: skip
        self.find_btn.clicked.connect(self.find_adapters)
        self.found: list[tuple[str, str]] = []
        """(label, channel) of what Find… found."""
        self._finder: Any = None
        self.fd = QCheckBox("CAN FD")
        self.listen_only = QCheckBox("Listen only")
        self.listen_only.setChecked(True)
        self.listen_only.setToolTip("Never send a frame (and ask the interface not to acknowledge, where it can). "
                                    "Untick to send or replay: only on a bench or with the car standing still.")  # fmt: skip
        self.listen_only.toggled.connect(self._listen_changed)
        self.ask_car = QCheckBox("Ask the car")
        self.ask_car.setToolTip("An OBD adapter (elm327): ask the car for engine speed and speed once a second while "
                            "listening (some 0.1 s of frames are lost each time), so the Reverse tab can fit the car's "
                            "own messages to them with only this one adapter")  # fmt: skip
        self.ask_car.hide()
        self.j1939 = QCheckBox("J1939")
        self.j1939.setToolTip("Trucks, buses, tractors, machines: name the 29-bit frames by their parameter group, "
                              "join transport messages (BAM, RTS/CTS) and show DM1 trouble codes in the trace")  # fmt: skip
        self._j1939 = J1939()
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setDefault(True)
        self.connect_btn.clicked.connect(self.toggle_connection)
        dbc_btn = QPushButton("DBC file…")
        dbc_btn.clicked.connect(self._choose_dbc)
        edit_btn = QPushButton("Edit DBC…")
        edit_btn.setToolTip(
            "The messages and signals in a table: write a DBC file for a bus that has none, or change one"
        )
        edit_btn.clicked.connect(lambda: self.edit_dbc())
        self.dbc_label = QLabel("no DBC file: raw frames")
        self.dbc_label.setObjectName("muted")
        top = QHBoxLayout()
        for w in (QLabel("Interface"), self.interface, QLabel("Channel"), self.channel, self.find_btn, QLabel("Bit rate"),
                  self.bitrate, self.fd, self.listen_only, self.ask_car, self.j1939, self.connect_btn, dbc_btn, edit_btn, self.dbc_label):  # fmt: skip
            top.addWidget(w)
        top.addStretch(1)

        # monitor ----------------------------------------------------------------------------------------
        self.table = QTableWidget(0, 5 + BYTES)
        self.table.setHorizontalHeaderLabels(["ID", "Message", "DLC", *(f"B{k}" for k in range(BYTES)), "Count",
                                              "Cycle [ms]"])  # fmt: skip
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 90)
        self.table.setColumnWidth(2, 44)
        for k in range(BYTES):
            self.table.setColumnWidth(3 + k, 34)
        mono = QFont("Menlo")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.table.setFont(mono)
        self.table.itemSelectionChanged.connect(self._show_decoded)
        self.decoded = QTableWidget(0, 3)
        self.decoded.setHorizontalHeaderLabels(["Signal", "Value", "Unit"])
        self.decoded.verticalHeader().setVisible(False)
        self.decoded.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.decoded.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        mon = QSplitter()
        mon.addWidget(self.table)
        mon.addWidget(self.decoded)
        mon.setSizes([820, 340])

        # trace ------------------------------------------------------------------------------------------
        self.trace = QPlainTextEdit()
        self.trace.setReadOnly(True)
        self.trace.setMaximumBlockCount(3000)
        self.trace.setFont(mono)

        # signals ----------------------------------------------------------------------------------------
        self.signal_filter = QLineEdit()
        self.signal_filter.setPlaceholderText("Filter signals")
        self.signal_filter.textChanged.connect(self._filter_signals)
        self.signal_list = QListWidget()
        self.signal_list.itemChanged.connect(lambda _i: self._watch())
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.4)
        self.plot.setLabel("bottom", "time", units="s")
        self.legend = self.plot.addLegend(offset=(10, 10))
        self._curves: dict[str, Any] = {}
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.signal_filter)
        lv.addWidget(self.signal_list)
        sig = QSplitter()
        sig.addWidget(left)
        sig.addWidget(self.plot)
        sig.setSizes([300, 860])
        self.dashboard = DashboardWidget()

        # transmit ---------------------------------------------------------------------------------------
        self.tx_table = QTableWidget(0, 5)
        self.tx_table.setHorizontalHeaderLabels(["ID (hex)", "Extended", "Data (hex)", "Period [ms]", "Message"])
        self.tx_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tx_table.verticalHeader().setVisible(False)
        add = QPushButton("+ Frame")
        add.clicked.connect(lambda: self.add_transmit(Transmit(0x100, bytes(8))))
        self.from_dbc = QPushButton("From DBC ▾")
        self.from_dbc.setToolTip("A frame of a DBC message with its signals' start values (change the data after)")
        self.from_dbc.setMenu(QMenu(self))
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove_transmit)
        self.send_btn = QPushButton("Send once")
        self.send_btn.clicked.connect(lambda: self.send_selected())
        self.periodic_btn = QPushButton("Send periodically")
        self.periodic_btn.setCheckable(True)
        self.periodic_btn.setToolTip("Every row with a period, until pressed again")
        self.periodic_btn.toggled.connect(self._periodic)
        self.replay_btn = QPushButton("Replay a log…")
        self.replay_btn.setCheckable(True)
        self.replay_btn.setToolTip("Send a recorded log (BLF, ASC, TRC, candump) onto the bus with its timing")
        self.replay_btn.toggled.connect(self._replay_toggled)
        self.tx_note = QLabel("")
        self.tx_note.setWordWrap(True)
        tx_buttons = QHBoxLayout()
        for w in (add, self.from_dbc, remove, self.send_btn, self.periodic_btn, self.replay_btn):
            tx_buttons.addWidget(w)
        tx_buttons.addStretch(1)
        tx = QWidget()
        tv = QVBoxLayout(tx)
        tv.addLayout(tx_buttons)
        tv.addWidget(self.tx_table, 1)
        tv.addWidget(self.tx_note)

        self.tabs = QTabWidget()
        self.tabs.addTab(mon, "Monitor")
        self.tabs.addTab(self.trace, "Trace")
        self.tabs.addTab(sig, "Signals")
        self.tabs.addTab(self.dashboard, "Dashboard")
        self.tabs.addTab(tx, "Transmit")
        from nervus.gui.views.can_reverse_panel import ReversePanel

        self.reverse = ReversePanel(self)
        self.tabs.addTab(self.reverse, "Reverse")

        # bottom -----------------------------------------------------------------------------------------
        self.pause = QCheckBox("Pause")
        self.pause.setToolTip("Stop updating (frames are still recorded, if recording)")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter IDs: 7E8-7EF, 100, 18DA*, !200")
        self.filter.setMinimumWidth(260)
        self.filter.textChanged.connect(self._filter_changed)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)
        self.record_btn = QPushButton("● Record…")
        self.record_btn.setCheckable(True)
        self.record_btn.setToolTip("Record every frame to a BLF, ASC, candump, CSV or MF4 file (open it in the "
                                   "Data Inspector with the DBC file afterwards)")  # fmt: skip
        self.record_btn.toggled.connect(self._record_toggled)
        self.stats = QLabel("Not connected")
        bottom = QHBoxLayout()
        for w in (self.pause, self.filter, clear, self.record_btn):
            bottom.addWidget(w)
        bottom.addWidget(self.stats, 1)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        from nervus.gui.views.practice_car_panel import PracticeCarPanel

        self.practice = PracticeCarPanel(self)
        layout.addWidget(self.practice)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(bottom)

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self._listen_changed(True)

    # connection ---------------------------------------------------------------------------------------------

    def toggle_connection(self) -> None:
        if self.bus is None:
            self.connect_bus()
        else:
            self.disconnect_bus()

    def connect_bus(self, bus: Any = None) -> bool:
        """Open the chosen interface (or use *bus*, a python-can bus) and start listening."""
        try:
            import can
        except ImportError:
            self.stats.setText("The CAN Monitor needs python-can: uv sync --extra can")
            return False
        try:
            if bus is None and self.interface.currentText().strip() == ELM:
                bus = self._elm_bus()
            if bus is None and self.interface.currentText().strip() == PRACTICE:
                bus = self.practice.start()
            if bus is None:
                kwargs: dict[str, Any] = {"interface": self.interface.currentText().strip(),
                                          "channel": self.channel.text().strip() or None}  # fmt: skip
                if kwargs["interface"] != "virtual":
                    rate = parse_bitrate(self.bitrate.currentText())
                    if rate is None:
                        raise ValueError("choose the bit rate (Auto works with an OBD adapter, elm327); most cars use "
                                         "500 kbit/s")  # fmt: skip
                    kwargs["bitrate"] = rate
                    if self.fd.isChecked():
                        kwargs["fd"] = True
                bus = can.Bus(**kwargs)
            if self.listen_only.isChecked():  # where the interface can: do not even acknowledge frames
                with contextlib.suppress(Exception):
                    bus.state = can.BusState.PASSIVE
        except Exception as exc:  # no driver, no device, wrong channel
            self.stats.setText(f"<span style='color:{current_theme().error}'>Cannot open the interface: {exc}</span>")
            return False
        self.bus = bus
        found = getattr(bus, "bitrate", None)  # an OBD adapter on Auto: what the car said
        self.monitor.bitrate = (
            (found if isinstance(found, int) else None) or parse_bitrate(self.bitrate.currentText()) or 500_000
        )
        self.reader = can.BufferedReader()
        self.notifier = can.Notifier(bus, [self.reader], timeout=0.1)
        self.t0 = None
        self._send_confirmed = False
        self.connect_btn.setText("Disconnect")
        self.stats.setText("Connected: listening" + (f" at {bitrate_text(found)}, found by asking the car"
                                                     if isinstance(found, int) and self.bitrate.currentText() == AUTO
                                                     else ""))  # fmt: skip
        self.timer.start()
        return True

    def _elm_bus(self) -> Any:
        """An ELM327 in monitor mode: the channel is a serial port, ``ble:NAME`` or ``wifi:HOST:PORT``."""
        from nervus.can_elm import ElmBus
        from nervus.obd_link import open_transport

        channel = self.channel.text().strip()
        if channel.lower().startswith("ble:"):
            transport = open_transport(ble=channel[4:])
        elif channel.lower().startswith("wifi"):
            transport = open_transport(wifi=channel.partition(":")[2])
        else:
            transport = open_transport(port=channel)
        self.listen_only.setChecked(True)  # an adapter in monitor mode only listens
        one = self.filter.text().strip()  # one identifier in the filter: the adapter itself passes only that one,
        only = int(one, 16) if re.fullmatch(r"[0-9A-Fa-f]{3}|[0-9A-Fa-f]{8}", one) else None  # so none are lost
        return ElmBus(transport, parse_bitrate(self.bitrate.currentText()),  # None: Auto, ask the car
                      extended=only is not None and len(one) == 8, filter_id=only,
                      ask=ASK_PIDS if self.ask_car.isChecked() and only is None else ())  # fmt: skip

    def _interface_changed(self, name: str) -> None:
        """An OBD adapter can ask the car its bit rate: offer Auto, and choose it; other interfaces cannot."""
        k = self.bitrate.findText(AUTO)
        self.ask_car.setVisible(name.strip() == ELM)
        if name.strip() == PRACTICE:
            self.channel.setText("")
            self.channel.setPlaceholderText("a made-up car: no channel needed")
        if name.strip() == ELM:
            if k < 0:
                self.bitrate.insertItem(0, AUTO)
            self.bitrate.setCurrentText(AUTO)
            if self.channel.text().strip() in ("", "can0"):
                self.channel.setPlaceholderText("press Find… (ble:vLinker, a serial port, wifi:192.168.0.10:35000)")
                self.channel.clear()
        elif k >= 0:
            was_auto = self.bitrate.currentText() == AUTO
            self.bitrate.removeItem(k)
            if was_auto:
                self.bitrate.setCurrentText("500 kbit/s")
        self.bitrate.setMinimumContentsLength(16)  # "Auto (ask the car)" and "500 kbit/s" in full

    def find_adapters(self) -> None:
        """Look for adapters (Bluetooth LE takes a few seconds, in a thread); the results open as a list to pick from
        (:meth:`choose_found`)."""
        self.found = []
        name = self.interface.currentText().strip()
        if name == PRACTICE:
            self.stats.setText("The practice car needs no adapter: press Connect")
            return
        if name != ELM:
            try:
                import can

                configs = can.detect_available_configs(interfaces=[name])
            except Exception as exc:  # no driver for it
                self.stats.setText(f"Nothing found for {name}: {exc}")
                return
            self._show_found([(f"{c.get('channel')}", str(c.get("channel"))) for c in configs])
            return
        from nervus.gui.views.obd_dialog import serial_ports

        self.found = [(f"Serial port {p}", p) for p in serial_ports()]
        self.find_btn.setEnabled(False)
        self.stats.setText("Looking for Bluetooth LE OBD adapters (5 s)… Plug the adapter in, ignition on.")
        from PySide6.QtCore import QThread

        from nervus.gui.views.obd_dialog import _Scanner

        thread = QThread(self)
        worker = _Scanner()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(self._scanned)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._finder = (thread, worker)
        thread.start()

    def _scanned(self, devices: Any) -> None:
        from nervus.obd_link import WIFI_HOST, WIFI_PORT

        self.find_btn.setEnabled(True)
        ble: list[tuple[str, str]] = []
        if isinstance(devices, str):  # Bluetooth is off, or not allowed (macOS)
            self.stats.setText(f"<span style='color:{current_theme().error}'>{devices}</span>")
        else:
            devices = sorted(devices, key=lambda d: not d.looks_like_obd)
            ble = [(f"Bluetooth: {d}", f"ble:{d.name or d.address}") for d in devices]
        wifi = [(f"Wi-Fi adapter ({WIFI_HOST}:{WIFI_PORT}): join its network first", f"wifi:{WIFI_HOST}:{WIFI_PORT}")]
        self._show_found(ble + self.found + wifi)

    def _show_found(self, found: list[tuple[str, str]]) -> None:
        from PySide6.QtWidgets import QMenu

        self.found = found
        if not found:
            self.stats.setText("No adapter found. Is it plugged in (and not connected to a phone)?")
            return
        self.stats.setText(f"Found {len(found)}: choose one from the list")
        menu = QMenu(self)
        for k, (label, _channel) in enumerate(found):
            action = menu.addAction(label)
            action.triggered.connect(lambda _c=False, k=k: self.choose_found(k))
        menu.popup(self.find_btn.mapToGlobal(self.find_btn.rect().bottomLeft()))
        self._found_menu = menu

    def choose_found(self, k: int) -> None:
        label, channel = self.found[k]
        self.channel.setText(channel)
        self.stats.setText(f"{label}: press Connect")

    def disconnect_bus(self) -> None:
        self.timer.stop()
        self.periodic_btn.setChecked(False)
        self.replay_btn.setChecked(False)
        self.record_btn.setChecked(False)
        if self.notifier is not None:
            self.notifier.stop()
        if self.bus is not None:
            with contextlib.suppress(Exception):
                self.bus.shutdown()
        self.bus = self.notifier = self.reader = None
        self.practice.stop()
        self.connect_btn.setText("Connect")
        self.stats.setText("Not connected")

    def closeEvent(self, event: Any) -> None:
        self.disconnect_bus()
        super().closeEvent(event)

    # the DBC file -------------------------------------------------------------------------------------------

    def _choose_dbc(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "DBC file", "", "DBC files and car profiles (*.dbc *.nervcar)")
        if path:
            self.load_dbc(path)

    def load_dbc(self, path: str) -> bool:
        """Decode with a DBC file, or with the CAN messages of a car profile (``.nervcar``)."""
        from nervus.can import load_dbc

        try:
            if path.lower().endswith(".nervcar"):
                from nervus.car_file import CarFile

                inner = CarFile.load(path).dbc_file()
                if inner is None:
                    raise ValueError(f"{Path(path).name} has no CAN messages yet: find some with the Reverse tab")
                messages = load_dbc(str(inner))
            else:
                messages = load_dbc(path)
        except Exception as exc:  # cantools missing, or a broken file
            self.dbc_label.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
            return False
        self.dbc_path = path
        self.set_messages(messages, Path(path).name)
        return True

    def set_messages(self, messages: dict[str, Any], label: str = "edited") -> None:
        """Decode with these messages (by name): the monitor, the signal list, the dashboard and *From DBC*."""
        self.monitor.set_dbc(messages)
        self.dbc_label.setText(f"{label}: {len(messages)} messages")
        self.signal_list.blockSignals(True)
        self.signal_list.clear()
        for name, unit in self.monitor.signals():
            item = QListWidgetItem(f"{name} [{unit}]" if unit else name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.signal_list.addItem(item)
        self.signal_list.blockSignals(False)
        self.dashboard.set_signals(self.monitor.signals())
        menu = self.from_dbc.menu()
        menu.clear()
        for m in sorted(messages.values(), key=lambda m: m.frame_id):
            menu.addAction(f"{m.frame_id:X}  {m.name}").triggered.connect(
                lambda _c=False, m=m: self.add_transmit(Transmit(m.frame_id, bytes(int(x) for x in pack(m, {})),
                                                                 m.is_extended, m.cycle_time or 0.0, m.name)))  # fmt: skip

    # scripting (from the console: mon = can_monitor()) -----------------------------------------------------------

    def on_message(self, can_id: int | None, fn: Any) -> Any:
        """Call ``fn(message)`` for every received frame of *can_id* (None: every frame), in the GUI thread, as the
        frames are shown. A function that raises is dropped. Returns *fn* (to :meth:`remove_handler` it)."""
        self.handlers.append((can_id, fn))
        return fn

    def remove_handler(self, fn: Any) -> None:
        self.handlers = [(i, f) for i, f in self.handlers if f is not fn]

    def send(self, can_id: int, data: bytes, extended: bool = False) -> bool:
        """Send one frame (only with *Listen only* off; the first send asks, unless ``ask`` is False)."""
        row = self.add_transmit(Transmit(can_id, bytes(data), extended))
        try:
            return self.send_selected([row]) == 1
        finally:
            self.tx_table.removeRow(row)

    def values(self) -> dict[str, float]:
        """The latest value of every decoded DBC signal."""
        return {name: v for name, (_t, v) in self.monitor.values.items()}

    def edit_dbc(self) -> Any:
        from nervus.gui.views.dbc_editor import DbcEditor

        dlg = DbcEditor(list(self.monitor.messages.values()),
                        lambda msgs: self.set_messages({m.name: m for m in msgs}, "edited"), self)  # fmt: skip
        dlg.show()
        return dlg

    # receiving ----------------------------------------------------------------------------------------------

    def poll(self) -> int:
        """Take the frames that arrived (called by a timer every 0.1 s); returns how many."""
        if self.reader is None:
            return 0
        n = 0
        paused = self.pause.isChecked()
        while n < 20000:
            msg = self.reader.get_message(0.0)
            if msg is None:
                break
            n += 1
            if paused:
                continue
            self._feed(msg, "rx")
        if not paused:
            self.refresh()
        return n

    def _feed(self, msg: Any, direction: str) -> None:
        stamp = msg.timestamp or time.time()
        if self.t0 is None:
            self.t0 = stamp
        t = stamp - self.t0
        data = bytes(msg.data)
        self.monitor.feed(t, msg.arbitration_id, msg.is_extended_id, data, bool(msg.is_error_frame), direction)
        if direction == "rx" and not msg.is_error_frame:
            for can_id, fn in list(self.handlers):
                if can_id is None or can_id == msg.arbitration_id:
                    try:
                        fn(msg)
                    except Exception as exc:  # a script's error: said once, and the handler is dropped
                        self.handlers.remove((can_id, fn))
                        self.stats.setText(
                            f"<span style='color:{current_theme().error}'>A script stopped: {exc}</span>"
                        )
        if self.reverse.capturing and not msg.is_error_frame:
            self.reverse.add(t, msg.arbitration_id, msg.is_extended_id, data)
        if msg.is_error_frame:
            self._trace_lines.append(f"{t:10.4f}  {direction}  error frame  {data.hex(' ').upper():<24}  "
                                     f"{self.monitor.error_state.last}")  # fmt: skip
            return
        if not self._keep(msg.arbitration_id):
            return
        ident = f"{msg.arbitration_id:08X}" if msg.is_extended_id else f"{msg.arbitration_id:03X}     "
        if msg.is_extended_id:
            meaning = self._j1939.describe(msg.arbitration_id, data) if self.j1939.isChecked() else ""
        else:
            meaning = describe_frame(msg.arbitration_id, data, self._isotp)
        self._trace_lines.append(f"{t:10.4f}  {direction}  {ident}  [{len(data):2d}]  {data.hex(' ').upper():<24}"
                                 + (f"  {meaning}" if meaning else ""))  # fmt: skip

    def refresh(self) -> None:
        """Show what the monitor holds: the table, the trace, the plot, the dashboard and the statistics."""
        now = self.monitor.trace[-1][0] if self.monitor.trace else 0.0
        t = current_theme()
        hot = QColor(t.series[1])
        hot.setAlphaF(0.45)
        rows = self.monitor.rows(self._keep)
        if [(r.can_id, r.extended) for r in rows] != list(self._row_of):
            self.table.setRowCount(len(rows))
            self._row_of = {(r.can_id, r.extended): k for k, r in enumerate(rows)}
        for k, st in enumerate(rows):
            texts = [st.label, st.name, str(len(st.data))]
            texts += [f"{st.data[i]:02X}" if i < len(st.data) else "" for i in range(BYTES)]
            texts += [str(st.count), f"{st.cycle * 1000:.1f}" if st.cycle else ""]
            for c, text in enumerate(texts):
                item = self.table.item(k, c)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(k, c, item)
                if item.text() != text:
                    item.setText(text)
                if 3 <= c < 3 + BYTES:
                    i = c - 3
                    fresh = i < len(st.changed) and now - st.changed[i] < CHANGED
                    item.setBackground(QBrush(hot) if fresh else QBrush())
            first = self.table.item(k, 0)
            if first is not None and st.direction == "tx":
                first.setForeground(QColor(t.accent))
        if self._trace_lines:
            self.trace.appendPlainText("\n".join(self._trace_lines))
            self._trace_lines = []
        self._show_decoded()
        self._draw_signals(now)
        if self.reverse.capturing and self.tabs.currentWidget() is self.reverse:
            self.reverse.info.setText(f"{len(self.reverse.frames)} frames, {self.reverse.now():.1f} s (capturing)")
        self.dashboard.set_values({n: v for n, (_t, v) in self.monitor.values.items()})
        mode = "listening" if self.listen_only.isChecked() else "sending allowed"
        rec = f" · recording {Path(self.record_path).name}" if self.logger is not None else ""
        full = getattr(self.bus, "overflows", 0)  # an OBD adapter that could not pass every frame
        lost = (f" · <span style='color:{current_theme().error}'>buffer full {full}×: frames lost, filter "
                "the IDs you need</span>") if isinstance(full, int) and full else ""  # fmt: skip
        self.stats.setText(f"{self.monitor.rate():.0f} frames/s · load {self.monitor.load():.0%} · "
                           f"{self.monitor.errors} error frames · {len(rows)} IDs · {mode}{rec}{lost}"
                           + self._error_text())  # fmt: skip

    def _error_text(self) -> str:
        """The controller's error state, coloured, for the status line ('' while all is well)."""
        st = self.monitor.error_state
        if self.bus is not None and not self.listen_only.isChecked():  # listening sets the state passive itself
            reported = bus_state(self.bus)
            if reported is not None and (reported != "active" or st.state != "warning"):
                st.state = reported
        text = st.text()
        if not text:
            return ""
        t = current_theme()
        colour = t.warning if st.state in ("active", "warning") else t.error
        last = f": {st.last}" if st.last else ""
        return f" · <span style='color:{colour}'>{text}{last}</span>"

    def _show_decoded(self) -> None:
        r = self.table.currentRow()
        rows = self.monitor.rows(self._keep)
        if r < 0 or r >= len(rows):
            self.decoded.setRowCount(0)
            return
        st = rows[r]
        found = self.monitor.decode(st.can_id, st.extended, st.data)
        self.decoded.setRowCount(len(found))
        for k, (name, (value, unit, label)) in enumerate(sorted(found.items())):
            for c, text in enumerate((name, f"{value:.6g}" + (f" ({label})" if label else ""), unit)):
                item = self.decoded.item(k, c)
                if item is None:
                    self.decoded.setItem(k, c, QTableWidgetItem(text))
                elif item.text() != text:
                    item.setText(text)

    def _filter_changed(self, text: str) -> None:
        try:
            self._keep = parse_filter(text)
            self.filter.setStyleSheet("")
        except ValueError:
            self.filter.setStyleSheet(f"color: {current_theme().error}")
            return
        self._row_of = {}
        self.refresh()

    def clear(self) -> None:
        self.monitor.clear()
        self.trace.clear()
        self._trace_lines = []
        self._row_of = {}
        self.table.setRowCount(0)
        self.t0 = None
        self.refresh()

    # signals ------------------------------------------------------------------------------------------------

    def _filter_signals(self, text: str) -> None:
        for k in range(self.signal_list.count()):
            item = self.signal_list.item(k)
            item.setHidden(bool(text) and text.lower() not in item.text().lower())

    def watched(self) -> list[str]:
        return [str(self.signal_list.item(k).data(Qt.ItemDataRole.UserRole)) for k in range(self.signal_list.count())
                if self.signal_list.item(k).checkState() == Qt.CheckState.Checked]  # fmt: skip

    def _watch(self) -> None:
        names = self.watched()
        self.monitor.watch(names)
        t = current_theme()
        self.plot.clear()
        self.legend.clear()
        self._curves = {n: self.plot.plot(pen=pg.mkPen(t.series[k % len(t.series)], width=2), name=n)
                        for k, n in enumerate(names)}  # fmt: skip

    def _draw_signals(self, now: float) -> None:
        for name, curve in self._curves.items():
            h = self.monitor.history.get(name)
            if h is None or not h[0]:
                continue
            ts, vs = np.fromiter(h[0], float), np.fromiter(h[1], float)
            keep = ts >= now - PLOT_SPAN
            curve.setData(ts[keep], vs[keep])

    # sending ------------------------------------------------------------------------------------------------

    def _listen_changed(self, on: bool) -> None:
        for w in (self.send_btn, self.periodic_btn, self.replay_btn):
            w.setEnabled(not on)
        if self.bus is not None:  # connected: the interface itself goes quiet too (or active again), where it can
            with contextlib.suppress(Exception):
                import can

                self.bus.state = can.BusState.PASSIVE if on else can.BusState.ACTIVE
        if on:
            self.periodic_btn.setChecked(False)
            self.replay_btn.setChecked(False)
        self.tx_note.setText("Listen only: untick it (at the top) to send. Frames you send reach every ECU on "
                             "the bus and can change how the car behaves: only on a bench or with the car "
                             "standing still, never while driving." if on else
                             "Sending is allowed. Sent frames are listed in the monitor in the accent colour.")  # fmt: skip

    def _remove_transmit(self) -> None:
        for r in sorted({i.row() for i in self.tx_table.selectedIndexes()}, reverse=True):
            self.tx_table.removeRow(r)

    def add_transmit(self, frame: Transmit) -> int:
        r = self.tx_table.rowCount()
        self.tx_table.insertRow(r)
        ident = f"{frame.can_id:08X}" if frame.extended else f"{frame.can_id:03X}"
        ext = QTableWidgetItem("")
        ext.setFlags(ext.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        ext.setCheckState(Qt.CheckState.Checked if frame.extended else Qt.CheckState.Unchecked)
        self.tx_table.setItem(r, 0, QTableWidgetItem(ident))
        self.tx_table.setItem(r, 1, ext)
        self.tx_table.setItem(r, 2, QTableWidgetItem(frame.data.hex(" ").upper()))
        self.tx_table.setItem(r, 3, QTableWidgetItem(f"{frame.period * 1000:g}" if frame.period else ""))
        self.tx_table.setItem(r, 4, QTableWidgetItem(frame.message))
        return r

    def transmit(self, row: int) -> Transmit:
        """The frame of a row of the Transmit table (raises ValueError, naming the row, if it is not right)."""

        def cell(c: int) -> str:
            item = self.tx_table.item(row, c)
            return item.text().strip() if item is not None else ""

        try:
            can_id = int(cell(0).lower().removeprefix("0x"), 16)
            ext_item = self.tx_table.item(row, 1)
            extended = ext_item is not None and ext_item.checkState() == Qt.CheckState.Checked
            if can_id > (0x1FFFFFFF if extended else 0x7FF):
                raise ValueError(f"the identifier {cell(0)} is too large for a {'29' if extended else '11'}-bit ID")
            period = float(cell(3).replace(",", ".")) / 1000 if cell(3) else 0.0
            return Transmit(can_id, parse_data(cell(2)), extended, period, cell(4))
        except ValueError as exc:
            raise ValueError(f"row {row + 1}: {exc}") from exc

    def _may_send(self) -> bool:
        if self.bus is None:
            self.tx_note.setText("Connect first.")
            return False
        if self.listen_only.isChecked():
            self.tx_note.setText("Listen only is on: nothing is sent.")
            return False
        if self.ask and not self._send_confirmed:
            answer = QMessageBox.question(
                self, "Send on the CAN bus",
                "Frames you send reach every ECU on this bus and can change how the vehicle behaves. Send only on a "
                "bench or with the vehicle standing still, never while driving.\n\nSend?")  # fmt: skip
            if answer != QMessageBox.StandardButton.Yes:
                return False
        self._send_confirmed = True
        return True

    def send_selected(self, rows: list[int] | None = None) -> int:
        """Send the selected rows (or *rows*) once; returns how many frames were sent."""
        rows = rows if rows is not None else sorted({i.row() for i in self.tx_table.selectedIndexes()})
        if not rows or not self._may_send():
            return 0
        sent = 0
        for r in rows:
            try:
                msg = self.transmit(r).frame()
                self.bus.send(msg)
            except Exception as exc:  # a wrong row, or the interface refused it (bus off, no ACK)
                self.tx_note.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
                break
            msg.timestamp = time.time()
            self._feed(msg, "tx")
            sent += 1
        self.refresh()
        return sent

    def _periodic(self, on: bool) -> None:
        for task in self._tasks:
            with contextlib.suppress(Exception):
                task.stop()
        self._tasks = []
        if not on:
            return
        if not self._may_send():
            self.periodic_btn.setChecked(False)
            return
        try:
            frames = [self.transmit(r) for r in range(self.tx_table.rowCount())]
        except ValueError as exc:
            self.tx_note.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")
            self.periodic_btn.setChecked(False)
            return
        for f in frames:
            if f.period > 0:
                self._tasks.append(self.bus.send_periodic(f.frame(), f.period))
        self.tx_note.setText(f"Sending {len(self._tasks)} frames periodically (press again to stop).")

    def _replay_toggled(self, on: bool) -> None:
        if not on:
            self._replay_stop.set()
            if self._replay is not None:
                self._replay.join(timeout=2.0)
            self._replay = None
            return
        path, _ = QFileDialog.getOpenFileName(self, "Replay a log", "", "CAN logs (*.blf *.asc *.trc *.log *.csv)")
        if not path or not self.replay_file(path):
            self.replay_btn.setChecked(False)

    def replay_file(self, path: str, speed: float = 1.0) -> bool:
        """Send the frames of a log onto the bus with their timing, in the background."""
        if not self._may_send():
            return False
        self._replay_stop = threading.Event()
        bus, stop = self.bus, self._replay_stop

        def run() -> None:
            with contextlib.suppress(Exception):  # the bus went away: the replay just ends
                replay(bus, path, stop, speed)

        self._replay = threading.Thread(target=run, name="can-replay", daemon=True)
        self._replay.start()
        self.tx_note.setText(f"Replaying {Path(path).name} …")
        return True

    # recording ----------------------------------------------------------------------------------------------

    def _record_toggled(self, on: bool) -> None:
        if not on:
            self.stop_recording()
            return
        path, _ = QFileDialog.getSaveFileName(self, "Record the bus", "bus.blf", RECORD_FILTER)
        if not path or not self.start_recording(path):
            self.record_btn.setChecked(False)

    def start_recording(self, path: str) -> bool:
        """Record every frame from now on (BLF, ASC, candump .log, CSV or MF4, by the suffix)."""
        import can

        if self.notifier is None:
            self.stats.setText("Connect first.")
            return False
        if not path.lower().endswith(RECORD_SUFFIXES):
            path += ".blf"
        try:
            self.logger = can.Logger(path)
        except Exception as exc:  # MF4 without asammdf, or a folder that cannot be written
            self.stats.setText(f"<span style='color:{current_theme().error}'>Cannot record: {exc}</span>")
            return False
        self.record_path = path
        self.notifier.add_listener(self.logger)
        self.record_btn.blockSignals(True)
        self.record_btn.setChecked(True)
        self.record_btn.setText("■ Stop recording")
        self.record_btn.blockSignals(False)
        return True

    def stop_recording(self) -> str:
        """Stop recording; returns the file."""
        if self.logger is None:
            return ""
        with contextlib.suppress(Exception):
            if self.notifier is not None:
                self.notifier.remove_listener(self.logger)
        self.logger.stop()
        self.logger = None
        self.record_btn.blockSignals(True)
        self.record_btn.setChecked(False)
        self.record_btn.setText("● Record…")
        self.record_btn.blockSignals(False)
        self.stats.setText(f"Recorded {self.record_path} (open it with Tools → Open Vehicle Log and the DBC file)")
        return self.record_path
