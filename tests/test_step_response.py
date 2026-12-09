"""Step response numbers against a second-order system, whose overshoot and peak time are known exactly."""

import math

import numpy as np
import pytest

from nervus.step_response import is_steplike, pick_signals, step_info


def _second_order(zeta: float, t: np.ndarray) -> np.ndarray:
    wd = math.sqrt(1 - zeta**2)
    return 1 - np.exp(-zeta * t) / wd * np.sin(wd * t + math.acos(zeta))


def test_a_second_order_step() -> None:
    t = np.linspace(0, 30, 30001)
    step_at = 1.0
    r = np.where(t >= step_at, 2.0, 0.0)
    y = np.where(t >= step_at, 2 * _second_order(0.5, np.maximum(t - step_at, 0)), 0.0)
    info = step_info(t, y, r)
    assert info is not None
    assert info.start == pytest.approx(step_at, abs=1e-3)
    assert info.target == 2.0 and info.initial == 0.0
    assert info.overshoot == pytest.approx(100 * math.exp(-math.pi * 0.5 / math.sqrt(0.75)), abs=0.05)  # 16.3 %
    assert info.peak_time == pytest.approx(math.pi / math.sqrt(0.75), abs=0.01)
    assert info.rise_time == pytest.approx(1.64, abs=0.02)
    assert info.settling_time == pytest.approx(8.0, abs=0.5)  # about 4 / (zeta * wn)
    assert info.error == pytest.approx(0.0, abs=1e-4)
    wider = step_info(t, y, r, band=0.05)
    assert wider is not None and wider.settling_time is not None and wider.settling_time < info.settling_time


def test_not_settled_error_and_no_step() -> None:
    t = np.linspace(0, 5, 501)
    r = np.where(t >= 1, 1.0, 0.0)
    slow = np.where(t >= 1, 0.8 * (1 - np.exp(-(t - 1))), 0.0)  # ends at 0.8 * (1 - e^-4)
    info = step_info(t, slow, r)
    assert info is not None
    assert info.overshoot == 0.0 and info.settling_time is None
    assert info.error == pytest.approx(1 - slow[-1])
    assert step_info(t, np.zeros_like(t), np.zeros_like(t)) is None
    no_setpoint = step_info(t, slow)  # from the first value to the last
    assert no_setpoint is not None and no_setpoint.target == slow[-1]


def test_finding_the_response_and_the_setpoint() -> None:
    t = np.linspace(0, 1, 101)
    ref = np.where(t > 0.5, 1.0, 0.0)
    pos = np.sin(t)
    assert is_steplike(ref) and not is_steplike(pos) and not is_steplike(np.zeros(5))
    assert pick_signals([("reference", ref), ("position", pos), ("u", np.cos(t))]) == ("position", "reference")
    assert pick_signals([("position", pos)]) == ("position", None)
