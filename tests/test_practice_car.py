"""The practice car of the CAN sniffing tutorial: what the tutorial says is found, is found."""

import numpy as np

from nervus.can_reverse import find_action, fit_signal, obd_references
from nervus.practice_car import PracticeCar


def _drive(car: PracticeCar, seconds: float, frames: list, t0: float, **do) -> float:  # type: ignore[type-arg]
    for name, value in do.items():
        getattr(car, name)(value) if callable(getattr(car, name)) and value is not None else setattr(car, name, value)
    t = t0
    for _ in range(int(seconds / 0.01)):
        car.step(0.01)
        frames += [(t, cid, False, data) for cid, data in car.frames()]
        t += 0.01
    return t


def test_the_tutorials_findings() -> None:
    car, frames = PracticeCar(), []
    t = _drive(car, 8.0, frames, 0.0, pedal=60.0)  # pull away: gears 1, 2 …
    car.pedal = 0.0
    car.press_brake(True)
    t = _drive(car, 6.0, frames, t)  # stop: the brake is then pressed standing still, as on a real car
    car.press_brake(False)
    assert car.speed == 0.0
    quiet = (t, t + 5.0)
    t = _drive(car, 5.0, frames, t)
    car.press_brake(True)
    action = (t, t + 5.0)
    t = _drive(car, 2.0, frames, t)
    car.press_brake(False)
    t = _drive(car, 3.0, frames, t)
    found = find_action(frames, quiet, action)
    assert found[0].label == "3E9 byte 2 bit 4", [c.label for c in found[:5]]

    quiet = (t, t + 5.0)
    t = _drive(car, 5.0, frames, t)
    action = (t, t + 5.0)
    car.cruise_switch()
    t = _drive(car, 1.0, frames, t)
    car.seat_button()
    t = _drive(car, 4.0, frames, t)
    labels = [c.label for c in find_action(frames, quiet, action)][:4]
    assert {"4F1 byte 0 bit 0", "541 byte 3 bit 0"} <= set(labels), labels

    refs = obd_references(frames)
    name = "rpm"
    fits = fit_signal(frames, 0x110, refs[name][0], refs[name][1])
    best = fits[0]
    assert (best.start, best.length, best.little_endian) == (1, 16, False) and best.r2 > 0.999
    assert abs(best.factor - 0.25) < 1e-3
    gears = {f[3][2] for f in frames if f[1] == 0x2B0}
    assert {1, 2, 3} <= gears


def test_cruise_control_holds_and_the_brake_cancels() -> None:
    car, frames = PracticeCar(), []
    _drive(car, 20.0, frames, 0.0, pedal=70.0)
    car.cruise_switch()
    car.cruise_set()
    held = car.set_speed
    car.pedal = 0.0
    _drive(car, 10.0, frames, 0.0)
    assert car.cruise_active and abs(car.speed - held) < 2.0
    car.press_brake(True)
    assert not car.cruise_active
    assert np.isfinite(car.rpm)


def test_cruise_set_is_found_right_after_a_quiet_stretch() -> None:
    """An action at the very start of its stretch (where the quiet one ended) is still found."""
    car, frames = PracticeCar(), []
    t = _drive(car, 25.0, frames, 0.0, pedal=55.0)
    car.pedal = 20.0
    car.cruise_switch()
    t = _drive(car, 5.0, frames, t)
    quiet = (t, t + 5.0)
    t = _drive(car, 5.0, frames, t)
    action = (t, t + 5.0)
    car.cruise_set()
    _drive(car, 5.0, frames, t)
    assert "4F1 byte 0 bit 1" in [c.label for c in find_action(frames, quiet, action)][:3]
