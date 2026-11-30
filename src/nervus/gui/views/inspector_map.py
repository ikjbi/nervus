"""The Data Inspector's map: a logged trip's GPS route on a map, coloured by a signal (speed, fuel consumption, gear
ratio, ...), with a dot at the cursor's time and a summary of the trip.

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
from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGraphicsPixmapItem,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from nervus import __version__
from nervus.gui.theme import current_theme

R = 6378137.0
"""The Earth's radius of the Web Mercator projection, in metres."""
WORLD = 2 * math.pi * R
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
ATTRIBUTION = "© OpenStreetMap contributors"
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


def fetch_tile(z: int, x: int, y: int, timeout: float = 10.0) -> bytes | None:
    """A map tile (PNG), from the cache or OpenStreetMap; None if it cannot be had (offline, say)."""
    path = _cache_dir() / str(z) / str(x) / f"{y}.png"
    if path.exists():
        return path.read_bytes()
    request = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y),
                                     headers={"User-Agent": f"Nervus/{__version__} (+https://github.com/ikjbi/nervus)"})  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            data = bytes(answer.read())
    except OSError:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError:
        pass
    return data


class _Tiles(QObject):
    """Loads tiles in a background thread; ``ready`` brings each one to the window's thread."""

    ready = Signal(int, int, int, bytes)
    failed = Signal()

    def load(self, z: int, tiles: list[tuple[int, int]], fetch: Any) -> None:
        def run() -> None:
            for tx, ty in tiles:
                data = fetch(z, tx, ty)
                if data is None:
                    self.failed.emit()
                    return
                self.ready.emit(z, tx, ty, data)

        threading.Thread(target=run, name="map-tiles", daemon=True).start()


