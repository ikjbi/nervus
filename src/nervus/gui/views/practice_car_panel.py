"""The practice car's controls in the CAN Monitor (interface ``practice``): drive the made-up car of
:mod:`nervus.practice_car` and watch its messages change."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSlider


class PracticeCarPanel(QGroupBox):
    def __init__(self, parent: Any = None) -> None:
        super().__init__("Practice car: drive it, and find what changes", parent)
        self.runner: Any = None
        self.pedal = QSlider(Qt.Orientation.Horizontal)
        self.pedal.setRange(0, 100)
        self.pedal.setFixedWidth(140)
        self.pedal.setToolTip("The accelerator, 0 to 100 %")
        self.pedal.valueChanged.connect(lambda v: self._do(lambda car: setattr(car, "pedal", float(v))))
        self.brake = QPushButton("Brake pedal")
        self.brake.setCheckable(True)
        self.brake.setToolTip("Pressed while down (click again to let go); it cancels the cruise control")
        self.brake.toggled.connect(lambda on: self._do(lambda car: car.press_brake(on)))
        self.cruise = QPushButton("Cruise ON/OFF")
        self.cruise.setToolTip("The cruise control's main switch")
        self.cruise.clicked.connect(lambda: self._do(lambda car: car.cruise_switch()))
        self.cruise_set = QPushButton("SET")
        self.cruise_set.setToolTip("Hold the speed now (main switch on, above 30 km/h)")
        self.cruise_set.clicked.connect(lambda: self._do(lambda car: car.cruise_set()))
        self.seat = QPushButton("Seat heating")
        self.seat.setToolTip("Off, 1, 2, 3, off …")
        self.seat.clicked.connect(lambda: self._do(lambda car: car.seat_button()))
        self.lights = QCheckBox("Low beam")
        self.lights.toggled.connect(lambda on: self._do(lambda car: setattr(car, "low_beam", on)))
        self.dash = QLabel("")
        self.dash.setMinimumWidth(330)
        row = QHBoxLayout(self)
        for w in (QLabel("Accelerator"), self.pedal, self.brake, self.cruise, self.cruise_set, self.seat, self.lights,
                  self.dash):  # fmt: skip
            row.addWidget(w)
        row.addStretch(1)
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.refresh)
        self.hide()

    def _do(self, action: Any) -> None:
        if self.runner is not None:
            with self.runner.lock:
                action(self.runner.car)
            self.refresh()

    def start(self) -> Any:
        """Start the car; returns the bus to listen on."""
        import can

        from nervus.practice_car import CHANNEL, PracticeCarRunner

        self.stop()
        self.runner = PracticeCarRunner()
        self.pedal.setValue(0)
        for b in (self.brake, self.lights):
            b.setChecked(False)
        self.show()
        self.timer.start()
        return can.Bus(interface="virtual", channel=CHANNEL)

    def stop(self) -> None:
        self.timer.stop()
        if self.runner is not None:
            self.runner.stop()
            self.runner = None
        self.hide()

    def refresh(self) -> None:
        if self.runner is None:
            return
        car = self.runner.car
        cruise = "off" if not car.cruise_main else f"holds {car.set_speed:.0f} km/h" if car.cruise_active else "ready"
        heat = f"seat heating {car.seat_heat}" if car.seat_heat else "seat heating off"
        self.dash.setText(f"{car.speed:.1f} km/h · gear {car.gear} · {car.rpm:.0f} rpm · cruise {cruise} · {heat}")
