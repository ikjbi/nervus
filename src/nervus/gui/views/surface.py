"""A 3-D view of a calibration map, painted without OpenGL (so it works everywhere, also in pictures and tests):
coloured quads in a turnable projection, drawn back to front. Drag to turn it, double-click to go back to the
first view; click a point to select that cell of the map."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from nervus.gui.theme import current_theme

AZIMUTH, ELEVATION = -35.0, 30.0
"""The first view, in degrees."""


class SurfaceView(QWidget):
    """``set_map(values, x, y)`` shows ``values[i][j]`` at ``(x[i], y[j])``; :attr:`cell_clicked` gives ``(i, j)``."""

    cell_clicked = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.z = np.zeros((0, 0))
        self.grid_x = np.zeros(0)
        self.grid_y = np.zeros(0)
        self.names = ("", "", "")
        self.azimuth, self.elevation = AZIMUTH, ELEVATION
        self.selected: tuple[int, int] | None = None
        self.operating: tuple[float, float] | None = None
        """Where the ECU reads the map now, as fractional (row, column) indices."""
        self.trail: list[tuple[float, float]] = []
        """The operating points before it (the newest last)."""
        self._drag: QPointF | None = None
        self._moved = False
        self._points: np.ndarray = np.zeros((0, 2))
        self.setMinimumSize(220, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip("Drag to turn the map; double-click: the first view; click a point to select its cell")
        self._cmap = pg.colormap.get("viridis")

    def set_map(self, values: Sequence[Sequence[float]], x: Sequence[float], y: Sequence[float],
                names: tuple[str, str, str] = ("", "", "")) -> None:  # fmt: skip
        self.z = np.asarray(values, dtype=float)
        nx, ny = self.z.shape if self.z.ndim == 2 else (0, 0)
        self.grid_x = np.asarray(x, dtype=float) if len(x) == nx else np.arange(nx, dtype=float)
        self.grid_y = np.asarray(y, dtype=float) if len(y) == ny else np.arange(ny, dtype=float)
        self.names = names
        if self.selected is not None and not (self.selected[0] < nx and self.selected[1] < ny):
            self.selected = None
        self.update()

    def select(self, i: int, j: int) -> None:
        self.selected = (i, j)
        self.update()

    def set_operating_point(self, fi: float | None, fj: float | None, trail: int = 60) -> None:
        """Mark where the ECU reads the map now (fractional row and column indices), with a trail of the last
        *trail* points; None clears it."""
        if fi is None or fj is None:
            self.operating = None
            self.trail = []
        else:
            if self.operating is not None:
                self.trail = [*self.trail, self.operating][-trail:]
            self.operating = (fi, fj)
        self.update()

    def _point_at(self, fi: float, fj: float) -> tuple[QPointF, float]:
        """The screen position of the map at fractional indices (bilinear between the points), and its value."""
        nx, ny = self.z.shape
        fi, fj = min(max(fi, 0.0), nx - 1.0), min(max(fj, 0.0), ny - 1.0)
        i0, j0 = min(int(fi), nx - 2), min(int(fj), ny - 2)
        a, b = fi - i0, fj - j0
        z = self.z
        value = float((1 - a) * (1 - b) * z[i0, j0] + a * (1 - b) * z[i0 + 1, j0] + (1 - a) * b * z[i0, j0 + 1]
                      + a * b * z[i0 + 1, j0 + 1])  # fmt: skip
        gx, gy = self._norm(self.grid_x), self._norm(self.grid_y)
        xn = float((1 - a) * gx[i0] + a * gx[i0 + 1])
        yn = float((1 - b) * gy[j0] + b * gy[j0 + 1])
        zlo, zhi = float(np.nanmin(z)), float(np.nanmax(z))
        zn = (value - zlo) / (zhi - zlo) - 0.5 if zhi > zlo else 0.0
        return self._corner(xn, yn, zn), value

    # ------------------------------------------------------------------ geometry

    @staticmethod
    def _norm(v: np.ndarray) -> np.ndarray:
        lo, hi = float(np.nanmin(v)), float(np.nanmax(v))
        return (v - lo) / (hi - lo) - 0.5 if hi > lo else np.zeros_like(v)

    def _project(self) -> tuple[np.ndarray, np.ndarray]:
        """Screen positions (nx, ny, 2) of the map's points and their depth (larger: further away)."""
        X, Y = np.meshgrid(self._norm(self.grid_x), self._norm(self.grid_y), indexing="ij")
        Z = self._norm(self.z) * 0.8
        az, el = math.radians(self.azimuth), math.radians(self.elevation)
        sx = X * math.cos(az) - Y * math.sin(az)
        depth = X * math.sin(az) + Y * math.cos(az)
        sy = Z * math.cos(el) - depth * math.sin(el)
        far = depth * math.cos(el) + Z * math.sin(el)
        r = self._plot_rect()
        scale = min(r.width() * 0.8, r.height() * 0.95)
        pts = np.stack([r.center().x() + sx * scale, r.center().y() - sy * scale], axis=-1)
        return pts, far

    def _plot_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(40, 24, -70, -40)

    def _corner(self, xn: float, yn: float, zn: float) -> QPointF:
        """A point given in the normalised cube (each -0.5 … 0.5) on the screen."""
        az, el = math.radians(self.azimuth), math.radians(self.elevation)
        sx = xn * math.cos(az) - yn * math.sin(az)
        depth = xn * math.sin(az) + yn * math.cos(az)
        sy = zn * 0.8 * math.cos(el) - depth * math.sin(el)
        r = self._plot_rect()
        scale = min(r.width() * 0.8, r.height() * 0.95)
        return QPointF(r.center().x() + sx * scale, r.center().y() - sy * scale)

    # ------------------------------------------------------------------ painting

    def paintEvent(self, event: Any) -> None:
        t = current_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(t.plot_surface))
        if self.z.ndim != 2 or self.z.shape[0] < 2 or self.z.shape[1] < 2 or not np.isfinite(self.z).any():
            p.setPen(QColor(t.text_secondary))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "A map (two axes) is shown here in 3-D")
            p.end()
            return
        pts, far = self._project()
        self._points = pts.reshape(-1, 2)
        nx, ny = self.z.shape
        zlo, zhi = float(np.nanmin(self.z)), float(np.nanmax(self.z))
        self._floor(p, t)
        self._labels(p, t)  # under the surface: hidden where it is in front of them
        quads = []
        for i in range(nx - 1):
            for j in range(ny - 1):
                d = float(far[i, j] + far[i + 1, j] + far[i, j + 1] + far[i + 1, j + 1])
                quads.append((d, i, j))
        quads.sort(reverse=True)  # the furthest first
        edge = QPen(QColor(t.plot_surface), 1.0)
        for _d, i, j in quads:
            corners = [pts[i, j], pts[i + 1, j], pts[i + 1, j + 1], pts[i, j + 1]]
            mean = float(np.nanmean([self.z[i, j], self.z[i + 1, j], self.z[i + 1, j + 1], self.z[i, j + 1]]))
            frac = 0.5 if zhi == zlo else (mean - zlo) / (zhi - zlo)
            p.setPen(edge)
            p.setBrush(self._cmap.mapToQColor(frac))
            p.drawPolygon(QPolygonF([QPointF(float(c[0]), float(c[1])) for c in corners]))
        if self.selected is not None:
            i, j = self.selected
            c = pts[i, j]
            p.setPen(QPen(QColor(t.text), 2))
            p.setBrush(QColor(t.error))
            p.drawEllipse(QPointF(float(c[0]), float(c[1])), 5, 5)
            p.setPen(QColor(t.text))
            p.drawText(QPointF(float(c[0]) + 8, float(c[1]) - 8),
                       f"{self.grid_x[i]:g}, {self.grid_y[j]:g}: {self.z[i, j]:.4g}")  # fmt: skip
        if self.operating is not None:
            self._operating(p, t)
        self._caption(p, t)
        self._legend(p, t, zlo, zhi)
        p.end()

    def _operating(self, p: QPainter, t: Any) -> None:
        """The operating point: a ring where the ECU reads the map, its trail fading behind it."""
        color = QColor(t.series[1] if len(t.series) > 1 else t.error)
        n = len(self.trail)
        p.setPen(Qt.PenStyle.NoPen)
        for k, (fi, fj) in enumerate(self.trail):
            dot = QColor(color)
            dot.setAlphaF(0.15 + 0.6 * (k + 1) / max(n, 1))
            p.setBrush(dot)
            pos, _v = self._point_at(fi, fj)
            p.drawEllipse(pos, 3, 3)
        assert self.operating is not None
        pos, value = self._point_at(*self.operating)
        p.setPen(QPen(QColor(t.plot_surface), 2))
        p.setBrush(color)
        p.drawEllipse(pos, 7, 7)
        p.setPen(QColor(t.text))
        p.drawText(QPointF(pos.x() + 10, pos.y() + 16), f"now: {value:.4g}")

    def _floor(self, p: QPainter, t: Any) -> None:
        """The base of the cube, under the surface."""
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
        p.setFont(small)
        p.setPen(QPen(QColor(t.plot_grid), 1))
        base = -0.5
        ring = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
        p.drawPolygon(QPolygonF([self._corner(a, b, base) for a, b in ring]))

    def _labels(self, p: QPainter, t: Any) -> None:
        """The two axes' first, middle and last values and their names, outside the floor (over the surface)."""
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
        p.setFont(small)
        base = -0.5
        az = math.radians(self.azimuth)
        near_y = -0.66 if math.cos(az) >= 0 else 0.66  # the edges nearest to the viewer
        near_x = -0.66 if math.sin(az) >= 0 else 0.66
        p.setPen(QColor(t.text_muted))
        for k, value in (
            (0, self.grid_x[0]),
            (len(self.grid_x) // 2, self.grid_x[len(self.grid_x) // 2]),
            (-1, self.grid_x[-1]),
        ):
            xn = float(self._norm(self.grid_x)[k])
            pos = self._corner(xn, near_y, base)
            p.drawText(QRectF(pos.x() - 30, pos.y() - 2, 60, 16), Qt.AlignmentFlag.AlignCenter, f"{value:g}")
        for k, value in (
            (0, self.grid_y[0]),
            (len(self.grid_y) // 2, self.grid_y[len(self.grid_y) // 2]),
            (-1, self.grid_y[-1]),
        ):
            yn = float(self._norm(self.grid_y)[k])
            pos = self._corner(near_x, yn, base)
            p.drawText(QRectF(pos.x() - 30, pos.y() - 2, 60, 16), Qt.AlignmentFlag.AlignCenter, f"{value:g}")

    def _caption(self, p: QPainter, t: Any) -> None:
        """The axes' names under the view: which way is which."""
        if self.names[0] or self.names[1]:
            small = QFont(self.font())
            small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
            p.setFont(small)
            p.setPen(QColor(t.text_secondary))
            text = f"rows: {self.names[0] or 'x'}   ·   columns: {self.names[1] or 'y'}"
            p.drawText(QRectF(8, self.height() - 22, self.width() - 70, 18), Qt.AlignmentFlag.AlignLeft, text)

    def _legend(self, p: QPainter, t: Any, zlo: float, zhi: float) -> None:
        """A colour bar on the right with the lowest and highest value."""
        r = QRectF(self.width() - 52, 24, 12, max(40.0, self.height() - 60))
        steps = 40
        for k in range(steps):
            frac = 1 - k / (steps - 1)
            p.fillRect(QRectF(r.left(), r.top() + r.height() * k / steps, r.width(), r.height() / steps + 1),
                       self._cmap.mapToQColor(frac))  # fmt: skip
        p.setPen(QColor(t.text_muted))
        p.drawText(QRectF(r.right() + 3, r.top() - 6, 40, 14), Qt.AlignmentFlag.AlignLeft, f"{zhi:.4g}")
        p.drawText(QRectF(r.right() + 3, r.bottom() - 8, 40, 14), Qt.AlignmentFlag.AlignLeft, f"{zlo:.4g}")
        if self.names[2]:
            p.save()
            p.translate(r.left() - 4, r.center().y())
            p.rotate(-90)
            p.drawText(QRectF(-80, -14, 160, 14), Qt.AlignmentFlag.AlignCenter, self.names[2])
            p.restore()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event: Any) -> None:
        self._drag = event.position()
        self._moved = False

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag is None:
            return
        d = event.position() - self._drag
        if abs(d.x()) + abs(d.y()) > 2:
            self._moved = True
        self.turn(d.x() * 0.5, -d.y() * 0.3)
        self._drag = event.position()

    def mouseReleaseEvent(self, event: Any) -> None:
        if self._drag is not None and not self._moved:
            self.click(event.position())
        self._drag = None

    def mouseDoubleClickEvent(self, event: Any) -> None:
        self.azimuth, self.elevation = AZIMUTH, ELEVATION
        self.update()

    def turn(self, azimuth: float, elevation: float) -> None:
        """Turn the view by these degrees (the elevation stays between 0 and 90)."""
        self.azimuth = (self.azimuth + azimuth + 180) % 360 - 180
        self.elevation = min(90.0, max(0.0, self.elevation + elevation))
        self.update()

    def click(self, pos: QPointF) -> tuple[int, int] | None:
        """Select the map point nearest to *pos* (within 20 px)."""
        if not len(self._points) or self.z.ndim != 2:
            return None
        d = np.hypot(self._points[:, 0] - pos.x(), self._points[:, 1] - pos.y())
        k = int(np.argmin(d))
        if d[k] > 20:
            return None
        i, j = divmod(k, self.z.shape[1])
        self.select(i, j)
        self.cell_clicked.emit(i, j)
        return i, j
