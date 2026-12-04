"""Lambda in a diesel: the smoke limiter, and why a turbo diesel hesitates when you floor it.

A diesel always runs lean (lambda 1.3 to 5): its torque is set by the fuel injected, and the air is whatever the
turbo delivers. Too little air for the fuel and the fuel cannot burn completely: **black smoke** (soot), which the
particulate filter must catch and burn off later. Below about lambda 1.2 the smoke rises steeply.

When you floor the accelerator at low engine speed, the driver's fuel request jumps at once, but the turbo needs
a second or two to spin up and bring the air (*turbo lag*). The ECU's **smoke limiter** caps the fuel at what the
measured air can burn cleanly:

    q_max = m_air / (14.5 · lambda_min)

and takes the smaller of the driver's request and that cap. The torque then rises with the boost: no smoke, but
the hesitation you feel. Old diesels without it (or with it "tuned away") smoke black on every pull-away. Lower
``lambda_min`` and the torque comes sooner, with smoke.

The loop also explains the turbo lag itself: more fuel makes more exhaust energy, which spins the turbo up, which
brings more air, which allows more fuel.

Compare with your own diesel over OBD-II: the mass air flow (``maf``), the boost (``map``) and the load while you
pull away in third gear at about 1500 rpm.

Run with ``uv run python examples/diesel_smoke_limit.py``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    Bias,
    Constant,
    Gain,
    Inport,
    Lookup1D,
    MinMax,
    Outport,
    Product,
    RelationalOperator,
    Scope,
    SignalBuilder,
    Subsystem,
    TransferFunction,
)
from nervus.core import Check, TestCase, Variable

HERE = Path(__file__).parent
AFR_DIESEL = 14.5
"""The stoichiometric air-fuel ratio of diesel fuel."""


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
    """The fuel quantity task (10 ms): the driver's request, the smoke limit from the measured air, the smaller."""
    d = Diagram("fuel_quantity")
    pedal = d.add(Inport(port=1), name="pedal")
    air = d.add(Inport(port=2), name="air_mg_meas")
    request = d.add(Lookup1D(breakpoints=[0.0, 1.0], table=[3.0, 45.0]), name="driver_request_mg")
    per_lambda = d.add(Gain(gain=f"1 / ({AFR_DIESEL} * lambda_min)"), name="smoke_limit_mg")
    smaller = d.add(MinMax(function="min"), name="fuel_mg")
    limiting = d.add(RelationalOperator(operator=">"), name="limiting")
    d.chain(pedal, request)
    d.chain(air, per_lambda)
    d.connect(request, smaller.in_port(0))
    d.connect(per_lambda, smaller.in_port(1))
    d.connect(request, limiting.in_port(0))
    d.connect(per_lambda, limiting.in_port(1))
    d.chain(smaller, d.add(Outport(port=1), name="fuel_out"))
    d.chain(limiting, d.add(Outport(port=2), name="limiting_out"))
    d.chain(request, d.add(Outport(port=3), name="request_out"))
    _place(d, {
        "pedal": (0, 0), "driver_request_mg": (200, 0), "air_mg_meas": (0, 160), "smoke_limit_mg": (200, 160),
        "fuel_mg": (400, 60), "fuel_out": (560, 60), "limiting": (400, 200), "limiting_out": (560, 200),
        "request_out": (400, -80),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("diesel_smoke_limit")
    d.settings.t_final = 10.0
    d.settings.solver = "rk4"
    d.settings.step = 0.002
    ws = d.workspace
    ws.add(Variable("Ts", 0.01, "Fuel task period", "s"))
    ws.add(Variable("lambda_min", 1.2, "The smoke limit: the lowest lambda allowed", "-"))
    ws.add(Variable("m_air_1bar", 430.0, "Air per cylinder stroke at 1 bar boost (1.6 L, 1500 rpm)", "mg"))
    ws.add(Variable("k_turbo", 1.2, "Boost above ambient at full fuel", "bar"))
    ws.add(Variable("tau_turbo", 1.2, "Turbo spin-up time constant at low engine speed", "s"))
    ws.add(Variable("tau_maf", 0.05, "Air flow sensor time constant", "s"))
    ws.add(Variable("nm_per_mg", 6.5, "Torque per mg of fuel per stroke", "N·m/mg"))

    driver = d.add(SignalBuilder(definition=(
        "# cruising at 1500 rpm, floored at 2 s\n"
        "group pull_away\n"
        "  pedal: 0 0.2, 2 0.2, 2 1, 10 1\n")), name="driver")  # fmt: skip
    ecu = d.add(build_ecu(), name="ECU")
    # the turbo: boost from the exhaust energy (the fuel), with its spin-up lag
    energy = d.add(Gain(gain="k_turbo / 45"), name="exhaust_energy")
    turbo = d.add(TransferFunction(numerator=[1.0], denominator="[tau_turbo, 1]"), name="turbo_lag")
    boost = d.add(Bias(bias=1.0), name="boost_bar")
    air = d.add(Gain(gain="m_air_1bar"), name="air_mg")
    maf = d.add(TransferFunction(numerator=[1.0], denominator="[tau_maf, 1]"), name="maf_sensor")
    stoich = d.add(Gain(gain=AFR_DIESEL), name="air_needed_mg")
    least = d.add(Constant(value=AFR_DIESEL), name="for_1mg")
    some = d.add(MinMax(function="max"), name="never_zero")  # no fuel (the first instant): no division by 0
    lam = d.add(Product(ops="*/"), name="lambda")
    smoke = d.add(Lookup1D(breakpoints=[0.9, 1.0, 1.1, 1.2, 1.3, 1.5], table=[80.0, 60.0, 30.0, 8.0, 2.0, 0.0]),
                  name="smoke_opacity_pct")  # fmt: skip
    torque = d.add(Gain(gain="nm_per_mg"), name="torque_nm")
    d.connect(driver, ecu.in_port(0))
    d.connect(maf, ecu.in_port(1))
    d.chain(ecu, energy, turbo, boost, air, maf)
    d.chain(ecu, stoich)
    d.connect(stoich, some.in_port(0))
    d.connect(least, some.in_port(1))
    d.connect(air, lam.in_port(0))
    d.connect(some, lam.in_port(1))
    d.chain(lam, smoke)
    d.chain(ecu, torque)
    scope = d.add(Scope(num_inputs=2), name="fuel")
    d.connect(ecu.out_port(0), scope.in_port(0))
    d.connect(ecu.out_port(2), scope.in_port(1))
    d.connect(lam, d.add(Scope(), name="lambda_scope"))
    d.connect(smoke, d.add(Scope(), name="smoke"))
    d.connect(torque, d.add(Scope(), name="torque"))
    _place(d, {
        "driver": (0, 0), "ECU": (200, 40), "exhaust_energy": (400, 160), "turbo_lag": (560, 160),
        "boost_bar": (720, 160), "air_mg": (880, 160), "maf_sensor": (880, 300), "air_needed_mg": (400, 40), "for_1mg": (560, -20),
        "never_zero": (720, 40), "lambda": (1040, 80), "smoke_opacity_pct": (1200, 80), "torque_nm": (400, -80), "fuel": (400, -200),
        "lambda_scope": (1200, -40), "smoke": (1360, 80), "torque": (560, -80),
    })  # fmt: skip
    _make_room(d, "ECU", 160)
    d.block("maf_sensor").meta["flipped"] = True
    d.tests = [
        TestCase(
            "no smoke with the limiter",
            "Floored at 2 s: lambda never goes below 1.2 and the smoke stays below 10 %",
            checks=[Check("min", "lambda", {"value": 1.19}), Check("max", "smoke_opacity_pct", {"value": 10.0})],
        ),
        TestCase(
            "the torque comes with the boost",
            "90 % of full torque (263 N·m) within 2 s of flooring it (at 4 s), full torque at the end",
            checks=[
                Check("reaches", "torque_nm", {"value": 263.0, "before": 4.0}),
                Check("final_value", "torque_nm", {"value": 292.5, "tolerance": 1.0}),
            ],
        ),
        TestCase(
            "without the limiter it smokes",
            "lambda_min = 0.7 (as good as none): the torque comes at once, with a cloud of black smoke",
            parameters={"lambda_min": 0.7},
            checks=[
                Check("reaches", "lambda", {"value": 1.0, "direction": "below", "before": 2.5}),
                Check("reaches", "smoke_opacity_pct", {"value": 50.0, "before": 2.5}),
            ],
        ),
    ]
    return d


def main() -> SimResult:
    d = build()
    save(d, HERE / "diesel_smoke_limit.nervus")
    res = simulate(d)
    for when in (1.9, 2.2, 2.5, 3.0, 4.0, 6.0):
        k = int(np.argmin(abs(res.t - when)))
        print(f"t = {when:3.1f} s: boost {res['boost_bar'][k]:.2f} bar, fuel {res['ECU/fuel_out'][k]:4.1f} mg, lambda "
              f"{res['lambda'][k]:.2f}, torque {res['torque_nm'][k]:5.1f} N·m, smoke {res['smoke_opacity_pct'][k]:4.1f} %")  # fmt: skip
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
