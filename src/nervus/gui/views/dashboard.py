"""The dashboard widget: a grid of instruments (gauge, bar, number, lamp, state) showing the latest values of a
recording, in the OBD recorder and the Calibration window. The layout is a :class:`nervus.dashboard.Dashboard`."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nervus.dashboard import ALARM, KIND_NAMES, KINDS, WARNING, Dashboard, Instrument, suggest, suggest_dashboard
from nervus.gui.theme import current_theme

SWEEP = 240.0
"""Degrees of a gauge's scale, from lower left round to lower right."""


def _nice_ticks(lo: float, hi: float, count: int = 6) -> list[float]:
    """About *count* round numbers from *lo* to *hi* (for a gauge's scale)."""
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    first = math.ceil(lo / step) * step
    return [first + k * step for k in range(int((hi - first) / step + 1e-9) + 1)]


class InstrumentWidget(QWidget):
    """One instrument, painted; double-click to change it, right-click for more."""

    edit_requested = Signal(object)
    menu_requested = Signal(object, object)  # self, global position

    def __init__(self, instrument: Instrument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.instrument = instrument
        self.value: float | None = None
        self.peak: float | None = None
        """The highest value since the dashboard was reset (shown on gauges and bars)."""
        self.setMinimumSize(170, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip(f"{instrument.signal}: double-click to change it, right-click for more")

    def sizeHint(self) -> QSize:
        return QSize(220, 200)

    def set_value(self, value: float | None) -> None:
        if value is not None and math.isfinite(value):
            self.peak = value if self.peak is None else max(self.peak, value)
        self.value = value
        self.update()

    def mouseDoubleClickEvent(self, event: Any) -> None:
        self.edit_requested.emit(self)
        event.ignore()  # on to the window too: full screen, a double-click closes it

    def contextMenuEvent(self, event: Any) -> None:
        self.menu_requested.emit(self, event.globalPos())

    # ------------------------------------------------------------------ painting

    def _status_color(self) -> QColor | None:
        t = current_theme()
        level = self.instrument.level(self.value)
        return QColor(t.error) if level == ALARM else QColor(t.warning) if level == WARNING else None

    def paintEvent(self, event: Any) -> None:
        t = current_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        status = self._status_color()
        p.setPen(QPen(status if status is not None else QColor(t.border), 2 if status is not None else 1))
        p.setBrush(QColor(t.panel))
        p.drawRoundedRect(r, 8, 8)
        inst = self.instrument
        title_font = QFont(self.font())
        title_font.setPointSizeF(max(8.0, self.font().pointSizeF()))
        p.setFont(title_font)
        p.setPen(QColor(t.text_secondary))
        head = inst.label + (f" [{inst.unit}]" if inst.unit and inst.kind not in ("lamp", "state") else "")
        p.drawText(r.adjusted(10, 6, -10, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                   p.fontMetrics().elidedText(head, Qt.TextElideMode.ElideRight, int(r.width() - 20)))  # fmt: skip
        body = r.adjusted(10, 28, -10, -10)
        draw = {"gauge": self._gauge, "bar": self._bar, "number": self._number, "lamp": self._lamp,
                "state": self._state}[inst.kind]  # fmt: skip
        draw(p, body, status)
        p.end()

    def _value_text(self, p: QPainter, rect: QRectF, size: float, status: QColor | None) -> None:
        t = current_theme()
        font = QFont(self.font())
        font.setPointSizeF(size)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(t.text))  # the value stays in text colour; the frame and the marks carry the status
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.instrument.text(self.value))

    def _gauge(self, p: QPainter, body: QRectF, status: QColor | None) -> None:
        """A 240° dial: the value fills the ring (amber or red past a limit), the warning and alarm zones are a
        thin band outside it, the scale's numbers inside, a needle, and the value in large digits below."""
        t = current_theme()
        inst = self.instrument
        radius = max(20.0, min(body.width() / 2 - 8, (body.height() - 12) / 1.95))
        centre = QPointF(body.center().x(), body.top() + radius + 8)
        start = 90 + SWEEP / 2  # Qt angles: counter-clockwise from 3 o'clock

        def angle(frac: float) -> float:
            return start - frac * SWEEP

        def at(rad: float, frac: float) -> QPointF:
            a = math.radians(angle(frac))
            return QPointF(centre.x() + math.cos(a) * rad, centre.y() - math.sin(a) * rad)

        def ring(rad: float) -> QRectF:
            return QRectF(centre.x() - rad, centre.y() - rad, 2 * rad, 2 * rad)

        width = max(5.0, radius * 0.11)
        main = radius - width / 2
        pen = QPen(QColor(t.plot_grid), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.drawArc(ring(main), int(start * 16), int(-SWEEP * 16))
        frac = inst.fraction(self.value)
        has_value = self.value is not None and math.isfinite(self.value)
        if has_value and frac > 0:
            pen.setColor(status if status is not None else QColor(t.accent))
            p.setPen(pen)
            p.drawArc(ring(main), int(start * 16), int(-frac * SWEEP * 16))
        band = QPen(QColor(t.warning), max(2.0, width * 0.35), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        downward = inst.warn is not None and inst.alarm is not None and inst.alarm < inst.warn
        for limit, colour, other in ((inst.warn, t.warning, inst.alarm), (inst.alarm, t.error, None)):
            if limit is None:
                continue
            a = inst.fraction(limit)
            b = 1.0 if not downward else 0.0
            if other is not None:  # the warning zone ends where the alarm zone begins
                b = inst.fraction(other)
            lo, hi = sorted((a, b))
            band.setColor(QColor(colour))
            p.setPen(band)
            p.drawArc(ring(radius + width * 0.45), int(angle(lo) * 16), int(-(hi - lo) * SWEEP * 16))
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, min(11.0, radius / 8)))
        p.setFont(small)
        for tick in _nice_ticks(inst.lo, inst.hi, 5):
            f = inst.fraction(tick)
            p.setPen(QPen(QColor(t.text_muted), 1.5))
            p.drawLine(at(radius - width - 1, f), at(radius - width - 6, f))
            label = f"{tick:g}" if abs(tick) < 10000 else f"{tick / 1000:g}k"
            c = at(radius - width - 6 - p.fontMetrics().height() * 0.9, f)
            p.drawText(QRectF(c.x() - 24, c.y() - 8, 48, 16), Qt.AlignmentFlag.AlignCenter, label)
        if self.peak is not None:  # a small mark at the highest value
            p.setPen(QPen(QColor(t.text_secondary), 2))
            p.drawLine(at(radius + 1, inst.fraction(self.peak)), at(radius - width - 1, inst.fraction(self.peak)))
        if has_value:  # the needle
            p.setPen(QPen(QColor(t.text), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(centre, at(radius - width * 1.6, frac))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.text))
            p.drawEllipse(centre, 4, 4)
        below = QRectF(body.left(), centre.y() + radius * 0.5, body.width(), radius * 0.5)  # in the dial's gap
        self._value_text(p, below, max(11.0, min(26.0, radius / 4.4)), status)

    def _bar(self, p: QPainter, body: QRectF, status: QColor | None) -> None:
        t = current_theme()
        inst = self.instrument
        self._value_text(p, QRectF(body.left(), body.top(), body.width(), body.height() * 0.5),
                         max(14.0, min(body.height() / 4, body.width() / 7)), status)  # fmt: skip
        track = QRectF(body.left() + 4, body.top() + body.height() * 0.58, body.width() - 8, 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.plot_grid))
        p.drawRoundedRect(track, 4, 4)
        frac = inst.fraction(self.value)
        if frac > 0:
            p.setBrush(status if status is not None else QColor(t.accent))
            p.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * frac, track.height()), 4, 4)
        for limit, colour in ((inst.warn, t.warning), (inst.alarm, t.error)):
            if limit is not None:
                x = track.left() + track.width() * inst.fraction(limit)
                p.setPen(QPen(QColor(colour), 2))
                p.drawLine(QPointF(x, track.top() - 4), QPointF(x, track.bottom() + 4))
        if self.peak is not None:
            x = track.left() + track.width() * inst.fraction(self.peak)
            p.setPen(QPen(QColor(t.text_secondary), 2))
            p.drawLine(QPointF(x, track.top()), QPointF(x, track.bottom()))
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
        p.setFont(small)
        p.setPen(QColor(t.text_muted))
        under = QRectF(track.left(), track.bottom() + 4, track.width(), 16)
        p.drawText(under, Qt.AlignmentFlag.AlignLeft, f"{inst.lo:g}")
        p.drawText(under, Qt.AlignmentFlag.AlignRight, f"{inst.hi:g}")

    def _number(self, p: QPainter, body: QRectF, status: QColor | None) -> None:
        self._value_text(p, body, max(16.0, min(body.height() / 2.6, body.width() / 6)), status)

    def _lamp(self, p: QPainter, body: QRectF, status: QColor | None) -> None:
        t = current_theme()
        on = self.value is not None and math.isfinite(self.value) and self.value != 0
        d = min(body.width(), body.height() * 0.62) * 0.7
        lamp = QRectF(body.center().x() - d / 2, body.top() + 4, d, d)
        colour = status if status is not None else QColor(t.accent)
        p.setPen(QPen(QColor(t.border), 1.5))
        p.setBrush(colour if on else QColor(t.plot_grid))
        p.drawEllipse(lamp)
        self._value_text(p, QRectF(body.left(), lamp.bottom() + 2, body.width(), body.bottom() - lamp.bottom() - 2),
                         max(11.0, d / 5), status)  # fmt: skip

    def _state(self, p: QPainter, body: QRectF, status: QColor | None) -> None:
        t = current_theme()
        pill = QRectF(body.left() + 8, body.center().y() - 22, body.width() - 16, 44)
        path = QPainterPath()
        path.addRoundedRect(pill, 22, 22)
        p.fillPath(path, status if status is not None else QColor(t.accent_soft))
        self._value_text(p, pill, max(12.0, min(pill.height() / 2.4, pill.width() / 9)), status)


