"""Automatic calibration: sweep, fit, optimum, maps from the fit."""

from __future__ import annotations

import numpy as np
import pytest

from nervus.autocal import fit, grid, latin_hypercube, map_values, optimum, sweep


class Engine:
    """A made-up engine on a bench: torque over spark advance, best at 25 degrees, with a little noise."""

    def __init__(self) -> None:
        self.cal = {"advance": 10.0, "afr": 14.7}
        self.rng = np.random.default_rng(1)
        self.writes: list[tuple[str, float]] = []

    def write(self, name: str, value: float) -> None:
        self.cal[name] = value
        self.writes.append((name, value))

    def read(self, name: str) -> float:
        if name in self.cal:
            return self.cal[name]
        a, f = self.cal["advance"], self.cal["afr"]
        return 200 - 0.2 * (a - 25) ** 2 - 3 * (f - 13.2) ** 2 + float(self.rng.normal(0, 0.2))


def test_a_plan() -> None:
    plan = grid({"advance": (10, 40), "afr": (12, 15)}, steps={"advance": 4, "afr": 3})
    assert len(plan) == 12 and plan[0] == {"advance": 10.0, "afr": 12.0} and plan[-1] == {"advance": 40.0, "afr": 15.0}
    lhs = latin_hypercube({"a": (0, 1), "b": (10, 20)}, 10)
    assert len(lhs) == 10 and sorted(int(p["a"] * 10) for p in lhs) == list(range(10))  # each tenth once


def test_sweep_fit_and_the_best_setting() -> None:
    engine = Engine()
    plan = grid({"advance": (10, 40), "afr": (12, 15)}, steps=5)
    waited: list[float] = []
    points = sweep(plan, engine.write, engine.read, ["torque"], settle=0.5, average=0.3, interval=0.1,
                   wait=waited.append)  # fmt: skip
    assert len(points) == 25 and sum(waited) == pytest.approx(25 * (0.5 + 0.3))
    assert engine.cal == {"advance": 10.0, "afr": 14.7}  # put back as it was
    model = fit(points, "torque", degree=2)
    assert model.r2 > 0.99 and model.rmse < 0.5 and "R²" in model.text()
    best, torque = optimum(model, {"advance": (10, 40), "afr": (12, 15)}, goal="max")
    assert best["advance"] == pytest.approx(25, abs=0.5) and best["afr"] == pytest.approx(13.2, abs=0.1)
    assert torque == pytest.approx(200, abs=0.5)
    _at, value = optimum(model, {"advance": (10, 40), "afr": (13.2, 13.2)}, goal="target", target=180)
    assert value == pytest.approx(180, abs=0.5)
    values = map_values(model, "advance", [15, 25, 35], "afr", [12.5, 13.2])
    assert len(values) == 3 and len(values[0]) == 2 and values[1][1] == pytest.approx(200, abs=0.5)


def test_too_few_points_and_stopping() -> None:
    engine = Engine()
    points = sweep(grid({"advance": (10, 40)}, 3), engine.write, engine.read, ["torque"], settle=0, average=0,
                   wait=lambda s: None)  # fmt: skip
    with pytest.raises(ValueError, match="too few"):
        fit(points, "torque", degree=3)
    calls = []
    stopped = sweep(grid({"advance": (10, 40)}, 10), engine.write, engine.read, ["torque"], settle=0, average=0,
                    wait=lambda s: None, stop=lambda: len(calls) >= 2, progress=lambda k, n, p: calls.append(k))  # fmt: skip
    assert len(stopped) == 2
