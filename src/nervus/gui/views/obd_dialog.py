"""Tools → Record from OBD-II: read live data from a car (or a simulated ECU) with live plots."""

from __future__ import annotations

import contextlib
import json
import math
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nervus.gps import GPS_UNITS
from nervus.gui.models.simulation_model import SimulationModel
from nervus.gui.theme import current_theme
from nervus.gui.threads import delete_when_finished
from nervus.gui.views.dashboard import DashboardWidget
from nervus.obd import PIDS, SLOW_EVERY, SLOW_PIDS, Elm327, ObdError, RecordingInterruptedError, record
from nervus.obd_custom import CustomPid
from nervus.sim import SimResult
from nervus.triggers import Trigger, holds

if TYPE_CHECKING:
    from nervus.gui.views.pid_editor import CustomPidDialog

ELM327 = "ELM327: USB or Bluetooth (serial port)"
BLE = "ELM327: Bluetooth LE (e.g. iPhone adapters)"
WIFI = "ELM327: WiFi"
CAN, SIMULATED = "CAN interface (python-can)", "Simulated ECU (OBD Responder)"
SOURCES = (ELM327, BLE, WIFI, CAN, SIMULATED)
DEFAULT_PIDS = ("rpm", "speed", "coolant_temp", "engine_load")
MAX_PLOTS = 6


