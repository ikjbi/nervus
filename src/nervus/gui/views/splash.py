"""The splash screen shown while Nervus starts (the main window and the block library take a moment to load)."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QShowEvent
from PySide6.QtWidgets import QApplication, QSplashScreen, QWidget

import nervus

WIDTH, HEIGHT = 600, 340
BACKGROUND = ("#0e1726", "#16294a")
ACCENT = "#2dd4bf"
TEXT, MUTED = "#f1f5f9", "#94a3b8"
SHORTEST = 1.0
"""Seconds the splash stays at least, so a fast computer does not just flash it."""


def splash_pixmap(scale: float = 1.0) -> QPixmap:
    """The splash picture: a signal through a network of blocks, the name, the version and what Nervus does."""
    pm = QPixmap(int(WIDTH * scale), int(HEIGHT * scale))
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, WIDTH, HEIGHT)
    grad.setColorAt(0, QColor(BACKGROUND[0]))
    grad.setColorAt(1, QColor(BACKGROUND[1]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, WIDTH, HEIGHT), 14, 14)

    # Blocks joined by wires, faint, on the right
    p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
    p.setBrush(QColor(255, 255, 255, 14))
    blocks = [QRectF(372, 56, 64, 40), QRectF(482, 104, 64, 40), QRectF(392, 156, 64, 40)]
    for r in blocks:
        p.drawRoundedRect(r, 6, 6)
    for a, b in ((0, 1), (2, 1)):
        ra, rb = blocks[a], blocks[b]
        path = QPainterPath(QPointF(ra.right(), ra.center().y()))
        mid = (ra.right() + rb.left()) / 2
        path.cubicTo(QPointF(mid, ra.center().y()), QPointF(mid, rb.center().y()), QPointF(rb.left(), rb.center().y()))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    # The signal: a nerve impulse (a spike) on a sine, in the accent colour, with a dot at its head
    pulse = QPainterPath()
    x0, x1, y0 = 40.0, 560.0, 250.0
    for k in range(261):
        x = x0 + (x1 - x0) * k / 260
        u = (x - 300) / 18
        y = y0 - 10 * math.sin((x - x0) / 34) - 58 * math.exp(-u * u) + 22 * math.exp(-((u - 1.6) ** 2))
        if k == 0:
            pulse.moveTo(x, y)
        else:
            pulse.lineTo(x, y)
    glow = QColor(ACCENT)
    glow.setAlpha(60)
    p.setPen(QPen(glow, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(pulse)
    p.setPen(QPen(QColor(ACCENT), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(pulse)
    head = pulse.currentPosition()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawEllipse(head, 5, 5)

    # The name, the version and the line under it
    title = QFont()
    title.setPixelSize(54)
    title.setWeight(QFont.Weight.Bold)
    p.setFont(title)
    p.setPen(QColor(TEXT))
    p.drawText(QRectF(40, 40, 340, 70), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Nervus")
    small = QFont()
    small.setPixelSize(15)
    p.setFont(small)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(42, 108, 330, 44), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
               "Model, simulate, test and calibrate\nECU software")  # fmt: skip
    tiny = QFont()
    tiny.setPixelSize(12)
    p.setFont(tiny)
    p.drawText(QRectF(42, 160, 300, 20), Qt.AlignmentFlag.AlignLeft, f"Version {nervus.__version__}  ·  MIT licence")
    p.end()
    return pm


class Splash(QSplashScreen):
    """Shows the steps of the start-up (``step``) under the picture, until ``finish(window)`` (but at least
    :data:`SHORTEST` seconds)."""

    def __init__(self) -> None:
        app = QApplication.instance()
        screen = app.primaryScreen() if isinstance(app, QApplication) else None
        scale = screen.devicePixelRatio() if screen is not None else 1.0
        super().__init__(splash_pixmap(scale))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.shown_at = time.monotonic()

    def showEvent(self, event: QShowEvent) -> None:
        self.shown_at = time.monotonic()  # the shortest time counts from here
        super().showEvent(event)

    def step(self, message: str) -> None:
        self.showMessage(f"  {message}", Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, QColor(MUTED))
        QApplication.processEvents()

    def finish(self, window: QWidget) -> None:
        """Closes the splash when *window* is shown, but not before it has been up :data:`SHORTEST` seconds."""
        left = SHORTEST - (time.monotonic() - self.shown_at)
        if left > 0:
            QTimer.singleShot(int(left * 1000), lambda: super(Splash, self).finish(window))
        else:
            super().finish(window)
