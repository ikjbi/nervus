"""Automatic calibration: sweep characteristics on the ECU while measuring, fit a model to the results, and find
the best setting or generate a map from the fit (what ETAS ASCMO and AVL CAMEO do, in small)::

    plan = grid({"ECU_P.Kp": (0.5, 3.0), "ECU_P.Ki": (0.0, 2.0)}, steps=5)     # or latin_hypercube(..., n=20)
    points = sweep(plan, write=cal_write, read=cal_value, responses=["ECU_B.error_rms"], settle=1.0, average=2.0)
    model = fit(points, "ECU_B.error_rms", degree=2)
    model.r2, model.rmse                     # how well the model describes the measurements
    best = optimum(model, {"ECU_P.Kp": (0.5, 3.0), "ECU_P.Ki": (0.0, 2.0)}, goal="min")
    values = map_values(model, "rpm", [1000, 2000, 3000], "load", [20, 50, 80])   # values[x][y], for a MAP

*write* sets one characteristic (name, value) and *read* returns a measurement's latest value; with the
Calibration window they are ``cal.write`` and ``cal.value``, so every write is checked against the A2L limits and
logged. Run a sweep only on a bench or a test vehicle that is safe to do so: it changes the ECU's calibration.
"""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

GOALS = ("max", "min", "target")


@dataclass
class Point:
    settings: dict[str, float]
    responses: dict[str, float] = field(default_factory=dict)
    """The mean of each response over the averaging time (NaN if nothing was measured)."""
    spread: dict[str, float] = field(default_factory=dict)
    """The standard deviation of each response over the averaging time: noise, or a point that did not settle."""


def grid(ranges: Mapping[str, tuple[float, float]], steps: int | Mapping[str, int] = 5) -> list[dict[str, float]]:
    """Every combination of evenly spaced values: *steps* per variable (one number, or per name)."""
    axes = []
    for name, (lo, hi) in ranges.items():
        n = steps.get(name, 5) if isinstance(steps, Mapping) else steps
        axes.append([float(v) for v in np.linspace(lo, hi, max(1, int(n)))])
    return [dict(zip(ranges, combo, strict=True)) for combo in itertools.product(*axes)]


def latin_hypercube(ranges: Mapping[str, tuple[float, float]], n: int, seed: int = 0) -> list[dict[str, float]]:
    """*n* points spread over the ranges so that each variable's range is covered evenly (fewer points than a grid
    for three or more variables)."""
    rng = np.random.default_rng(seed)
    columns = []
    for lo, hi in ranges.values():
        cells = (rng.permutation(n) + rng.random(n)) / n
        columns.append(lo + cells * (hi - lo))
    return [{name: float(col[k]) for name, col in zip(ranges, columns, strict=True)} for k in range(n)]


def sweep(plan: Sequence[Mapping[str, float]], write: Callable[[str, float], Any], read: Callable[[str], Any],
          responses: Sequence[str], settle: float = 1.0, average: float = 1.0, interval: float = 0.1,
          wait: Callable[[float], None] = time.sleep, stop: Callable[[], bool] | None = None,
          progress: Callable[[int, int, Point], None] | None = None,
          restore: bool = True) -> list[Point]:  # fmt: skip
    """Set each point of the *plan*, wait *settle* seconds, then read the *responses* every *interval* for
    *average* seconds; returns the points with their means. *wait* is called to let time pass (in a window, one
    that keeps the window responsive); *stop* ends the sweep early. With *restore*, the characteristics get their
    first values back at the end (as they were before, if *read* can read them)."""
    before: dict[str, float] = {}
    if restore and plan:
        for name in plan[0]:
            try:
                value = read(name)
                if isinstance(value, (int, float)):
                    before[name] = float(value)
            except Exception:  # a characteristic the reader cannot read: not restored
                pass
    out: list[Point] = []
    try:
        for k, settings in enumerate(plan):
            if stop is not None and stop():
                break
            for name, value in settings.items():
                write(name, float(value))
            wait(settle)
            samples: dict[str, list[float]] = {r: [] for r in responses}
            for _ in range(max(1, round(average / interval)) if average > 0 else 1):
                for r in responses:
                    value = read(r)
                    if isinstance(value, (int, float)) and np.isfinite(value):
                        samples[r].append(float(value))
                if average > 0:
                    wait(interval)
            point = Point(dict(settings),
                          {r: float(np.mean(v)) if v else float("nan") for r, v in samples.items()},
                          {r: float(np.std(v)) if v else float("nan") for r, v in samples.items()})  # fmt: skip
            out.append(point)
            if progress is not None:
                progress(k + 1, len(plan), point)
    finally:
        _restore(write, before)
    return out


def _restore(write: Callable[[str, float], Any], before: Mapping[str, float]) -> None:
    """Write every characteristic back, even when some fail; then one error names the ones that could not be."""
    failed = []
    for name, value in before.items():
        try:
            write(name, value)
        except Exception as exc:  # the link dropped, a write check refused it: try the others anyway
            failed.append(f"{name} ({exc})")
    if failed:
        raise RuntimeError("could not write back the value from before the sweep: " + "; ".join(failed))


def _terms(n_vars: int, degree: int) -> list[tuple[int, ...]]:
    """The exponents of each term of a full polynomial of *degree* in *n_vars* variables (the constant first)."""
    terms = []
    for total in range(degree + 1):
        for combo in itertools.product(range(total + 1), repeat=n_vars):
            if sum(combo) == total:
                terms.append(combo)
    return terms


