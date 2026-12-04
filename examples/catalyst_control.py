"""The catalyst's oxygen storage and the second lambda sensor: why the sensor after the catalyst trims the one
before it.

A three-way catalyst stores oxygen (ceria in its coating): when the mixture is lean it takes up the extra oxygen,
when rich it gives it back to burn the CO and HC. As long as it is neither full nor empty, the gas that leaves it
is clean and at lambda = 1, whatever small swings come in. Full, NOx gets through (a *lean breakthrough*); empty,
CO and HC do (a *rich breakthrough*).

The ECU has two sensors:

* the **wideband sensor before the catalyst** for the fast inner loop (a PI on its lambda, as in the *Lambda
  control and fuel trims* tutorial);
* a **switching sensor after the catalyst**, which shows how full the oxygen storage is: about 0.6 V half full,
  towards 0.85 V empty (rich), towards 0.1 V full (lean).

The slow **outer loop** moves the inner loop's lambda target by a few tenths of a percent so the storage stays
about half full. It catches what the inner loop cannot: the front sensor ages and reads wrong. At 20 s it starts to
read 1 % lean (``sensor_offset``): the inner loop then runs the engine 1 % rich without knowing. Without the outer
loop (``Kp_outer = Ki_outer = 0``) the storage empties within half a minute and CO breaks through.

Run with ``uv run python examples/catalyst_control.py``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    Bias,
    Constant,
    DiscretePID,
    Gain,
    Inport,
    IntegerDelay,
    Integrator,
    Lookup1D,
    MathFunction,
    Outport,
    Product,
    Scope,
    Step,
    Subsystem,
    Sum,
    TransferFunction,
    ZeroOrderHold,
)
from nervus.core import Check, TestCase, Variable

HERE = Path(__file__).parent


def _place(d: Diagram, positions: dict[str, tuple[int, int]]) -> None:
    for name, (x, y) in positions.items():
        d.block(name).meta["position"] = [float(x), float(y)]


def _make_room(d: Diagram, name: str, dx: float) -> None:
    """Move every block to the right of *name* further right by *dx*: room for its port names."""
    x0 = d.block(name).meta["position"][0]
    for b in d.blocks:
        if b.meta["position"][0] > x0:
            b.meta["position"][0] += dx


def build_ecu() -> Subsystem:
    """The fuel task (10 ms): the outer loop trims the target, the inner loop follows it with the front sensor."""
    d = Diagram("two_sensors")
    lam_front = d.add(Inport(port=1), name="lambda_front")
    v_rear = d.add(Inport(port=2), name="rear_sensor_volts")
    # outer loop: the rear sensor's voltage to its target (half-full storage), slowly, within ±3 %
    v_target = d.add(Constant(value="v_rear_target"), name="v_target")
    outer_err = d.add(Sum(signs="+-"), name="rear_error")  # > 0: too rich, the storage is emptying
    outer = d.add(DiscretePID(P="Kp_outer", I="Ki_outer", upper=0.03, lower=-0.03, anti_windup="clamping",
                              sample_time=-1), name="outer_trim")  # fmt: skip
    target = d.add(Bias(bias=1.0), name="lambda_target")
    # inner loop: the front sensor to that target
    inner_err = d.add(Sum(signs="+-"), name="front_error")  # > 0: lean, needs more fuel
    inner = d.add(DiscretePID(P="Kp_inner", I="Ki_inner", upper=0.25, lower=-0.25, anti_windup="clamping",
                              sample_time=-1), name="inner_trim")  # fmt: skip
    factor = d.add(Bias(bias=1.0), name="fuel_factor")
    d.connect(v_rear, outer_err.in_port(0))
    d.connect(v_target, outer_err.in_port(1))
    d.chain(outer_err, outer, target)
    d.connect(lam_front, inner_err.in_port(0))
    d.connect(target, inner_err.in_port(1))
    d.chain(inner_err, inner, factor, d.add(Outport(port=1), name="fuel_factor_out"))
    d.chain(outer, d.add(Gain(gain=100.0), name="outer_pct"), d.add(Outport(port=2), name="outer_out"))
    _place(d, {
        "rear_sensor_volts": (0, 0), "v_target": (0, 100), "rear_error": (200, 40), "outer_trim": (360, 40),
        "lambda_target": (520, 40), "lambda_front": (0, 240), "front_error": (680, 200), "inner_trim": (840, 200),
        "fuel_factor": (1000, 200), "fuel_factor_out": (1160, 200), "outer_pct": (520, -80),
        "outer_out": (680, -80),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("catalyst_control")
    d.settings.t_final = 120.0
    d.settings.solver = "rk4"
    d.settings.step = 0.005
    ws = d.workspace
    ws.add(Variable("Ts", 0.01, "Fuel task period", "s"))
    ws.add(Variable("Kp_inner", 0.1, "Inner loop proportional gain", "1/λ"))
    ws.add(Variable("Ki_inner", 1.0, "Inner loop integral gain", "1/(λ·s)"))
    ws.add(Variable("Kp_outer", 0.08, "Outer loop proportional gain", "λ/V"))
    ws.add(Variable("Ki_outer", 0.01, "Outer loop integral gain", "λ/(V·s)"))
    ws.add(Variable("v_rear_target", 0.6, "Rear sensor target: the storage half full", "V"))
    ws.add(Variable("sensor_offset", 0.01, "From 20 s the front sensor reads this much lean", "λ"))
    ws.add(Variable("k_fill", 2.5, "How fast the storage fills: per second at lambda 2", "1/s"))
    ws.add(Variable("n_exh", 8, "Exhaust transport delay to the front sensor", "samples of 10 ms"))

    ecu = d.add(build_ecu(), name="ECU")
    inv = d.add(MathFunction(function="reciprocal"), name="lambda_engine")  # lambda = 1 / fuel factor
    sample = d.add(ZeroOrderHold(sample_time=0.01), name="exhaust_sample")
    delay = d.add(IntegerDelay(delay="n_exh", initial=1.0, sample_time=0.01), name="exhaust_delay")
    dev = d.add(Bias(bias=-1.0), name="deviation")
    lag = d.add(TransferFunction(numerator=[1.0], denominator=[0.1, 1.0]), name="sensor_lag")
    true_front = d.add(Bias(bias=1.0), name="lambda_before_cat")
    offset = d.add(Step(time=20.0, final="sensor_offset"), name="sensor_ageing")
    front = d.add(Sum(signs="++"), name="front_sensor")
    # the catalyst: oxygen storage filled by lean gas, emptied by rich gas (0 empty, 1 full)
    fill_rate = d.add(Gain(gain="k_fill"), name="fill_rate")
    storage = d.add(Integrator(initial=0.5, upper=1.0, lower=0.0), name="oxygen_storage")
    through = d.add(Lookup1D(breakpoints=[0.0, 0.05, 0.95, 1.0], table=[1.0, 0.0, 0.0, 1.0]),
                    name="breakthrough")  # fmt: skip
    passed = d.add(Product(ops="**"), name="deviation_passed")
    after = d.add(Bias(bias=1.0), name="lambda_after_cat")
    rear = d.add(Lookup1D(breakpoints=[0.0, 0.05, 0.5, 0.95, 1.0], table=[0.85, 0.78, 0.6, 0.2, 0.1]),
                 name="rear_sensor_volts")  # fmt: skip
    d.chain(ecu, inv, sample, delay, dev, lag, true_front)
    d.connect(true_front, front.in_port(0))
    d.connect(offset, front.in_port(1))
    d.connect(front, ecu.in_port(0))
    d.connect(dev, fill_rate)  # the gas reaches the catalyst with the same delay as the sensor
    d.chain(fill_rate, storage, through)
    d.connect(dev, passed.in_port(0))
    d.connect(through, passed.in_port(1))
    d.chain(passed, after)
    d.chain(storage, rear)
    d.connect(rear, ecu.in_port(1))
    lams = d.add(Scope(num_inputs=2), name="lambda")
    d.connect(true_front, lams.in_port(0))
    d.connect(after, lams.in_port(1))
    d.connect(storage, d.add(Scope(), name="storage"))
    d.connect(ecu.out_port(1), d.add(Scope(), name="outer_trim"))
    _place(d, {
        "ECU": (0, 160), "lambda_engine": (200, 160), "exhaust_sample": (360, 160), "exhaust_delay": (520, 160),
        "deviation": (680, 160), "sensor_lag": (840, 40), "lambda_before_cat": (1000, 40),
        "sensor_ageing": (1000, -80), "front_sensor": (1160, 0), "fill_rate": (840, 280),
        "oxygen_storage": (1000, 280), "breakthrough": (1160, 280), "deviation_passed": (1320, 200),
        "lambda_after_cat": (1480, 200), "rear_sensor_volts": (1160, 400), "lambda": (1640, 120),
        "storage": (1320, 340), "outer_trim": (200, 300),
    })  # fmt: skip
    _make_room(d, "ECU", 200)
    d.tests = [
        TestCase(
            "the outer loop keeps the storage half full",
            "The front sensor reads 1 % lean from 20 s: the outer loop moves the target, the storage stays "
            "between 30 % and 70 % and nothing breaks through",
            checks=[
                Check("bounds", "oxygen_storage", {"lower": 0.3, "upper": 0.7}),
                Check("bounds", "lambda_after_cat", {"lower": 0.999, "upper": 1.001}),
                Check("final_value", "ECU/outer_out", {"value": 1.0, "tolerance": 0.2}),
            ],
        ),
        TestCase(
            "without the outer loop the catalyst empties",
            "The inner loop alone follows the wrong front sensor: the storage empties and CO and HC break through",
            parameters={"Kp_outer": 0.0, "Ki_outer": 0.0},
            checks=[
                Check("reaches", "oxygen_storage", {"value": 0.05, "direction": "below", "before": 60.0}),
                Check("min", "lambda_after_cat", {"value": 0.98}),
            ],
        ),
    ]
    return d


def main() -> SimResult:
    d = build()
    save(d, HERE / "catalyst_control.nervus")
    res = simulate(d)
    for when in (19.0, 30.0, 60.0, 120.0):
        k = int(np.argmin(abs(res.t - when)))
        print(f"t = {when:5.1f} s: lambda before {res['lambda_before_cat'][k]:.4f}, storage {res['oxygen_storage'][k]:.2f}, "
              f"rear {res['rear_sensor_volts'][k]:.2f} V, outer trim {res['ECU/outer_out'][k]:+.2f} %")  # fmt: skip
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