def serial_ports() -> list[str]:
    """Serial ports that may be an ELM327 (USB or Bluetooth), if pyserial is installed."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [p.device for p in list_ports.comports()]


class _Scanner(QObject):
    done = Signal(object)  # list[BleDevice] or an error message

    @Slot()
    def run(self) -> None:
        from nervus.obd_link import LinkError, scan_ble

        try:
            self.done.emit(scan_ble())
        except LinkError as exc:
            self.done.emit(str(exc))


class _Connector(QObject):
    """Opens the link and initialises the adapter in a thread (a scan, a connect and ATZ take seconds)."""

    done = Signal(object, object)  # client, supported PIDs; or None, an error message

    def __init__(self, open_client: Any) -> None:
        super().__init__()
        self.open_client = open_client

    @Slot()
    def run(self) -> None:
        client = None
        try:
            client = self.open_client()
            supported = client.initialize()
        except Exception as exc:  # any failure of the link: shown, and the link closed
            _close(client)
            self.done.emit(None, str(exc) or type(exc).__name__)
        else:
            self.done.emit(client, supported)


class _Answers(QObject):
    """Asks the car for each of its values alone, in a thread (some 80 requests take seconds)."""

    done = Signal(str)


def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        with contextlib.suppress(Exception):  # already gone
            close()


ANSWERS = "copying the car's answers"


def recording_path() -> str:
    """Where a recording is written as it comes (a CSV file per drive), so nothing is lost if the link or Nervus
    stops: the Nervus folder in the documents (``~/Documents/Nervus/recordings``)."""
    from datetime import datetime
    from pathlib import Path

    from PySide6.QtCore import QStandardPaths

    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
    folder = Path(docs) / "Nervus" / "recordings"
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder / f"obd-{datetime.now():%Y%m%d-%H%M%S}.csv")


class _Recorder(QObject):
    sample = Signal(float, object)  # time, {pid: value}
    finished = Signal(object)  # SimResult
    failed = Signal(str)
    interrupted = Signal(object, str)  # what was recorded, why it stopped
    status = Signal(str)  # the link failed / reconnected

    def __init__(self, client: Any, pids: list[str], duration: float, interval: float, stop: threading.Event,
                 trigger: Trigger | None = None, custom: list[CustomPid] | None = None,
                 every: dict[str, int] | None = None, stream: str | None = None,
                 reconnect: Any = None, gps: Any = None) -> None:  # fmt: skip
        super().__init__()
        self.client, self.pids, self.duration, self.interval, self.stop = client, pids, duration, interval, stop
        self.trigger = trigger
        self.custom = list(custom or [])
        self.every, self.stream, self.reconnect, self.gps = every, stream, reconnect, gps

    @Slot()
    def run(self) -> None:
        try:
            res = record(
                self.client,
                self.pids,
                self.duration,
                self.interval,
                on_sample=lambda t, v: self.sample.emit(t, dict(v)),
                should_stop=self.stop.is_set,
                trigger=self.trigger,
                custom=self.custom,
                every=self.every,
                stream=self.stream,
                reconnect=self.reconnect,
                on_status=self.status.emit,
                extra=self.gps.values if self.gps is not None else None,
                extra_units=GPS_UNITS if self.gps is not None else None,
            )
        except RecordingInterruptedError as exc:
            self.interrupted.emit(exc.result, str(exc))
        except Exception as exc:  # any failure of the link (bleak, sockets, serial): reported, never a hang
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.finished.emit(res)


class ObdRecordDialog(QDialog):
    """Connect to a car through an ELM327 or a CAN interface (or to a simulated ECU), choose PIDs and record
    them with live plots; save the drive or open it in the Data Inspector."""

    def __init__(self, sim_model: SimulationModel | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.sim_model = sim_model
        self.setWindowTitle("Record from OBD-II")
        self.resize(980, 720)
        self.client: Any = None
        self.gps: Any = None
        """The GPS of a recording (a nervus.gps.GpsReader), while it records."""
        self.recording: SimResult | None = None
        self._thread: QThread | None = None
        self._stop = threading.Event()
        self.adapter_user = ""
        """What uses the adapter besides a recording ("" nobody): Copy answers, the PID finder, the diagnosis.
        One at a time: two would talk to the car at once and get each other's answers."""
        self._t: list[float] = []
        self._data: dict[str, list[float]] = {}
        self._curves: dict[str, Any] = {}
        self._latest: dict[str, float] = {}
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(100)
        self._redraw.timeout.connect(self._refresh_plots)

        self.source = QComboBox()
        self.source.addItems(list(SOURCES))
        self.port = QComboBox()
        self.port.setEditable(True)
        self.port.addItems(serial_ports())
        self.port.setCurrentText(self.port.currentText() or "/dev/tty.usbserial")
        self.port.setToolTip("A USB adapter, or a classic Bluetooth adapter after pairing it in the system settings")
        self.ble_device = QComboBox()
        self.ble_device.setEditable(True)
        self.ble_device.setMinimumWidth(320)
        self.ble_device.setToolTip("Scan, then choose the adapter (or type part of its name, e.g. vLinker)")
        self.scan_button = QPushButton("Scan")
        self.scan_button.clicked.connect(self.scan)
        ble_row = QWidget()
        bl = QHBoxLayout(ble_row)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self.ble_device, 1)
        bl.addWidget(self.scan_button)
        from nervus.obd_link import WIFI_HOST, WIFI_PORT

        self.wifi_address = QLineEdit(f"{WIFI_HOST}:{WIFI_PORT}")
        self.wifi_address.setToolTip("Join the adapter's WiFi network first; most adapters are at 192.168.0.10:35000")
        self.can_interface = QComboBox()
        self.can_interface.setEditable(True)
        self.can_interface.addItems(["socketcan", "pcan", "kvaser", "vector", "slcan", "virtual"])
        self.can_channel = QLineEdit("can0")
        self.ecu_name = QLineEdit("ecu")
        pages = QStackedWidget()
        for rows in (
            (("Serial port", self.port),),
            (("Device", ble_row),),
            (("Address", self.wifi_address),),
            (("Interface", self.can_interface), ("Channel", self.can_channel)),
            (("ECU name", self.ecu_name),),
        ):
            page = QWidget()
            form = QFormLayout(page)
            form.setContentsMargins(0, 0, 0, 0)
            for label, w in rows:
                form.addRow(label, w)
            pages.addWidget(page)
        self.source.currentIndexChanged.connect(pages.setCurrentIndex)
        self.connect_button = QPushButton("Connect")
        self.connect_button.clicked.connect(lambda: self.connect_in_background())

        self.pid_list = QListWidget()
        for p in PIDS.values():
            item = QListWidgetItem(f"{p.name}  ({p.unit}) — {p.description}")
            item.setData(Qt.ItemDataRole.UserRole, p.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if p.name in DEFAULT_PIDS else Qt.CheckState.Unchecked)
            self.pid_list.addItem(item)
        self.pid_list.setMaximumHeight(170)
        self.pid_filter = QLineEdit()
        self.pid_filter.setPlaceholderText("Search values: boost, exhaust, rail, dpf …")
        self.pid_filter.setClearButtonEnabled(True)
        self.pid_filter.textChanged.connect(lambda _t: self._filter_pids())
        self.tick_all_button = QPushButton("Tick all")
        self.tick_all_button.setToolTip("Tick every value in the list: all the car reports, or those the search shows")
        self.tick_all_button.clicked.connect(lambda: self.tick_shown(True))
        self.untick_all_button = QPushButton("Untick all")
        self.untick_all_button.setToolTip("Untick every value in the list (those the search shows)")
        self.untick_all_button.clicked.connect(lambda: self.tick_shown(False))
        self.supported: set[int] | None = None
        """The PIDs the car reports (after Connect): the others are hidden."""
        self.empty: set[str] = set()
        self.qsettings = getattr(parent, "qsettings", None)
        self.custom: list[CustomPid] = []
        """The manufacturer PIDs (listed after the standard ones; kept for the next time)."""
        self.custom_button = QPushButton("Manufacturer PIDs…")
        self.custom_button.setToolTip("Values beyond the standard list (mode 22 and 21): the gear, the oil "
                                      "temperature, the battery … Import a Torque PID list or write your own.")  # fmt: skip
        self.custom_button.clicked.connect(lambda: self.edit_custom())
        self.car_button = QPushButton("Car…")
        self.car_button.setToolTip("The car's fuel, engine size and fuel price: the fuel used is estimated from the "
                                   "air flow when the car reports no fuel rate")  # fmt: skip
        self.car_button.clicked.connect(lambda: self.edit_car())
        self.profile_button = QPushButton("Car profile ▾")
        self.profile_button.setToolTip("A car profile (.nervcar) keeps the manufacturer PIDs, the CAN messages (a DBC) "
                                       "and the car (Car…) of one car together; the PID finder finds its PIDs")  # fmt: skip
        from PySide6.QtWidgets import QMenu

        profile_menu = QMenu(self)
        profile_menu.addAction("Find manufacturer PIDs…").triggered.connect(lambda: self.find_pids())
        profile_menu.addSeparator()
        profile_menu.addAction("Open a car profile…").triggered.connect(lambda: self._open_profile())
        profile_menu.addAction("Save as a car profile…").triggered.connect(lambda: self._save_profile())
        profile_menu.addSeparator()
        profile_menu.addAction("Copy the car's answers (when a value looks wrong)").triggered.connect(
            lambda: self.copy_answers()
        )
        self.profile_button.setMenu(profile_menu)
        self.profile: Any = None
        """The car profile opened (a :class:`nervus.car_file.CarFile`), if any."""
        stored = self.qsettings.value("obd/custom_pids", "") if self.qsettings is not None else ""
        if stored:
            with contextlib.suppress(ValueError, TypeError, KeyError):
                self.set_custom([CustomPid.from_dict(d) for d in json.loads(str(stored))])
        self.duration = QDoubleSpinBox()
        self.duration.setRange(0.0, 86400.0)
        self.duration.setValue(0.0)
        self.duration.setSpecialValueText("until Stop")
        self.duration.setSuffix(" s")
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.0, 60.0)
        self.interval.setValue(0.0)
        self.interval.setSpecialValueText("as fast as possible")
        self.interval.setSuffix(" s")
        self.gps_source = QLineEdit()
        self.gps_source.setPlaceholderText(
            "none; hotspot (an iPhone with GPS2IP), a phone app: tcp:192.168.1.20:11123, a USB GPS: COM4"
        )
        self.gps_source.setToolTip("A GPS that sends NMEA: the recording gets Latitude, Longitude and Speed (GPS), "
                                   "for the map. hotspot: the laptop is on the iPhone's Personal Hotspot and GPS2IP "
                                   "runs on it; udp: the app sends to the laptop")  # fmt: skip
        self.gps_test_button = QPushButton("Test")
        self.gps_test_button.setToolTip("Connect to the GPS for up to 10 s and say whether it gives a position")
        self.gps_test_button.clicked.connect(lambda: self.test_gps())
        self.slow_less = QCheckBox("Slow values less often")
        self.slow_less.setChecked(True)
        self.slow_less.setToolTip("Read temperatures, the fuel level, the battery voltage and the like only every "
                                  f"{SLOW_EVERY}th sweep, so engine speed, speed and throttle are read more often")  # fmt: skip
        self.auto_record = QCheckBox("Record when connected")
        self.auto_record.setToolTip("Start recording as soon as the car answers (with the ticked PIDs and trigger)")
        self.auto_inspect = QCheckBox("Then open in the Data Inspector")
        self.auto_inspect.setToolTip("When the recording stops, add it to the Data Inspector")
        self.record_button = QPushButton("Record")
        self.record_button.setObjectName("primary")
        self.record_button.setEnabled(False)
        self.record_button.clicked.connect(self.toggle)
        self.save_button = QPushButton("Save…")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save)
        self.inspect_button = QPushButton("Open in Data Inspector")
        self.inspect_button.setEnabled(False)
        self.inspect_button.clicked.connect(self.to_inspector)
        self.status = QLabel("Connect to the car (ignition on), choose PIDs and press Record. Nervus only reads.")
        self.status.setWordWrap(True)
        self.plots = pg.GraphicsLayoutWidget()
        self.plots.setBackground(current_theme().plot_surface)
        self.dashboard = DashboardWidget()
        self.views = QTabWidget()
        self.views.addTab(self.plots, "Plots")
        self.views.addTab(self.dashboard, "Dashboard")
        from nervus.gui.views.live_map import LiveMap

        self.live_map = LiveMap()
        self.views.addTab(self.live_map, "Map")
        self.views.currentChanged.connect(
            lambda _i: self.live_map.redraw() if self.views.currentWidget() is self.live_map else None
        )
        from nervus.gui.views.obd_diagnosis import DiagnosisPanel

        self.diagnosis = DiagnosisPanel(self)
        self.views.addTab(self.diagnosis, "Codes && readiness")
        self.pid_list.itemChanged.connect(lambda _i: self._offer_signals())
        self._offer_signals()
        self.start_when = QLineEdit()
        self.start_when.setPlaceholderText("at once (e.g. rpm > 3000)")
        self.start_when.setToolTip("Record from when this holds, written like a computed signal with the PID names: "
                                   "rpm > 3000, speed > 50 and throttle > 80")  # fmt: skip
        self.stop_when = QLineEdit()
        self.stop_when.setPlaceholderText("with Stop or the duration (e.g. speed < 1)")
        self.stop_when.setToolTip("Stop when this holds (after the start)")
        self.before = QDoubleSpinBox()
        self.before.setRange(0.0, 600.0)
        self.before.setSuffix(" s before")
        self.before.setToolTip("Keep this many seconds from before the start condition held (the lead-up)")
        self.after = QDoubleSpinBox()
        self.after.setRange(0.0, 600.0)
        self.after.setSuffix(" s after")
        self.after.setToolTip("Go on recording this many seconds after the stop condition held")

        top = QFormLayout()
        top.addRow("Source", self.source)
        top.addRow("", pages)
        conn = QHBoxLayout()
        conn.addWidget(self.connect_button)
        conn.addStretch(1)
        top.addRow("", conn)
        pid_box = QVBoxLayout()
        search_row = QHBoxLayout()
        search_row.addWidget(self.pid_filter, 1)
        search_row.addWidget(self.tick_all_button)
        search_row.addWidget(self.untick_all_button)
        pid_box.addLayout(search_row)
        pid_box.addWidget(self.pid_list)
        pid_row = QHBoxLayout()
        pid_row.addWidget(self.custom_button)
        pid_row.addWidget(self.car_button)
        pid_row.addWidget(self.profile_button)
        pid_row.addStretch(1)
        pid_box.addLayout(pid_row)
        top.addRow("PIDs", pid_box)
        timing = QHBoxLayout()
        timing.addWidget(QLabel("duration"))
        timing.addWidget(self.duration)
        timing.addWidget(QLabel("interval"))
        timing.addWidget(self.interval)
        timing.addWidget(self.slow_less)
        timing.addStretch(1)
        top.addRow("", timing)
        trig = QHBoxLayout()
        trig.addWidget(QLabel("start when"))
        trig.addWidget(self.start_when, 2)
        trig.addWidget(self.before)
        trig.addWidget(QLabel("stop when"))
        trig.addWidget(self.stop_when, 2)
        trig.addWidget(self.after)
        top.addRow("Trigger", trig)
        gps_row = QHBoxLayout()
        gps_row.addWidget(self.gps_source, 1)
        gps_row.addWidget(self.gps_test_button)
        top.addRow("GPS", gps_row)
        buttons = QHBoxLayout()
        for b in (self.record_button, self.save_button, self.inspect_button):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.auto_record)
        buttons.addWidget(self.auto_inspect)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addWidget(self.views, 1)
        for box, key in ((self.auto_record, "obd/auto_record"), (self.auto_inspect, "obd/auto_inspect"),
                         (self.slow_less, "obd/slow_less")):  # fmt: skip
            if self.qsettings is not None:
                stored = self.qsettings.value(key, None)
                if stored is not None:
                    box.setChecked(str(stored).lower() in ("true", "1"))
                box.toggled.connect(lambda on, k=key: self.qsettings.setValue(k, on))

    # ------------------------------------------------------------------ connection

    def connect_car(self, client: Any = None) -> bool:
        """Open the chosen source (or use ``client``, e.g. an ``Elm327``) and ask which PIDs it supports. This
        waits; the Connect button uses :meth:`connect_in_background`."""
        self._disconnect()
        opened = None
        try:
            self._opener = None if client is not None else self._open  # what reconnects a dropped link
            opened = client if client is not None else self._open()
            supported = opened.initialize()
        except Exception as exc:  # any failure of the link: shown, and the link closed so it can be tried again
            _close(opened)
            self._connected(None, str(exc) or type(exc).__name__)
            return False
        self._connected(opened, supported)
        return True

    def connect_in_background(self) -> None:
        """Connect without freezing the window."""
        self._disconnect()
        self.connect_button.setEnabled(False)
        self.record_button.setEnabled(False)
        self.status.setText("Connecting… (a Bluetooth LE adapter is looked for first, which takes a few seconds)")
        thread = QThread(self)
        worker = _Connector(self._open)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(self._connected)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)  # thread-safe; also while the GUI waits
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._connecting = (thread, worker)
        thread.start()

    def wait_connected(self, timeout_ms: int = 30000) -> None:
        conn = getattr(self, "_connecting", None)
        if conn is not None:
            conn[0].wait(timeout_ms)

    def _disconnect(self) -> None:
        """Close the link of an earlier connection (an adapter talks to one client at a time)."""
        if self.client is not None and not self.is_recording:
            _close(self.client)
            self.client = None
            self.record_button.setEnabled(False)

    @Slot(object, object)
    def _connected(self, client: Any, supported: Any) -> None:
        self.connect_button.setEnabled(True)
        if client is None:
            self.status.setText(f"<span style='color:{current_theme().error}'>{supported}</span>")
            return
        self.client = client
        self.empty = set(getattr(client, "empty", set()))  # announced, but answered without a value
        for k in range(self.pid_list.count()):
            item = self.pid_list.item(k)
            if item.data(Qt.ItemDataRole.UserRole + 1):  # a manufacturer PID: the car does not announce those
                continue
            pid = PIDS[str(item.data(Qt.ItemDataRole.UserRole))]
            ok = pid.pid in supported and pid.name not in self.empty
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled if ok else item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            if not ok:
                item.setCheckState(Qt.CheckState.Unchecked)
        self.supported = set(supported)
        self._filter_pids()
        n = sum(1 for p in PIDS.values() if p.pid in supported and p.name not in self.empty)
        empty = f"; {len(self.empty)} more it announces but answers empty" if self.empty else ""
        self.status.setText(f"Connected: the car reports {n} of the {len(PIDS)} standard values Nervus decodes{empty} "
                            "(the others are hidden). Kia's, VW's … own values: Manufacturer PIDs….")  # fmt: skip
        self.record_button.setEnabled(True)
        if self.auto_record.isChecked() and not self.is_recording:
            self.start()

    def _filter_pids(self) -> None:
        """Show the values that match the search, and (once connected) that the car reports."""
        words = self.pid_filter.text().lower().split()
        for k in range(self.pid_list.count()):
            item = self.pid_list.item(k)
            name = str(item.data(Qt.ItemDataRole.UserRole))
            reported = (self.supported is None or bool(item.data(Qt.ItemDataRole.UserRole + 1))
                        or name not in PIDS or (PIDS[name].pid in self.supported and name not in self.empty))  # fmt: skip
            item.setHidden(not reported or not all(w in item.text().lower() for w in words))

    def scan(self) -> None:
        """Look for Bluetooth LE adapters (in a thread: a scan takes a few seconds)."""
        self.scan_button.setEnabled(False)
        self.status.setText("Scanning for Bluetooth LE adapters (5 s)… Plug the adapter in and switch the ignition on.")
        thread = QThread(self)
        worker = _Scanner()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.done.connect(self._scanned)
        worker.done.connect(thread.quit, Qt.ConnectionType.DirectConnection)  # thread-safe; also while the GUI waits
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._scan = (thread, worker)
        thread.start()

    @Slot(object)
    def _scanned(self, found: Any) -> None:
        self.scan_button.setEnabled(True)
        if isinstance(found, str):
            self.status.setText(f"<span style='color:{current_theme().error}'>{found}</span>")
            return
        self.show_devices(found)

    def show_devices(self, devices: list[Any]) -> None:
        self.ble_device.clear()
        for d in devices:
            self.ble_device.addItem(str(d), d.address)
        obd = sum(1 for d in devices if d.looks_like_obd)
        self.status.setText(
            f"Found {len(devices)} Bluetooth LE devices, {obd} named like an OBD adapter (listed "
            "first). Choose it and press Connect."
            if devices
            else "No Bluetooth LE devices found. Is the adapter plugged in and not connected to a phone?"
        )

    def _ble_address(self) -> str:
        k = self.ble_device.currentIndex()
        if k >= 0 and self.ble_device.itemText(k) == self.ble_device.currentText():
            return str(self.ble_device.itemData(k))
        return self.ble_device.currentText().strip()  # typed: an address or part of a name

    def _open(self) -> Any:
        source = self.source.currentText()
        if source in (ELM327, BLE, WIFI):
            from nervus.obd_link import open_transport

            if source == ELM327:
                return Elm327(open_transport(port=self.port.currentText().strip()))
            if source == BLE:
                return Elm327(open_transport(ble=self._ble_address()))
            return Elm327(open_transport(wifi=self.wifi_address.text()))
        if source == CAN:
            from nervus.obd_can import CanObd

            return CanObd(interface=self.can_interface.currentText().strip(), channel=self.can_channel.text().strip())
        from nervus.obd_sim import ecu

        return Elm327(ecu(self.ecu_name.text().strip() or "ecu"))

    # ------------------------------------------------------------------ manufacturer PIDs

    def set_custom(self, pids: list[CustomPid]) -> None:
        """Use these manufacturer PIDs (listed after the standard ones, ticks kept by name)."""
        ticked = set(self.chosen_pids())
        for k in range(self.pid_list.count() - 1, -1, -1):
            if self.pid_list.item(k).data(Qt.ItemDataRole.UserRole + 1):
                self.pid_list.takeItem(k)
        self.custom = list(pids)
        for p in self.custom:
            item = QListWidgetItem(f"{p.name}  ({p.unit or '-'}) — {p.description or 'manufacturer PID'} "
                                   f"[{p.request}{' @' + p.header if p.header else ''}]")  # fmt: skip
            item.setData(Qt.ItemDataRole.UserRole, p.name)
            item.setData(Qt.ItemDataRole.UserRole + 1, True)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if p.name in ticked else Qt.CheckState.Unchecked)
            item.setForeground(QColor(current_theme().accent))
            self.pid_list.addItem(item)
        if self.qsettings is not None:
            self.qsettings.setValue("obd/custom_pids", json.dumps([p.to_dict() for p in self.custom]))
        if getattr(self, "dashboard", None) is not None:  # not while the dialog is being built
            self._offer_signals()

    def read_custom(self, pid: CustomPid) -> float | None:
        """One manufacturer PID from the connected car (for *Test* in the editor)."""
        read = getattr(self.client, "read_custom", None)
        if self.client is None or not callable(read):
            raise ValueError("connect first (an ELM327 or a CAN interface)")
        busy = self.adapter_busy()
        if busy:
            raise ValueError(busy)
        value = read(pid)
        return None if value is None else float(value)

    def edit_custom(self) -> CustomPidDialog:
        from nervus.gui.views.pid_editor import CustomPidDialog

        dlg = CustomPidDialog(self.custom, self.read_custom, self)
        dlg.accepted.connect(lambda: self.set_custom(dlg.pids()))
        dlg.open()
        return dlg

    def car(self) -> Any:
        """The car's profile (kept in the settings)."""
        from nervus.car import CarProfile

        stored = self.qsettings.value("obd/car", "") if self.qsettings is not None else ""
        try:
            return CarProfile.from_dict(json.loads(str(stored))) if stored else CarProfile()
        except (ValueError, TypeError):
            return CarProfile()

    def set_car(self, car: Any) -> None:
        if self.qsettings is not None:
            self.qsettings.setValue("obd/car", json.dumps(car.to_dict()))

    # ------------------------------------------------------------------ car profiles and the PID finder

    def find_pids(self) -> Any:
        """The PID finder, on this connection."""
        from nervus.gui.views.pid_finder import PidFinder

        finder = PidFinder(self)
        finder.show()
        self._finder = finder
        return finder

    def open_profile(self, path: str) -> Any:
        """Use a car profile: its manufacturer PIDs and its car (fuel, engine size …)."""
        from nervus.car_file import CarFile

        profile = CarFile.load(path)
        self.profile = profile
        self.set_custom(profile.pids)
        self.set_car(profile.car)
        self.status.setText(f"Car profile {profile.summary()}")
        return profile

    def save_profile(self, path: str, name: str = "") -> Any:
        """Save the manufacturer PIDs and the car as a car profile (into the file's profile, if it exists: its CAN
        messages and notes are kept)."""
        from nervus.car_file import CarFile

        p = Path(path)
        car_name = self.car().name if self.car().name != "My car" else p.stem.replace("_", " ").strip()
        profile = CarFile.load(p) if p.exists() else CarFile(name or car_name)
        profile.pids = list(self.custom)
        profile.car = self.car()
        out = profile.save(p)
        self.profile = profile
        self.status.setText(f"Saved {out.name}: {profile.summary()}")
        return profile

    def copy_answers(self) -> Any:
        """Ask the car for every value it reports, each alone, and copy its answers as text (a value that looks
        wrong can then be checked against the bytes the car sent). Only live values: no VIN."""
        ask = getattr(self.client, "raw_answers", None)
        if not callable(ask):
            self.status.setText("Connect first to copy the car's answers.")
            return None
        if not self.claim_adapter(ANSWERS):
            self.status.setText(f"Not now: {self.adapter_busy()}.")
            return None
        self.status.setText("Asking the car for each value alone…")
        answers = _Answers(self)
        answers.done.connect(self._answers_copied)

        def run() -> None:
            try:
                text = ask()
            except Exception as exc:  # the link failed: say so instead
                text = f"! {exc or type(exc).__name__}"
            answers.done.emit(text)

        thread = threading.Thread(target=run, name="obd-answers", daemon=True)
        thread.start()
        return thread

    @Slot(str)
    def _answers_copied(self, text: str) -> None:
        self.release_adapter(ANSWERS)
        if text.startswith("! "):
            self.status.setText(f"<span style='color:{current_theme().error}'>The car's answers: {text[2:]}</span>")
            return
        QApplication.clipboard().setText(text)
        self.status.setText(f"Copied the car's answers to {len(text.splitlines()) - 1} values: paste them into a "
                            "message or a text file. They hold no VIN and no position.")  # fmt: skip

    def _open_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Car profile", "", "Car profiles (*.nervcar)")
        if path:
            try:
                self.open_profile(path)
            except (OSError, ValueError) as exc:
                self.status.setText(f"<span style='color:{current_theme().error}'>{exc}</span>")

    def _save_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Car profile", "my_car.nervcar", "Car profiles (*.nervcar)")
        if path:
            self.save_profile(path)

    def edit_car(self) -> Any:
        from nervus.gui.views.car_dialog import CarDialog

        dlg = CarDialog(self.car(), self)
        dlg.accepted.connect(lambda: self.set_car(dlg.profile()))
        dlg.open()
        return dlg

    def _add_fuel_estimate(self, result: SimResult) -> str:
        """A fuel rate estimated from the air flow, when the car gave none: a note for the status line."""
        from nervus.car import estimate_fuel

        names = set(result.names())
        if "fuel_rate" in names or not len(result.t):
            return ""
        wanted: tuple[str, ...] = ("maf", "map", "rpm", "intake_temp", "lambda_cmd")
        values: dict[str, np.ndarray] = {n: np.asarray(result[n], dtype=float) for n in wanted
                  if n in names}  # fmt: skip
        rate, how = estimate_fuel(values, self.car())
        if rate is None:
            return ""
        result.signals["fuel_rate_est:0"] = np.asarray(rate, dtype=float).reshape(-1, 1)
        result.units["fuel_rate_est:0"] = "L/h"
        return f"; the fuel rate is estimated {how} (fuel_rate_est)"

    def _add_power_estimate(self, result: SimResult) -> str:
        """The power at the wheels estimated from the speed and the car's profile: a note for the status line."""
        from nervus.car import estimate_power

        if "speed" not in result.names() or len(result.t) < 3:
            return ""
        car = self.car()
        power = estimate_power(np.asarray(result.t, dtype=float), np.asarray(result["speed"], dtype=float), car)
        result.signals["wheel_power_est:0"] = np.asarray(power, dtype=float).reshape(-1, 1)
        result.units["wheel_power_est:0"] = "kW"
        return f"; the power at the wheels is estimated from the speed for {car.mass:g} kg (wheel_power_est)"

    def unit(self, name: str) -> str:
        if name in PIDS:
            return PIDS[name].unit
        return next((p.unit for p in self.custom if p.name == name), "")

    def test_gps(self, wait: float = 10.0) -> Any:
        """Try the GPS in the field (in a thread): the status line says whether it gives a position, or why not."""
        from nervus.gps import try_source

        source = self.gps_source.text().strip()
        if not source:
            self.status.setText("Write a GPS first: hotspot (an iPhone with GPS2IP), tcp:<address>:<port>, or a port.")
            return None
        self.gps_test_button.setEnabled(False)
        self.status.setText(f"Testing the GPS ({source})…")
        answers = _Answers(self)
        answers.done.connect(self._gps_tested)

        def run() -> None:
            ok, text = try_source(source, wait)
            answers.done.emit(("" if ok else "! ") + text)

        thread = threading.Thread(target=run, name="gps-test", daemon=True)
        thread.start()
        return thread

    @Slot(str)
    def _gps_tested(self, text: str) -> None:
        self.gps_test_button.setEnabled(True)
        if text.startswith("! "):
            self.status.setText(f"<span style='color:{current_theme().error}'>GPS: {text[2:]}</span>")
        else:
            self.status.setText(f"GPS: {text}")

    def _close_gps(self) -> None:
        gps, self.gps = getattr(self, "gps", None), None
        if gps is not None:
            with contextlib.suppress(Exception):
                gps.close()

    def _reconnect(self) -> Any:
        """Open the link again (in the recording's thread) after it failed during a drive."""
        _close(self.client)
        opener = getattr(self, "_opener", None)
        if opener is None:
            raise ObdError("cannot reconnect")
        client = opener()
        client.initialize()
        self.client = client
        return client

    def tick_shown(self, on: bool = True) -> int:
        """Tick (or untick) every value the list shows: after Connect those the car reports, narrowed by the
        search. Returns how many changed."""
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        changed = 0
        for k in range(self.pid_list.count()):
            item = self.pid_list.item(k)
            if item.isHidden() or not item.flags() & Qt.ItemFlag.ItemIsEnabled or item.checkState() == state:
                continue
            item.setCheckState(state)
            changed += 1
        return changed

    def chosen_pids(self) -> list[str]:
        return [
            str(self.pid_list.item(k).data(Qt.ItemDataRole.UserRole))
            for k in range(self.pid_list.count())
            if self.pid_list.item(k).checkState() == Qt.CheckState.Checked
        ]

    # ------------------------------------------------------------------ recording

    @property
    def is_recording(self) -> bool:
        return self._thread is not None

    def adapter_busy(self) -> str:
        """Why the adapter cannot be used now ("" when it can)."""
        if self.is_recording:
            return "stop the recording first"
        if self.adapter_user:
            return f"wait until the adapter is free ({self.adapter_user})"
        return ""

    def claim_adapter(self, who: str) -> bool:
        """Use the adapter for *who* (a thread may use it until :meth:`release_adapter`); False if it is busy."""
        if self.adapter_busy():
            return False
        self.adapter_user = who
        self.record_button.setEnabled(False)
        return True

    def release_adapter(self, who: str) -> None:
        if self.adapter_user == who:
            self.adapter_user = ""
            self.record_button.setEnabled(self.client is not None)

    def toggle(self) -> None:
        if self.is_recording:
            self._stop.set()
        else:
            self.start()

    def start(self) -> bool:
        if self.adapter_user:
            self.status.setText(f"Wait until the adapter is free ({self.adapter_user}), then record.")
            return False
        pids = self.chosen_pids()
        if self.client is None or not pids:
            self.status.setText("Connect first, and tick at least one PID.")
            return False
        trigger = self.trigger()
        try:
            trigger.check(pids)
        except ValueError as exc:
            self.status.setText(f"<span style='color:{current_theme().error}'>Trigger: {exc}</span>")
            return False
        # the GPS first: if it cannot be opened (a serial port that is not there), nothing has changed yet, and
        # the field can be corrected and Record pressed again
        self.gps = None
        if self.gps_source.text().strip():
            from nervus.gps import GpsReader

            try:
                self.gps = GpsReader(self.gps_source.text().strip(), keep_trying=True)  # a phone: may come later
            except Exception as exc:  # no such serial port, a mistyped source
                self.status.setText(f"<span style='color:{current_theme().error}'>GPS: {exc}. Correct it or empty "
                                    "the field, and press Record again.</span>")  # fmt: skip
                return False
        self._setup_plots(pids)
        self._stop.clear()
        self._trigger, self._started = trigger, False
        self.dashboard.reset_peaks()
        self.live_map.clear()
        self.recording = None
        self.record_button.setText("Stop")
        self.save_button.setEnabled(False)
        self.inspect_button.setEnabled(False)
        self.status.setText(f"Waiting until {trigger.start.strip()}…" if trigger.start.strip() else "Recording…")
        thread = QThread(self)
        every = {n: SLOW_EVERY for n in pids if n in SLOW_PIDS} if self.slow_less.isChecked() else {}
        self.stream_path = recording_path()
        worker = _Recorder(self.client, pids, self.duration.value(), self.interval.value(), self._stop,
                           trigger if trigger.active else None, self.custom, every, self.stream_path,
                           self._reconnect if getattr(self, "_opener", None) is not None else None,
                           self.gps)  # fmt: skip
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.sample.connect(self._on_sample)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.interrupted.connect(self._on_interrupted)
        # A method of this window, not a lambda: a lambda would run in the recording's thread (PySide calls a slot
        # without a receiver where the signal is emitted), and a widget touched from two threads can hang.
        worker.status.connect(self._on_link_status)
        worker.finished.connect(
            thread.quit, Qt.ConnectionType.DirectConnection
        )  # thread-safe; also while the GUI waits
        worker.failed.connect(thread.quit, Qt.ConnectionType.DirectConnection)  # thread-safe; also while the GUI waits
        worker.interrupted.connect(
            thread.quit, Qt.ConnectionType.DirectConnection
        )  # thread-safe; also while the GUI waits
        delete_when_finished(thread, worker)  # not deleteLater: see nervus.gui.threads
        self._thread, self._worker = thread, worker
        thread.start()
        return True

    def wait(self, timeout_ms: int = 30000) -> None:
        if self._thread is not None:
            self._thread.wait(timeout_ms)

    def _setup_plots(self, pids: list[str]) -> None:
        t = current_theme()
        self.plots.clear()
        self._t, self._data, self._curves = [], {p: [] for p in pids}, {}
        first = None
        shown = pids[:MAX_PLOTS]
        for k, name in enumerate(shown):
            plot = self.plots.addPlot(row=k, col=0)
            plot.showGrid(x=True, y=True, alpha=0.4)
            plot.setTitle(f"{name} [{self.unit(name)}]", size="9pt", color=t.text_secondary)
            if k < len(shown) - 1:
                plot.getAxis("bottom").setStyle(showValues=False)
            if first is None:
                first = plot
            else:
                plot.setXLink(first)
            self._curves[name] = plot.plot(pen=pg.mkPen(t.series[k % len(t.series)], width=2))
        if first is not None:
            self.plots.getItem(min(len(pids), MAX_PLOTS) - 1, 0).setLabel("bottom", "time", units="s")

    def trigger(self) -> Trigger:
        """The trigger set in the dialog (empty: record at once, until Stop or the duration)."""
        return Trigger(self.start_when.text().strip(), self.stop_when.text().strip(), self.before.value(),
                       self.after.value())  # fmt: skip

    def _waiting(self) -> bool:
        """Whether the start condition has not held yet in this recording (judged from the live samples)."""
        trig = getattr(self, "_trigger", None)
        if trig is None or not trig.start.strip():
            return False
        if getattr(self, "_started", False):
            return False
        try:
            self._started = holds(trig.start, 0.0, self._latest)
        except ValueError:
            return False
        return not self._started

    def _offer_signals(self) -> None:
        """The dashboard can show the ticked PIDs."""
        self.dashboard.set_signals([(n, self.unit(n)) for n in self.chosen_pids()])

    @Slot(float, object)
    def _on_sample(self, time: float, values: dict[str, float]) -> None:
        self._t.append(time)
        for name, series in self._data.items():
            series.append(values.get(name, np.nan))
        self._latest = values
        self.live_map.add(values.get("Latitude", math.nan), values.get("Longitude", math.nan))
        if not self._redraw.isActive():
            self._redraw.start()  # redraw at most 10 times a second, however fast the samples come

    def _refresh_plots(self) -> None:
        if not self._t:
            return
        t = np.asarray(self._t)
        for name, curve in self._curves.items():
            curve.setData(t, np.asarray(self._data[name], dtype=float), connect="finite")
        self.dashboard.set_values(self._latest)
        if self.views.currentWidget() is self.live_map:
            self.live_map.redraw()
        latest = ", ".join(f"{k} = {v:.1f}" for k, v in self._latest.items() if np.isfinite(v))
        if not self.is_recording:
            return
        if self._waiting():
            self.status.setText(f"Waiting until {self._trigger.start.strip()} ({t[-1]:.1f} s) — {latest}")
        else:
            self.status.setText(f"Recording: {len(t)} samples, {t[-1]:.1f} s{self._gps_note()} — {latest}")

    def _gps_note(self) -> str:
        """What the GPS is doing, while it records with one: a dropped link, or no position yet."""
        gps = getattr(self, "gps", None)
        if gps is None:
            return ""
        if getattr(gps, "problem", ""):
            return f" (GPS: {gps.problem})"
        return "" if gps.fix is not None else " (GPS: no position yet)"

    @Slot(object)
    def _on_finished(self, result: SimResult) -> None:
        self._thread = None
        self._close_gps()
        self._refresh_plots()
        self.recording = result
        self.record_button.setText("Record")
        self.save_button.setEnabled(True)
        self.inspect_button.setEnabled(self.sim_model is not None)
        if self.auto_inspect.isChecked() and self.sim_model is not None:
            QTimer.singleShot(0, self.to_inspector)
        duration = float(result.t[-1] - result.t[0]) if len(result.t) > 1 else 0.0
        rates = []
        if duration > 0:
            for name in result.names():
                times = result.measured_times(name)
                n = len(times) if times is not None else len(result.t)
                rates.append(f"{name} {n / duration:.2g}/s")
        fuel_note = self._add_fuel_estimate(result) + self._add_power_estimate(result)
        self.status.setText(f"Recorded {len(result.t)} samples in {duration:.1f} s{fuel_note}"
                            + (f" (read: {', '.join(rates)})" if rates else "")
                            + (f"; also written to {self.stream_path}" if getattr(self, "stream_path", "") else "")
                            + ".")  # fmt: skip

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._thread = None
        self._close_gps()
        self.record_button.setText("Record")
        self.status.setText(f"<span style='color:{current_theme().error}'>{message}</span>")

    @Slot(str)
    def _on_link_status(self, text: str) -> None:
        """The recording's link failed or came back (from the recording's thread, queued to this one)."""
        self.status.setText(f"<span style='color:{current_theme().warning}'>{text}</span>")

    @Slot(object, str)
    def _on_interrupted(self, result: SimResult, message: str) -> None:
        """The link failed during the drive: keep what was recorded (save it or open it in the Data Inspector)."""
        self._on_finished(result)
        self.status.setText(f"<span style='color:{current_theme().warning}'>{message}. What was recorded is kept: "
                            "save it, or reconnect and record again.</span>")  # fmt: skip

    def save(self) -> None:
        if self.recording is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the drive", "drive.nervres", "Nervus results (*.nervres);;CSV (*.csv)"
        )
        if not path:
            return
        if path.endswith(".csv"):
            self.recording.to_csv(path)
        else:
            self.recording.save(path)
        self.status.setText(f"Saved {path}")

    def to_inspector(self) -> None:
        if self.recording is not None and self.sim_model is not None:
            self.sim_model.add_run(self.recording, "OBD recording")
            show = getattr(self.parent(), "show_inspector", None)
            if callable(show):
                show()

    def closeEvent(self, event: Any) -> None:
        if self.is_recording:
            self._stop.set()
            self.wait()
        self.wait_connected()
        _close(self.client)
        self.client = None
        super().closeEvent(event)