@dataclass
class Model:
    """A polynomial fitted to measured points (inputs scaled to -1 … 1 inside, so the coefficients are well
    conditioned)."""

    inputs: list[str]
    response: str
    degree: int
    terms: list[tuple[int, ...]]
    coefficients: np.ndarray
    center: np.ndarray
    scale: np.ndarray
    r2: float = float("nan")
    rmse: float = float("nan")
    n: int = 0

    def _design(self, x: np.ndarray) -> np.ndarray:
        z = (np.atleast_2d(x) - self.center) / self.scale
        return np.column_stack([np.prod(z ** np.array(t), axis=1) for t in self.terms])

    def predict(self, settings: Mapping[str, float] | Sequence[Mapping[str, float]]) -> Any:
        """The modelled response at one point (a float) or several (an array)."""
        many = not isinstance(settings, Mapping)
        rows: list[Mapping[str, float]] = [settings] if isinstance(settings, Mapping) else list(settings)
        x = np.array([[float(r[name]) for name in self.inputs] for r in rows])
        y = self._design(x) @ self.coefficients
        return y if many else float(y[0])

    def text(self) -> str:
        return (f"{self.response} = polynomial of degree {self.degree} in {', '.join(self.inputs)}: "
                f"R² {self.r2:.3f}, RMSE {self.rmse:.4g} over {self.n} points")  # fmt: skip


def fit(points: Sequence[Point], response: str, degree: int = 2, inputs: Sequence[str] | None = None) -> Model:
    """A polynomial of *degree* through the measured points, by least squares. Points without a measured
    response are left out. Raises ``ValueError`` when there are fewer points than the model has terms."""
    inputs = list(inputs or (points[0].settings if points else []))
    rows = [(p.settings, p.responses.get(response, float("nan"))) for p in points]
    rows = [(s, y) for s, y in rows if np.isfinite(y)]
    terms = _terms(len(inputs), degree)
    if len(rows) < len(terms):
        raise ValueError(f"{len(rows)} measured points are too few for a degree-{degree} model in {len(inputs)} "
                         f"variables ({len(terms)} terms): measure more points, or a lower degree")  # fmt: skip
    x = np.array([[float(s[name]) for name in inputs] for s, _y in rows])
    y = np.array([float(v) for _s, v in rows])
    lo, hi = x.min(axis=0), x.max(axis=0)
    center, scale = (lo + hi) / 2, np.where(hi > lo, (hi - lo) / 2, 1.0)
    model = Model(inputs, response, degree, terms, np.zeros(len(terms)), center, scale, n=len(y))
    design = model._design(x)
    model.coefficients = np.linalg.lstsq(design, y, rcond=None)[0]
    residual = y - design @ model.coefficients
    total = float(np.sum((y - y.mean()) ** 2))
    model.r2 = 1.0 - float(np.sum(residual**2)) / total if total > 0 else 1.0
    model.rmse = float(np.sqrt(np.mean(residual**2)))
    return model


def optimum(model: Model, ranges: Mapping[str, tuple[float, float]], goal: str = "max",
            target: float = 0.0, resolution: int = 41) -> tuple[dict[str, float], float]:  # fmt: skip
    """The settings within *ranges* where the model is highest (``max``), lowest (``min``) or nearest *target*,
    found on a fine grid (and refined around the best point); returns (settings, modelled response)."""
    if goal not in GOALS:
        raise ValueError(f"the goal is one of {', '.join(GOALS)}")

    def score(values: np.ndarray) -> np.ndarray:
        return -values if goal == "max" else values if goal == "min" else np.abs(values - target)

    names = list(model.inputs)
    spans = {n: ranges[n] for n in names}
    best: dict[str, float] = {}
    for _round in range(3):
        per_var = max(3, round(resolution ** (1 / len(names))) if len(names) > 2 else resolution)
        cands = grid(spans, per_var)
        values = model.predict(cands)
        k = int(np.argmin(score(np.asarray(values))))
        best = cands[k]
        spans = {n: (max(ranges[n][0], best[n] - (spans[n][1] - spans[n][0]) / per_var),
                     min(ranges[n][1], best[n] + (spans[n][1] - spans[n][0]) / per_var)) for n in names}  # fmt: skip
    return best, float(model.predict(best))


def map_values(model: Model, x_name: str, x_axis: Sequence[float], y_name: str, y_axis: Sequence[float],
               fixed: Mapping[str, float] | None = None) -> list[list[float]]:  # fmt: skip
    """The model over a map's axes: values[i][j] at x_axis[i], y_axis[j] (as the Calibration window writes a MAP),
    with any other inputs at their *fixed* values."""
    fixed = dict(fixed or {})
    missing = [n for n in model.inputs if n not in (x_name, y_name) and n not in fixed]
    if missing:
        raise ValueError(f"give the other inputs a value: {', '.join(missing)}")
    return [[float(model.predict({**fixed, x_name: float(x), y_name: float(y)})) for y in y_axis] for x in x_axis]


def curve_values(model: Model, x_name: str, x_axis: Sequence[float],
                 fixed: Mapping[str, float] | None = None) -> list[float]:  # fmt: skip
    """The model along a curve's axis, with any other inputs at their *fixed* values."""
    fixed = dict(fixed or {})
    return [float(model.predict({**fixed, x_name: float(x)})) for x in x_axis]
