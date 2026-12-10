"""The map of a recording as it is made: the route so far over OpenStreetMap, the car's position, and the view
following it (see :mod:`nervus.gui.views.inspector_map` for the map of a finished drive)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSettings, Qt, QTimer, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QGraphicsPixmapItem, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from nervus.gui.theme import current_theme
from nervus.gui.views.inspector_map import ATTRIBUTION, _Tiles, fetch_tile, mercator, tile_box, tiles_for_view

FOLLOW_SPAN = 1200.0
"""The width of the map around the car while following, in metres."""


class LiveMap(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.fetch: Any = fetch_tile
        self.xs: list[float] = []
        self.ys: list[float] = []
        self._tiles: dict[tuple[int, int, int], QGraphicsPixmapItem] = {}
        self._zoom = -1
        self.view = pg.GraphicsLayoutWidget()
        self.view.setBackground("#e8e4dc")
        self.plot = self.view.addPlot()
        self.plot.setAspectLocked(True)
        self.plot.hideAxis("left")
        self.plot.hideAxis("bottom")
        t = current_theme()
        self.route = pg.PlotDataItem([], [], pen=pg.mkPen(t.series[0], width=3))
        self.car = pg.ScatterPlotItem(size=16, pen=pg.mkPen("#ffffff", width=2), brush=pg.mkBrush(t.accent))
        self.car.setZValue(50)
        self.plot.addItem(self.route)
        self.plot.addItem(self.car)
        self.attribution = pg.TextItem(ATTRIBUTION, anchor=(1, 1), color="#444444", fill=pg.mkBrush(255, 255, 255, 190))
        self.attribution.setZValue(100)
        self.plot.addItem(self.attribution, ignoreBounds=True)
        self.follow = QCheckBox("Follow the car")
        self.follow.setChecked(True)
        self.follow.setToolTip("Keep the car in the middle; untick to move and zoom the map yourself")
        self.background = QCheckBox("Map background (OpenStreetMap)")
        self.background.setChecked(bool(QSettings().value("map/background", True, type=bool)))
        self.background.toggled.connect(self._background_changed)
        self.status = QLabel("No position yet: give the recorder a GPS (a USB receiver or a phone app).")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.loader = _Tiles()
        self.loader.ready.connect(self._place_tile)
        # a method, not a lambda: the loader's thread emits it, and a lambda would touch the label from there
        self.loader.failed.connect(self._tiles_failed)
        self._tile_timer = QTimer(self)
        self._tile_timer.setSingleShot(True)
        self._tile_timer.setInterval(400)
        self._tile_timer.timeout.connect(self.load_tiles)
        self.plot.vb.sigRangeChanged.connect(lambda *_a: self._tile_timer.start())
        top = QHBoxLayout()
        top.addWidget(self.follow)
        top.addWidget(self.background)
        top.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.status)

    def clear(self) -> None:
        self.xs, self.ys = [], []
        self.route.setData([], [])
        self.car.setData([], [])

    def add(self, latitude: float, longitude: float) -> bool:
        """Add a position (NaN or 0, 0: no fix, ignored); True if it was drawn."""
        if not (math.isfinite(latitude) and math.isfinite(longitude)) or (
            abs(latitude) < 1e-6 and abs(longitude) < 1e-6
        ):
            return False
        x, y = mercator(np.array([latitude]), np.array([longitude]))
        self.xs.append(float(x[0]))
        self.ys.append(float(y[0]))
        return True

    def redraw(self) -> None:
        """Draw what has been added (called a few times a second, not for every sample)."""
        if not self.xs:
            return
        self.route.setData(self.xs, self.ys)
        self.car.setData([self.xs[-1]], [self.ys[-1]])
        self.status.setText(f"{len(self.xs)} positions. Map data {ATTRIBUTION}.")
        if self.follow.isChecked():
            # web mercator metres grow with 1/cos(latitude): keep the span in real metres
            lat = math.degrees(math.atan(math.sinh(self.ys[-1] / 6378137.0)))
            half = FOLLOW_SPAN / 2 / max(0.2, math.cos(math.radians(lat)))
            x, y = self.xs[-1], self.ys[-1]
            self.plot.vb.setRange(xRange=(x - half, x + half), yRange=(y - half, y + half), padding=0)

    def load_tiles(self) -> None:
        if not self.background.isChecked() or not self.xs:
            return
        (x0, x1), (y0, y1) = self.plot.vb.viewRange()
        self.attribution.setPos(x1, y0)
        z, tiles = tiles_for_view(x0, x1, y0, y1, self.view.width())
        if z != self._zoom:
            for item in self._tiles.values():
                self.plot.removeItem(item)
            self._tiles.clear()
            self._zoom = z
        wanted = set(tiles)
        if len(self._tiles) > 4 * len(wanted) + 16:  # following the car: drop the tiles it left behind
            for key in [k for k in self._tiles if (k[1], k[2]) not in wanted]:
                self.plot.removeItem(self._tiles.pop(key))
        missing = [(tx, ty) for tx, ty in tiles if (z, tx, ty) not in self._tiles]
        if missing:
            self.loader.load("Streets", z, missing, self.fetch)

    @Slot()
    def _tiles_failed(self) -> None:
        self.status.setText("Some map tiles could not be loaded (no internet?).")

    def _place_tile(self, _style: str, z: int, tx: int, ty: int, data: bytes) -> None:
        if z != self._zoom or (z, tx, ty) in self._tiles or not self.background.isChecked():
            return
        pix = QPixmap()
        if not pix.loadFromData(data):
            return
        left, top, size = tile_box(z, tx, ty)
        item = QGraphicsPixmapItem(pix)
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        item.setScale(size / pix.width())
        item.setTransform(item.transform().scale(1, -1))
        item.setPos(left, top)
        item.setZValue(-100)
        self.plot.addItem(item, ignoreBounds=True)
        self._tiles[(z, tx, ty)] = item

    def _background_changed(self, on: bool) -> None:
        QSettings().setValue("map/background", on)
        if not on:
            for item in self._tiles.values():
                self.plot.removeItem(item)
            self._tiles.clear()
            self._zoom = -1
        self.attribution.setVisible(on)
        self.load_tiles()
