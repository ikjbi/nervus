"""The Data Inspector's map: a logged trip's GPS route on a map, coloured by a signal (speed, fuel consumption, gear,
...), the chosen signals drawn against the distance under it, a dot at the cursor's time and a summary of the trip.
The position signals are found by themselves (only signals that can be latitudes and longitudes are offered).
Hovering the route shows when the car was there and the chosen values; clicking it shows every value there.

The background is OpenStreetMap (tiles downloaded as they are needed and kept in a cache; switch it off to draw the
route on a plain grid, for example without a network). The route uses the Web Mercator projection, as web maps do.
"""

from __future__ import annotations

import math
import threading
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, QPoint, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGraphicsPixmapItem,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nervus import __version__
from nervus.gui.theme import current_theme
from nervus.units import convert

R = 6378137.0
"""The Earth's radius of the Web Mercator projection, in metres."""
WORLD = 2 * math.pi * R
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
ATTRIBUTION = "© OpenStreetMap contributors"
STYLES = {
    "Streets": (TILE_URL, ATTRIBUTION),
    "Terrain": ("https://tile.opentopomap.org/{z}/{x}/{y}.png",
                "© OpenStreetMap contributors, SRTM; style © OpenTopoMap (CC-BY-SA)"),
}  # fmt: skip
"""The map backgrounds: name -> (tile URL, attribution). Terrain shows the height lines and the hills."""
MAX_TILES = 48
"""At most this many tiles for one view (OpenStreetMap asks tools not to load more than needed)."""


def mercator(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Web Mercator x, y in metres for latitudes and longitudes in degrees."""
    lat = np.clip(np.asarray(lat, dtype=float), -85.05, 85.05)
    x = R * np.radians(np.asarray(lon, dtype=float))
    y = R * np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))
    return x, y


def tiles_for_view(x0: float, x1: float, y0: float, y1: float, width_px: float) -> tuple[int, list[tuple[int, int]]]:
    """The zoom level and the (x, y) tiles that cover a view (Web Mercator metres), about one tile pixel per screen
    pixel; never more than :data:`MAX_TILES`."""
    span = max(x1 - x0, 1.0)
    z = int(max(1, min(19, math.floor(math.log2(WORLD * max(width_px, 64) / (256 * span))))))
    while True:
        n = 2**z
        size = WORLD / n

        def col(x: float, n: int = n, size: float = size) -> int:
            return int(min(n - 1, max(0, math.floor((x + WORLD / 2) / size))))

        def row(y: float, n: int = n, size: float = size) -> int:
            return int(min(n - 1, max(0, math.floor((WORLD / 2 - y) / size))))

        tiles = [(tx, ty) for tx in range(col(x0), col(x1) + 1) for ty in range(row(y1), row(y0) + 1)]
        if len(tiles) <= MAX_TILES or z <= 1:
            return z, tiles
        z -= 1


def tile_box(z: int, tx: int, ty: int) -> tuple[float, float, float]:
    """The left x, the top y and the size of a tile, in Web Mercator metres."""
    size = WORLD / 2**z
    return -WORLD / 2 + tx * size, WORLD / 2 - ty * size, size


def haversine_km(lat: np.ndarray, lon: np.ndarray) -> float:
    """The length of a route in km (points where the position is missing are skipped)."""
    lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
    ok = np.isfinite(lat) & np.isfinite(lon)
    la, lo = np.radians(lat[ok]), np.radians(lon[ok])
    if la.size < 2:
        return 0.0
    a = np.sin(np.diff(la) / 2) ** 2 + np.cos(la[:-1]) * np.cos(la[1:]) * np.sin(np.diff(lo) / 2) ** 2
    return float(np.sum(2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))))


def _cache_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation) or str(Path.home() / ".cache")
    return Path(base) / "nervus" / "tiles"


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def fetch_tile(z: int, x: int, y: int, timeout: float = 10.0, style: str = "Streets") -> bytes | None:
    """A map tile (PNG), from the cache or the tile server of *style* (see :data:`STYLES`); None if it cannot be
    had (offline, say). Only real PNG images are kept: a Wi-Fi login page answered instead is not cached."""
    url = STYLES.get(style, STYLES["Streets"])[0]
    folder = _cache_dir() if style == "Streets" else _cache_dir() / style.lower()
    path = folder / str(z) / str(x) / f"{y}.png"
    if path.exists():
        data = path.read_bytes()
        if data.startswith(PNG_SIGNATURE):
            return data
        path.unlink(missing_ok=True)  # not a tile (cached by an older version): fetch it again
    request = urllib.request.Request(url.format(z=z, x=x, y=y),
                                     headers={"User-Agent": f"Nervus/{__version__} (+https://github.com/ikjbi/nervus)"})  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            data = bytes(answer.read())
    except OSError:
        return None
    if not data.startswith(PNG_SIGNATURE):
        return None
    try:  # whole or not at all: another thread or process may read it meanwhile
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.name}.{threading.get_ident()}.part")
        part.write_bytes(data)
        part.replace(path)
    except OSError:
        pass
    return data


class _Tiles(QObject):
    """Loads tiles one after the other in one background thread; ``ready`` brings each to the window's thread.
    A tile already waiting or being fetched is not asked for again, and when the view moves to another zoom level
    or background, the tiles still waiting for the old one are dropped (the tile servers ask for no more requests
    than needed)."""

    ready = Signal(str, int, int, int, bytes)  # the background's name, the zoom level, the tile, the PNG
    failed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._queue: list[tuple[str, int, int, int]] = []
        self._busy: tuple[str, int, int, int] | None = None
        self._fetch: Any = None
        self._thread: threading.Thread | None = None

    def queued(self) -> list[tuple[str, int, int, int]]:
        """The tiles waiting and the one being fetched: (background, zoom, x, y)."""
        with self._lock:
            return [*([self._busy] if self._busy else []), *self._queue]

    def load(self, style: str, z: int, tiles: list[tuple[int, int]], fetch: Any) -> None:
        with self._lock:
            self._fetch = fetch
            self._queue = [k for k in self._queue if k[0] == style and k[1] == z]  # the view moved on
            known = {*self._queue, *([self._busy] if self._busy else [])}
            self._queue += [k for k in ((style, z, tx, ty) for tx, ty in tiles) if k not in known]
            if self._queue and (self._thread is None or not self._thread.is_alive()):
                self._thread = threading.Thread(target=self._run, name="map-tiles", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        got = missed = 0
        while True:
            with self._lock:
                if not self._queue:
                    self._busy = None
                    self._thread = None
                    break
                key = self._busy = self._queue.pop(0)
                fetch = self._fetch
            style, z, tx, ty = key
            data = fetch(z, tx, ty)
            if data is None:  # one tile missing (a busy server): the others still come
                missed += 1
                if missed >= 3 and not got:  # not one so far: offline, no use trying the rest
                    with self._lock:
                        self._queue.clear()
                continue
            got += 1
            self.ready.emit(style, z, tx, ty, data)
        if missed:
            self.failed.emit()


GEAR = "Gear (estimated)"
"""Offered when a run has engine speed and vehicle speed (as the ``gear()`` of computed signals)."""
MAX_PROFILES = 6
"""At most this many signals are drawn along the route under the map."""
PROFILE_ROW = 72
"""The height of each signal's plot under the map, in pixels."""
HOVER_PX = 14
"""The route answers the mouse within this many pixels."""


def plausible_position(values: np.ndarray | None, limit: float) -> bool:
    """Whether a signal can be a latitude (*limit* 90) or a longitude (180): within the range, not all 0, and
    spanning less than 10° (a trip, not a speed or a temperature)."""
    if values is None:
        return False
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v) & (np.abs(v) > 1e-6)]
    if v.size < 2 or np.any(np.abs(v) > limit):
        return False
    span = float(np.max(v) - np.min(v))
    return 0 < span < 10