class MapWindow(QWidget):
    """The GPS route of a run on a map, coloured by a signal; it follows the Data Inspector's runs, names and
    cursor."""

    def __init__(self, inspector: Any) -> None:
        super().__init__(inspector, Qt.WindowType.Window)
        self.inspector = inspector
        self.setWindowTitle("Map")
        self.resize(1000, 720)
        self.fetch = fetch_tile
        self._tile_timer = QTimer(self)
        self._tile_timer.setSingleShot(True)
        self._tile_timer.setInterval(250)
        self._tiles: dict[tuple[int, int, int], QGraphicsPixmapItem] = {}
        self._zoom = -1
        self.route_t = np.zeros(0)
        self.route_x = np.zeros(0)
        self.route_y = np.zeros(0)
        self.run = QComboBox()
        self.lat = QComboBox()
        self.lon = QComboBox()
        self.color_by = QComboBox()
        self.background = QCheckBox("Map background (OpenStreetMap)")
        self.background.setChecked(True)
        self.background.setToolTip("Downloads map tiles from openstreetmap.org as needed (they are cached); off: "
                                   "the route on a plain grid")  # fmt: skip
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

        form = QFormLayout()
        form.addRow("Run", self.run)
        form.addRow("Latitude", self.lat)
        form.addRow("Longitude", self.lon)
        form.addRow("Colour by", self.color_by)
        form.addRow("", self.background)
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.addLayout(form)
        sv.addWidget(QLabel("<b>Trip</b>"))
        sv.addWidget(self.summary, 1)
        sv.addWidget(QLabel("<small>Click the route to put the Data Inspector's cursor there.</small>"))
        splitter = QSplitter()
        splitter.addWidget(self.view)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([720, 280])
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        layout.addLayout(row)

        self.loader = _Tiles()
        self.loader.ready.connect(self._place_tile)
        self.loader.failed.connect(lambda: self.status.setText(
            "The map tiles could not be loaded (no network?): the route is drawn without the map."))  # fmt: skip
        self._tile_timer.timeout.connect(self.load_tiles)
        for box in (self.run, self.lat, self.lon, self.color_by):
            box.currentIndexChanged.connect(lambda _k: self.draw())
        self.background.toggled.connect(self._background_changed)

    # ------------------------------------------------------------------ data

    def reload(self) -> None:
        """Take the runs and signals of the Data Inspector again (keeping the choices where possible)."""
        insp = self.inspector
        runs = insp.checked_runs() or list(insp.sim.runs)
        keep = {b: b.currentText() for b in (self.run, self.lat, self.lon, self.color_by)}
        for b in (self.run, self.lat, self.lon, self.color_by):
            b.blockSignals(True)
            b.clear()
        for r in runs:
            self.run.addItem(r.label)
        self.run.setCurrentText(keep[self.run] or (runs[0].label if runs else ""))
        names = sorted(insp.shown_names(self._run())) if self._run() is not None else []
        lat = [n for n in names if "lat" in n.lower()]
        lon = [n for n in names if any(k in n.lower() for k in ("lon", "lng"))]
        self.lat.addItems(lat + [n for n in names if n not in lat])
        self.lon.addItems(lon + [n for n in names if n not in lon])
        self.color_by.addItem("(one colour)")
        self.color_by.addItems(names)
        speed = next((n for n in names if any(k in n.lower() for k in ("speed", "hastighet", "geschwind"))), "")
        for b, default in ((self.lat, lat[0] if lat else ""), (self.lon, lon[0] if lon else ""),
                           (self.color_by, speed)):  # fmt: skip
            b.setCurrentText(keep[b] if keep[b] and b.findText(keep[b]) >= 0 else default)
        for b in (self.run, self.lat, self.lon, self.color_by):
            b.blockSignals(False)
        self.draw(fit=True)

    def _run(self) -> Any:
        return next((r for r in self.inspector.sim.runs if r.label == self.run.currentText()), None)

    def draw(self, fit: bool = False) -> None:
        """The route, coloured by the chosen signal, and the trip's summary."""
        insp, run = self.inspector, self._run()
        for item in list(self.plot.items):
            if not isinstance(item, QGraphicsPixmapItem):
                self.plot.removeItem(item)
        if self.colorbar is not None:
            self.plot.layout.removeItem(self.colorbar)
            self.colorbar.setParentItem(None)
            if self.colorbar.scene() is not None:
                self.colorbar.scene().removeItem(self.colorbar)
            self.colorbar = None
        lat = insp.values(run, self.lat.currentText()) if run is not None else None
        lon = insp.values(run, self.lon.currentText()) if run is not None else None
        if lat is None or lon is None:
            self.summary.setText("This run has no position: choose its latitude and longitude signals.")
            self.route_t = self.route_x = self.route_y = np.zeros(0)
            return
        ok = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) > 1e-6) & (np.abs(lon) > 1e-6)  # 0, 0: no fix
        t = np.asarray(run.result.t, dtype=float)[ok]
        x, y = mercator(lat[ok], lon[ok])
        self.route_t, self.route_x, self.route_y = t, x, y
        t_ = current_theme()
        self.plot.addItem(pg.PlotDataItem(x, y, pen=pg.mkPen(QColor(t_.text_secondary), width=1)))
        values = insp.values(run, self.color_by.currentText()) if self.color_by.currentIndex() > 0 else None
        if values is not None and np.isfinite(values[ok]).any():
            c = values[ok]
            good = np.isfinite(c)
            lo, hi = float(np.min(c[good])), float(np.max(c[good]))
            cmap = pg.colormap.get("viridis")
            norm = np.where(good, (c - lo) / (hi - lo) if hi > lo else 0.0, 0.0)
            brushes = [pg.mkBrush(q) for q in cmap.map(norm, mode="qcolor")]
            route = pg.ScatterPlotItem(x, y, size=6, pen=None, brush=brushes)
            unit = insp.unit(run, self.color_by.currentText())
            self.colorbar = pg.ColorBarItem(values=(lo, hi), colorMap=cmap, interactive=False, width=14,
                                            label=self.color_by.currentText() + (f" [{unit}]" if unit else ""))  # fmt: skip
            self.colorbar.axis.setWidth(48)  # room for labels like 2300 or 4.5
            self.plot.layout.addItem(self.colorbar, 2, 5)
        else:
            route = pg.ScatterPlotItem(x, y, size=5, pen=None, brush=pg.mkBrush(t_.series[0]))
        route.sigClicked.connect(self._clicked)
        self.plot.addItem(route)
        self.marker = pg.ScatterPlotItem(size=14, pen=pg.mkPen("#ffffff", width=2), brush=pg.mkBrush(t_.accent))
        self.marker.setZValue(50)
        self.plot.addItem(self.marker)
        self.plot.addItem(self.attribution, ignoreBounds=True)
        self.attribution.setVisible(self.background.isChecked())
        self.update_cursor()
        self.summary.setText(self.trip_summary(run, lat, lon))
        if fit and len(x):
            self.plot.vb.autoRange(padding=0.05)
        self._tile_timer.start()

    def update_cursor(self) -> None:
        """The dot where the run is at the Data Inspector's cursor."""
        marker = getattr(self, "marker", None)
        if marker is None:
            return
        tc = self.inspector.cursor_t
        if tc is None or not len(self.route_t):
            marker.setData([], [])
            return
        k = int(np.clip(np.searchsorted(self.route_t, tc), 0, len(self.route_t) - 1))
        marker.setData([self.route_x[k]], [self.route_y[k]])

    def _clicked(self, _item: Any, points: Any, *_a: Any) -> None:
        if not len(points):
            return
        k = int(points[0].index())
        if 0 <= k < len(self.route_t):
            self.inspector.set_cursor(True)
            for cursor in self.inspector._cursors:
                if getattr(cursor, "cursor", "A") == "A":
                    cursor.setValue(float(self.route_t[k]))
            self.update_cursor()

    def trip_summary(self, run: Any, lat: np.ndarray, lon: np.ndarray) -> str:
        """Duration, distance, speeds, fuel (with a fuel rate signal in L/h) and time standing still."""
        insp = self.inspector
        t = np.asarray(run.result.t, dtype=float)
        km = haversine_km(lat, lon)
        hours = (t[-1] - t[0]) / 3600 if len(t) > 1 else 0.0
        lines = [f"Duration: {_clock(hours * 3600)}", f"Distance (GPS): {km:.2f} km"]
        if hours > 0:
            lines.append(f"Average speed: {km / hours:.1f} km/h")
        names = insp.shown_names(run)
        speed_name = next((n for n in names if insp.unit(run, n) == "km/h" and "gps" not in n.lower()),
                          next((n for n in names if insp.unit(run, n) == "km/h"), None))  # fmt: skip
        if speed_name is not None:
            v = insp.values(run, speed_name)
            if v is not None and np.isfinite(v).any():
                lines.append(f"Top speed: {np.nanmax(v):.0f} km/h ({speed_name})")
                dt = np.diff(t, append=t[-1])
                still = float(np.sum(dt[np.nan_to_num(v, nan=np.inf) < 1.0]))
                lines.append(f"Standing still: {_clock(still)}")
        rate_name = next((n for n in names if insp.unit(run, n).lower() in ("l/h", "l/hr")), None)
        if rate_name is not None:
            r = insp.values(run, rate_name)
            both = np.isfinite(r[:-1]) & np.isfinite(r[1:]) if r is not None else np.zeros(0, dtype=bool)
            if both.any():  # only the time the fuel rate was logged counts (a gap is not 0 L/h)
                dt = np.diff(t)
                litres = float(np.sum((dt * (r[1:] + r[:-1]) / 2)[both]) / 3600)
                logged = float(np.sum(dt[both]))
                share = "" if logged > 0.95 * (t[-1] - t[0]) else f", logged for {_clock(logged)}"
                lines.append(f"Fuel used: {litres:.2f} L ({rate_name}{share})")
                v = insp.values(run, speed_name) if speed_name is not None else None
                km_logged = (float(np.sum((dt * np.nan_to_num((v[1:] + v[:-1]) / 2))[both]) / 3600)
                             if v is not None else km * logged / max(t[-1] - t[0], 1e-9))  # fmt: skip
                if km_logged > 0.1:
                    lines.append(f"Average consumption: {100 * litres / km_logged:.1f} L/100 km (while logged)")
        return "<br>".join(lines)

    # ------------------------------------------------------------------ map tiles

    def _background_changed(self, on: bool) -> None:
        self.attribution.setVisible(on)
        if not on:
            for item in self._tiles.values():
                self.plot.removeItem(item)
            self._tiles.clear()
            self._zoom = -1
        else:
            self.load_tiles()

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
            self.status.setText(f"Map: zoom level {z}, {len(missing)} tiles to load. Map data {ATTRIBUTION}.")
            self.loader.load(z, missing, self.fetch)

    def _place_tile(self, z: int, tx: int, ty: int, data: bytes) -> None:
        if z != self._zoom or (z, tx, ty) in self._tiles or not self.background.isChecked():
            return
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
        self.status.setText(f"Map data {ATTRIBUTION}.")


def _clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
