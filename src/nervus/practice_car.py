"""A made-up car on a simulated CAN bus, to learn sniffing on before trying a real one (the *Sniffing a car's CAN
bus* tutorial).

Its ECUs send what a real car's do, each message at its own rate: engine speed, the accelerator, wheel speeds,
the gear, the brake light switch, the cruise control, the lights and the seat heating, plus messages that only
count (alive counters) or change by themselves (a steering angle that wobbles). Once a second a scan tool asks
for engine speed and speed, and the engine ECU answers (OBD-II on 7DF/7E8), as Nervus does with *Ask the car*.
You drive it from its panel in the CAN Monitor (interface ``practice``); nothing about it is secret, so the
tutorial can say what is where, but the tutorial finds it as if it were not known.

The layout is invented and belongs to no real car:

========  =====  ===========================================================================
ID        every  contents
========  =====  ===========================================================================
0x110     10 ms  engine: byte 1-2 engine speed (0.25 rpm, Motorola), byte 3 accelerator
                 (0.4 %), byte 7 counter
0x1A0     20 ms  wheel speeds: four 16-bit Intel values, 0.03125 km/h
0x260     10 ms  steering angle: byte 0-1, signed Intel, 0.1°; byte 7 counter
0x2B0     50 ms  gearbox: byte 2 gear (1-6), byte 0 counter (high nibble)
0x3E9     20 ms  brakes: byte 2 bit 4 brake light switch, byte 3 brake pressure (bar)
0x4F1    100 ms  cruise control: byte 0 bit 0 main switch, bit 1 active; byte 1 set speed (km/h)
0x541    200 ms  body: byte 1 bit 2 low beam; byte 3 bits 0-1 driver's seat heating (0-3)
0x5A0    500 ms  odometer: bytes 0-3 (0.1 km), Intel
========  =====  ===========================================================================
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

CHANNEL = "nervus_practice_car"
"""The python-can ``virtual`` channel the car sends on."""
RATIOS = (125.0, 65.0, 42.0, 32.0, 26.0, 21.0)
"""Engine rpm per km/h in gears 1 to 6 (a 1.6 l diesel's, roughly)."""
UP = (15.0, 30.0, 50.0, 70.0, 95.0)
"""The speeds [km/h] at which the automatic gearbox shifts up."""
IDLE = 800.0


@dataclass
class PracticeCar:
    """The car's state, what the driver does, and the frames its ECUs send (:meth:`frames`)."""

    pedal: float = 0.0
    """Accelerator, 0..100 %."""
    brake: bool = False
    cruise_main: bool = False
    cruise_active: bool = False
    set_speed: float = 0.0
    low_beam: bool = False
    seat_heat: int = 0
    """0 off, 1-3."""
    speed: float = 0.0
    """km/h"""
    t: float = 0.0
    odometer: float = 12345.6
    _k: int = 0
    _rng: Any = field(default_factory=lambda: np.random.default_rng(7))

    # ----------------------------------------------------------------------------- the driver

    def cruise_switch(self) -> None:
        """The main switch on the steering wheel: on (ready) or off."""
        self.cruise_main = not self.cruise_main
        self.cruise_active = False

    def cruise_set(self) -> None:
        """SET: hold the speed now (above 30 km/h, with the main switch on)."""
        if self.cruise_main and self.speed >= 30.0:
            self.cruise_active, self.set_speed = True, round(self.speed)

    def press_brake(self, on: bool) -> None:
        self.brake = on
        if on:
            self.cruise_active = False  # braking cancels the cruise control

    def seat_button(self) -> None:
        self.seat_heat = (self.seat_heat + 1) % 4

    # ----------------------------------------------------------------------------- the car

    @property
    def gear(self) -> int:
        return 1 + sum(self.speed >= s for s in UP)

    @property
    def rpm(self) -> float:
        return max(IDLE + 6.0 * self.pedal * (self.speed < 3.0), self.speed * RATIOS[self.gear - 1])

    def step(self, dt: float) -> None:
        drive = self.pedal
        if self.cruise_active:  # the cruise control works the throttle itself
            hold = (0.0004 * self.set_speed**2 + 0.3) / 0.09  # what holds the set speed against the drag
            drive = float(np.clip(hold + 8.0 * (self.set_speed - self.speed), 0.0, 100.0))
        accel = 0.09 * drive - 0.0004 * self.speed**2 - 0.3 - (12.0 if self.brake else 0.0)  # km/h per s
        self.speed = max(0.0, self.speed + accel * dt * 3.6)
        self.odometer += self.speed * dt / 3600.0
        self.t += dt

    def frames(self) -> list[tuple[int, bytes]]:
        """What is sent in this 10 ms tick: (identifier, data)."""
        k = self._k
        self._k += 1
        out: list[tuple[int, bytes]] = []
        raw = int(self.rpm / 0.25)
        pedal = self.pedal if not self.cruise_active else 0.0
        out.append((0x110, bytes([0, raw >> 8 & 0xFF, raw & 0xFF, int(pedal / 0.4), 0, 0, 0, k & 0xFF])))
        angle = int((2.0 * np.sin(0.7 * self.t) + self._rng.normal(0, 0.3)) / 0.1) & 0xFFFF
        out.append((0x260, bytes([angle & 0xFF, angle >> 8, 0, 0, 0, 0, 0, (k * 3) & 0xFF])))
        if k % 2 == 0:
            wheels = b"".join(int(max(0.0, self.speed + d) / 0.03125).to_bytes(2, "little")
                              for d in (0.0, 0.1, -0.05, 0.05))  # fmt: skip
            out.append((0x1A0, wheels))
            pressure = int(35 + self._rng.integers(0, 4)) if self.brake else 0
            out.append((0x3E9, bytes([0x12, 0x34, 0x10 if self.brake else 0, pressure, 0, 0, 0, 0])))
        if k % 5 == 0:
            out.append((0x2B0, bytes([(k // 5 % 16) << 4, 0, self.gear, 0, 0, 0, 0, 0])))
        if k % 10 == 0:
            flags = (1 if self.cruise_main else 0) | (2 if self.cruise_active else 0)
            out.append((0x4F1, bytes([flags, int(self.set_speed) if self.cruise_active else 0, 0, 0, 0, 0, 0, 0])))
        if k % 20 == 0:
            out.append((0x541, bytes([0, 4 if self.low_beam else 0, 0, self.seat_heat, 0, 0, 0, 0])))
        if k % 50 == 0:
            out.append((0x5A0, int(self.odometer * 10).to_bytes(4, "little") + bytes(4)))
        if k % 100 == 0:  # a scan tool asks for engine speed and speed; the engine ECU answers
            rpm4 = int(self.rpm * 4)
            out += [(0x7DF, bytes([2, 1, 0x0C, 0, 0, 0, 0, 0])),
                    (0x7E8, bytes([4, 0x41, 0x0C, rpm4 >> 8 & 0xFF, rpm4 & 0xFF, 0, 0, 0])),
                    (0x7DF, bytes([2, 1, 0x0D, 0, 0, 0, 0, 0])),
                    (0x7E8, bytes([3, 0x41, 0x0D, min(255, int(self.speed)), 0, 0, 0, 0]))]  # fmt: skip
        return out


class PracticeCarRunner:
    """Drives a :class:`PracticeCar` in real time and sends its frames on the ``virtual`` bus *channel*."""

    def __init__(self, car: PracticeCar | None = None, channel: str = CHANNEL) -> None:
        import can

        self.car = car or PracticeCar()
        self.bus = can.Bus(interface="virtual", channel=channel, receive_own_messages=False)
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="practice-car", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import can

        tick, next_t = 0.01, time.monotonic()
        while not self._stop.is_set():
            with self.lock:
                self.car.step(tick)
                frames = self.car.frames()
            for can_id, data in frames:
                self.bus.send(can.Message(arbitration_id=can_id, data=data, is_extended_id=False))
            next_t += tick
            time.sleep(max(0.0, next_t - time.monotonic()))

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)
        self.bus.shutdown()
