"""Two-point lambda control with a switching (narrowband) oxygen sensor: the jump and the ramp.

Most petrol cars until about 2010, and the sensor after the catalyst in every petrol car since, have a
**switching** oxygen sensor (a zirconia "Nernst" cell). It cannot say *how* rich or lean the mixture is, only
*which*: about 0.8 V when rich, 0.1 V when lean, with a steep step at lambda = 1. The ECU therefore cannot use a
normal PI controller on the lambda error. It uses the classic **two-point control**:

* while the sensor says lean, the fuel correction **ramps** up (``I_ramp`` per second); while it says rich, it
  ramps down;
* the moment the sensor switches, the correction **jumps** by ``P_jump`` the other way, so it does not have to
  ramp all the way back through the exhaust delay.

The mixture never settles: lambda swings around 1 in a **limit cycle** of about one to two hertz at part load.
That is on purpose: the catalyst stores oxygen in the lean half and gives it back in the rich half, and a sensor
that switches often shows it is alive. The swing's size and speed come from the gas transport delay, the jump and
the ramp. **Switching delays** (``n_rich``, ``n_lean``: samples the sensor must stay rich or lean before the ECU
believes it) shift the mean lambda: believing *rich* later keeps adding fuel longer, so the mean goes rich, and
the other way round. It is the knob manufacturers use to trade NOx against CO.

At 10 s the injectors start delivering 4 % more fuel (``injector_error``); the correction finds its new centre
within a second or two.

Run with ``uv run python examples/lambda_two_point.py``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    Bias,
    CompareToConstant,
    Constant,
    Debounce,
    DiscretePID,
    Gain,
    Inport,
    IntegerDelay,
    MathFunction,
    MovingAverage,
    Outport,
    Product,
    Scope,
    Step,
    Subsystem,
    TransferFunction,
    ZeroOrderHold,
)
from nervus.core import Check, TestCase, Variable

HERE = Path(__file__).parent
AFR_STOICH = 14.7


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
    """The two-point controller (10 ms): rich or lean from the sensor's voltage, switching delays, jump and ramp."""
    d = Diagram("two_point")
    air = d.add(Inport(port=1), name="air_charge_mg")
    volts = d.add(Inport(port=2), name="sensor_volts")
    base = d.add(Gain(gain=f"1 / {AFR_STOICH}"), name="base_fuel")
    rich = d.add(CompareToConstant(operator=">=", constant=0.45), name="rich")
    delays = d.add(Debounce(on_samples="n_rich", off_samples="n_lean", sample_time=-1), name="switching_delays")
    sign = d.add(Gain(gain=-2.0), name="minus_2")
    direction = d.add(Bias(bias=1.0), name="lean_plus_rich_minus")  # +1 lean (more fuel), -1 rich
    pi = d.add(DiscretePID(P="P_jump", I="I_ramp", upper=0.25, lower=-0.25, anti_windup="clamping", sample_time=-1),
               name="jump_and_ramp")  # fmt: skip
    factor = d.add(Bias(bias=1.0), name="correction")
    fuel = d.add(Product(ops="**"), name="fuel_cmd_mg")
    d.chain(air, base)
    d.chain(volts, rich, delays, sign, direction, pi, factor)
    d.connect(base, fuel.in_port(0))
    d.connect(factor, fuel.in_port(1))
    d.chain(fuel, d.add(Outport(port=1), name="fuel_mg"))
    d.chain(pi, d.add(Gain(gain=100.0), name="trim_pct"), d.add(Outport(port=2), name="trim_out"))
    d.chain(delays, d.add(Outport(port=3), name="rich_seen"))
    _place(d, {
        "air_charge_mg": (0, 0), "base_fuel": (200, 0), "sensor_volts": (0, 200), "rich": (160, 200),
        "switching_delays": (320, 200), "minus_2": (480, 200), "lean_plus_rich_minus": (640, 200),
        "jump_and_ramp": (800, 200), "correction": (960, 200), "fuel_cmd_mg": (1120, 40), "fuel_mg": (1280, 40),
        "trim_pct": (960, 320), "trim_out": (1120, 320), "rich_seen": (480, 320),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("lambda_two_point")
    d.settings.t_final = 20.0
    d.settings.solver = "rk4"
    d.settings.step = 0.002
    ws = d.workspace
    ws.add(Variable("Ts", 0.01, "Fuel task period", "s"))
    ws.add(Variable("P_jump", 0.01, "Jump at each switch of the sensor", "-"))
    ws.add(Variable("I_ramp", 0.05, "Ramp of the correction", "1/s"))
    ws.add(Variable("n_rich", 1, "Samples the sensor must read rich before the ECU switches", "-"))
    ws.add(Variable("n_lean", 1, "Samples the sensor must read lean before the ECU switches", "-"))
    ws.add(Variable("n_exh", 20, "Exhaust transport delay to the sensor", "samples of 10 ms"))
    ws.add(Variable("tau_sensor", 0.05, "Sensor time constant", "s"))
    ws.add(Variable("injector_error", 0.04, "Extra fuel from the injectors from 10 s", "-"))

    air = d.add(Constant(value=250.0), name="air_charge_mg")
    ecu = d.add(build_ecu(), name="ECU")
    error = d.add(Step(time=10.0, initial=1.0, final="1 + injector_error"), name="injector_drift")
    fuel = d.add(Product(ops="**"), name="fuel_delivered")
    ratio = d.add(Product(ops="*/"), name="air_fuel_ratio")
    lam = d.add(Gain(gain=f"1 / {AFR_STOICH}"), name="lambda_cyl")
    sample = d.add(ZeroOrderHold(sample_time=0.01), name="exhaust_sample")
    delay = d.add(IntegerDelay(delay="n_exh", initial=1.0, sample_time=0.01), name="exhaust_delay")
    dev = d.add(Bias(bias=-1.0), name="deviation")
    lag = d.add(TransferFunction(numerator=[1.0], denominator="[tau_sensor, 1]"), name="sensor_lag")
    steep = d.add(Gain(gain=-60.0), name="steepness")  # rich (lambda < 1): positive
    step = d.add(MathFunction(function="tanh"), name="nernst_step")
    swing = d.add(Gain(gain=0.4), name="swing")
    volts = d.add(Bias(bias=0.45), name="sensor_volts")
    mean = d.add(MovingAverage(length=100, initial=1.0, sample_time=0.01), name="lambda_mean_1s")
    d.connect(air, ecu.in_port(0))
    d.connect(volts, ecu.in_port(1))
    d.connect(ecu, fuel.in_port(0))
    d.connect(error, fuel.in_port(1))
    d.connect(air, ratio.in_port(0))
    d.connect(fuel, ratio.in_port(1))
    d.chain(ratio, lam, sample, delay, dev, lag, steep, step, swing, volts)
    d.chain(lam, mean)
    scope = d.add(Scope(num_inputs=2), name="lambda")
    d.connect(lam, scope.in_port(0))
    d.connect(mean, scope.in_port(1))
    d.connect(volts, d.add(Scope(), name="sensor"))
    d.connect(ecu.out_port(1), d.add(Scope(), name="trim"))
    _place(d, {
        "air_charge_mg": (0, 0), "ECU": (200, 160), "injector_drift": (200, 320), "fuel_delivered": (400, 200),
        "air_fuel_ratio": (600, 60), "lambda_cyl": (800, 60), "lambda_mean_1s": (1000, -60), "lambda": (1200, 0),
        "exhaust_sample": (1000, 420), "exhaust_delay": (840, 420), "deviation": (680, 420),
        "sensor_lag": (520, 420), "steepness": (360, 420), "nernst_step": (200, 420), "swing": (40, 420),
        "sensor_volts": (-120, 300), "sensor": (-120, 160), "trim": (400, 320),
    })  # fmt: skip
    _make_room(d, "ECU", 160)
    for name in ("exhaust_sample", "exhaust_delay", "deviation", "sensor_lag", "steepness", "nernst_step", "swing"):
        d.block(name).meta["flipped"] = True
    d.tests = [
        TestCase(
            "a limit cycle around lambda 1",
            "Lambda swings by less than 3 % and its mean over a second stays within 0.5 % of 1",
            checks=[
                Check("bounds", "lambda_cyl", {"lower": 0.97, "upper": 1.03, "t_from": 2.0, "t_to": 9.9}),
                Check("bounds", "lambda_mean_1s", {"lower": 0.995, "upper": 1.005, "t_from": 3.0, "t_to": 9.9}),
            ],
        ),
        TestCase(
            "4 % more fuel is found",
            "The injectors drift rich at 10 s: within 3 s the mean is back at lambda 1, the correction near -4 %",
            checks=[
                Check("bounds", "lambda_mean_1s", {"lower": 0.995, "upper": 1.005, "t_from": 14.0}),
                Check("bounds", "ECU/trim_out", {"lower": -8.0, "upper": 0.5, "t_from": 14.0}),
            ],
        ),
        TestCase(
            "a delay before believing rich shifts the mean rich",
            "Waiting 10 samples (100 ms) before believing the sensor's rich keeps adding fuel that much longer: the "
            "mixture is about half a percent rich on average",
            parameters={"n_rich": 10, "injector_error": 0.0},
            checks=[Check("bounds", "lambda_mean_1s", {"lower": 0.985, "upper": 0.999, "t_from": 4.0})],
        ),
    ]
    return d


def limit_cycle(res: SimResult, t_from: float = 3.0, t_to: float = 9.9) -> tuple[float, float]:
    """(frequency [Hz], peak-to-peak swing of lambda) of the limit cycle, from the sensor's switches."""
    t, v = res.t, np.asarray(res["sensor_volts"])
    inside = (t >= t_from) & (t <= t_to)
    rich = v[inside] >= 0.45
    switches = np.count_nonzero(rich[1:] != rich[:-1])
    lam = np.asarray(res["lambda_cyl"])[inside]
    return switches / 2 / (t_to - t_from), float(lam.max() - lam.min())


def main() -> SimResult:
    d = build()
    save(d, HERE / "lambda_two_point.nervus")
    res = simulate(d)
    f, swing = limit_cycle(res)
    print(f"limit cycle: {f:.2f} Hz, lambda swings by {swing:.3f}")
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
