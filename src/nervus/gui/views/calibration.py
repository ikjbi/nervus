"""The Calibration window: measure and calibrate an ECU over XCP (like INCA or CANape), or the virtual ECU of a model."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QBrush, QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSplitter,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.a2l import A2lError, A2lFile, Characteristic, Measurement, load_a2l
from nervus.cal_history import DEFAULT_FOLDER as DEFAULT_HISTORY_FOLDER
from nervus.cal_history import ChangeHistory, who_am_i
from nervus.core.errors import NervusError
from nervus.experiment import Experiment
from nervus.gui.theme import Theme, ThemeManager, current_theme
from nervus.gui.views.dashboard import DashboardWidget
from nervus.gui.views.surface import SurfaceView
from nervus.sim.result import SimResult
from nervus.triggers import Trigger, TriggerGate

OFFLINE = "Offline: a memory image (HEX, S19)"
CCP = "CCP on CAN"
TARGETS = ("Virtual ECU of this model", "XCP on UDP", "XCP on TCP", "XCP on CAN", CCP, OFFLINE)
WINDOW = 10.0
"""Seconds of measurement shown in the plot."""
MAX_STEP = 0.25
"""A write that changes a value by more than this part of its allowed range is asked about first."""
RATES = (1, 2, 5, 10, 100)
"""Every how many task cycles a measurement can be sent (DAQ prescalers)."""
DATA_SET_FILTER = "Data sets (*.dcm *.cdfx *.cdf);;DCM (DAMOS) (*.dcm);;CDF 2.0 (*.cdfx *.cdf)"


def load_seed_key(path: str, parent: QWidget | None = None, level: int = 0x01) -> Callable[[bytes], bytes]:
    """A seed-and-key function from a Python file (``key(seed) -> bytes``) or the supplier's library (.dll, .so,
    .dylib: asked first, with *parent*; see :mod:`nervus.seedkey`)."""
    from nervus.seedkey import LIBRARY_SUFFIXES, LIBRARY_WARNING
    from nervus.seedkey import load_seed_key as load

    if Path(path).suffix.lower() in LIBRARY_SUFFIXES and parent is not None:
        answer = QMessageBox.question(parent, "Seed and key", LIBRARY_WARNING.format(name=Path(path).name)
                                      + "\n\nLoad it?")  # fmt: skip
        if answer != QMessageBox.StandardButton.Yes:
            raise ValueError("not loaded")
    return load(path, level)


SEED_KEY_FILTER = "Seed and key (*.py *.dll *.so *.dylib);;Python (*.py);;Libraries (*.dll *.so *.dylib)"


class _OperatingCell(QStyledItemDelegate):
    """Draws a ring around the cell where the ECU reads the map now (seen also when the cell is selected)."""

    def __init__(self, window: CalibrationWindow) -> None:
        super().__init__(window.editor)
        self.window = window

    def paint(self, painter: QPainter, option: Any, index: Any) -> None:
        super().paint(painter, option, index)
        if (index.row(), index.column()) in self.window._op_cells:
            painter.save()
            painter.setPen(QPen(QColor(current_theme().series[1]), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(option.rect.adjusted(2, 2, -2, -2))
            painter.restore()


class CalibrationWindow(QWidget):
    """Connect to an ECU, measure its variables (DAQ, else polling), record them, and change its calibration
    (values, curves and maps), with plausibility limits from the A2L file, the working and the reference page, and
    a log of every write."""

    def __init__(self, main: Any = None, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.main = main
        self.setWindowTitle("Calibration")
        self.resize(1200, 760)
        self.a2l: A2lFile | None = None
        self.master: Any = None
        self.vecu: Any = None
        self.seed_key: Callable[[bytes], bytes] | None = None
        self.daq = False
        self.watched: list[str] = []
        self.data: dict[str, tuple[list[float], list[float]]] = {}
        self.recording: dict[str, tuple[list[float], list[float]]] | None = None
        self.record_to: str | None = None
        """Where the next recording is saved when it stops, without asking ("": not saved); None: ask."""
        self.checksums: list[Any] = []
        """The checksum blocks of the offline image (corrected when it is saved; see :meth:`load_checksums`)."""
        self.remote: Any = None
        """The remote-control server, while it runs (*Experiment ▾ ▸ Remote control…*)."""
        self.current: Characteristic | None = None
        self._raw = b""
        self._loading = False
        self.t0 = time.monotonic()
        self.log: list[str] = []
        self.gate: TriggerGate | None = None
        self.rates: dict[str, int] = {}
        """Measurement -> every how many task cycles it is measured (1: every cycle)."""
        self._polls = 0
        self.a2l_path = ""
        self.seed_key_path = ""
        self._pending: Experiment | None = None
        """An experiment's measurements and characteristic, shown once connected."""
        self.shown_values: list[Any] = []
        """The values of the characteristic in the editor, as read from the ECU (a list, or rows of a map)."""
        self.shown_axes: list[list[float]] = []
        self.operating_inputs: list[str] = []
        """The measurements the shown curve or map is read at (its axes' input quantities), when the A2L file
        names them: their values mark the operating point."""
        self.operating: tuple[float, ...] | None = None
        """The operating point as fractional indices along each axis (row, column)."""
        self.undo_stack: list[tuple[str, list[Any], str]] = []
        """(characteristic, its values before, what was done) for every write, the newest last."""
        self._baseline: dict[str, list[Any]] = {}
        """Each characteristic's values when first shown after connecting (changed cells are marked)."""
        self._op_cells: list[tuple[int, int]] = []
        self._op_line: Any = None
        self._cell_range = (0.0, 1.0)

        # connection ---------------------------------------------------------------------------------------
        self.target = QComboBox()
        self.target.addItems(TARGETS)
        self.subsystem = QComboBox()
        self.address = QLineEdit("127.0.0.1:5555")
        self.address.setToolTip("UDP/TCP: host:port. CAN: interface:channel:bitrate:request id:response id")
        self.a2l_label = QLabel("no A2L file")
        self.a2l_label.setObjectName("muted")
        a2l_btn = QPushButton("A2L file…")
        key_btn = QPushButton("Seed && key…")
        key_btn.setToolTip("A Python file defining key(seed) -> bytes, for ECUs that protect calibration")
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setDefault(True)
        self.page = QComboBox()
        self.page.addItems(["Working page", "Reference page"])
        self.page.setEnabled(False)
        self.page.setToolTip("The reference page holds the safe calibration; switch to it in one click")
        self.allow_writes = QCheckBox("Allow writes")
        self.allow_writes.setToolTip(
            "Writing changes the ECU's behaviour: allow it only on a bench or in a test vehicle standing still. "
            "Off when connecting to a real ECU; on for the virtual ECU of a model."
        )
        self.allow_writes.setEnabled(False)
        self.record_btn = QPushButton("● Record")
        self.record_btn.setCheckable(True)
        self.record_btn.setEnabled(False)
        self.save_set_btn = QPushButton("Save data set…")
        self.save_set_btn.setToolTip("Read every characteristic from the ECU and save them as a DCM or CDF file")
        self.load_set_btn = QPushButton("Load data set…")
        self.load_set_btn.setToolTip(
            "Compare a DCM or CDF file with the ECU, and write what differs (within the A2L limits)"
        )
        for b in (self.save_set_btn, self.load_set_btn):
            b.setEnabled(False)
        self.save_set_btn.clicked.connect(self._save_data_set)
        self.load_set_btn.clicked.connect(self._load_data_set)
        self.status = QLabel("Not connected")
        self.status.setObjectName("muted")
        form = QFormLayout()
        row = QHBoxLayout()
        row.addWidget(self.target)
        row.addWidget(self.subsystem, 1)
        row.addWidget(self.address, 1)
        form.addRow("Target", row)
        row2 = QHBoxLayout()
        row2.addWidget(a2l_btn)
        row2.addWidget(self.a2l_label, 1)
        self.variant_btn = QPushButton("Variant…")
        self.variant_btn.setToolTip("The A2L file describes several variants (gearbox, market, …): choose this ECU's, "
                                    "so the characteristics are read and written at its addresses")  # fmt: skip
        self.variant_btn.clicked.connect(self._choose_variant)
        self.variant_btn.setVisible(False)
        row2.addWidget(self.variant_btn)
        row2.addWidget(key_btn)
        row2.addWidget(self.connect_btn)
        row2.addWidget(self.page)
        row2.addWidget(self.allow_writes)
        row2.addWidget(self.record_btn)
        row2.addWidget(self.save_set_btn)
        row2.addWidget(self.load_set_btn)
        exp_btn = QPushButton("Experiment ▾")
        exp_btn.setToolTip(
            "Save this session (target, A2L file, measurements, dashboard, trigger) as a file, or open one"
        )
        exp_menu = QMenu(exp_btn)
        exp_menu.addAction("Open experiment…").triggered.connect(self._open_experiment)
        exp_menu.addAction("Save experiment…").triggered.connect(self._save_experiment)
        exp_menu.addSeparator()
        exp_menu.addAction("Save the image… (offline)").triggered.connect(self._save_image)
        exp_menu.addAction("Checksums of the image… (offline)").triggered.connect(self._choose_checksums)
        exp_menu.addAction("Program the ECU's flash… (XCP)").triggered.connect(lambda: self.program_flash())
        exp_menu.addSeparator()
        exp_menu.addAction("Open label list…").triggered.connect(self._open_lab)
        exp_menu.addAction("Save label list…").triggered.connect(self._save_lab)
        exp_menu.addSeparator()
        exp_menu.addAction("Automatic calibration…").triggered.connect(self.show_autocal)
        exp_menu.addAction("Remote control…").triggered.connect(self.show_remote)
        exp_btn.setMenu(exp_menu)
        row2.addWidget(exp_btn)
        form.addRow("", row2)
        self.start_when = QLineEdit()
        self.start_when.setPlaceholderText("at once (e.g. nEng > 3000)")
        self.start_when.setToolTip("Record from when this holds, written with the measurements' names like a computed "
                                   "signal: nEng > 3000, {Engine speed} > 3000 and tCoolant > 80")  # fmt: skip
        self.stop_when = QLineEdit()
        self.stop_when.setPlaceholderText("with Stop recording")
        self.stop_when.setToolTip("Stop recording when this holds (after the start)")
        self.before = QDoubleSpinBox()
        self.before.setRange(0.0, 600.0)
        self.before.setSuffix(" s before")
        self.before.setToolTip("Keep this many seconds from before the start condition held")
        self.after = QDoubleSpinBox()
        self.after.setRange(0.0, 600.0)
        self.after.setSuffix(" s after")
        self.after.setToolTip("Go on recording this many seconds after the stop condition held")
        trig = QHBoxLayout()
        trig.addWidget(QLabel("start when"))
        trig.addWidget(self.start_when, 2)
        trig.addWidget(self.before)
        trig.addWidget(QLabel("stop when"))
        trig.addWidget(self.stop_when, 2)
        trig.addWidget(self.after)
        form.addRow("Trigger", trig)

        # variables ----------------------------------------------------------------------------------------
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter variables")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Variable", "Unit"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.filter)
        lv.addWidget(self.tree, 1)
        hint = QLabel("Tick measurements to plot them; click a characteristic to edit it.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lv.addWidget(hint)

        # measurement -------------------------------------------------------------------------------------
        pg.setConfigOptions(antialias=True)
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.6)
        self.plot.setLabel("bottom", "time", units="s")
        self.legend = self.plot.addLegend(offset=(10, 10))
        self.values = QTableWidget(0, 4)
        self.values.setHorizontalHeaderLabels(["Measurement", "Value", "Unit", "Every"])
        every = QTableWidgetItem("Every")
        every.setToolTip("How often the ECU sends the value: every cycle of its task, or every 2nd, 5th, 10th or "
                         "100th, so slow values do not take room in every packet")  # fmt: skip
        self.values.setHorizontalHeaderItem(3, every)
        self.values.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.values.verticalHeader().setVisible(False)
        self.values.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        # calibration --------------------------------------------------------------------------------------
        self.editor_title = QLabel("<b>Calibration</b>: select a characteristic")
        self.editor = QTableWidget(0, 0)
        self.editor.horizontalHeader().setDefaultSectionSize(64)  # a map's columns side by side
        self.editor.itemChanged.connect(self._edited)
        self.editor.setItemDelegate(_OperatingCell(self))
        self.editor_plot = pg.PlotWidget()
        self.editor_plot.showGrid(x=True, y=True, alpha=0.6)
        self.limits = QLabel("")
        self.limits.setObjectName("muted")
        self.writes = QListWidget()
        self.writes.setToolTip("Every value written to the ECU in this session")
        ed = QWidget()
        ev = QVBoxLayout(ed)
        ev.setContentsMargins(0, 0, 0, 0)
        self.edit_btn = QPushButton("Edit ▾")
        self.edit_btn.setToolTip("Change the selected cells together: set, add, multiply, interpolate between the "
                                 "corners, smooth; copy and paste with a spreadsheet")  # fmt: skip
        self.edit_menu = QMenu(self)
        for text, fn in (
            ("Set to…", lambda: self._ask_edit("set")),
            ("Add…", lambda: self._ask_edit("add")),
            ("Multiply by…", lambda: self._ask_edit("multiply")),
            ("Interpolate between the corners", lambda: self.edit_selection("interpolate")),
            ("Smooth", lambda: self.edit_selection("smooth")),
            (None, None),
            ("Copy", self.copy_selection),
            ("Paste", self.paste),
        ):
            if text is None:
                self.edit_menu.addSeparator()
            else:
                self.edit_menu.addAction(text).triggered.connect(fn)
        self.edit_btn.setMenu(self.edit_menu)
        self.undo_btn = QPushButton("Undo")
        self.undo_btn.setToolTip("Write back the values before the last change (Ctrl+Z / ⌘Z in the table)")
        self.undo_btn.clicked.connect(lambda: self.undo())
        self.undo_btn.setEnabled(False)
        self.editor.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.editor.customContextMenuRequested.connect(lambda pos: self.edit_menu.popup(self.editor.mapToGlobal(pos)))
        for keys, fn in ((QKeySequence.StandardKey.Copy, self.copy_selection), (QKeySequence.StandardKey.Paste,
                         self.paste), (QKeySequence.StandardKey.Undo, lambda: self.undo())):  # fmt: skip
            act = QAction(self.editor)
            act.setShortcut(keys)
            act.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            act.triggered.connect(fn)
            self.editor.addAction(act)
        self.op_label = QLabel("")
        self.op_label.setObjectName("muted")
        self.op_label.setToolTip("Where the ECU reads the curve or map now, from the measurements its axes are read "
                                 "at (the A2L file's input quantities)")  # fmt: skip
        title_row = QHBoxLayout()
        title_row.addWidget(self.editor_title, 1)
        title_row.addWidget(self.edit_btn)
        title_row.addWidget(self.undo_btn)
        ev.addLayout(title_row)
        self.surface = SurfaceView()
        self.surface.cell_clicked.connect(lambda i, j: self.editor.setCurrentCell(i, j))
        self.editor.currentCellChanged.connect(self._cell_selected)
        self.editor_views = QTabWidget()
        self.editor_views.addTab(self.editor_plot, "Curves")
        self.editor_views.addTab(self.surface, "3-D")
        eh = QSplitter()
        eh.addWidget(self.editor)
        eh.addWidget(self.editor_views)
        self._editor_split = eh
        eh.setSizes([500, 300])
        ev.addWidget(eh, 1)
        ev.addWidget(self.op_label)
        ev.addWidget(self.limits)
        self.who = QLineEdit()
        self.who.setPlaceholderText("Who")
        self.who.setToolTip("Your name in the calibration history (kept for the next time)")
        self.who.setMaximumWidth(140)
        self.why = QLineEdit()
        self.why.setPlaceholderText("Why: the reason for the next changes (kept in the history)")
        self.history_btn = QPushButton("History…")
        self.history_btn.setToolTip("Every change of this ECU's calibration: who, when, from what to what, why; and "
                                    "going back to before one")  # fmt: skip
        self.history_btn.clicked.connect(lambda: self.show_history())
        reason_row = QHBoxLayout()
        reason_row.addWidget(self.who)
        reason_row.addWidget(self.why, 1)
        reason_row.addWidget(self.history_btn)
        ev.addLayout(reason_row)
        ev.addWidget(QLabel("<b>Write log</b>"))
        ev.addWidget(self.writes)
        self.history: ChangeHistory = ChangeHistory()
        """The calibration history of the ECU (its A2L file); in memory only until an A2L file is loaded."""
        self.history_folder: Path = _history_folder()
        self._settings = getattr(main, "qsettings", None) or QSettings("Nervus", "Nervus")
        self.who.setText(str(self._settings.value("calibration/who", "")) or who_am_i())
        self.who.editingFinished.connect(lambda: self._settings.setValue("calibration/who", self.who.text().strip()))

        self.dashboard = DashboardWidget()
        self.views = QTabWidget()
        self.views.addTab(self.plot, "Plot")
        self.views.addTab(self.dashboard, "Dashboard")
        meas = QSplitter()
        meas.addWidget(self.views)
        meas.addWidget(self.values)
        meas.setSizes([650, 300])
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(meas)
        right.addWidget(ed)
        right.setSizes([380, 380])
        body = QSplitter()
        body.addWidget(left)
        body.addWidget(right)
        body.setSizes([360, 940])
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(body, 1)
        layout.addWidget(self.status)

        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._acquire)
        self.target.currentIndexChanged.connect(self._target_changed)
        a2l_btn.clicked.connect(self._choose_a2l)
        key_btn.clicked.connect(self._choose_seed_key)
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.page.currentIndexChanged.connect(self._set_page)
        self.record_btn.toggled.connect(self._record)
        self.filter.textChanged.connect(self._filter)
        self.tree.itemChanged.connect(self._ticked)
        self.tree.itemClicked.connect(self._clicked)
        ThemeManager.instance().themeChanged.connect(self._apply_theme)
        self._apply_theme(current_theme())
        self._fill_subsystems()
        self._target_changed()

    # connection -----------------------------------------------------------------------------------------------

    def _fill_subsystems(self) -> None:
        self.subsystem.clear()
        self.subsystem.addItem("whole model", "")
        diagram = getattr(getattr(self.main, "diagram_model", None), "diagram", None)
        if diagram is not None:
            for b in diagram.blocks:
                if getattr(b, "system", None) is not None:
                    self.subsystem.addItem(b.name, b.name)
            k = self.subsystem.findData("ECU")
            if k >= 0:
                self.subsystem.setCurrentIndex(k)

    def _target_changed(self) -> None:
        vecu = self.target.currentIndex() == 0
        self.subsystem.setVisible(vecu)
        self.address.setVisible(not vecu)
        if self.target.currentText() == OFFLINE:
            self.address.setPlaceholderText("the image file (HEX, S19, BIN): Connect asks for it")
        on_can = self.target.currentText() in ("XCP on CAN", CCP)
        if on_can and ":" not in self.address.text().split(".")[-1]:
            self.address.setText("virtual:nervus:500000:0x7F0:0x7F1")
        if self.target.currentText() == CCP:
            self.address.setToolTip("interface:channel:bit rate:CRO id:DTO id[:station address], e.g. "
                                    "pcan:PCAN_USBBUS1:500000:0x7F0:0x7F1:0x0000")  # fmt: skip
        elif not on_can and self.address.text().startswith(("virtual", "pcan", "kvaser")):
            self.address.setText("127.0.0.1:5555")

    def _choose_a2l(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "A2L file of the ECU", "", "A2L, TunerPro XDF or RomRaider "
                                              "definition (*.a2l *.xdf *.xml);;All files (*)")  # fmt: skip
        if path:
            self.load_a2l(path)

    def _romraider(self, path: str | Path, rom: str | None) -> A2lFile | None:
        """A RomRaider definition's ROM: *rom*, the one the offline image has the ID of, the only one, or the one
        chosen from a list; None if the choice was cancelled."""
        from nervus.datasets import MemoryImage
        from nervus.romraider import find_rom, load_romraider, rom_list

        roms = rom_list(Path(path).read_text(encoding="utf-8", errors="replace"))
        image_path = Path(self.address.text().strip()) if self.target.currentText() == OFFLINE else None
        if rom is None and image_path is not None and image_path.is_file():
            found = find_rom(roms, MemoryImage.load(image_path))
            rom = found.xmlid if found is not None else None
        if rom is None and len(roms) > 1:
            labels = [r.label() for r in roms]
            label, ok = QInputDialog.getItem(self, "RomRaider definition", "The definition describes "
                                             f"{len(roms)} ROMs; which is the image's? (Choose the image first, "
                                             "and Nervus finds it by its ID.)", labels, 0, False)  # fmt: skip
            if not ok:
                return None
            rom = roms[labels.index(label)].xmlid
        return load_romraider(path, xmlid=rom)

    def load_a2l(self, path: str | Path, rom: str | None = None) -> bool:
        """Read the ECU's description: an A2L file, a TunerPro definition (.xdf) or a RomRaider definition (one
        *rom* of it; see :meth:`_romraider`)."""
        from nervus.romraider import is_romraider

        try:
            if str(path).lower().endswith(".xdf"):
                from nervus.xdf import load_xdf

                self.a2l = load_xdf(path)
            elif str(path).lower().endswith(".xml") and is_romraider(path):
                a2l = self._romraider(path, rom)
                if a2l is None:
                    return False
                self.a2l = a2l
            else:
                self.a2l = load_a2l(path)
        except (A2lError, OSError, NervusError) as exc:
            QMessageBox.warning(self, "A2L file", f"Could not read {path}:\n{exc}")
            return False
        self.a2l_path = str(Path(path).resolve())
        self._forget_session_changes()  # another description: other names and addresses
        self.history = ChangeHistory.for_a2l(self.a2l_path, self.history_folder)
        self.a2l_label.setText(f"{Path(path).name}: {len(self.a2l.measurements)} measurements, "
                               f"{len(self.a2l.characteristics)} characteristics")  # fmt: skip
        if self.history.problem:
            self.a2l_label.setText(f"{self.a2l_label.text()}  ⚠ {self.history.problem}")
        if self.a2l.xcp_ip and self.target.currentIndex() == 1:
            ip = self.a2l.xcp_ip[0]
            self.address.setText(f"{ip.host or '127.0.0.1'}:{ip.port}")
        if self.a2l.xcp_can and self.target.currentText() == "XCP on CAN":
            parts = self.address.text().split(":")
            c = self.a2l.xcp_can
            self.address.setText(f"{parts[0]}:{parts[1] if len(parts) > 1 else ''}:{c.baudrate or 500000}:"
                                 f"0x{c.request_id:X}:0x{c.response_id:X}")  # fmt: skip
        self._fill_tree()
        self.variant_btn.setVisible(bool(self.a2l.variant_criteria))
        return True

    def set_variant(self, chosen: dict[str, str]) -> list[str]:
        """Use the characteristics of a variant (*chosen*: criterion -> value); the names of those that moved."""
        if self.a2l is None:
            return []
        moved = self.a2l.choose_variant(chosen)
        self.variant = dict(chosen)
        self._forget_session_changes()  # undo and the change marks were for the other variant's addresses
        if self.current is not None and self.master is not None:
            self.show_characteristic(self.current.name)
        self.status.setText(f"Variant {', '.join(chosen.values())}: {len(moved)} characteristics at its addresses")
        return moved

    def read_variant(self) -> dict[str, str]:
        """The variant the ECU says it is (its selection measurements: the value's number picks the criterion's
        value); criteria without a selector, or that cannot be read, are left out."""
        out: dict[str, str] = {}
        if self.a2l is None or self.master is None:
            return out
        for criterion, selector in self.a2l.variant_selectors.items():
            m = self.a2l.measurements.get(selector)
            values = self.a2l.variant_criteria.get(criterion, [])
            if m is None or not values:
                continue
            try:
                k = int(m.decode(self.master.upload(m.address, m.size()), self.a2l)[0])
            except Exception:  # not readable: the user chooses
                continue
            if 0 <= k < len(values):
                out[criterion] = values[k]
        return out

    def _choose_variant(self) -> None:
        if self.a2l is None:
            return
        from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout

        dlg = QDialog(self)
        dlg.setWindowTitle("Variant")
        form = QFormLayout(dlg)
        found = self.read_variant()
        current = getattr(self, "variant", {})
        boxes = {}
        for criterion, values in self.a2l.variant_criteria.items():
            box = QComboBox()
            box.addItems(values)
            box.setCurrentText(found.get(criterion) or current.get(criterion, values[0] if values else ""))
            form.addRow(criterion + (" (from the ECU)" if criterion in found else ""), box)
            boxes[criterion] = box
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec():
            self.set_variant({c: b.currentText() for c, b in boxes.items()})

    def _choose_seed_key(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Seed and key", "", SEED_KEY_FILTER)
        if path:
            try:
                self.seed_key = load_seed_key(path, self)
                self.seed_key_path = str(Path(path).resolve())
                self.status.setText(f"Seed and key from {Path(path).name}")
            except Exception as exc:  # the user's file: show why it fails
                QMessageBox.warning(self, "Seed and key", str(exc))

    def toggle_connection(self) -> None:
        if self.master is not None:
            self.disconnect_ecu()
        else:
            self.connect_ecu()

    def _transport(self) -> Any:
        from nervus.xcp import CanTransport, TcpTransport, UdpTransport

        kind = self.target.currentText()
        text = self.address.text().strip()
        if kind in ("XCP on CAN", CCP):
            import can

            parts = text.split(":")
            interface, channel = parts[0], parts[1] if len(parts) > 1 else None
            bitrate = int(parts[2]) if len(parts) > 2 and parts[2] else None
            req = int(parts[3], 0) if len(parts) > 3 else 0x7F0
            resp = int(parts[4], 0) if len(parts) > 4 else 0x7F1
            kwargs: dict[str, Any] = {"interface": interface, "channel": channel or None}
            if bitrate and interface != "virtual":
                kwargs["bitrate"] = bitrate
            self._bus: Any = can.Bus(**kwargs)
            return CanTransport(self._bus, req, resp)
        host, _, port = text.rpartition(":")
        return (UdpTransport if kind == "XCP on UDP" else TcpTransport)(host or "127.0.0.1", int(port or 5555))

    def connect_ecu(self) -> bool:
        from nervus.xcp import XcpMaster

        try:
            if self.target.currentText() == OFFLINE:
                if self.a2l is None:
                    QMessageBox.information(self, "Calibration", "Choose the A2L file of the image first.")
                    return False
                path = self.address.text().strip()
                if not path or not Path(path).is_file():
                    path, _ = QFileDialog.getOpenFileName(self, "The memory image", "", "Memory images (*.hex *.ihex "
                                                          "*.s19 *.s28 *.s37 *.srec *.mot *.bin *.ori *.rom)")  # fmt: skip
                    if not path:
                        return False
                    self.address.setText(path)
                from nervus.datasets import bin_base

                self.master = ImageMaster(path, bin_base(self.a2l))
                info = self.master.connect()
            else:
                if self.target.currentIndex() == 0:
                    transport = self._start_vecu()
                else:
                    if self.a2l is None:
                        QMessageBox.information(self, "Calibration", "Choose the ECU's A2L file first.")
                        return False
                    transport = self._transport()
                if self.target.currentText() == CCP:
                    from nervus.ccp import CcpMaster

                    parts = self.address.text().strip().split(":")
                    station = int(parts[5], 0) if len(parts) > 5 and parts[5] else 0
                    self.master = CcpMaster(transport.bus, transport.request_id, transport.response_id, station)
                else:
                    self.master = XcpMaster(transport, timeout=0.3)
                info = self.master.connect()
            if self.seed_key is not None:
                self.master.unlock(self.seed_key)
        except Exception as exc:  # no answer, a wrong address, a missing compiler, ...
            self.master = None
            self._stop_vecu()
            QMessageBox.warning(self, "Connect", f"Could not connect:\n{exc}")
            return False
        self.connect_btn.setText("Disconnect")
        for w in (self.page, self.record_btn, self.save_set_btn, self.load_set_btn, self.allow_writes):
            w.setEnabled(True)
        offline = isinstance(self.master, ImageMaster)
        self.allow_writes.setChecked(self.vecu is not None or offline)  # a real ECU: read only until allowed
        epk_note = self._check_epk()  # a different software: writes off again
        self.record_btn.setEnabled(not offline)
        self.page.setEnabled(not offline)
        if offline:
            beside = Path(self.master.path).with_suffix(".nervsum")
            if not self.checksums and beside.is_file():  # a description next to the image: used by itself
                self.load_checksums(beside)
            sums = self.checksum_text()
            self.status.setText(f"Offline: {Path(self.master.path).name}. Changes go into the image; Experiment ▾ "
                                "▸ Save the image… writes it" + (f", with its checksums corrected ({sums})" if sums
                                else " (describe its checksums in Experiment ▾ ▸ Checksums of the image…)") + ".")  # fmt: skip
        else:
            self.status.setText(f"Connected: MAX_CTO {info['max_cto']}, MAX_DTO {info['max_dto']}"
                                + (f"; virtual ECU, base period {self.vecu.period * 1000:g} ms" if self.vecu else "")
                                + epk_note)  # fmt: skip
        self.t0 = time.monotonic()
        self.data = {}
        self._forget_session_changes()  # changed cells are marked against what this ECU had when connected
        pending, self._pending = self._pending, None
        if pending is not None and self.a2l is not None:  # what an opened experiment measured and showed
            self.watched = [m for m in pending.measurements if m in self.a2l.measurements]
            self._fill_tree()
        self._restart_measurement()
        if pending is not None and self.a2l is not None and pending.characteristic in self.a2l.characteristics:
            self.show_characteristic(pending.characteristic)
        self.timer.start()
        return True

    def _forget_session_changes(self) -> None:
        """Forget the undo list and the change marks (another ECU, variant or A2L file: other addresses)."""
        self._baseline.clear()
        self.undo_stack.clear()
        self.undo_btn.setEnabled(False)

    def _check_epk(self) -> str:
        """Compare the A2L file's software identifier (EPK) with the ECU's: a different software means other
        addresses, so writes stay off until the right A2L file is loaded. A note for the status line."""
        a2l = self.a2l
        if a2l is None or not a2l.epk or a2l.epk_address is None or self.master is None:
            return ""
        try:
            raw = self.master.upload(a2l.epk_address, len(a2l.epk.encode("latin-1")))
        except Exception:  # not readable: say nothing
            return ""
        found = raw.decode("latin-1", errors="replace")
        if found == a2l.epk:
            return f"; EPK {a2l.epk} matches"
        self.allow_writes.setChecked(False)
        QMessageBox.warning(self, "Calibration", f"The ECU's software is {found!r}, but the A2L file describes "
                            f"{a2l.epk!r}: its addresses may be wrong for this ECU. Writes stay off; load the A2L file of "
                            "this software.")  # fmt: skip
        return f"; EPK MISMATCH: the ECU has {found!r}, the A2L file {a2l.epk!r}"

    def _start_vecu(self) -> Any:
        from nervus.vecu import VirtualEcu
        from nervus.xcp import UdpTransport

        diagram = self.main.diagram_model.diagram
        name = self.subsystem.currentData()
        target = diagram.block(name) if name else diagram
        self.vecu = VirtualEcu(target, seed_key=self.seed_key)
        self.vecu.start(udp_port=0)
        self.a2l = self.vecu.a2l
        self.history = ChangeHistory.for_a2l(self.vecu.a2l_path, self.history_folder)
        self.a2l_label.setText(f"{self.vecu.a2l_path.name} (generated): {len(self.a2l.measurements)} measurements, "
                               f"{len(self.a2l.characteristics)} characteristics")  # fmt: skip
        if self.history.problem:
            self.a2l_label.setText(f"{self.a2l_label.text()}  ⚠ {self.history.problem}")
        self._fill_tree()
        return UdpTransport("127.0.0.1", self.vecu.udp_port)

    def _stop_vecu(self) -> None:
        if self.vecu is not None:
            self.vecu.stop()
            self.vecu = None

    def disconnect_ecu(self) -> None:
        self.timer.stop()
        if self.master is not None:
            try:
                if self.daq:
                    self.master.stop_daq()
                self.master.disconnect()
            except Exception:  # the ECU may be gone already
                pass
        self.master = None
        self.daq = False
        self._stop_vecu()
        bus = getattr(self, "_bus", None)
        if bus is not None:
            bus.shutdown()
            self._bus = None
        if self.record_btn.isChecked():
            self.record_btn.setChecked(False)
        self.connect_btn.setText("Connect")
        for w in (self.page, self.record_btn, self.save_set_btn, self.load_set_btn):
            w.setEnabled(False)
        self.status.setText("Not connected")

    def closeEvent(self, event: Any) -> None:
        self.stop_remote()
        self.disconnect_ecu()
        super().closeEvent(event)

    def _set_page(self, index: int) -> None:
        if self.master is None:
            return
        try:
            self.master.set_page(index)
        except Exception as exc:  # the ECU may have no pages
            QMessageBox.warning(self, "Page", str(exc))
            return
        self._log(f"page → {'reference' if index else 'working'}")
        if self.current is not None:
            self.show_characteristic(self.current.name)

    # variables ------------------------------------------------------------------------------------------------

    def _fill_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        assert self.a2l is not None
        groups = []
        sections: list[tuple[str, dict[str, Any]]] = [("Measurements", dict(self.a2l.measurements)),
                                                      ("Characteristics", dict(self.a2l.characteristics))]  # fmt: skip
        for title, objects in sections:
            g = QTreeWidgetItem([f"{title} ({len(objects)})", ""])
            g.setFlags(Qt.ItemFlag.ItemIsEnabled)
            for name, obj in sorted(objects.items()):
                it = QTreeWidgetItem([name, obj.unit])
                it.setToolTip(0, f"{obj.description or name}\n{getattr(obj, 'type', 'MEASUREMENT')}, "
                                 f"limits {obj.lower:g} … {obj.upper:g}")  # fmt: skip
                it.setData(0, Qt.ItemDataRole.UserRole, (title[0], name))
                if title == "Measurements":
                    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    it.setCheckState(0, Qt.CheckState.Checked if name in self.watched else Qt.CheckState.Unchecked)
                g.addChild(it)
            groups.append(g)
        self.tree.addTopLevelItems(groups)
        for g in groups:
            g.setExpanded(True)
        self.tree.blockSignals(False)

    def _filter(self, text: str) -> None:
        t = text.lower()
        for k in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(k)
            assert g is not None
            for j in range(g.childCount()):
                child = g.child(j)
                assert child is not None
                child.setHidden(bool(t) and t not in child.text(0).lower())

    def _ticked(self, item: QTreeWidgetItem, _col: int) -> None:
        kind, name = item.data(0, Qt.ItemDataRole.UserRole) or ("", "")
        if kind != "M":
            return
        if item.checkState(0) == Qt.CheckState.Checked and name not in self.watched:
            self.watched.append(name)
        elif item.checkState(0) != Qt.CheckState.Checked and name in self.watched:
            self.watched.remove(name)
        self._restart_measurement()

    def set_rate(self, name: str, every: int) -> None:
        """Measure *name* every *every* task cycles (1, 2, 5, 10 or 100)."""
        if every == 1:
            self.rates.pop(name, None)
        else:
            self.rates[name] = every
        self._restart_measurement()

    def watch(self, names: list[str]) -> None:
        """Measure these measurements (used by tests and scripts)."""
        self.watched = list(names)
        self._fill_tree()
        self._restart_measurement()

    def _clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        kind, name = item.data(0, Qt.ItemDataRole.UserRole) or ("", "")
        if kind == "C":
            self.show_characteristic(name)

    # measurement ----------------------------------------------------------------------------------------------

    def _daq_signal(self, m: Measurement) -> Any:
        from nervus.xcp import DaqSignal

        a2l = self.a2l
        assert a2l is not None

        def decode(raw: bytes, m: Measurement = m) -> float:
            return m.decode(raw, a2l)[0]

        return DaqSignal(m.name, m.address, m.size(), decode)

    def _restart_measurement(self) -> None:
        a2l = self.a2l
        if a2l is not None:  # another ECU (or A2L file) than before: forget what it does not have
            self.watched = [n for n in self.watched if n in a2l.measurements]
        self.dashboard.set_signals([(n, a2l.measurements[n].unit if a2l and n in a2l.measurements else "")
                                    for n in self.watched])  # fmt: skip
        self.values.setRowCount(len(self.watched))
        for r, name in enumerate(self.watched):
            m = self.a2l.measurements[name] if self.a2l else None
            for c, text in enumerate((name, "", m.unit if m else "")):
                self.values.setItem(r, c, QTableWidgetItem(text))
            rate = QComboBox()
            for every in RATES:
                rate.addItem("cycle" if every == 1 else f"{every}th" if every > 3 else "2nd", every)
            rate.setCurrentIndex(max(0, rate.findData(self.rates.get(name, 1))))
            rate.currentIndexChanged.connect(
                lambda _k, name=name, box=rate: self.set_rate(name, int(box.currentData()))
            )
            self.values.setCellWidget(r, 3, rate)
        if self.master is None or self.a2l is None or isinstance(self.master, ImageMaster):
            return
        self.daq = False
        if not self.watched:
            return
        try:
            if any(self.a2l.measurements[n].virtual for n in self.watched):
                raise ValueError("virtual measurements are computed from others")
            groups: dict[int, list[Any]] = {}
            for n in self.watched:
                groups.setdefault(self.rates.get(n, 1), []).append(self._daq_signal(self.a2l.measurements[n]))
            self.master.start_daq_lists([(sigs, 0, every) for every, sigs in sorted(groups.items())])
            self.daq = True
            rates = ", ".join("every cycle" if e == 1 else f"every {e}th" for e in sorted(groups))
            self.status.setText(f"Measuring with DAQ (event 0; {rates})")
        except Exception as exc:  # no DAQ, or the values do not fit in a packet: poll them
            reason = str(exc)
            self.status.setText(f"Measuring by polling ({reason})" if "fit" in reason or "virtual" in reason
                                else "Measuring by polling")  # fmt: skip

    def _read_measurement(self, name: str) -> float:
        """A measurement's value now, by reading the ECU (a virtual one: computed from the ones it names)."""
        assert self.a2l is not None and self.master is not None
        m = self.a2l.measurements[name]
        if m.virtual:
            return self.a2l.virtual_value(name, self._read_measurement)
        return float(m.decode(self.master.upload(m.address, m.size()), self.a2l)[0])

    def _acquire(self) -> None:
        if self.master is None or self.a2l is None or isinstance(self.master, ImageMaster):
            return  # offline: nothing runs, nothing to measure
        now = time.monotonic() - self.t0
        new: dict[str, list[tuple[float, float]]] = {}
        try:
            if self.daq:
                new = self.master.read_daq(0.0)
            else:
                self._polls += 1
                for name in self.watched:
                    if (self._polls - 1) % self.rates.get(name, 1):
                        continue
                    new[name] = [(now, self._read_measurement(name))]
        except Exception as exc:  # the ECU stopped answering
            self.status.setText(f"Measurement failed: {exc}")
            return
        for name, samples in new.items():
            ts, vs = self.data.setdefault(name, ([], []))
            for t, v in samples:
                ts.append(t)
                vs.append(v)
        latest = {name: vs[-1] for name, (_ts, vs) in self.data.items() if vs}
        self.dashboard.set_values(latest)
        self.show_operating_point(latest)
        if self.recording is not None and self.gate is not None:
            try:
                kept = self.gate.feed(now, latest, new)
            except ValueError as exc:  # a measurement of the condition is not measured any more
                kept = []
                self.status.setText(f"Trigger: {exc}")
            for _t, batch in kept:
                for name, samples in batch.items():
                    rt, rv = self.recording.setdefault(name, ([], []))
                    rt.extend(t for t, _v in samples)
                    rv.extend(v for _t, v in samples)
            if self.gate.waiting:
                self.status.setText(f"Recording waits until {self.gate.trigger.start.strip()}")
            elif self.gate.done:
                self.status.setText(f"Recording stopped: {self.gate.trigger.stop.strip()}")
                self.record_btn.setChecked(False)  # stops and saves, as the button does
        self._refresh_plot()

    def _refresh_plot(self) -> None:
        t = current_theme()
        self.plot.clear()
        self.legend.clear()
        for k, name in enumerate(self.watched):
            ts, vs = self.data.get(name, ([], []))
            if not ts:
                continue
            tend = ts[-1]
            start = next((i for i, x in enumerate(ts) if x >= tend - WINDOW), 0)
            del ts[: max(0, start - 1)]
            del vs[: max(0, start - 1)]
            self.plot.plot(ts, vs, pen=pg.mkPen(t.series[k % len(t.series)], width=2), name=name)
            item = self.values.item(k, 1)
            if item is not None:
                item.setText(f"{vs[-1]:.6g}")
        self.legend.setVisible(len(self.watched) > 1)

    def _record(self, on: bool) -> None:
        if on:
            trigger = self.trigger()
            try:
                trigger.check(self.watched)
            except ValueError as exc:
                self.status.setText(f"Trigger: {exc}")
                self.record_btn.blockSignals(True)
                self.record_btn.setChecked(False)
                self.record_btn.blockSignals(False)
                return
            self.gate = TriggerGate(trigger)
            self.recording = {}
            self.record_btn.setText("■ Stop recording")
            self.dashboard.reset_peaks()
            if trigger.start.strip():
                self.status.setText(f"Recording waits until {trigger.start.strip()}")
            return
        self.record_btn.setText("● Record")
        rec, self.recording = self.recording, None
        self.gate = None
        if not rec or not any(ts for ts, _v in rec.values()):
            return
        assert self.a2l is not None
        units = {n: self.a2l.measurements[n].unit for n in rec if n in self.a2l.measurements}
        first = min(ts[0] for ts, _v in rec.values() if ts)  # the recording starts at t = 0 ...
        result = SimResult.from_channels({n: (np.array(ts) - first, np.array(vs)) for n, (ts, vs) in rec.items() if ts},
                                         units=units)  # fmt: skip
        now = time.localtime()
        day = now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec - (time.monotonic() - self.t0)
        result.start_of_day = (day + first) % 86400  # ... which was at this time of day
        self.last_recording = result
        sim = getattr(self.main, "sim_model", None)
        if sim is not None:
            sim.add_run(result, f"ECU recording {time.strftime('%H:%M:%S')}")
        if self.record_to is not None:
            path = self.record_to
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Save the recording", "recording.mf4",
                                                  "MDF4 (*.mf4);;Nervus results (*.nervres)")  # fmt: skip
        if path:
            if path.endswith(".nervres"):
                result.save(path)
            else:
                from nervus.mdf import write_mdf

                write_mdf(result, path, units=units, comment="Nervus calibration recording")

    # experiments and scripting -------------------------------------------------------------------------------

    def experiment(self) -> Experiment:
        """This session as an :class:`~nervus.experiment.Experiment` (to save it)."""
        vecu = self.target.currentIndex() == 0
        return Experiment(self.target.currentText(), str(self.subsystem.currentData() or "") if vecu else "",
                          "" if vecu else self.address.text().strip(), "" if vecu else self.a2l_path,
                          self.seed_key_path, list(self.watched), self.current.name if self.current else "",
                          self.dashboard.dashboard, self.trigger(), dict(self.rates))  # fmt: skip

    def apply_experiment(self, exp: Experiment, load_seed_key_file: bool | None = None) -> None:
        """Set the window up as *exp* says; its measurements and characteristic are shown once connected (at once
        if connected now). A seed and key file runs Python code, so it is loaded only when
        *load_seed_key_file* is True, or None and the user agrees."""
        if self.master is not None:
            self.disconnect_ecu()
        k = self.target.findText(exp.target)
        self.target.setCurrentIndex(max(0, k))
        if exp.subsystem:
            self._fill_subsystems()
            j = self.subsystem.findData(exp.subsystem)
            if j >= 0:
                self.subsystem.setCurrentIndex(j)
        if exp.address:
            self.address.setText(exp.address)
        if exp.a2l and self.target.currentIndex() != 0:
            self.load_a2l(exp.a2l)
        if exp.seed_key:
            if load_seed_key_file is None:
                load_seed_key_file = QMessageBox.question(
                    self, "Seed and key", f"The experiment uses the seed and key file\n{exp.seed_key}\n\nIt is "
                    "Python code or a program library: load and run it only if you trust it. Load it?") == QMessageBox.StandardButton.Yes  # fmt: skip
            if load_seed_key_file:
                self.seed_key = load_seed_key(exp.seed_key)
                self.seed_key_path = exp.seed_key
        self.start_when.setText(exp.trigger.start)
        self.stop_when.setText(exp.trigger.stop)
        self.before.setValue(exp.trigger.before)
        self.after.setValue(exp.trigger.after)
        self.dashboard.set_dashboard(exp.dashboard)
        self.rates = dict(exp.rates)
        self._pending = exp
        self.status.setText("Experiment opened: press Connect")

    def _open_experiment(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open an experiment", "", "Experiments (*.nervexp)")
        if path:
            try:
                self.apply_experiment(Experiment.load(path))
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, "Open an experiment", str(exc))

    def save_image(self, path: str) -> str:
        """Offline: the changed memory image, as Intel HEX, S-records or raw bytes (by the file's suffix)."""
        if not isinstance(self.master, ImageMaster):
            raise ValueError("only offline: open a memory image (the target) first")
        if self.checksums:
            from nervus.image_checksums import correct

            changed = correct(self.master.image, self.checksums)
            self._log(f"checksums corrected: {', '.join(changed)}" if changed else "checksums: all match")
        out = self.master.image.save(path)
        self._log(f"image saved: {out}")
        return str(out)

    def load_checksums(self, path: str | Path) -> bool:
        """The checksums of the image, from a ``.nervsum`` description (see :mod:`nervus.image_checksums`): checked
        now if an image is open, corrected when it is saved."""
        from nervus.image_checksums import load_blocks

        try:
            self.checksums = load_blocks(path)
        except (OSError, NervusError) as exc:
            QMessageBox.warning(self, "Checksums", f"Could not read {path}:\n{exc}")
            return False
        self._log(f"checksums from {Path(path).name}: {self.checksum_text()}")
        self.status.setText(f"Checksums: {self.checksum_text()}; they are corrected when the image is saved.")
        return True

    def checksum_text(self) -> str:
        """Whether each checksum block matches the open image (or just their names, without an image)."""
        if not self.checksums:
            return ""
        if not isinstance(self.master, ImageMaster):
            return ", ".join(b.name for b in self.checksums)
        from nervus.image_checksums import check

        try:
            return ", ".join(f"{n} {'matches' if ok else 'wrong'}" for n, ok, _s, _c in check(self.master.image,
                                                                                              self.checksums))  # fmt: skip
        except NervusError as exc:
            return f"cannot be checked ({exc})"

    def program_flash(self, path: str | None = None, confirm: bool = True) -> list[tuple[int, int]] | None:
        """Flash an image (HEX, S-record) into the connected ECU over XCP (PROGRAM_START, clear, program, a CRC-32
        check of each segment, PROGRAM_RESET); the ECU then starts again and is disconnected. Returns each
        segment's (address, CRC-32), or None."""
        from nervus.datasets import DataSetError, MemoryImage
        from nervus.xcp import RESOURCE_PGM, XcpMaster

        if not isinstance(self.master, XcpMaster):
            QMessageBox.information(self, "Program the flash", "Connect to an ECU over XCP first (programming is "
                                    "an XCP service; with UDS, use the Flash tab of the Diagnostics window).")  # fmt: skip
            return None
        if not self.allow_writes.isChecked():
            self._refuse("Writes are off: tick Allow writes to program the flash (only on a bench).")
            return None
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "The image to program", "", "Memory images (*.hex *.ihex "
                                                  "*.s19 *.s28 *.s37 *.srec *.mot)")  # fmt: skip
            if not path:
                return None
        try:
            segments = MemoryImage.load(path).segments
        except (DataSetError, OSError) as exc:
            QMessageBox.warning(self, "Program the flash", str(exc))
            return None
        where = ", ".join(f"0x{a:X} ({len(d)} bytes)" for a, d in segments[:6]) + (" …" if len(segments) > 6 else "")
        if confirm and QMessageBox.question(
            self, "Program the flash",
            f"Program {Path(path).name} into the ECU's flash: {where}?\n\nThose ranges are cleared first. If the "
            "programming stops halfway, the ECU may not start until it is programmed again: keep the power on, and "
            "have the original image at hand.") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return None
        bar = QProgressDialog("Programming…", "", 0, 1000, self)
        bar.setCancelButton(None)  # stopping halfway would leave the flash half programmed
        bar.setWindowModality(Qt.WindowModality.WindowModal)
        bar.setMinimumDuration(300)
        self.timer.stop()
        try:
            if self.seed_key is not None:
                self.master.unlock(self.seed_key, RESOURCE_PGM)
            crcs = self.master.program(segments, lambda f: bar.setValue(round(f * 1000)))
        except Exception as exc:  # the ECU refused (XcpError), or the link failed (a timeout, the bus went away)
            bar.close()
            self.timer.start()  # measuring goes on, as far as the ECU still answers
            self.status.setText(f"Programming failed: {exc}")
            QMessageBox.warning(self, "Program the flash", f"Programming failed:\n{exc}")
            return None
        bar.close()
        size = sum(len(d) for _a, d in segments)
        self._log(f"programmed {Path(path).name}: {size} bytes in {len(segments)} segment(s), checksums checked")
        self.master = None  # the ECU started again: a new session
        self.disconnect_ecu()
        self.status.setText(f"Programmed {Path(path).name} ({size} bytes, each segment's CRC-32 checked). The ECU "
                            "started again: Connect to go on.")  # fmt: skip
        return crcs

    def _choose_checksums(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Checksums of the image", "", "Checksum descriptions (*.nervsum)")
        if path:
            self.load_checksums(path)

    def _save_image(self) -> None:
        if not isinstance(self.master, ImageMaster):
            self.status.setText("Save the image: choose the offline target and open an image first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save the image", Path(self.master.path).name,
                                              "Intel HEX (*.hex);;S-records (*.s19 *.s28 *.s37);;"
                                              "Raw binary (*.bin)")  # fmt: skip
        if path:
            from nervus.datasets import DataSetError

            try:
                self.save_image(path)
            except (DataSetError, OSError) as exc:  # e.g. parts too far apart for a raw binary
                QMessageBox.warning(self, "Save the image", f"The image was not saved:\n{exc}")

    def save_lab(self, path: str) -> str:
        """The measured variables and the shown characteristic as a label list (``.lab``, for INCA and CANape)."""
        from nervus.experiment import write_lab

        chars = [self.current.name] if self.current is not None else []
        return str(write_lab(path, list(self.watched), chars))

    def open_lab(self, path: str) -> tuple[list[str], list[str]]:
        """Measure the label list's variables (those in the A2L file) and show its first characteristic; returns
        the names the A2L file does not have."""
        from nervus.experiment import read_lab

        measurements, characteristics = read_lab(path)
        a2l = self.a2l
        if a2l is None:
            self.status.setText("Load an A2L file (or connect) first.")
            return measurements, characteristics
        known_m = [m for m in measurements if m in a2l.measurements]
        known_c = [c for c in characteristics if c in a2l.characteristics]
        self.watch(known_m)
        if known_c and self.master is not None:
            self.show_characteristic(known_c[0])
        missing = [m for m in measurements if m not in a2l.measurements] + [
            c for c in characteristics if c not in a2l.characteristics]  # fmt: skip
        self._log(f"label list {Path(path).name}: {len(known_m)} measurements, {len(known_c)} characteristics"
                  + (f"; not in the A2L file: {', '.join(missing[:8])}" if missing else ""))  # fmt: skip
        return [m for m in measurements if m not in a2l.measurements], [
            c for c in characteristics if c not in a2l.characteristics
        ]

    def _open_lab(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open label list", "", "Label lists (*.lab)")
        if path:
            self.open_lab(path)

    def _save_lab(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save label list", "labels.lab", "Label lists (*.lab)")
        if path:
            self.save_lab(path)

    def start_remote(self, port: int = 0, host: str = "127.0.0.1") -> Any:
        """Start the remote-control interface (see :mod:`nervus.remote`); returns the server."""
        from nervus.gui.views.remote_control import CalibrationRemote
        from nervus.remote import RemoteServer

        if self.remote is None:
            self.remote = RemoteServer(CalibrationRemote(self), host, port)
            self.status.setText(f"Remote control at {self.remote.url}")
        return self.remote

    def stop_remote(self) -> None:
        if self.remote is not None:
            self.remote.close()
            self.remote = None
            self.status.setText("Remote control stopped")

    def show_autocal(self) -> Any:
        """Sweep values on the ECU while measuring, fit a model and write the best setting."""
        from nervus.gui.views.autocal_dialog import show

        if self.a2l is None:
            self.status.setText("Automatic calibration: load the A2L file and connect first.")
            return None
        return show(self)

    def show_remote(self) -> Any:
        from nervus.gui.views.remote_control import RemoteDialog

        dlg = RemoteDialog(self)
        dlg.show()
        return dlg

    def _save_experiment(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the experiment", "experiment.nervexp",
                                              "Experiments (*.nervexp)")  # fmt: skip
        if path:
            self.status.setText(f"Saved {self.experiment().save(path)}")

    def read(self, name: str) -> Any:
        """The physical value of a characteristic read from the ECU: a number, a list (curve, array) or a list of
        rows (map). For scripts: ``cal.read("ECU_P.Kp")``."""
        if self.master is None or self.a2l is None:
            raise RuntimeError("not connected")
        c = self.a2l.characteristics[name]
        com = {ax.reference: self._axis(ax.reference) for ax in c.axes if ax.attribute == "COM_AXIS"}
        values = c.decode(self.master.upload(c.address, c.size(self.a2l)), self.a2l, com)["values"]
        return values[0] if c.type == "VALUE" and len(values) == 1 else values

    def write(self, name: str, value: float, row: int = 0, column: int = 0, force: bool = False) -> None:
        """Write one value of a characteristic (checked against its limits), as editing its cell does. Raises
        ``PermissionError`` when writes are off or the step is large (more than a quarter of the allowed range)
        and *force* is not set."""
        if not self.write_value(name, row, column, value, force=force or False):
            raise PermissionError(self.status.text() or f"{name} was not written")

    def value(self, measurement: str) -> float | None:
        """The latest measured value of a ticked measurement (None before the first)."""
        series = self.data.get(measurement)
        return series[1][-1] if series and series[1] else None

    def trigger(self) -> Trigger:
        """The recording trigger set in the window (empty: record from Record to Stop recording)."""
        return Trigger(self.start_when.text().strip(), self.stop_when.text().strip(), self.before.value(),
                       self.after.value())  # fmt: skip

    # calibration ----------------------------------------------------------------------------------------------

    def show_characteristic(self, name: str) -> None:
        """Read a characteristic from the ECU and show it in the editor."""
        assert self.a2l is not None
        c = self.a2l.characteristics[name]
        self.current = c
        self.editor_title.setText(f"<b>{name}</b> ({c.type}{', ' + c.unit if c.unit else ''}): {c.description}")
        lo, hi = c.extended_limits or (c.lower, c.upper)
        self.limits.setText(f"Allowed values: {c.lower:g} … {c.upper:g}" + (
            f" (extended {lo:g} … {hi:g})" if c.extended_limits else ""))  # fmt: skip
        if self.master is None:
            self.editor.setRowCount(0)
            return
        try:
            self._raw = self.master.upload(c.address, c.size(self.a2l))
            com = {ax.reference: self._axis(ax.reference) for ax in c.axes if ax.attribute == "COM_AXIS"}
            dec = c.decode(self._raw, self.a2l, com)
        except Exception as exc:  # unsupported layout or an ECU error
            self.editor.setRowCount(0)
            self.limits.setText(f"Cannot read {name}: {exc}")
            return
        self._loading = True
        values, axes = dec["values"], dec["axes"]
        self.shown_values, self.shown_axes = values, axes
        self._baseline.setdefault(name, _copy(values))
        self._op_cells = []
        if c.type == "MAP":
            nx, ny = len(values), len(values[0]) if values else 0
            self.editor.setRowCount(nx)
            self.editor.setColumnCount(ny)
            self.editor.setVerticalHeaderLabels([f"{v:g}" for v in axes[0]])
            self.editor.setHorizontalHeaderLabels([f"{v:g}" for v in axes[1]])
            flat = [v for row in values for v in row]
            vmin, vmax = (min(flat), max(flat)) if flat else (0.0, 1.0)
            self._cell_range = (vmin, vmax)
            for i in range(nx):
                for j in range(ny):
                    self.editor.setItem(i, j, self._cell(values[i][j], vmin, vmax, self._was(name, i, j)))
        else:
            n = len(values)
            self.editor.setRowCount(1)
            self.editor.setColumnCount(n)
            self.editor.setVerticalHeaderLabels(["value"])
            labels = [f"{v:g}" for v in axes[0]] if axes else [str(k) for k in range(n)]
            self.editor.setHorizontalHeaderLabels(labels)
            self._cell_range = (min(values), max(values)) if values else (0.0, 1.0)
            for j, v in enumerate(values):
                self.editor.setItem(0, j, self._cell(v, *self._cell_range, self._was(name, 0, j)))
        self._loading = False
        self._plot_characteristic(values, axes, c)
        self._find_operating_inputs(c)

    def _axis(self, name: str) -> list[float]:
        assert self.a2l is not None
        ap = self.a2l.axis_pts[name]
        return ap.decode(self.master.upload(ap.address, ap.size(self.a2l)), self.a2l)

    def _cell(self, v: float, vmin: float, vmax: float, was: float | None = None) -> QTableWidgetItem:
        """A cell of the editor, coloured by its value; bold, with the value before, if it changed this session."""
        item = QTableWidgetItem(f"{v:.6g}")
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._paint(item, v, vmin, vmax)
        if was is not None and was != v:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setToolTip(f"Changed in this session: was {was:.6g}")
        return item

    @staticmethod
    def _paint(item: QTableWidgetItem, v: float, vmin: float, vmax: float) -> None:
        if vmax > vmin:  # a light colour scale for maps and curves
            f = (v - vmin) / (vmax - vmin)
            accent = QColor(current_theme().accent)
            accent.setAlphaF(0.08 + 0.32 * f)
            item.setBackground(QBrush(accent))
        else:
            item.setBackground(QBrush())

    def _was(self, name: str, row: int, column: int) -> float | None:
        """The value of a cell when the characteristic was first shown after connecting."""
        base = self._baseline.get(name)
        try:
            return float(base[row][column] if base and isinstance(base[0], list) else base[column]) if base else None
        except (IndexError, TypeError):
            return None

    # the operating point --------------------------------------------------------------------------------------

    def _find_operating_inputs(self, c: Characteristic) -> None:
        """The measurements the curve or map is read at (from the A2L file), measured from now on."""
        assert self.a2l is not None
        names = []
        for ax in c.axes:
            q = ax.input_quantity
            if q in ("", "NO_INPUT_QUANTITY") and ax.reference in self.a2l.axis_pts:
                q = self.a2l.axis_pts[ax.reference].input_quantity
            names.append(q)
        found = c.type in ("CURVE", "MAP") and bool(names) and all(n in self.a2l.measurements for n in names)
        self.operating_inputs = names if found else []
        if not found:
            self.operating = None
            self.surface.set_operating_point(None, None)
            self.op_label.setText("")
            return
        missing = [n for n in names if n not in self.watched]
        if missing:
            self.watched += missing
            self._fill_tree()
            self._restart_measurement()
            self._log(f"measuring {', '.join(missing)}: where {c.name} is read")

    def show_operating_point(self, latest: dict[str, float]) -> tuple[float, ...] | None:
        """Mark where the ECU reads the shown curve or map: the cell(s) in the table, a point with its trail on the
        3-D view, a line on the curve. Returns the fractional indices along each axis."""
        c = self.current
        if c is None or not self.operating_inputs or any(n not in latest for n in self.operating_inputs):
            return None
        if len(self.shown_axes) < len(self.operating_inputs):
            return None
        at = [float(latest[n]) for n in self.operating_inputs]
        frac = tuple(float(np.interp(x, ax, np.arange(len(ax)))) for x, ax in zip(at, self.shown_axes, strict=False))
        self.operating = frac
        # the table: a ring around the nearest cell
        cell = (round(frac[0]), round(frac[1])) if c.type == "MAP" else (0, round(frac[0]))
        if self._op_cells != [cell]:
            self._op_cells = [cell]
            self.editor.viewport().update()
        value = self._interpolate(frac)
        where = ", ".join(f"{n} = {x:.4g}" for n, x in zip(self.operating_inputs, at, strict=False))
        self.op_label.setText(f"Operating point: {where} → {value:.4g} (the ringed cell is the nearest)")
        if c.type == "MAP":
            self.surface.set_operating_point(frac[0], frac[1])
        elif self._op_line is not None and self.shown_axes:
            self._op_line.setValue(at[0])
            self._op_line.setVisible(True)
        return frac

    def _interpolate(self, frac: tuple[float, ...]) -> float:
        v = self.shown_values
        if not v:
            return float("nan")
        if isinstance(v[0], list):
            z = np.asarray(v, dtype=float)
            fi, fj = (min(max(f, 0.0), n - 1.0) for f, n in zip(frac, z.shape, strict=False))
            i0, j0 = min(int(fi), z.shape[0] - 2), min(int(fj), z.shape[1] - 2)
            a, b = fi - i0, fj - j0
            return float((1 - a) * (1 - b) * z[i0, j0] + a * (1 - b) * z[i0 + 1, j0] + (1 - a) * b * z[i0, j0 + 1]
                         + a * b * z[i0 + 1, j0 + 1])  # fmt: skip
        return float(np.interp(frac[0], np.arange(len(v)), np.asarray(v, dtype=float)))

    def _plot_characteristic(self, values: list[Any], axes: list[list[float]], c: Characteristic) -> None:
        t = current_theme()
        self.editor_plot.clear()
        self._op_line = pg.InfiniteLine(angle=90, pen=pg.mkPen(t.series[1], width=2))
        self._op_line.setVisible(False)
        self.editor_plot.addItem(self._op_line, ignoreBounds=True)
        self.editor_views.setVisible(c.type in ("MAP", "CURVE") or len(values) > 1)
        is_map = c.type == "MAP"
        self.editor_views.setTabVisible(1, is_map)
        if is_map:
            names = tuple(self._axis_name(ax, n) for ax, n in zip(c.axes, ("x", "y"), strict=False))
            self.surface.set_map(values, axes[0], axes[1], (*names, c.unit or c.name))  # type: ignore[arg-type]
            self._editor_split.setSizes([450, 450])
        if c.type == "MAP":
            for j in range(len(values[0]) if values else 0):  # one curve per column (y axis point)
                self.editor_plot.plot(axes[0], [row[j] for row in values],
                                      pen=pg.mkPen(t.series[j % len(t.series)], width=2), symbol="o", symbolSize=5)  # fmt: skip
        elif len(values) > 1:
            x = axes[0] if axes else list(range(len(values)))
            self.editor_plot.plot(x, values, pen=pg.mkPen(t.series[0], width=2), symbol="o", symbolSize=6)

    def _axis_name(self, ax: Any, fallback: str) -> str:
        """An axis of a curve or map: its input quantity, or its axis points' name (``rpm_axis``), with the unit."""
        assert self.a2l is not None
        name, unit = fallback, self.a2l.unit(ax.conversion)
        if ax.input_quantity not in ("", "NO_INPUT_QUANTITY"):
            name = ax.input_quantity
        elif ax.reference:
            name = ax.reference.rsplit(".", 1)[-1]
            if ax.reference in self.a2l.axis_pts:
                unit = unit or self.a2l.unit(self.a2l.axis_pts[ax.reference].conversion)
        return f"{name} [{unit}]" if unit else name

    def _cell_selected(self, row: int, column: int, *_previous: int) -> None:
        """The table's current cell is marked on the 3-D map."""
        if self.current is not None and self.current.type == "MAP" and row >= 0 and column >= 0:
            self.surface.select(row, column)

    def _edited(self, item: QTableWidgetItem) -> None:
        if self._loading or self.current is None or self.master is None or self.a2l is None:
            return
        c = self.current
        try:
            value = float(item.text())
        except ValueError:
            self.show_characteristic(c.name)
            return
        lo, hi = c.lower, c.upper
        if not lo <= value <= hi:
            QMessageBox.warning(self, "Calibration", f"{value:g} is outside the allowed range {lo:g} … {hi:g} of "
                                f"{c.name} (from the A2L file); not written.")  # fmt: skip
            self.show_characteristic(c.name)
            return
        self.write_value(c.name, item.row(), item.column(), value)

    def write_value(self, name: str, row: int, column: int, value: float, force: bool | None = None) -> bool:
        """Write one value of a characteristic (row and column of the editor) to the ECU, and log it. Only when
        *Allow writes* is on; a step of more than a quarter of the A2L range is written only after asking (or with
        *force* True; False refuses it without asking). Returns whether it was written."""
        assert self.a2l is not None
        c = self.a2l.characteristics[name]
        values = self._read_values(c)
        if values is None:
            return False
        old = values[row][column] if c.type == "MAP" else values[column]
        new = _copy(values)
        if c.type == "MAP":
            new[row][column] = value
        else:
            new[column] = value
        where = f"[{row}][{column}]" if c.type == "MAP" else f"[{column}]" if c.type != "VALUE" else ""
        return self.write_values(name, new, f"{name}{where}: {old:.6g} → {value:.6g}", force, cell=where)

    def _read_values(self, c: Characteristic) -> list[Any] | None:
        assert self.a2l is not None
        if self.master is None:
            return None
        com = {ax.reference: self._axis(ax.reference) for ax in c.axes if ax.attribute == "COM_AXIS"}
        return list(c.decode(self.master.upload(c.address, c.size(self.a2l)), self.a2l, com)["values"])

    def write_values(self, name: str, values: list[Any], what: str = "", force: bool | None = None,
                     undoable: bool = True, source: str = "editor", cell: str = "") -> bool:  # fmt: skip
        """Write all values of a characteristic (a list, or the rows of a map) to the ECU: only the bytes that
        change. The same checks as :meth:`write_value`, for every value: *Allow writes*, the A2L limits, and a
        question for the largest step if it is more than a quarter of the range. Logged as *what*, and undoable
        (:meth:`undo`). Returns whether it was written."""
        assert self.a2l is not None
        c = self.a2l.characteristics[name]
        if not self.allow_writes.isChecked():
            self._refuse("Writes are off: tick Allow writes (only on a bench or a test vehicle standing still).")
            return False
        if not self.a2l.writable(c.address, c.size(self.a2l)):
            QMessageBox.warning(self, "Calibration", f"{name} is not in a calibration memory segment; not written.")
            return False
        raw = self.master.upload(c.address, c.size(self.a2l))
        com = {ax.reference: self._axis(ax.reference) for ax in c.axes if ax.attribute == "COM_AXIS"}
        old = list(c.decode(raw, self.a2l, com)["values"])
        flat_old, flat_new = _flat(old), _flat(values)
        if len(flat_old) != len(flat_new):
            self._refuse(f"{name}: {len(flat_new)} values given for {len(flat_old)}; not written.")
            return False
        outside = [v for v in flat_new if not c.lower <= v <= c.upper]
        if outside:
            self._refuse(f"{name}: {outside[0]:.6g} is outside the allowed range {c.lower:g} … {c.upper:g} (from "
                         "the A2L file); not written.")  # fmt: skip
            self.show_characteristic(name)
            return False
        steps = [abs(b - a) for a, b in zip(flat_old, flat_new, strict=True)]
        if not steps or max(steps) == 0:
            return True  # nothing changes
        k = int(np.argmax(steps))
        if not self._plausible(c, flat_old[k], flat_new[k], force):
            self.show_characteristic(name)
            return False
        written = False
        try:
            new = c.encode(values, self.a2l, raw)
            changed = [i for i in range(len(raw)) if raw[i] != new[i]]
            if changed:  # only the bytes that change
                self.master.download(c.address + changed[0], new[changed[0] : changed[-1] + 1])
        except Exception as exc:  # write protected, locked, out of range, ...
            QMessageBox.warning(self, "Calibration", f"Could not write {name}: {exc}")
        else:
            self._log(what or f"{name}: {sum(1 for st in steps if st)} values")
            self._remember(name, old, values, source, cell)
            if undoable:
                self.undo_stack.append((name, old, what or name))
            written = True
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.show_characteristic(name)
        return written

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def undo(self) -> bool:
        """Write back the values before the last change (also when written from a script or a data set cell)."""
        if not self.undo_stack:
            return False
        name, old, what = self.undo_stack.pop()
        ok = self.write_values(name, old, f"undo: {what}", force=True, undoable=False, source="undo")
        if not ok:
            self.undo_stack.append((name, old, what))
        self.undo_btn.setEnabled(bool(self.undo_stack))
        return ok

    # editing several cells ------------------------------------------------------------------------------------

    def selected_cells(self) -> list[tuple[int, int]]:
        """The selected cells of the editor (the current one if none is selected), as (row, column)."""
        cells = sorted({(ix.row(), ix.column()) for ix in self.editor.selectedIndexes()})
        if not cells and self.editor.currentRow() >= 0 and self.editor.currentColumn() >= 0:
            cells = [(self.editor.currentRow(), self.editor.currentColumn())]
        return cells

    def edit_selection(self, op: str, value: float = 0.0, force: bool | None = None) -> bool:
        """Change the selected cells of the shown characteristic: ``set`` to *value*, ``add`` *value*,
        ``multiply`` by *value*, ``interpolate`` between the corners of the selection (a straight line on a curve,
        a plane-like surface on a map), or ``smooth`` (each the mean of itself and its neighbours). Written in
        one step, with the checks of :meth:`write_values`."""
        c = self.current
        cells = self.selected_cells()
        if c is None or not cells or not self.shown_values:
            return False
        is_map = isinstance(self.shown_values[0], list)
        current = self._read_values(c)  # what the ECU has now: the other cells are written as they are
        if current is None:
            return False
        old = np.asarray(current if is_map else [current], dtype=float)
        new = old.copy()
        rows = [r for r, _c in cells]
        cols = [k for _r, k in cells]
        r0, r1, c0, c1 = min(rows), max(rows), min(cols), max(cols)
        for r, k in cells:
            if op == "set":
                new[r, k] = value
            elif op == "add":
                new[r, k] = old[r, k] + value
            elif op == "multiply":
                new[r, k] = old[r, k] * value
            elif op == "interpolate":
                a = (r - r0) / (r1 - r0) if r1 > r0 else 0.0
                b = (k - c0) / (c1 - c0) if c1 > c0 else 0.0
                new[r, k] = ((1 - a) * (1 - b) * old[r0, c0] + a * (1 - b) * old[r1, c0] + (1 - a) * b * old[r0, c1]
                             + a * b * old[r1, c1])  # fmt: skip
            elif op == "smooth":
                block = old[max(0, r - 1) : r + 2, max(0, k - 1) : k + 2]
                new[r, k] = float(np.mean(block))
            else:
                raise ValueError(f"unknown edit {op!r}")
        values = [list(map(float, row)) for row in new] if is_map else list(map(float, new[0]))
        text = {"set": f"set to {value:g}", "add": f"{value:+g}", "multiply": f"× {value:g}"}.get(op, op)
        return self.write_values(c.name, values, f"{c.name}: {text} ({len(cells)} values)", force)

    def _ask_edit(self, op: str) -> None:
        label = {"set": "Set the selected cells to", "add": "Add to the selected cells",
                 "multiply": "Multiply the selected cells by"}[op]  # fmt: skip
        value, ok = QInputDialog.getDouble(self, "Edit", label, 1.0 if op == "multiply" else 0.0, -1e12, 1e12, 6)
        if ok:
            self.edit_selection(op, value)

    def copy_selection(self) -> str:
        """The selected cells as tab-separated text on the clipboard (pastes into a spreadsheet)."""
        cells = self.selected_cells()
        if not cells:
            return ""
        # the whole rectangle around the selection: an unselected cell inside it is a blank field, so paste puts
        # every value back in its own column
        rows = list(range(min(r for r, _c in cells), max(r for r, _c in cells) + 1))
        cols = list(range(min(k for _r, k in cells), max(k for _r, k in cells) + 1))
        lines = []
        for r in rows:
            items = [self.editor.item(r, k) for k in cols]
            lines.append("\t".join(it.text() if it is not None and (r, k) in cells else "" for it, k in
                                    zip(items, cols, strict=True)))  # fmt: skip
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text

    def paste(self, text: str | None = None) -> bool:
        """Tab-separated values (from a spreadsheet, or :meth:`copy_selection`) written from the current cell on."""
        c = self.current
        if c is None or not self.shown_values:
            return False
        text = QApplication.clipboard().text() if text is None else text
        try:  # a blank field leaves its cell as it is (a spreadsheet's empty cell, an unselected one copied)
            block = [[float(x.replace(",", ".")) if x.strip() else None for x in line.split("\t")]
                     for line in text.strip("\n").splitlines() if line.strip()]  # fmt: skip
        except ValueError:
            self._refuse("The clipboard does not hold numbers (tab-separated, as a spreadsheet copies them).")
            return False
        cells = self.selected_cells()
        r0, c0 = min(cells) if cells else (0, 0)
        is_map = isinstance(self.shown_values[0], list)
        current = self._read_values(c)  # what the ECU has now: only the pasted cells change
        if current is None:
            return False
        new = np.asarray(current if is_map else [current], dtype=float)
        n = 0
        for i, row in enumerate(block):
            for j, v in enumerate(row):
                if v is not None and r0 + i < new.shape[0] and c0 + j < new.shape[1]:
                    new[r0 + i, c0 + j] = v
                    n += 1
        values = [list(map(float, r)) for r in new] if is_map else list(map(float, new[0]))
        return self.write_values(c.name, values, f"{c.name}: pasted {n} values")

    def _plausible(self, c: Characteristic, old: float, new: float, force: bool | None) -> bool:
        """Whether to write a step from *old* to *new*: a quarter of the allowed range or less, or confirmed."""
        span = c.upper - c.lower
        if not (0 < span < 1e11) or abs(new - old) <= MAX_STEP * span or force:
            return True
        text = (f"{c.name}: {old:.6g} → {new:.6g} is a step of {abs(new - old) / span:.0%} of its allowed range "
                f"({c.lower:g} … {c.upper:g}).")  # fmt: skip
        if force is False:
            self._refuse(text + " Not written (force=True writes it).")
            return False
        return QMessageBox.question(self, "Calibration", text + "\n\nWrite it?") == QMessageBox.StandardButton.Yes

    def _refuse(self, text: str) -> None:
        self.status.setText(text)
        self._log(f"refused: {text}")

    # data sets ------------------------------------------------------------------------------------------------

    def data_set(self) -> Any:
        """Every characteristic of the A2L file, read from the ECU now (a :data:`nervus.datasets.DataSet`)."""
        from nervus.datasets import from_image

        assert self.a2l is not None
        return from_image(_EcuMemory(self), self.a2l)

    def save_data_set(self, path: str) -> int:
        from nervus.datasets import write_data_file

        data = self.data_set()
        comment = f"read from the ECU by Nervus, {time.strftime('%Y-%m-%d %H:%M')}"
        changes = self.history.as_comment(set(data))
        write_data_file(data, path, comment + ("\n" + changes if changes else ""))
        self._log(f"data set saved: {Path(path).name} ({len(data)} characteristics)")
        return len(data)

    def load_data_set(self, path: str, confirm: bool = True) -> Any:
        """Write the characteristics of a DCM or CDF file that differ from the ECU's (each within its A2L limits).
        Returns what :func:`nervus.datasets.apply` did, or None if nothing differs or the user said no."""
        from nervus.datasets import apply, compare, read_data_file

        assert self.a2l is not None
        if not self.allow_writes.isChecked():
            self._refuse("Writes are off: tick Allow writes to load a data set into the ECU.")
            return None
        wanted = read_data_file(path)
        now = self.data_set()
        diffs = [d for d in compare(now, wanted, 1e-9) if d.what in ("values", "text", "axes")]
        if not diffs:
            QMessageBox.information(self, "Load data set", f"{Path(path).name} has the ECU's values already.")
            return None
        lines = "\n".join(str(d) for d in diffs[:25]) + ("\n…" if len(diffs) > 25 else "")
        if confirm and QMessageBox.question(
            self, "Load data set", f"{len(diffs)} characteristics differ from the ECU:\n\n{lines}\n\nWrite them "
            "to the ECU?") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return None
        res = apply(_EcuMemory(self), self.a2l, wanted, [d.name for d in diffs])
        for name in res.written:
            self._log(f"{name}: from {Path(path).name}")
            self._remember(name, now[name].values if name in now else None, wanted[name].values,
                           f"data set {Path(path).name}")  # fmt: skip
        problems = [f"{n}: outside the A2L limits" for n in res.outside] + [f"{n}: {why}" for n, why in res.failed]
        problems += [f"{n}: not in the A2L file" for n in res.unknown]
        problems += [f"{n}: written, but its axis points were kept" for n in res.axes_kept]
        if problems:
            QMessageBox.warning(self, "Load data set", "Not everything was written:\n" + "\n".join(problems[:30]))
        if self.current is not None:
            self.show_characteristic(self.current.name)
        return res

    def _save_data_set(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save data set", "ecu.dcm", DATA_SET_FILTER)
        if path:
            try:
                self.save_data_set(path)
            except Exception as exc:  # the ECU stopped answering
                QMessageBox.warning(self, "Save data set", str(exc))

    def _load_data_set(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load data set", "", DATA_SET_FILTER)
        if path:
            try:
                self.load_data_set(path)
            except Exception as exc:  # a broken file, or the ECU stopped answering
                QMessageBox.warning(self, "Load data set", str(exc))

    def _remember(self, name: str, old: Any, new: Any, source: str, cell: str = "") -> None:
        """A write in the calibration history: who (the Who field), why (the Why field), from where."""
        ecu = Path(self.a2l_path).name if self.a2l_path else "virtual ECU" if self.vecu is not None else ""
        self.history.record(name, old, new, self.who.text().strip() or who_am_i(), self.why.text().strip(), source,
                            cell, ecu)  # fmt: skip

    def show_history(self) -> Any:
        """The history window: every change, the newest first; *Go back to before this* undoes a change and the
        ones after it."""
        dlg = HistoryDialog(self)
        dlg.show()
        self._history_dialog = dlg
        return dlg

    def go_back(self, change: Any) -> list[str]:
        """Write every characteristic changed since *change* (included) back to its values before it. Returns the
        names written; the history gets these writes too (source *back to …*)."""
        done = []
        for name, old in self.history.state_before(change).items():
            if self.a2l is None or name not in self.a2l.characteristics or old is None:
                continue
            values = old if isinstance(old, list) else [old]
            if self.write_values(name, values, f"{name}: back to before {change.when}", force=True,
                                 source=f"back to before {change.when}"):  # fmt: skip
                done.append(name)
        return done

    def _log(self, text: str) -> None:
        line = f"{time.strftime('%H:%M:%S')}  {text}"
        self.log.append(line)
        self.writes.addItem(line)
        self.writes.scrollToBottom()

    def _apply_theme(self, t: Theme) -> None:
        for p in (self.plot, self.editor_plot):
            p.setBackground(t.plot_surface)
            for axis in ("left", "bottom"):
                ax = p.getAxis(axis)
                ax.setPen(pg.mkPen(t.plot_grid))
                ax.setTextPen(pg.mkPen(t.text_secondary))
        self.legend.setLabelTextColor(t.text_secondary)


class _EcuMemory:
    """The ECU's memory as a memory image (for :mod:`nervus.datasets`): read and written over XCP."""

    def __init__(self, window: CalibrationWindow) -> None:
        self.window = window

    def read(self, address: int, n: int) -> bytes:
        assert self.window.master is not None
        return bytes(self.window.master.upload(address, n))

    def write(self, address: int, data: bytes, extend: bool = False) -> None:
        assert self.window.master is not None
        old = self.read(address, len(data))
        changed = [k for k in range(len(data)) if data[k] != old[k]]
        if changed:  # only the bytes that change
            self.window.master.download(address + changed[0], data[changed[0] : changed[-1] + 1])


def _copy(values: list[Any]) -> list[Any]:
    """A copy of a characteristic's values (a list, or the rows of a map)."""
    return [list(v) if isinstance(v, list) else v for v in values]


def _flat(values: list[Any]) -> list[float]:
    return [float(x) for v in values for x in (v if isinstance(v, list) else [v])]


class ImageMaster:
    """A memory image (HEX or S-records) in the place of an ECU: the editors read and write it offline."""

    def __init__(self, path: str | Path, base: int = 0) -> None:
        from nervus.datasets import MemoryImage

        self.path = str(path)
        self.image = MemoryImage.load(path, base)  # a raw binary is put at *base* (the start of the flash)

    def connect(self) -> dict[str, int]:
        return {"max_cto": 0, "max_dto": 0}

    def unlock(self, *_args: Any) -> None:
        pass

    def upload(self, address: int, n: int) -> bytes:
        return self.image.read(address, n)

    def download(self, address: int, data: bytes) -> None:
        self.image.write(address, data)

    def start_daq_lists(self, *_args: Any) -> None:
        raise ValueError("offline: nothing to measure")

    def read_daq(self, *_args: Any) -> dict[str, list[tuple[float, float]]]:
        return {}

    def stop_daq(self) -> None:
        pass

    def set_page(self, *_args: Any) -> None:
        raise ValueError("offline: an image has one page")

    def disconnect(self) -> None:
        pass


def _history_folder() -> Path:
    """Where calibration histories are kept: Documents/Nervus/calibration (in tests, Qt's test folder)."""
    from PySide6.QtCore import QStandardPaths

    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(docs) / "Nervus" / "calibration" if docs else DEFAULT_HISTORY_FOLDER.expanduser()


class HistoryDialog(QWidget):
    """The calibration history of the window's ECU: who changed what, when, from what to what and why."""

    def __init__(self, window: CalibrationWindow) -> None:
        super().__init__(window, Qt.WindowType.Window)
        self.window_ = window
        self.setWindowTitle("Calibration history")
        self.resize(900, 460)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Show only: a characteristic, a name, a word of the reason …")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda _t: self.refresh())
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["When", "Who", "Change", "Why", "From"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.back_btn = QPushButton("Go back to before this…")
        self.back_btn.setToolTip("Write the values from before the selected change: for its characteristic and every "
                                 "one changed after it (the history keeps both)")  # fmt: skip
        self.back_btn.clicked.connect(lambda: self.go_back())
        self.where = QLabel("")
        self.where.setObjectName("muted")
        self.where.setWordWrap(True)
        bottom = QHBoxLayout()
        bottom.addWidget(self.where, 1)
        bottom.addWidget(self.back_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.filter)
        layout.addWidget(self.table, 1)
        layout.addLayout(bottom)
        self.shown: list[Any] = []
        self.refresh()

    def refresh(self) -> None:
        history = self.window_.history
        words = self.filter.text().lower().split()
        self.shown = [c for c in reversed(history.changes)
                      if all(w in f"{c.name} {c.who} {c.why} {c.source}".lower() for w in words)]  # fmt: skip
        self.table.setRowCount(len(self.shown))
        for r, c in enumerate(self.shown):
            for col, text in enumerate((c.when, c.who, c.summary(), c.why, c.source)):
                self.table.setItem(r, col, QTableWidgetItem(text))
        self.back_btn.setEnabled(bool(self.shown) and self.window_.master is not None)
        path = history.path
        self.where.setText(f"{len(history)} changes, kept in {path}" if path is not None else
                           f"{len(history)} changes (load an A2L file to keep them in a file)")  # fmt: skip

    def go_back(self, row: int | None = None, confirm: bool = True) -> list[str]:
        r = self.table.currentRow() if row is None else row
        if not 0 <= r < len(self.shown):
            return []
        change = self.shown[r]
        names = list(self.window_.history.state_before(change))
        if confirm and QMessageBox.question(
            self, "Go back", f"Write back the values from before {change.when} ({change.summary()})?\n\n"
            f"Characteristics: {', '.join(names)}") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return []
        done = self.window_.go_back(change)
        self.refresh()
        return done