def position_candidates(names: list[str], values: Any, unit: Any, limit: float, words: tuple[str, ...]) -> list[str]:
    """The signals that can be a latitude (*limit* 90) or a longitude (180): those named so (``Latitude``,
    ``GPS lat``), else every signal in degrees or without a unit whose values could be positions."""
    plausible = [
        n for n in names if unit(n).lower() in ("", "°", "deg", "degrees") and plausible_position(values(n), limit)
    ]
    named = [n for n in plausible if any(w in n.lower() for w in words)]
    return named or plausible


def whole_steps(values: np.ndarray) -> int:
    """How many colours a signal of whole numbers needs (a gear: 1 to 6 is 6), or 0 for any other signal (or one
    spanning more than 12 values), which gets a gradient."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if not v.size or not np.all(v == np.round(v)):
        return 0
    n = int(np.max(v) - np.min(v)) + 1
    return n if 2 <= n <= 12 else 0


def filled(values: np.ndarray) -> np.ndarray:
    """The last value before each sample where it is missing (the first one before the first); the value of a
    signal at any moment of a log where the signals are sampled at different times."""
    v = np.asarray(values, dtype=float)
    ok = np.isfinite(v)
    if ok.all() or not ok.any():
        return v
    k = np.where(ok, np.arange(len(v)), 0)
    np.maximum.accumulate(k, out=k)
    out = v[k]
    first = int(np.argmax(ok))
    out[:first] = v[first]
    return out


def _number(v: float) -> str:
    if not math.isfinite(v):
        return "–"
    if v == round(v) and abs(v) < 1e6:
        return f"{v:.0f}"
    a = abs(v)
    return f"{v:.0f}" if a >= 100 else f"{v:.1f}" if a >= 10 else f"{v:.2f}" if a >= 0.1 else f"{v:.3g}"


class PointPopup(QFrame):
    """The values of every signal where the run was at one point of the route; colour the route by one of them or
    show it along the route."""

    def __init__(self, window: MapWindow, k: int) -> None:
        super().__init__(window, Qt.WindowType.Popup)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.window_ = window
        self.k = k
        self.title = QLabel(window.point_title(k))
        self.title.setTextFormat(Qt.TextFormat.RichText)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter the signals")
        self.filter.setClearButtonEnabled(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Signal", "Value", "Unit"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        rows = [(n, window.value_at(n, k), window.unit(n)) for n in window.signal_names()]
        self.table.setRowCount(len(rows))
        for i, (name, value, unit) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            item = QTableWidgetItem(_number(value))
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(i, 1, item)
            self.table.setItem(i, 2, QTableWidgetItem(unit))
        self.colour_btn = QPushButton("Colour the route by it")
        self.along_btn = QPushButton("Show along the route")
        self.colour_btn.clicked.connect(self._colour)
        self.along_btn.clicked.connect(self._along)
        self.table.itemSelectionChanged.connect(self._selected)
        self.table.itemDoubleClicked.connect(lambda _i: self._colour())
        self.filter.textChanged.connect(self._filter)
        self.laps_btn = QPushButton("Laps from here")
        self.laps_btn.setToolTip("This point as the start and finish line: every lap becomes a run of its own, with "
                                 "its lap time")  # fmt: skip
        self.laps_btn.clicked.connect(self._laps)
        buttons = QHBoxLayout()
        buttons.addWidget(self.colour_btn)
        buttons.addWidget(self.along_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.filter)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        layout.addWidget(self.laps_btn)
        self.resize(440, 440)
        self._selected()

    def signal(self) -> str:
        rows = self.table.selectionModel().selectedRows()
        item = self.table.item(rows[0].row(), 0) if rows else None
        return item.text() if item is not None else ""

    def select(self, name: str) -> None:
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item is not None and item.text() == name:
                self.table.selectRow(i)
                return

    def _selected(self) -> None:
        name = self.signal()
        self.colour_btn.setEnabled(bool(name))
        self.along_btn.setEnabled(bool(name))
        self.along_btn.setText("Hide along the route" if name in self.window_.along() else "Show along the route")

    def _filter(self, text: str) -> None:
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            self.table.setRowHidden(i, bool(text) and (item is None or text.lower() not in item.text().lower()))

    def _colour(self) -> None:
        if self.signal():
            self.window_.color_by.setCurrentText(self.signal())
            self.close()

    def _along(self) -> None:
        name = self.signal()
        if name:
            self.window_.set_along(name, name not in self.window_.along())
            self._selected()

    def _laps(self) -> None:
        self.close()
        self.window_.laps_from(self.k)


class MapWindow(QWidget):
    """The GPS route of a run on a map, coloured by a signal, with chosen signals along the route under it; it
    follows the Data Inspector's runs, names and cursor. Hover the route to see when the car was there and the
    chosen values; click it for every value at that point."""

    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector)  # docked beside the Data Inspector's plots, or in a window of its own
        self.inspector = inspector
        self.setWindowTitle("Map")
        self.resize(1100, 780)
        self.fetch = fetch_tile
        self._tile_timer = QTimer(self)
        self._tile_timer.setSingleShot(True)
        self._tile_timer.setInterval(250)
        self._tiles: dict[tuple[int, int, int], QGraphicsPixmapItem] = {}
        self._zoom = -1
        self._cache: dict[str, np.ndarray | None] = {}
        self._along: list[str] | None = None
        """The signals shown along the route (None: not chosen yet, suggested on the first run)."""
        self.route_t = np.zeros(0)
        self.route_x = np.zeros(0)
        self.route_y = np.zeros(0)
        self.route_k = np.zeros(0, dtype=int)
        self.route_lat = self.route_lon = np.zeros(0)
        """The sample of the run at each point of the route (points without a position are left out)."""
        self.route_km = np.zeros(0)
        """The distance driven to each point, in km."""
        self.hovered: int | None = None
        self.popup: PointPopup | None = None
        self._select_from: int | None = None
        """The first point of a stretch being selected with Shift-click (None: none started)."""
        self.selection_line = pg.PlotDataItem([], [], pen=pg.mkPen(current_theme().accent, width=5))
        self.selection_line.setZValue(45)
        self.selection_halo = pg.PlotDataItem([], [], pen=pg.mkPen("#ffffff", width=11))
        """A white edge under the selected stretch, so it stands out from a route coloured by a signal."""
        self.selection_halo.setZValue(44)
        self.run = QComboBox()
        self.lat = QComboBox()
        self.lon = QComboBox()
        self.color_by = QComboBox()
        self.background = QCheckBox("Map background")
        self.background.setChecked(True)
        self.map_style = QComboBox()
        self.map_style.addItems(list(STYLES))
        self.map_style.setToolTip("Streets, or terrain with height lines (OpenTopoMap)")
        self.mark = QLineEdit()
        self.mark.setPlaceholderText("Mark where: e.g. ddt({Vehicle speed}) < -8")
        self.build_mark = QToolButton()
        self.build_mark.setText("Choose…")
        self.build_mark.setToolTip("Pick the signals and the limits from the run (no expression to write)")
        self._mark_choice: tuple[str, list[Any], bool] | None = None
        """(the expression, its conditions, any of them) last made with Choose…: opened again as it was."""
        self.mark.setClearButtonEnabled(True)
        self.mark.setToolTip("A condition, written as a computed signal: the places where it becomes true get a red "
                             "mark (hard braking, a knock, the engine past 5000 rpm)")  # fmt: skip
        self.others = QCheckBox("Other runs")
        self.others.setToolTip("Draw the routes of the other ticked runs in grey under this one")
        self.marks: list[tuple[float, float, float]] = []
        """(time, latitude, longitude) of each place *Mark where* found."""
        self.background.setToolTip("Downloads map tiles from openstreetmap.org as needed (they are cached); off: "
                                   "the route on a plain grid")  # fmt: skip
        self.position = QLabel()
        self.position.setObjectName("muted")
        self.position.setWordWrap(True)
        self.change_position = QToolButton()
        self.change_position.setText("Change…")
        self.change_position.setCheckable(True)
        self.change_position.setToolTip("Choose the latitude and longitude signals (only signals that can be "
                                        "positions are offered)")  # fmt: skip
        self.along_filter = QLineEdit()
        self.along_filter.setPlaceholderText("Filter")
        self.along_filter.setClearButtonEnabled(True)
        self.along_list = QListWidget()
        self.along_list.setToolTip("Ticked signals: shown when you hover the route, and drawn against the distance "
                                   "under the map")  # fmt: skip
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.status = QLabel(" ")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)

        self.view = pg.GraphicsLayoutWidget()
        self.view.setBackground("#e8e4dc")  # the colour of an empty map, where no tile is (yet)
        self.plot = self.view.addPlot()
        self.plot.setAspectLocked(True)
        self.plot.hideAxis("left")
        self.plot.hideAxis("bottom")
        self.plot.vb.sigRangeChanged.connect(lambda *_a: self._tile_timer.start())
        self.attribution = pg.TextItem(ATTRIBUTION, anchor=(1, 1), color="#444444",
                                       fill=pg.mkBrush(255, 255, 255, 190))  # fmt: skip
        self.attribution.setZValue(100)
        self.colorbar: Any = None
        self.marker: Any = None
        self.hover_marker = pg.ScatterPlotItem(size=11, pen=pg.mkPen("#222222", width=2), brush=pg.mkBrush(0, 0, 0, 0))
        self.hover_marker.setZValue(60)
        self.hover_text = pg.TextItem("", anchor=(0, 1), color="#222222", fill=pg.mkBrush(255, 255, 255, 235),
                                      border=pg.mkPen("#999999"))  # fmt: skip
        self.hover_text.setZValue(110)
        self.profile = pg.GraphicsLayoutWidget()
        self.profile.setMinimumHeight(90)
        self.profile_plots: list[pg.PlotItem] = []
        self._profile_lines: list[tuple[pg.InfiniteLine, pg.InfiniteLine]] = []

        # above the map: the run and the colour; beside it (Details): the rest, open when there is room
        self.details = QToolButton()
        self.details.setText("Details")
        self.details.setCheckable(True)
        self.details.setToolTip("The position signals, the signals along the route and the trip summary")
        self._details_chosen = False
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(QLabel("Run"))
        top.addWidget(self.run, 1)
        top.addWidget(QLabel("Colour by"))
        top.addWidget(self.color_by, 2)
        top.addWidget(self.details)
        form = QFormLayout()
        pos_row = QHBoxLayout()
        pos_row.addWidget(self.position, 1)
        pos_row.addWidget(self.change_position)
        form.addRow("Position", pos_row)
        self.position_box = QWidget()
        pform = QFormLayout(self.position_box)
        pform.setContentsMargins(0, 0, 0, 0)
        pform.addRow("Latitude", self.lat)
        pform.addRow("Longitude", self.lon)
        self.position_box.setVisible(False)
        self.change_position.toggled.connect(self.position_box.setVisible)
        side = self.side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(4, 0, 0, 0)
        sv.addLayout(form)
        sv.addWidget(self.position_box)
        bg = QHBoxLayout()
        bg.addWidget(self.background)
        bg.addWidget(self.map_style, 1)
        sv.addLayout(bg)
        sv.addWidget(self.others)
        mark_row = QHBoxLayout()
        mark_row.addWidget(self.mark, 1)
        mark_row.addWidget(self.build_mark)
        sv.addLayout(mark_row)
        sv.addWidget(QLabel("<b>Along the route</b>"))
        sv.addWidget(self.along_filter)
        sv.addWidget(self.along_list, 2)
        sv.addWidget(QLabel("<b>Trip</b>"))
        sv.addWidget(self.summary, 1)
        hint = QLabel("<small>Hover the route to see when you were there; click it for every value at that point "
                      "(and to put the Data Inspector's cursor there). Shift-click two points to select the stretch "
                      "between them in the plots; a selection in the plots is drawn on the route.</small>")  # fmt: skip
        hint.setWordWrap(True)
        gpx = QPushButton("Export the route…")
        gpx.setToolTip("The route as a GPX file (a sports app, a map service) or KML (Google Earth), with the marks")
        gpx.clicked.connect(self._export_gpx)
        sv.addWidget(gpx)
        sv.addWidget(hint)
        left = self._left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self.view)
        left.addWidget(self.profile)
        left.setStretchFactor(0, 3)
        left.setStretchFactor(1, 1)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([800, 300])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        self.details.toggled.connect(self._details_toggled)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        layout.addLayout(row)

        self.loader = _Tiles()
        self.loader.ready.connect(self._place_tile)
        self.loader.failed.connect(self._tiles_failed)  # a method: not called once the map is gone
        self._tile_timer.timeout.connect(self.load_tiles)
        self.run.currentIndexChanged.connect(lambda _k: self.reload())
        for box in (self.lat, self.lon, self.color_by):
            box.currentIndexChanged.connect(lambda _k: self.draw())
        self.background.toggled.connect(self._background_changed)
        self.map_style.currentIndexChanged.connect(lambda _k: self._background_changed(self.background.isChecked()))
        self.others.toggled.connect(lambda _on: self.draw())
        self.mark.editingFinished.connect(lambda: self.draw())
        self.build_mark.clicked.connect(lambda: self.choose_marks())
        self.along_list.itemChanged.connect(self._along_changed)
        self.along_filter.textChanged.connect(self._filter_along)
        self.view.scene().sigMouseMoved.connect(self._map_moved)
        self.view.scene().sigMouseClicked.connect(self._map_clicked)
        self.profile.scene().sigMouseMoved.connect(self._profile_moved)

    def _details_toggled(self, on: bool) -> None:
        self.side.setVisible(on)
        if self.details.underMouse() or self.details.hasFocus():
            self._details_chosen = True  # the user's choice: kept, whatever the width

    def resizeEvent(self, event: Any) -> None:
        """Details beside the map when there is room (a window of its own), not when docked in a narrow panel."""
        super().resizeEvent(event)
        if not self._details_chosen:
            self.details.blockSignals(True)
            self.details.setChecked(self.width() >= 900)
            self.details.blockSignals(False)
            self.side.setVisible(self.details.isChecked())

    # ------------------------------------------------------------------ data

    def _run(self) -> Any:
        return next((r for r in self.inspector.sim.runs if r.label == self.run.currentText()), None)

    def signal_names(self) -> list[str]:
        """The run's signals (with the estimated gear when it can be had), without its position."""
        run = self._run()
        if run is None:
            return []
        names = sorted(self.inspector.shown_names(run))
        if GEAR not in names and self._rpm_name() and self._speed_name():
            names.append(GEAR)
        position = {self.lat.currentText(), self.lon.currentText()}
        return [n for n in names if n not in position]

    def _drive_signals(self) -> tuple[str | None, str | None]:
        from nervus.inspector_project import drive_signals

        insp, run = self.inspector, self._run()
        if run is None:
            return None, None
        return drive_signals(insp.shown_names(run), lambda n: insp.unit(run, n, raw=True))

    def _speed_name(self) -> str | None:
        return self._drive_signals()[1]

    def _rpm_name(self) -> str | None:
        return self._drive_signals()[0]

    def _own_gear(self, run: Any) -> str | None:
        """The computed signal that is a gear estimate (``gear(...)``), if the user made one for this run."""
        shown = set(self.inspector.shown_names(run))
        return next((d.name for d in self.inspector.project.derived
                     if d.expression.strip().startswith("gear(") and d.name in shown), None)  # fmt: skip

    def values(self, name: str) -> np.ndarray | None:
        """A signal of the run, sample by sample, with gaps filled with the last value (None: not in the run)."""
        if name not in self._cache:
            run = self._run()
            if run is None:
                return None
            if name == GEAR and name not in self.inspector.shown_names(run):
                from nervus.inspector_project import estimate_gears, hold_gear

                own = self._own_gear(run)
                rpm, speed = self._rpm_name(), self._speed_name()
                v = None
                if own is not None:  # the user's gear(..., 6) knows how many gears the car has
                    v = self.inspector.values(run, own)
                elif rpm and speed:
                    a, b = self.inspector._between_samples(run, rpm), self.inspector._between_samples(run, speed)
                    if a is not None and b is not None:
                        v = hold_gear(np.asarray(run.result.t, dtype=float), estimate_gears(a, b), b)
            else:
                v = self.inspector.values(run, name)
            self._cache[name] = filled(v) if v is not None else None
        return self._cache[name]

    def unit(self, name: str) -> str:
        run = self._run()
        return "" if run is None or name == GEAR else self.inspector.unit(run, name)

    def value_at(self, name: str, k: int) -> float:
        """The value of a signal at point *k* of the route."""
        v = self.values(name)
        if v is None or not 0 <= k < len(self.route_k):
            return math.nan
        return float(v[self.route_k[k]])

    def along(self) -> list[str]:
        """The signals shown along the route."""
        return [] if self._along is None else list(self._along)

    def set_along(self, name: str, on: bool) -> None:
        for i in range(self.along_list.count()):
            item = self.along_list.item(i)
            if item.text() == name:
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                return

    def _suggested_along(self) -> list[str]:
        insp, run = self.inspector, self._run()
        names = self.signal_names()
        out = [n for n in (self._speed_name(), self._rpm_name()) if n]
        if GEAR in names:
            out.append(GEAR)
        fuel = next((n for n in names if insp.unit(run, n, raw=True).lower() in ("l/100km", "l/100 km")
                     and "genomsnitt" not in n.lower() and "average" not in n.lower()),
                    next((n for n in names if insp.unit(run, n, raw=True).lower() in ("l/h", "l/hr")), None))  # fmt: skip
        if fuel:
            out.append(fuel)
        return out

    def reload(self) -> None:
        """Take the runs and signals of the Data Inspector again (keeping the choices where possible)."""
        insp = self.inspector
        runs = insp.checked_runs() or list(insp.sim.runs)
        keep = {b: b.currentText() for b in (self.run, self.lat, self.lon, self.color_by)}
        self._cache.clear()
        for b in (self.run, self.lat, self.lon, self.color_by):
            b.blockSignals(True)
            b.clear()
        for r in runs:
            self.run.addItem(r.label)
        self.run.setCurrentText(keep[self.run] if self.run.findText(keep[self.run]) >= 0
                                else (runs[0].label if runs else ""))  # fmt: skip
        run = self._run()
        names = sorted(insp.shown_names(run)) if run is not None else []
        self.lat.addItems(position_candidates(names, lambda n: insp.values(run, n), lambda n: insp.unit(run, n, raw=True),
                                              90, ("lat", "bredd")))  # fmt: skip
        self.lon.addItems(position_candidates(names, lambda n: insp.values(run, n), lambda n: insp.unit(run, n, raw=True),
                                              180, ("lon", "lng", "läng")))  # fmt: skip
        for b in (self.lat, self.lon):
            if b.findText(keep[b]) >= 0:
                b.setCurrentText(keep[b])
        if self.lat.currentText() == self.lon.currentText() and self.lon.count() > 1:
            self.lon.setCurrentIndex(1)
        others = self.signal_names()
        self.color_by.addItem("(one colour)")
        self.color_by.addItems(others)
        speed = self._speed_name() or ""
        self.color_by.setCurrentText(keep[self.color_by] if keep[self.color_by]
                                     and self.color_by.findText(keep[self.color_by]) >= 0 else speed)  # fmt: skip
        for b in (self.run, self.lat, self.lon, self.color_by):
            b.blockSignals(False)
        if self._along is None and run is not None:
            self._along = self._suggested_along()
        chosen = set(self.along())
        self.along_list.blockSignals(True)
        self.along_list.clear()
        for n in others:
            item = QListWidgetItem(n)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if n in chosen else Qt.CheckState.Unchecked)
            self.along_list.addItem(item)
        self.along_list.blockSignals(False)
        self._filter_along(self.along_filter.text())
        self.draw(fit=True)

    def _along_changed(self, item: QListWidgetItem) -> None:
        along = self.along()
        name = item.text()
        if item.checkState() == Qt.CheckState.Checked and name not in along:
            along.append(name)
        elif item.checkState() != Qt.CheckState.Checked and name in along:
            along.remove(name)
        self._along = along
        self.draw_profile()
        if self.hovered is not None:
            self.hover_at(self.hovered)

    def _filter_along(self, text: str) -> None:
        for i in range(self.along_list.count()):
            item = self.along_list.item(i)
            item.setHidden(bool(text) and text.lower() not in item.text().lower())

    # ------------------------------------------------------------------ drawing

    def draw(self, fit: bool = False) -> None:
        """The route, coloured by the chosen signal, the signals along it and the trip's summary."""
        run = self._run()
        self._close_popup()
        for item in list(self.plot.items):
            if not isinstance(item, QGraphicsPixmapItem):
                self.plot.removeItem(item)
        if self.colorbar is not None:
            self.plot.layout.removeItem(self.colorbar)
            self.colorbar.setParentItem(None)
            if self.colorbar.scene() is not None:
                self.colorbar.scene().removeItem(self.colorbar)
            self.colorbar = None
        self.marker = None
        self.hovered = None
        lat = self.inspector.values(run, self.lat.currentText()) if run is not None and self.lat.count() else None
        lon = self.inspector.values(run, self.lon.currentText()) if run is not None and self.lon.count() else None
        if lat is None or lon is None:
            self.position.setText("none found")
            self.summary.setText("This run has no GPS position (no signals with latitudes and longitudes).")
            self.route_t = self.route_x = self.route_y = self.route_km = np.zeros(0)
            self.route_k = np.zeros(0, dtype=int)
            self.draw_profile()
            return
        self.position.setText(f"{self.lat.currentText()}, {self.lon.currentText()}")
        ok = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) > 1e-6) & (np.abs(lon) > 1e-6)  # 0, 0: no fix
        self.route_k = np.flatnonzero(ok)
        t = self.inspector.run_t(run)[ok]  # shifted like the run in the plots
        x, y = mercator(lat[ok], lon[ok])
        self.route_t, self.route_x, self.route_y = t, x, y
        self.route_lat, self.route_lon = np.asarray(lat, float)[ok], np.asarray(lon, float)[ok]
        steps = np.zeros(len(t))
        if len(t) > 1:
            la, lo = np.radians(lat[ok]), np.radians(lon[ok])
            a = np.sin(np.diff(la) / 2) ** 2 + np.cos(la[:-1]) * np.cos(la[1:]) * np.sin(np.diff(lo) / 2) ** 2
            steps[1:] = 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
        self.route_km = np.cumsum(steps)
        t_ = current_theme()
        self.plot.addItem(pg.PlotDataItem(x, y, pen=pg.mkPen(QColor(t_.text_secondary), width=1)))
        name = self.color_by.currentText() if self.color_by.currentIndex() > 0 else ""
        values = self.values(name) if name else None
        c = values[self.route_k] if values is not None else None
        if c is not None and np.isfinite(c).any():
            good = np.isfinite(c)
            lo, hi = float(np.min(c[good])), float(np.max(c[good]))
            cmap = pg.colormap.get("viridis")
            bands = whole_steps(c[good])
            if bands:  # a gear, a mode: one colour per value, not a gradient with 1.5 and 2.5 on it
                lo, hi = lo - 0.5, hi + 0.5
                colours = cmap.map(np.linspace(0, 1, bands), mode="byte")
                cmap = pg.ColorMap(np.repeat(np.linspace(0, 1, bands + 1), 2)[1:-1], np.repeat(colours, 2, axis=0))
            norm = np.where(good, (c - lo) / (hi - lo) if hi > lo else 0.0, 0.0)
            brushes = [pg.mkBrush(q) for q in cmap.map(norm, mode="qcolor")]
            route = pg.ScatterPlotItem(x, y, size=6, pen=None, brush=brushes)
            unit = self.unit(name)
            self.colorbar = pg.ColorBarItem(values=(lo, hi), colorMap=cmap, interactive=False, width=14,
                                            label=name + (f" [{unit}]" if unit else ""))  # fmt: skip
            self.colorbar.axis.setWidth(48)  # room for labels like 2300 or 4.5
            if bands:
                self.colorbar.axis.setTicks([[(v, f"{v:g}") for v in np.arange(lo + 0.5, hi)]])
            self.plot.layout.addItem(self.colorbar, 2, 5)
        else:
            route = pg.ScatterPlotItem(x, y, size=5, pen=None, brush=pg.mkBrush(t_.series[0]))
        self.plot.addItem(route)
        if self.others.isChecked():
            self._draw_other_runs(run)
        self._draw_marks(run, lat, lon)
        self.selection_line.setPen(pg.mkPen(t_.accent, width=5))
        self.plot.addItem(self.selection_halo, ignoreBounds=True)
        self.plot.addItem(self.selection_line, ignoreBounds=True)
        self.show_selection()
        self.marker = pg.ScatterPlotItem(size=14, pen=pg.mkPen("#ffffff", width=2), brush=pg.mkBrush(t_.accent))
        self.marker.setZValue(50)
        self.plot.addItem(self.marker)
        self.hover_marker.setData([], [])
        self.hover_text.setVisible(False)
        self.plot.addItem(self.hover_marker, ignoreBounds=True)
        self.plot.addItem(self.hover_text, ignoreBounds=True)
        self.plot.addItem(self.attribution, ignoreBounds=True)
        self.attribution.setVisible(self.background.isChecked())
        self.summary.setText(self.trip_summary(run, lat, lon))
        self.draw_profile()
        self.update_cursor()
        if fit and len(x):
            self.plot.vb.autoRange(padding=0.05)
        self._tile_timer.start()

    def draw_profile(self) -> None:
        """The ticked signals against the distance driven, one plot each, under the map."""
        self.profile.clear()
        self.profile_plots = []
        self._profile_lines = []
        names = [n for n in self.along() if self.values(n) is not None][:MAX_PROFILES]
        self.profile.setVisible(bool(names) and len(self.route_km) > 1)
        if not self.profile.isVisible():
            return
        t_ = current_theme()
        self.profile.setBackground(t_.plot_surface)
        first: pg.PlotItem | None = None
        for i, name in enumerate(names):
            p = self.profile.addPlot(row=i, col=0)
            v = self.values(name)
            assert v is not None
            unit = self.unit(name)
            p.plot(self.route_km, v[self.route_k], pen=pg.mkPen(t_.series[i % len(t_.series)], width=2),
                   connect="finite")  # fmt: skip
            p.setLabel("left", unit or " ")
            for side in ("left", "bottom"):  # "km", not "mkm" or "(x0.001)"
                p.getAxis(side).enableAutoSIPrefix(False)
            p.getAxis("left").setWidth(52)
            title = pg.TextItem(name, anchor=(0, 0), color=t_.text_secondary)
            title.setParentItem(p.vb)  # fixed in the plot's corner, whatever the range
            title.setPos(4, 0)
            p.showGrid(x=True, y=True, alpha=0.2)
            p.setMouseEnabled(x=True, y=False)
            p.hideButtons()
            if first is None:
                first = p
            else:
                p.setXLink(first)
            if i < len(names) - 1:
                p.getAxis("bottom").setStyle(showValues=False)
            else:
                p.setLabel("bottom", "Distance (km)")
            hover = pg.InfiniteLine(angle=90, pen=pg.mkPen(t_.text_secondary, width=1, style=Qt.PenStyle.DashLine))
            cursor = pg.InfiniteLine(angle=90, pen=pg.mkPen(t_.accent, width=2))
            for line in (hover, cursor):
                line.setVisible(False)
                p.addItem(line, ignoreBounds=True)
            self._profile_lines.append((hover, cursor))
            self.profile_plots.append(p)
        if first is not None:
            first.setXRange(0, float(self.route_km[-1]), padding=0.01)
        total = sum(self._left.sizes()) or self.height()
        wanted = min(PROFILE_ROW * len(names) + 40, total // 2)
        self._left.setSizes([total - wanted, wanted])

    def update_cursor(self) -> None:
        """The dot where the run is at the Data Inspector's cursor (and the line in the plots under the map)."""
        tc = self.inspector.cursor_t
        k = None
        if tc is not None and len(self.route_t):
            k = int(np.clip(np.searchsorted(self.route_t, tc), 0, len(self.route_t) - 1))
        if self.marker is not None:
            if k is None:
                self.marker.setData([], [])
            else:
                self.marker.setData([self.route_x[k]], [self.route_y[k]])
        for _hover, cursor in self._profile_lines:
            cursor.setVisible(k is not None)
            if k is not None:
                cursor.setValue(float(self.route_km[k]))

    # ------------------------------------------------------------------ hover and click

    def point_title(self, k: int) -> str:
        """When the car was at point *k*: the time of day (if the log has it), the time into the run and the
        distance driven."""
        run = self._run()
        t = float(self.route_t[k]) - (self.inspector.project.offsets.get(run.label, 0.0) if run is not None else 0.0)
        start = getattr(run.result, "start_of_day", None) if run is not None else None
        when = f"<b>{_time_of_day(start + t)}</b> · " if start is not None else ""
        return f"{when}{_clock(t - float(self.route_t[0]))} into the run · {self.route_km[k]:.2f} km"

    def hover_text_of(self, k: int) -> str:
        lines = [self.point_title(k)]
        for name in self.along() or ([self.color_by.currentText()] if self.color_by.currentIndex() > 0 else []):
            unit = self.unit(name)
            lines.append(f"{name}: <b>{_number(self.value_at(name, k))}</b>{' ' + unit if unit else ''}")
        return "<br>".join(lines)

    def hover_at(self, k: int | None) -> None:
        """Show where the car was at point *k* of the route and the chosen values there (None: hide it)."""
        self.hovered = k
        if k is None or not 0 <= k < len(self.route_x):
            self.hovered = None
            self.hover_marker.setData([], [])
            self.hover_text.setVisible(False)
            for hover, _cursor in self._profile_lines:
                hover.setVisible(False)
            return
        x, y = float(self.route_x[k]), float(self.route_y[k])
        self.hover_marker.setData([x], [y])
        self.hover_text.setHtml(f"<div style='font-size:9pt'>{self.hover_text_of(k)}</div>")
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        self.hover_text.setAnchor((1.0 if x > (x0 + x1) / 2 else 0.0, 0.0 if y > (y0 + y1) / 2 else 1.0))
        px, py = self.plot.vb.viewPixelSize()
        self.hover_text.setPos(x + (-10 if x > (x0 + x1) / 2 else 10) * px, y + (-10 if y > (y0 + y1) / 2 else 10) * py)
        self.hover_text.setVisible(True)
        for hover, _cursor in self._profile_lines:
            hover.setValue(float(self.route_km[k]))
            hover.setVisible(True)

    def nearest(self, x: float, y: float, px: float = HOVER_PX) -> int | None:
        """The route's point nearest to (x, y) in map metres, if it is within *px* pixels on the screen."""
        if not len(self.route_x):
            return None
        sx, sy = self.plot.vb.viewPixelSize()
        d = np.hypot((self.route_x - x) / max(sx, 1e-12), (self.route_y - y) / max(sy, 1e-12))
        k = int(np.argmin(d))
        return k if d[k] <= px else None

    def _map_moved(self, pos: Any) -> None:
        if not self.plot.vb.sceneBoundingRect().contains(pos):
            self.hover_at(None)
            return
        p = self.plot.vb.mapSceneToView(pos)
        self.hover_at(self.nearest(p.x(), p.y()))

    def _profile_moved(self, pos: Any) -> None:
        for p in self.profile_plots:
            if p.vb.sceneBoundingRect().contains(pos):
                km = p.vb.mapSceneToView(pos).x()
                k = int(np.clip(np.searchsorted(self.route_km, km), 0, len(self.route_km) - 1))
                self.hover_at(k)
                return
        self.hover_at(None)

    def _map_clicked(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton or event.double():
            return
        if not self.plot.vb.sceneBoundingRect().contains(event.scenePos()):
            return
        p = self.plot.vb.mapSceneToView(event.scenePos())
        k = self.nearest(p.x(), p.y())
        if k is not None:
            event.accept()
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.shift_click(k)
            else:
                self.click_point(k, event.screenPos().toPoint())

    # ------------------------------------------------------------------ a stretch, shared with the plots

    def shift_click(self, k: int) -> None:
        """The first Shift-click starts a stretch at point *k*, the second selects it (see :meth:`select_between`)."""
        if self._select_from is None:
            self._select_from = k
            for line in (self.selection_halo, self.selection_line):
                line.setData([self.route_x[k]], [self.route_y[k]])
            self.status.setText("Shift-click where the stretch ends.")
            return
        first, self._select_from = self._select_from, None
        self.select_between(first, k)

    def select_between(self, k1: int, k2: int) -> tuple[float, float] | None:
        """Select the stretch of the route between points *k1* and *k2* in the Data Inspector's plots (its time
        range, which the plots zoom to) and draw it on the route; returns the times."""
        if not len(self.route_t):
            return None
        a, b = sorted((int(k1), int(k2)))
        a, b = max(a, 0), min(b, len(self.route_t) - 1)
        t0, t1 = float(self.route_t[a]), float(self.route_t[b])
        if t1 <= t0:
            self.status.setText("Shift-click two different points of the route.")
            return None
        self.inspector.set_selection(t0, t1)
        self.inspector.zoom_to_selection()
        km = float(self.route_km[b] - self.route_km[a])
        self.status.setText(f"Selected {km:.2f} km, {_clock(t1 - t0)}: the plots show the stretch.")
        return t0, t1

    def laps_from(self, k: int, radius: float = 25.0) -> list[str]:
        """Split the run into laps at point *k* of the route (a start and finish line; see
        :meth:`DataInspector.split_laps`); returns the laps' labels."""
        run = self._run()
        if run is None or not 0 <= k < len(self.route_lat):
            return []
        labels = self.inspector.split_laps(run.label, self.lat.currentText(), self.lon.currentText(),
                                           float(self.route_lat[k]), float(self.route_lon[k]), radius)  # fmt: skip
        self.status.setText(self.inspector.summary.text())
        return labels

    def show_selection(self) -> None:
        """Draw the Data Inspector's selection (a time range) on the route."""
        sel = getattr(self.inspector, "selection", None)
        inside = (self.route_t >= sel[0]) & (self.route_t <= sel[1]) if sel is not None else np.zeros(0, bool)
        for line in (self.selection_halo, self.selection_line):
            line.setData(self.route_x[inside] if len(inside) else [], self.route_y[inside] if len(inside) else [])

    def click_point(self, k: int, screen_pos: Any = None) -> PointPopup:
        """Put the Data Inspector's cursor at point *k* and show every value there."""
        if 0 <= k < len(self.route_t):
            self.inspector.set_cursor(True)
            for cursor in self.inspector._cursors:
                if getattr(cursor, "cursor", "A") == "A":
                    cursor.setValue(float(self.route_t[k]))
            self.update_cursor()
        self._close_popup()
        self.popup = PointPopup(self, k)
        if screen_pos is not None:
            self.popup.move(screen_pos + QPoint(12, 12))
        self.popup.show()
        return self.popup

    def _close_popup(self) -> None:
        if self.popup is not None:
            self.popup.close()
            self.popup = None

    def _shown(self, value: float, unit: str, decimals: int) -> str:
        """A value of the summary in the unit chosen under the Data Inspector's *Units*."""
        v, shown = convert(np.array([value]), unit, getattr(self.inspector, "preferred_units", {}))
        return f"{float(v[0]):.{decimals}f} {shown}"

    def _fuel_price(self) -> float:
        """The fuel price of the car's profile (the OBD recorder's *Car…*), 0 if none."""
        import json

        settings = getattr(self.inspector, "qsettings", None)
        try:
            return (
                float(json.loads(str(settings.value("obd/car", "{}") or "{}")).get("price", 0.0)) if settings else 0.0
            )
        except (ValueError, TypeError, AttributeError):
            return 0.0

    def _draw_other_runs(self, shown: Any) -> int:
        """The routes of the other runs in the list, thin and grey under this one; how many were drawn."""
        drawn = 0
        insp = self.inspector
        for k in range(self.run.count()):
            run = next((r for r in insp.sim.runs if r.label == self.run.itemText(k)), None)
            if run is None or run is shown:
                continue
            names = sorted(insp.shown_names(run))
            lats = position_candidates(names, lambda n, r=run: insp.values(r, n), lambda n, r=run: insp.unit(r, n, raw=True),
                                       90, ("lat", "bredd"))  # fmt: skip
            lons = position_candidates(names, lambda n, r=run: insp.values(r, n), lambda n, r=run: insp.unit(r, n, raw=True),
                                       180, ("lon", "lng", "läng"))  # fmt: skip
            lat_name = self.lat.currentText() if self.lat.currentText() in lats else (lats[0] if lats else None)
            lon_name = self.lon.currentText() if self.lon.currentText() in lons else (
                next((n for n in lons if n != lat_name), None))  # fmt: skip
            if lat_name is None or lon_name is None:
                continue
            la, lo = insp.values(run, lat_name), insp.values(run, lon_name)
            ok = np.isfinite(la) & np.isfinite(lo) & (np.abs(la) > 1e-6) & (np.abs(lo) > 1e-6)
            if ok.sum() < 2:
                continue
            x, y = mercator(la[ok], lo[ok])
            line = pg.PlotDataItem(x, y, pen=pg.mkPen(QColor(110, 110, 110, 170), width=2))
            line.setZValue(-10)
            self.plot.addItem(line)
            drawn += 1
        return drawn

    def run_time(self) -> np.ndarray:
        """The time of each sample of the run (empty: no run)."""
        run = self._run()
        return np.zeros(0) if run is None else np.asarray(run.result.t, dtype=float)

    def _mark_starts(self, text: str) -> list[float]:
        """The times where the condition *text* becomes true (raises ValueError)."""
        from nervus.inspector_project import evaluate, stretches

        t = self.run_time()
        cond = evaluate(text, t, self.values)  # gaps filled, and the estimated gear can be used
        return [start for start, _end in stretches(t, cond)]

    def count_marks(self, text: str) -> int:
        """How many places *Mark where* would mark with the condition *text* (raises ValueError)."""
        return len(self._mark_starts(text))

    def choose_marks(self) -> Any:
        """Open the window that makes the *Mark where* condition from picked signals; returns it (shown)."""
        from nervus.gui.views.inspector_mark import MarkDialog

        choice = self._mark_choice
        same = choice is not None and choice[0] == self.mark.text().strip()
        dialog = MarkDialog(self, choice[1] if same and choice else None, bool(same and choice and choice[2]))
        dialog.accepted.connect(lambda: self._marks_chosen(dialog))
        dialog.setModal(True)
        dialog.show()
        return dialog

    def _marks_chosen(self, dialog: Any) -> None:
        text = dialog.expression()
        self._mark_choice = (text, dialog.conditions() or [], dialog.any_of())
        self.mark.setText(text)
        self.draw()

    def _draw_marks(self, run: Any, lat: np.ndarray, lon: np.ndarray) -> None:
        """The places where *Mark where* becomes true, as red marks."""
        self.marks = []
        text = self.mark.text().strip()
        if not text or run is None:
            return
        t = np.asarray(run.result.t, dtype=float)
        try:
            starts = self._mark_starts(text)
        except ValueError as exc:
            self.status.setText(f"Mark where: {exc}")
            return
        la, lo = filled(np.asarray(lat, float)), filled(np.asarray(lon, float))
        for start in starts:
            k = int(np.searchsorted(t, start))
            if k < len(la) and np.isfinite(la[k]) and np.isfinite(lo[k]):
                self.marks.append((float(self.inspector.run_t(run)[k]), float(la[k]), float(lo[k])))
        if self.marks:
            x, y = mercator(np.array([m[1] for m in self.marks]), np.array([m[2] for m in self.marks]))
            dots = pg.ScatterPlotItem(x, y, size=13, symbol="t", pen=pg.mkPen("#ffffff", width=1.5),
                                      brush=pg.mkBrush(current_theme().error))  # fmt: skip
            dots.setZValue(40)
            self.plot.addItem(dots)
        self.status.setText(f"{len(self.marks)} places where {text}.")

    def export_kml(self, path: str) -> str:
        """The route and the marks as KML (Google Earth)."""
        from nervus.gpx import write_kml

        run = self._run()
        if run is None or not len(self.route_t):
            raise ValueError("no route to export")
        marks = [(la, lo, f"{self.mark.text().strip()} at {_clock(t)}") for t, la, lo in self.marks]
        out = write_kml(path, self.route_lat, self.route_lon, run.label, marks)
        self.status.setText(f"Saved {out}")
        return str(out)

    def export_gpx(self, path: str) -> str:
        """The route (with the clock times if the log has them) as a GPX file."""
        from nervus.gpx import write_gpx

        run = self._run()
        if run is None or not len(self.route_t):
            raise ValueError("no route to export")
        offset = self.inspector.project.offsets.get(run.label, 0.0)
        out = write_gpx(path, self.route_t - offset, self.route_lat, self.route_lon,
                        getattr(run.result, "start_of_day", None), run.label)  # fmt: skip
        self.status.setText(f"Saved {out}")
        return str(out)

    def _export_gpx(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        if not len(self.route_t):
            self.status.setText("There is no route to export.")
            return
        path, chosen = QFileDialog.getSaveFileName(self, "Export the route", "route.gpx",
                                                   "GPX (*.gpx);;KML, Google Earth (*.kml)")  # fmt: skip
        if path:
            if path.lower().endswith(".kml") or "KML" in chosen:
                self.export_kml(path)
            else:
                self.export_gpx(path)

    def trip_summary(self, run: Any, lat: np.ndarray, lon: np.ndarray) -> str:
        """Duration, distance, speeds, fuel (with a fuel rate signal in L/h) and time standing still."""
        insp = self.inspector
        t = np.asarray(run.result.t, dtype=float)
        km = haversine_km(lat, lon)
        hours = (t[-1] - t[0]) / 3600 if len(t) > 1 else 0.0
        lines = [f"Duration: {_clock(hours * 3600)}", f"Distance (GPS): {self._shown(km, 'km', 2)}"]
        if hours > 0:
            lines.append(f"Average speed: {self._shown(km / hours, 'km/h', 1)}")
        names = insp.shown_names(run)
        speed_name = self._speed_name()
        if speed_name is not None:
            v = insp.values(run, speed_name, raw=True)
            if v is not None and np.isfinite(v).any():
                lines.append(f"Top speed: {self._shown(float(np.nanmax(v)), 'km/h', 0)} ({speed_name})")
                dt = np.diff(t, append=t[-1])
                still = float(np.sum(dt[np.nan_to_num(v, nan=np.inf) < 1.0]))
                lines.append(f"Standing still: {_clock(still)}")
        rate_name = next((n for n in names if insp.unit(run, n, raw=True).lower() in ("l/h", "l/hr")), None)
        if rate_name is not None:
            r = insp.values(run, rate_name, raw=True)
            both = np.isfinite(r[:-1]) & np.isfinite(r[1:]) if r is not None else np.zeros(0, dtype=bool)
            if both.any():  # only the time the fuel rate was logged counts (a gap is not 0 L/h)
                dt = np.diff(t)
                litres = float(np.sum((dt * (r[1:] + r[:-1]) / 2)[both]) / 3600)
                logged = float(np.sum(dt[both]))
                share = "" if logged > 0.95 * (t[-1] - t[0]) else f", logged for {_clock(logged)}"
                lines.append(f"Fuel used: {self._shown(litres, 'L', 2)} ({rate_name}{share})")
                price = self._fuel_price()
                if price > 0:
                    lines.append(f"Fuel cost: {litres * price:.2f} (at {price:g} per litre, from the car's profile)")
                v = insp.values(run, speed_name, raw=True) if speed_name is not None else None
                km_logged = (float(np.sum((dt * np.nan_to_num((v[1:] + v[:-1]) / 2))[both]) / 3600)
                             if v is not None else km * logged / max(t[-1] - t[0], 1e-9))  # fmt: skip
                if km_logged > 0.1:
                    lines.append(f"Average consumption: {self._shown(100 * litres / km_logged, 'L/100 km', 1)} "
                                 "(while logged)")  # fmt: skip
        return "<br>".join(lines)

    # ------------------------------------------------------------------ map tiles

    def _background_changed(self, on: bool) -> None:
        """The map background switched on or off, or another one chosen: the tiles shown go, the new ones load."""
        self.attribution.setVisible(on)
        for item in self._tiles.values():
            self.plot.removeItem(item)
        self._tiles.clear()
        self._zoom = -1
        if on:
            self.attribution.setText(self.attribution_text())
            self.load_tiles()

    def _tiles_failed(self) -> None:
        self.status.setText(
            "Some map tiles could not be loaded (no network, or the map server is busy): move the "
            "map a little to try again."
        )

    def load_tiles(self) -> None:
        """Load the tiles of the visible part of the map (from the cache, else in the background)."""
        if not self.background.isChecked() or not len(self.route_x):
            return
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        self.attribution.setPos(x1, y0)
        z, tiles = tiles_for_view(x0, x1, y0, y1, self.view.width())
        if z != self._zoom:  # another zoom level: the old tiles go
            for item in self._tiles.values():
                self.plot.removeItem(item)
            self._tiles.clear()
            self._zoom = z
        missing = [(tx, ty) for tx, ty in tiles if (z, tx, ty) not in self._tiles]
        if missing:
            self.status.setText(
                f"Map: zoom level {z}, {len(missing)} tiles to load. Map data {self.attribution_text()}."
            )
            style = self.map_style.currentText()
            fetch = self.fetch if self.fetch is not fetch_tile else (lambda z, x, y: fetch_tile(z, x, y, style=style))
            self.loader.load(style, z, missing, fetch)

    def attribution_text(self) -> str:
        return STYLES.get(self.map_style.currentText(), STYLES["Streets"])[1]

    def _place_tile(self, style: str, z: int, tx: int, ty: int, data: bytes) -> None:
        if (z != self._zoom or (z, tx, ty) in self._tiles or not self.background.isChecked()
                or style != self.map_style.currentText()):  # fmt: skip
            return  # late: another zoom level or background since
        pix = QPixmap()
        if not pix.loadFromData(data):
            return
        left, top, size = tile_box(z, tx, ty)
        item = QGraphicsPixmapItem(pix)
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        item.setScale(size / pix.width())
        item.setTransform(item.transform().scale(1, -1))  # pixel rows go down, northing goes up
        item.setPos(left, top)
        item.setZValue(-100)
        self.plot.addItem(item, ignoreBounds=True)
        self._tiles[(z, tx, ty)] = item
        self.status.setText(f"Map data {self.attribution_text()}.")


def _time_of_day(seconds: float) -> str:
    s = int(seconds) % 86400
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
