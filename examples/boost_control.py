"""Boost pressure control with a wastegate: a turbocharged engine accelerating in third gear.

A turbocharger's turbine is driven by the exhaust gas; the more exhaust energy, the more boost. The **wastegate**
is a valve that lets part of the exhaust go past the turbine, so the ECU controls the boost by opening it (less
boost) or closing it (more):

* **Boost target**: from the accelerator pedal, 1.0 to 2.2 bar absolute.
* **Feed-forward**: a map of the wastegate position that gives the target boost at this engine speed, made
  from the turbo's steady-state behaviour. Alone it would be right only for a perfect, new turbo.
* **PI controller** on the boost error, which corrects what the map gets wrong (an older turbo, the altitude).
* **Overboost protection**: above 2.5 bar the ECU halves the torque (and so the exhaust energy) until the boost
  is below 2.1 bar again, as with a wastegate stuck closed.

The plant: the turbo's available boost grows with the engine speed and the load; the wastegate bypasses part of
it; the turbo needs time to spin up (*turbo lag*, ``tau_turbo``) and the wastegate actuator time to move.

Below about 2300 rpm the turbo cannot make 2.2 bar even with the wastegate shut: the controller is then at its
limit, and the anti-windup keeps the integrator from running away so the boost does not overshoot later.

Run with ``uv run python examples/boost_control.py``.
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
    Lookup1D,
    Lookup2D,
    Outport,
    Product,
    Ramp,
    Relay,
    Saturation,
    Scope,
    SignalBuilder,
    Subsystem,
    Sum,
    Switch,
    TransferFunction,
)
from nervus.core import Check, TestCase, Variable

HERE = Path(__file__).parent
BYPASS = 0.85
"""The part of the turbo's boost a fully open wastegate takes away."""
RPM = [1000.0, 1500.0, 2000.0, 2500.0, 3000.0, 3500.0, 4000.0, 4500.0]
TARGETS = [1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4]


def available_boost(rpm: np.ndarray | float, load: np.ndarray | float = 1.0) -> np.ndarray:
    """The boost [bar absolute] the turbo makes with the wastegate shut: more with engine speed and load."""
    return 1.0 + 1.8 * np.asarray(load) * np.clip((np.asarray(rpm) - 1000.0) / 2000.0, 0.1, 1.0)


