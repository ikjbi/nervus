"""Step response numbers: how fast, how far past and how close a signal follows a step of its setpoint.

>>> info = step_info(t, position, setpoint=reference)
>>> info.overshoot, info.rise_time, info.settling_time, info.error

The step is the largest jump of the setpoint (without one: the response from its first to its last value). The
numbers are taken from the step until the setpoint jumps again, or the end."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from nervus.core.types import Array


@dataclass(frozen=True)
class StepInfo:
    start: float
    """Time of the step."""
    initial: float
    """The response just before the step."""
    target: float
    """Where it should go: the setpoint after the step (the last value without a setpoint)."""
    rise_time: float | None
    """From 10 % to 90 % of the way; None when it never got to 90 %."""
    overshoot: float
    """How far past the target it went, in % of the step (0: not past it)."""
    peak: float
    peak_time: float
    """From the step to the peak."""
    settling_time: float | None
    """From the step until it stays within *band* of the target; None when it is still outside at the end."""
    error: float
    """Target minus the last value: what is left (an I term makes it go to 0)."""
    band: float
    """The settling band, as a fraction of the step (0.02: ±2 %)."""


def _crossing(t: Array, progress: Array, level: float) -> float | None:
    """The first time *progress* reaches *level*, between samples by straight lines."""
    hit = np.flatnonzero(progress >= level)
    if hit.size == 0:
        return None
    k = int(hit[0])
    if k == 0:
        return float(t[0])
    p0, p1 = progress[k - 1], progress[k]
    f = (level - p0) / (p1 - p0) if p1 != p0 else 1.0
    return float(t[k - 1] + f * (t[k] - t[k - 1]))


def step_info(t: Array, y: Array, setpoint: Array | None = None, band: float = 0.02) -> StepInfo | None:
    """The step response numbers of *y* against *setpoint* (see the module docs). None when there is no step
    to measure: a flat setpoint and a response that ends where it began."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    if t.size < 3 or t.size != y.size:
        return None
    end = t.size
    if setpoint is not None and np.asarray(setpoint).size == t.size:
        r = np.asarray(setpoint, dtype=float)
        jumps = np.abs(np.diff(r))
        jumps[~np.isfinite(jumps)] = 0.0
        if jumps.max(initial=0.0) > 0:
            k = int(np.argmax(jumps)) + 1
            later = np.flatnonzero(jumps[k:] > 0)
            if later.size:
                end = k + int(later[0]) + 1
            t0, y0, target = float(t[k]), float(y[k - 1]), float(r[k])
        else:
            k, t0, y0, target = 0, float(t[0]), float(y[0]), float(r[-1])
    else:
        k, t0, y0, target = 0, float(t[0]), float(y[0]), float(y[-1])
    tt, yy = t[k:end], y[k:end]
    ok = np.isfinite(yy)
    tt, yy = tt[ok], yy[ok]
    span = target - y0
    if yy.size < 2 or not np.isfinite(span) or abs(span) <= 1e-12 * max(1.0, abs(target)):
        return None
    progress = (yy - y0) / span
    t10, t90 = _crossing(tt, progress, 0.1), _crossing(tt, progress, 0.9)
    rise = t90 - t10 if t10 is not None and t90 is not None else None
    i = int(np.argmax(progress))
    outside = np.abs(yy - target) > band * abs(span)
    if not outside.any():
        settling: float | None = 0.0
    elif outside[-1]:
        settling = None
    else:
        settling = float(tt[int(np.flatnonzero(outside)[-1]) + 1] - t0)
    return StepInfo(
        start=t0,
        initial=y0,
        target=target,
        rise_time=rise,
        overshoot=max(0.0, float(progress[i]) - 1.0) * 100.0,
        peak=float(yy[i]),
        peak_time=float(tt[i] - t0),
        settling_time=settling,
        error=float(target - yy[-1]),
        band=band,
    )


def is_steplike(y: Array) -> bool:
    """Whether *y* is a setpoint: a few values held, with a few jumps between them (a Step, a pulse)."""
    v = np.asarray(y, dtype=float)
    v = v[np.isfinite(v)]
    if v.size < 2:
        return False
    changes = int(np.count_nonzero(np.diff(v)))
    return 1 <= changes <= 6 and np.unique(v).size <= 7


def pick_signals(series: Sequence[tuple[str, Array]]) -> tuple[str | None, str | None]:
    """(response, setpoint) among a Scope's *series*: the first that looks like a setpoint, and the first other
    one that moves."""
    setpoint = next((name for name, y in series if is_steplike(y)), None)
    response = next(
        (name for name, y in series if name != setpoint and np.ptp(np.nan_to_num(np.asarray(y, float))) > 0), None
    )
    return response, setpoint