class InstrumentDialog(QDialog):
    """Choose an instrument's signal, kind, range, limits and text."""

    def __init__(self, signals: list[tuple[str, str]], instrument: Instrument | None = None,
                 parent: QWidget | None = None) -> None:  # fmt: skip
        super().__init__(parent)
        self.setWindowTitle("Instrument")
        self.units = dict(signals)
        inst = instrument or (suggest(*signals[0]) if signals else Instrument(""))
        self.signal = QComboBox()
        self.signal.setEditable(True)
        self.signal.addItems([n for n, _u in signals])
        self.signal.setCurrentText(inst.signal)
        self.kind = QComboBox()
        for k in KINDS:
            self.kind.addItem(KIND_NAMES[k], k)
        self.kind.setCurrentIndex(KINDS.index(inst.kind))
        self.title = QLineEdit(inst.title)
        self.title.setPlaceholderText("the signal's name")
        self.unit = QLineEdit(inst.unit)
        self.lo, self.hi, self.warn, self.alarm = (self._spin(v) for v in (inst.lo, inst.hi, inst.warn or 0.0,
                                                                           inst.alarm or 0.0))  # fmt: skip
        self.use_warn = QCheckBox("warning from")
        self.use_warn.setChecked(inst.warn is not None)
        self.use_alarm = QCheckBox("alarm from")
        self.use_alarm.setChecked(inst.alarm is not None)
        self.decimals = QSpinBox()
        self.decimals.setRange(0, 6)
        self.decimals.setValue(inst.decimals)
        self.states = QLineEdit(", ".join(f"{k}={v}" for k, v in inst.states.items()))
        self.states.setPlaceholderText("0=off, 1=idle, 2=running")
        self.signal.currentTextChanged.connect(self._signal_changed)
        form = QFormLayout(self)
        form.addRow("Signal", self.signal)
        form.addRow("Shown as", self.kind)
        form.addRow("Title", self.title)
        form.addRow("Unit", self.unit)
        rng = QHBoxLayout()
        rng.addWidget(self.lo)
        rng.addWidget(QLabel("to"))
        rng.addWidget(self.hi)
        form.addRow("Range", rng)
        for check, spin in ((self.use_warn, self.warn), (self.use_alarm, self.alarm)):
            row = QHBoxLayout()
            row.addWidget(check)
            row.addWidget(spin, 1)
            form.addRow("", row)
        form.addRow("", QLabel("<small>An alarm below the warning counts downward (a low battery).</small>"))
        form.addRow("Decimals", self.decimals)
        form.addRow("States", self.states)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    @staticmethod
    def _spin(value: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(-1e9, 1e9)
        s.setDecimals(3)
        s.setValue(value)
        return s

    def _signal_changed(self, name: str) -> None:
        """A new signal: take its suggested instrument (the user can change it)."""
        if name in self.units:
            s = suggest(name, self.units[name])
            self.kind.setCurrentIndex(KINDS.index(s.kind))
            self.unit.setText(s.unit)
            self.lo.setValue(s.lo)
            self.hi.setValue(s.hi)
            self.use_warn.setChecked(s.warn is not None)
            self.use_alarm.setChecked(s.alarm is not None)
            self.warn.setValue(s.warn or 0.0)
            self.alarm.setValue(s.alarm or 0.0)
            self.decimals.setValue(s.decimals)

    def instrument(self) -> Instrument:
        states: dict[int, str] = {}
        for part in self.states.text().split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    states[int(float(k.strip()))] = v.strip()
                except ValueError:
                    continue
        return Instrument(self.signal.currentText().strip(), str(self.kind.currentData()), self.title.text().strip(),
                          self.unit.text().strip(), self.lo.value(), self.hi.value(),
                          self.warn.value() if self.use_warn.isChecked() else None,
                          self.alarm.value() if self.use_alarm.isChecked() else None, self.decimals.value(), states)  # fmt: skip


class DashboardWidget(QWidget):
    """Instruments in a grid, with buttons to add them, change the columns, reset the peaks and open or save the
    layout. Give it the signals that can be shown (:meth:`set_signals`) and the latest values (:meth:`set_values`)."""

    changed = Signal()
    alarm_raised = Signal(str)
    """A signal's instrument has just crossed its alarm limit."""

    def __init__(self, parent: QWidget | None = None, hud: bool = False) -> None:
        super().__init__(parent)
        self.hud = hud
        """Full screen: no buttons, the instruments fill the screen."""
        self.hud_window: QWidget | None = None
        self._alarmed: set[str] = set()
        self.dashboard = Dashboard()
        self.available: list[tuple[str, str]] = []
        self.suggest_from: Callable[[], list[tuple[str, str]]] | None = None
        """What *Suggest* makes instruments for (default: every available signal)."""
        self.widgets: list[InstrumentWidget] = []
        self._values: dict[str, float] = {}
        add = QPushButton("+ Instrument")
        add.setToolTip("Show another signal (as a gauge, bar, number, lamp or state)")
        add.clicked.connect(lambda: self.add_instrument())
        auto = QPushButton("Suggest")
        auto.setToolTip("A dashboard with an instrument for every signal being recorded")
        auto.clicked.connect(self.suggest)
        reset = QPushButton("Reset peaks")
        reset.setToolTip("Forget the highest values marked on the gauges and bars")
        reset.clicked.connect(self.reset_peaks)
        self.columns = QSpinBox()
        self.columns.setRange(1, 8)
        self.columns.setValue(self.dashboard.columns)
        self.columns.setPrefix("columns: ")
        self.columns.valueChanged.connect(self._columns_changed)
        open_button = QPushButton("Open…")
        open_button.clicked.connect(self._open)
        save_button = QPushButton("Save…")
        save_button.clicked.connect(self._save)
        full = QPushButton("Full screen")
        full.setToolTip("The instruments alone, as large as the screen (a HUD for the car); Esc or a double-click "
                        "closes it")  # fmt: skip
        full.clicked.connect(lambda: self.show_full_screen())
        self.sound = QCheckBox("Sound on alarms")
        self.sound.setToolTip("A beep when an instrument crosses its alarm limit")
        bar_host = QWidget()
        bar = QHBoxLayout(bar_host)
        bar.setContentsMargins(0, 0, 0, 0)
        for w in (add, auto, reset, self.columns):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.sound)
        for b in (full, open_button, save_button):
            bar.addWidget(b)
        bar_host.setVisible(not hud)
        self.hint = QLabel("No instruments yet: press <b>Suggest</b> for one per recorded signal, or "
                           "<b>+ Instrument</b>.")  # fmt: skip
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setStyleSheet(f"color: {current_theme().text_secondary}")
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self.grid_host)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(bar_host)
        layout.addWidget(self.hint)
        layout.addWidget(scroll, 1)
        self.rebuild()

    # ------------------------------------------------------------------ content

    def set_signals(self, signals: list[tuple[str, str]]) -> None:
        """The (name, unit) of the signals that can be shown."""
        self.available = list(signals)

    def set_dashboard(self, dashboard: Dashboard) -> None:
        self.dashboard = dashboard
        self.columns.blockSignals(True)
        self.columns.setValue(dashboard.columns)
        self.columns.blockSignals(False)
        self.rebuild()

    def suggest(self) -> None:
        signals = self.suggest_from() if self.suggest_from is not None else self.available
        if not signals:
            self.hint.setText("Choose what to record first: the dashboard suggests an instrument for each.")
            return
        self.set_dashboard(suggest_dashboard(signals, self.dashboard.title))
        self.changed.emit()

    def rebuild(self) -> None:
        for w in self.widgets:
            self.grid.removeWidget(w)
            w.deleteLater()
        self.widgets = []
        cols = max(1, self.dashboard.columns)
        for k, inst in enumerate(self.dashboard.instruments):
            w = InstrumentWidget(inst)
            if not self.hud:  # full screen: a double-click closes the window instead
                w.edit_requested.connect(self.edit_instrument)
                w.menu_requested.connect(self._menu)
            w.set_value(self._values.get(inst.signal))
            w.peak = None
            self.grid.addWidget(w, k // cols, k % cols)
            self.widgets.append(w)
        for c in range(8):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        rows = (len(self.widgets) + cols - 1) // cols
        for r in range(rows + 8):  # the instruments keep their height; the room below stays empty
            self.grid.setRowStretch(r, (1 if r < rows else 0) if self.hud else (1 if r == rows else 0))
        self.hint.setVisible(not self.widgets)

    def set_values(self, values: Mapping[str, float]) -> None:
        """The latest values, by signal name (others keep theirs)."""
        self._values.update(values)
        for w in self.widgets:
            if w.instrument.signal in values:
                w.set_value(values[w.instrument.signal])
                name = w.instrument.signal
                value = values[name]
                alarm = w.instrument.level(value if math.isfinite(value) else None) == ALARM
                if alarm and name not in self._alarmed:
                    self._alarmed.add(name)
                    self.alarm_raised.emit(name)
                    if self.sound.isChecked():
                        QApplication.beep()
                elif not alarm:
                    self._alarmed.discard(name)
        hud = self.hud_window
        if hud is not None and hud.isVisible():
            hud.dashboard_widget.set_values(values)  # type: ignore[attr-defined]

    def show_full_screen(self, full: bool = True) -> QWidget:
        """The instruments in a window of their own, full screen (*full* False: a normal window, for tests)."""
        if self.hud_window is None:
            self.hud_window = HudWindow(self)
        hud: Any = self.hud_window
        hud.dashboard_widget.set_dashboard(self.dashboard)
        hud.dashboard_widget.set_values(self._values)
        if full:
            hud.showFullScreen()
        else:
            hud.show()
        return hud

    def reset_peaks(self) -> None:
        for w in self.widgets:
            w.peak = None
            w.update()

    # ------------------------------------------------------------------ editing

    def add_instrument(self, instrument: Instrument | None = None) -> Instrument | None:
        if instrument is None:
            used = {i.signal for i in self.dashboard.instruments}
            free = [s for s in self.available if s[0] not in used] or self.available
            dlg = InstrumentDialog(free, None, self)
            if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.instrument().signal:
                return None
            instrument = dlg.instrument()
        self.dashboard.instruments.append(instrument)
        self.rebuild()
        self.changed.emit()
        return instrument

    def edit_instrument(self, widget: InstrumentWidget) -> None:
        dlg = InstrumentDialog(self.available or [(widget.instrument.signal, widget.instrument.unit)],
                               widget.instrument, self)  # fmt: skip
        if dlg.exec() == QDialog.DialogCode.Accepted:
            k = self.widgets.index(widget)
            self.dashboard.instruments[k] = dlg.instrument()
            self.rebuild()
            self.changed.emit()

    def remove_instrument(self, index: int) -> None:
        del self.dashboard.instruments[index]
        self.rebuild()
        self.changed.emit()

    def move_instrument(self, index: int, step: int) -> None:
        j = index + step
        items = self.dashboard.instruments
        if 0 <= j < len(items):
            items[index], items[j] = items[j], items[index]
            self.rebuild()
            self.changed.emit()

    def _menu(self, widget: InstrumentWidget, pos: Any) -> None:
        k = self.widgets.index(widget)
        menu = QMenu(self)
        menu.addAction("Change…").triggered.connect(lambda: self.edit_instrument(widget))
        show_as = menu.addMenu("Show as")
        for kind in KINDS:
            act = show_as.addAction(KIND_NAMES[kind])
            act.setCheckable(True)
            act.setChecked(widget.instrument.kind == kind)
            act.triggered.connect(lambda _c=False, kind=kind: self._set_kind(k, kind))
        menu.addAction("Move earlier").triggered.connect(lambda: self.move_instrument(k, -1))
        menu.addAction("Move later").triggered.connect(lambda: self.move_instrument(k, 1))
        menu.addSeparator()
        menu.addAction("Remove").triggered.connect(lambda: self.remove_instrument(k))
        menu.exec(pos)

    def _set_kind(self, index: int, kind: str) -> None:
        self.dashboard.instruments[index].kind = kind
        self.rebuild()
        self.changed.emit()

    def _columns_changed(self, n: int) -> None:
        self.dashboard.columns = n
        self.rebuild()
        self.changed.emit()

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open a dashboard", "", "Dashboards (*.nervdash)")
        if path:
            try:
                self.set_dashboard(Dashboard.load(path))
            except ValueError as exc:
                QMessageBox.warning(self, "Open a dashboard", str(exc))

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the dashboard", "dashboard.nervdash",
                                              "Dashboards (*.nervdash)")  # fmt: skip
        if path:
            self.dashboard.save(path)


class HudWindow(QWidget):
    """The dashboard full screen: the same instruments, no buttons; Esc or a double-click closes it."""

    def __init__(self, source: DashboardWidget) -> None:
        super().__init__(source, Qt.WindowType.Window)
        self.setWindowTitle("Dashboard")
        self.dashboard_widget = DashboardWidget(self, hud=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.dashboard_widget)

    def keyPressEvent(self, event: Any) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        self.close()