def feedforward_map() -> list[list[float]]:
    """The wastegate position [0 shut, 1 open] that gives each target (rows) at each engine speed (columns) at
    full load: the steady state of the turbo, solved for the wastegate."""
    table = []
    for target in TARGETS:
        row = []
        for rpm in RPM:
            room = float(available_boost(rpm)) - 1.0
            wg = (1.0 - (target - 1.0) / room) / BYPASS if room > 0 else 0.0
            row.append(round(float(np.clip(wg, 0.0, 1.0)), 3))
        table.append(row)
    return table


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
    """The boost task (10 ms): target, feed-forward map, PI correction, wastegate limits, overboost protection."""
    d = Diagram("boost_control")
    pedal = d.add(Inport(port=1), name="pedal")
    rpm = d.add(Inport(port=2), name="engine_speed")
    p_meas = d.add(Inport(port=3), name="boost_meas")
    target = d.add(Lookup1D(breakpoints=[0.0, 0.2, 1.0], table="[1.0, 1.0, p_max]"), name="boost_target")
    ff = d.add(Lookup2D(row_breakpoints=TARGETS, column_breakpoints=RPM, table=feedforward_map()),
               name="wastegate_map")  # fmt: skip
    err = d.add(Sum(signs="+-"), name="boost_error")
    pi = d.add(DiscretePID(P="Kp_wg", I="Ki_wg", upper="pi_limit", lower="-pi_limit", anti_windup="clamping", sample_time=-1),
               name="pi")  # fmt: skip
    wg_raw = d.add(Sum(signs="+-"), name="ff_minus_pi")  # a positive error (too little boost) closes it
    wg = d.add(Saturation(upper=1.0, lower=0.0), name="wastegate_limits")
    ob = d.add(Relay(on_point="p_overboost", off_point="p_overboost - 0.4", on_value=1.0, off_value=0.0),
               name="overboost")  # fmt: skip
    open_wg = d.add(Constant(value=1.0), name="fully_open")
    wg_cmd = d.add(Switch(threshold=0.5), name="protect")
    torque = d.add(Lookup1D(breakpoints=[0.0, 1.0], table=[1.0, 0.5]), name="torque_factor")
    d.chain(pedal, target)
    d.connect(target, ff.in_port(0))
    d.connect(rpm, ff.in_port(1))
    d.connect(target, err.in_port(0))
    d.connect(p_meas, err.in_port(1))
    d.chain(err, pi)
    d.connect(ff, wg_raw.in_port(0))
    d.connect(pi, wg_raw.in_port(1))
    d.chain(wg_raw, wg)
    d.chain(p_meas, ob)
    d.connect(open_wg, wg_cmd.in_port(0))
    d.connect(ob, wg_cmd.in_port(1))
    d.connect(wg, wg_cmd.in_port(2))
    d.chain(wg_cmd, d.add(Outport(port=1), name="wastegate_cmd"))
    d.chain(ob, torque, d.add(Outport(port=2), name="torque_limit"))
    d.chain(target, d.add(Outport(port=3), name="target_out"))
    d.chain(ob, d.add(Outport(port=4), name="overboost_out"))
    _place(d, {
        "pedal": (0, 0), "boost_target": (160, 0), "engine_speed": (0, 120), "wastegate_map": (360, 60),
        "boost_meas": (0, 260), "boost_error": (360, 200), "pi": (520, 200), "ff_minus_pi": (680, 120),
        "wastegate_limits": (840, 120), "overboost": (360, 380), "fully_open": (840, 0), "protect": (1000, 120),
        "wastegate_cmd": (1160, 120), "torque_factor": (680, 380), "torque_limit": (840, 380),
        "target_out": (360, -80), "overboost_out": (680, 480),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("boost_control")
    d.settings.t_final = 20.0
    d.settings.solver = "rk4"
    d.settings.step = 0.005
    ws = d.workspace
    ws.add(Variable("Ts", 0.01, "Boost task period", "s"))
    ws.add(Variable("Kp_wg", 1.0, "PI proportional gain", "1/bar"))
    ws.add(Variable("Ki_wg", 0.6, "PI integral gain", "1/(bar·s)"))
    ws.add(Variable("pi_limit", 0.15, "How far the PI may move the wastegate from the map", "-"))
    ws.add(Variable("p_max", 2.2, "Boost target at full pedal", "bar"))
    ws.add(Variable("p_overboost", 2.5, "Overboost limit (torque halved above it)", "bar"))
    ws.add(Variable("tau_turbo", 0.6, "Turbo spin-up time constant", "s"))
    ws.add(Variable("tau_wg", 0.1, "Wastegate actuator time constant", "s"))
    ws.add(Variable("turbo_eff", 1.0, "The turbo's boost compared to the map (0.9: an older turbo)", "-"))
    ws.add(Variable("wg_stuck", 0.0, "1: the wastegate sticks shut from 9 s", "-"))

    pedal = d.add(SignalBuilder(definition=(
        "# full throttle in third gear, a lift-off at 12 s, back on at 15 s\n"
        "group acceleration\n"
        "  pedal: 0 0.3, 2 0.3, 2 1, 12 1, 12 0.3, 15 0.3, 15 1, 20 1\n")), name="driver")  # fmt: skip
    rpm = d.add(Ramp(slope=150.0, initial=1500.0), name="engine_speed")
    ecu = d.add(build_ecu(), name="ECU")
    # plant: the wastegate actuator, the turbo's available boost, the bypass and the turbo lag
    wg_act = d.add(TransferFunction(numerator=[1.0], denominator="[tau_wg, 1]"), name="wastegate_actuator")
    stuck = d.add(Lookup1D(breakpoints=[0.0, 8.99, 9.0, 100.0], table="[1, 1, 1 - wg_stuck, 1 - wg_stuck]"),
                  name="stuck_from_9s")  # fmt: skip
    clock = d.add(Ramp(slope=1.0), name="time")
    wg_real = d.add(Product(ops="**"), name="wastegate_pos")
    load = d.add(Product(ops="**"), name="engine_load")
    room = d.add(Lookup1D(breakpoints=RPM, table=[round(float(available_boost(r)) - 1.0, 4) for r in RPM]),
                 name="turbo_room_bar")  # fmt: skip
    room_load = d.add(Product(ops="**"), name="room_at_load")
    eff = d.add(Gain(gain="turbo_eff"), name="turbo_condition")
    bypass = d.add(Gain(gain=-BYPASS), name="bypass")
    keep = d.add(Bias(bias=1.0), name="kept_by_turbine")
    gain = d.add(Product(ops="**"), name="boost_above_ambient")
    lag = d.add(TransferFunction(numerator=[1.0], denominator="[tau_turbo, 1]"), name="turbo_lag")
    boost = d.add(Bias(bias=1.0), name="boost_bar")
    d.connect(pedal, ecu.in_port(0))
    d.connect(rpm, ecu.in_port(1))
    d.connect(boost, ecu.in_port(2))
    d.chain(ecu, wg_act)
    d.chain(clock, stuck)
    d.connect(wg_act, wg_real.in_port(0))
    d.connect(stuck, wg_real.in_port(1))
    d.connect(pedal, load.in_port(0))
    d.connect(ecu.out_port(1), load.in_port(1))
    d.chain(rpm, room)
    d.connect(room, room_load.in_port(0))
    d.connect(load, room_load.in_port(1))
    d.chain(room_load, eff)
    d.chain(wg_real, bypass, keep)
    d.connect(eff, gain.in_port(0))
    d.connect(keep, gain.in_port(1))
    d.chain(gain, lag, boost)
    scope = d.add(Scope(num_inputs=2), name="boost")
    d.connect(boost, scope.in_port(0))
    d.connect(ecu.out_port(2), scope.in_port(1))
    d.connect(wg_real, d.add(Scope(), name="wastegate"))
    d.connect(ecu.out_port(3), d.add(Scope(), name="overboost_flag"))
    _place(d, {
        "driver": (0, 0), "engine_speed": (0, 140), "ECU": (220, 60), "wastegate_actuator": (440, 40),
        "time": (440, 160), "stuck_from_9s": (600, 160), "wastegate_pos": (760, 60), "bypass": (920, 60),
        "kept_by_turbine": (1080, 60), "engine_load": (440, 300), "turbo_room_bar": (440, 420),
        "room_at_load": (600, 340), "turbo_condition": (760, 340), "boost_above_ambient": (1240, 200),
        "turbo_lag": (1400, 200), "boost_bar": (1560, 200), "boost": (1720, 120), "wastegate": (920, -60),
        "overboost_flag": (440, -100),
    })  # fmt: skip
    _make_room(d, "ECU", 200)
    d.tests = [
        TestCase(
            "the target is reached and held",
            "Once the turbo can make 2.2 bar (about 2300 rpm) the boost stays within 0.07 bar of the target, "
            "far from the overboost limit",
            checks=[
                Check("bounds", "boost_bar", {"lower": 2.15, "upper": 2.27, "t_from": 7.0, "t_to": 12.0}),
                Check("max", "boost_bar", {"value": 2.3}),
                Check("max", "ECU/overboost_out", {"value": 0.0}),
            ],
        ),
        TestCase(
            "an older turbo",
            "The turbo makes 10 % less boost than the map expects: the PI makes up for it",
            parameters={"turbo_eff": 0.9},
            checks=[Check("bounds", "boost_bar", {"lower": 2.15, "upper": 2.25, "t_from": 8.0, "t_to": 12.0})],
        ),
        TestCase(
            "wastegate stuck shut",
            "From 9 s the wastegate does not open: the overboost protection halves the torque and keeps the boost "
            "below 2.7 bar",
            parameters={"wg_stuck": 1.0},
            checks=[
                Check("reaches", "ECU/overboost_out", {"value": 1.0, "before": 12.0}),
                Check("max", "boost_bar", {"value": 2.7}),
            ],
        ),
    ]
    return d


def main() -> SimResult:
    d = build()
    save(d, HERE / "boost_control.nervus")
    res = simulate(d)
    for when in (2.0, 4.0, 6.0, 9.0, 12.5, 16.0, 20.0):
        k = int(np.argmin(abs(res.t - when)))
        print(f"t = {when:4.1f} s: boost {res['boost_bar'][k]:.2f} bar (target {res['ECU/target_out'][k]:.2f}), "
              f"wastegate {res['wastegate_pos'][k]:.2f}")  # fmt: skip
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
