"""The exhaust brake valve of a truck: when it may close, how much, and why its pressure is controlled.

On a long descent a 40-tonne truck's service brakes would overheat. An **exhaust brake** is a butterfly valve in
the exhaust behind the turbo: closing it builds up the **back pressure** the pistons push the exhaust out
against, so the engine works as a compressor and brakes the truck. The braking torque grows with the back
pressure, ``T = Δp · V_d / (4π)`` (V_d the displacement), and the back pressure with the valve's closing and
the engine speed.

The ECU (10 ms):

* **When**: the driver's stalk is on (stage 1 to 3), the accelerator released, the clutch engaged and the engine
  above 900 rpm (an exhaust brake can stall an idling engine). Pressing the clutch (a gear change) or the
  accelerator opens the valve at once.
* **How much**: each stage has a back pressure target, the highest ``p_bp_max``. A map gives the valve position
  for the target at this engine speed (feed-forward), and a PI controller on the measured back pressure corrects
  it.
* **Why controlled**: with the valve simply shut, the back pressure at high engine speed rises so far that it
  pushes the exhaust valves open against their springs (*valve float*): they can hit the pistons. Above
  ``p_float`` the ECU opens the valve fully. ``regulate = 0`` shows the valve simply shut.

The truck: 40 t on a 2 % descent in a fixed gear (30 rpm per km/h), starting at 70 km/h; the driver switches the
exhaust brake to stage 3, changes gear at 20 s (the clutch), touches the accelerator at 30 s and goes down to
stage 1 at 45 s.

Run with ``uv run python examples/exhaust_brake.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    Bias,
    CompareToConstant,
    Constant,
    DiscretePID,
    Gain,
    Inport,
    Integrator,
    LogicalOperator,
    Lookup1D,
    Lookup2D,
    MathFunction,
    Outport,
    Product,
    RateLimiter,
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
C_BP = 6.0
"""Back pressure above ambient [bar] with the valve shut at 2000 rpm: ``p = 1 + C_BP · x³ · (rpm/2000)²``."""
V_D = 0.0128
"""Displacement [m³] (12.8 L)."""
RPM = [800.0, 1200.0, 1600.0, 2000.0, 2400.0]
TARGETS = [1.0, 2.0, 3.0, 4.0, 5.0]
MASS, G, GRADE = 40000.0, 9.81, 0.02
I_OVER_R = 30 * 3.6 * 2 * math.pi / 60
"""Gear ratio over wheel radius [1/m] for 30 rpm per km/h."""


def back_pressure(x: float, rpm: float) -> float:
    return 1.0 + C_BP * x**3 * (rpm / 2000.0) ** 2


def valve_map() -> list[list[float]]:
    """The valve closing (0 open, 1 shut) that gives each back pressure target (rows) at each engine speed
    (columns): the plant solved for the valve."""
    return [[round(min(1.0, ((p - 1.0) / (C_BP * (rpm / 2000.0) ** 2)) ** (1 / 3)), 3) for rpm in RPM]
            for p in TARGETS]  # fmt: skip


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
    """The exhaust brake task: the conditions, the stage's target, the map and the PI, the valve float guard."""
    d = Diagram("exhaust_brake")
    stage = d.add(Inport(port=1), name="stalk_stage")
    pedal = d.add(Inport(port=2), name="accelerator")
    clutch = d.add(Inport(port=3), name="clutch_pressed")
    rpm = d.add(Inport(port=4), name="engine_speed")
    p_meas = d.add(Inport(port=5), name="back_pressure")
    on = d.add(CompareToConstant(operator=">", constant=0.5), name="stalk_on")
    released = d.add(CompareToConstant(operator="<", constant=0.02), name="pedal_released")
    engaged = d.add(CompareToConstant(operator="<", constant=0.5), name="clutch_engaged")
    fast = d.add(CompareToConstant(operator=">", constant=900.0), name="above_900rpm")
    allowed = d.add(LogicalOperator(operator="AND", num_inputs=4), name="allowed")
    target = d.add(Lookup1D(breakpoints=[0.0, 1.0, 2.0, 3.0], table="[1, 2.5, 3.5, p_bp_max]",
                            interpolation="nearest"), name="stage_target")  # fmt: skip
    idle = d.add(Constant(value=1.0), name="no_back_pressure")
    choose = d.add(Switch(threshold=0.5), name="target_when_allowed")
    ramp = d.add(RateLimiter(rising_rate="bp_ramp", falling_rate=-100.0, initial=1.0), name="target_ramp")
    ff = d.add(Lookup2D(row_breakpoints=TARGETS, column_breakpoints=RPM, table=valve_map()), name="valve_map")
    err = d.add(Sum(signs="+-"), name="pressure_error")
    gated = d.add(Product(ops="**"), name="error_when_allowed")  # off: the PI holds, it does not wind up
    pi = d.add(DiscretePID(P="Kp_eb", I="Ki_eb", upper=0.2, lower=-0.2, anti_windup="clamping", sample_time=-1),
               name="pi")  # fmt: skip
    pos = d.add(Sum(signs="++"), name="ff_plus_pi")
    limits = d.add(Saturation(upper=1.0, lower=0.0), name="valve_limits")
    shut = d.add(Constant(value=1.0), name="simply_shut")
    regulate = d.add(Constant(value="regulate"), name="regulate_on")
    how = d.add(Switch(threshold=0.5), name="regulated_or_shut")
    float_guard = d.add(Relay(on_point="p_float", off_point="p_float - 1", on_value=0.0, off_value=1.0,
                              initial_state="off"), name="valve_float_guard")  # fmt: skip
    gate = d.add(Product(ops="***"), name="when_allowed")
    d.chain(stage, on)
    d.chain(pedal, released)
    d.chain(clutch, engaged)
    d.chain(rpm, fast)
    for k, b in enumerate((on, released, engaged, fast)):
        d.connect(b, allowed.in_port(k))
    d.chain(stage, target)
    d.connect(target, choose.in_port(0))
    d.connect(allowed, choose.in_port(1))
    d.connect(idle, choose.in_port(2))
    d.chain(choose, ramp)  # the braking comes on smoothly, without a jerk
    d.connect(ramp, ff.in_port(0))
    d.connect(rpm, ff.in_port(1))
    d.connect(ramp, err.in_port(0))
    d.connect(p_meas, err.in_port(1))
    d.connect(err, gated.in_port(0))
    d.connect(allowed, gated.in_port(1))
    d.chain(gated, pi)
    d.connect(ff, pos.in_port(0))
    d.connect(pi, pos.in_port(1))
    d.chain(pos, limits)
    d.connect(limits, how.in_port(0))
    d.connect(regulate, how.in_port(1))
    d.connect(shut, how.in_port(2))
    d.chain(p_meas, float_guard)
    d.connect(how, gate.in_port(0))
    d.connect(allowed, gate.in_port(1))
    d.connect(float_guard, gate.in_port(2))
    d.chain(gate, d.add(Outport(port=1), name="valve_cmd"))
    d.chain(allowed, d.add(Outport(port=2), name="active"))
    d.chain(ramp, d.add(Outport(port=3), name="target_out"))
    d.chain(float_guard, d.add(Outport(port=4), name="guard_out"))
    _place(d, {
        "stalk_stage": (0, 0), "accelerator": (0, 100), "clutch_pressed": (0, 200), "engine_speed": (0, 300),
        "back_pressure": (0, 520), "stalk_on": (200, 0), "pedal_released": (200, 100), "clutch_engaged": (200, 200),
        "above_900rpm": (200, 300), "allowed": (400, 150), "stage_target": (200, -120), "no_back_pressure": (400, -20),
        "target_when_allowed": (560, -120), "target_ramp": (720, -120), "valve_map": (400, 380),
        "pressure_error": (400, 500), "error_when_allowed": (560, 560), "pi": (720, 560), "ff_plus_pi": (880, 420), "valve_limits": (1040, 420),
        "simply_shut": (1040, 560), "regulate_on": (1040, 300), "regulated_or_shut": (1200, 420),
        "valve_float_guard": (720, 680), "when_allowed": (1360, 300), "valve_cmd": (1520, 300),
        "guard_out": (880, 680),
        "active": (560, 150), "target_out": (400, -120),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("exhaust_brake")
    d.settings.t_final = 60.0
    d.settings.solver = "rk4"
    d.settings.step = 0.005
    ws = d.workspace
    ws.add(Variable("Ts", 0.01, "ECU task period", "s"))
    ws.add(Variable("p_bp_max", 4.5, "Back pressure target of stage 3", "bar"))
    ws.add(Variable("p_float", 5.5, "Back pressure at which the exhaust valves would float", "bar"))
    ws.add(Variable("bp_ramp", 3.0, "How fast the back pressure target rises", "bar/s"))
    ws.add(Variable("Kp_eb", 0.05, "PI proportional gain", "1/bar"))
    ws.add(Variable("Ki_eb", 0.3, "PI integral gain", "1/(bar·s)"))
    ws.add(Variable("regulate", 1.0, "1: the back pressure is controlled; 0: the valve is simply shut", "-"))
    ws.add(Variable("v0", 70.0, "Speed at the start", "km/h"))

    driver = d.add(SignalBuilder(definition=(
        "# stage 3 at 3 s, a gear change at 20 s, the accelerator at 30 s, stage 1 at 45 s\n"
        "group descent\n"
        "  stage: 0 0, 3 0, 3 3, 45 3, 45 1, 60 1\n"
        "  pedal: 0 0.15, 2 0.15, 2 0, 30 0, 30 0.4, 32 0.4, 32 0, 60 0\n"
        "  clutch: 0 0, 20 0, 20 1, 21.5 1, 21.5 0, 60 0\n")), name="driver")  # fmt: skip
    ecu = d.add(build_ecu(), name="ECU")
    # the valve: a pneumatic cylinder, full stroke in 0.2 s
    rate = d.add(RateLimiter(rising_rate=5.0, falling_rate=-5.0), name="valve_stroke")
    valve = d.add(TransferFunction(numerator=[1.0], denominator=[0.03, 1.0]), name="valve_position")
    # back pressure: 1 + C x³ (rpm/2000)²
    cube = d.add(Product(ops="***"), name="x_cubed")
    rpm_rel = d.add(Gain(gain=1 / 2000.0), name="rpm_over_2000")
    rpm_sq = d.add(MathFunction(function="square"), name="rpm_squared")
    bp = d.add(Product(ops="**"), name="bp_shape")
    bp_bar = d.add(Gain(gain=C_BP), name="bp_above_ambient")
    p_bp = d.add(Bias(bias=1.0), name="back_pressure_bar")
    p_sensor = d.add(TransferFunction(numerator=[1.0], denominator=[0.05, 1.0]), name="pressure_sensor")
    # torques at the engine: the exhaust brake, friction, the driver's torque (none with the clutch pressed)
    eb_torque = d.add(Gain(gain=1e5 * V_D / (4 * math.pi)), name="exhaust_brake_nm")
    drive_nm = d.add(Gain(gain=2500.0), name="drive_nm")
    not_clutch = d.add(Bias(bias=1.0), name="clutch_closed")
    minus_clutch = d.add(Gain(gain=-1.0), name="minus_clutch")
    net = d.add(Sum(signs="+--"), name="engine_nm")
    friction = d.add(Constant(value=150.0), name="friction_nm")
    at_wheels = d.add(Product(ops="**"), name="through_clutch")
    force = d.add(Gain(gain=I_OVER_R), name="wheel_force_n")
    grade = d.add(Constant(value=MASS * G * GRADE), name="downhill_force_n")
    resist = d.add(Constant(value=MASS * G * 0.006), name="rolling_n")
    v_sq = d.add(MathFunction(function="square"), name="v_squared")
    aero = d.add(Gain(gain=0.5 * 1.2 * 6.0 * 0.6 / 3.6**2), name="aero_n")
    f_sum = d.add(Sum(signs="++--"), name="net_force_n")
    accel = d.add(Gain(gain=3.6 / MASS), name="accel_kmh_per_s")
    speed = d.add(Integrator(initial="v0"), name="speed_kmh")
    rpm = d.add(Gain(gain=30.0), name="engine_rpm")
    d.connect(driver.out_port(0), ecu.in_port(0))
    d.connect(driver.out_port(1), ecu.in_port(1))
    d.connect(driver.out_port(2), ecu.in_port(2))
    d.connect(rpm, ecu.in_port(3))
    d.connect(p_sensor, ecu.in_port(4))
    d.chain(ecu, rate, valve)
    for k in range(3):
        d.connect(valve, cube.in_port(k))
    d.chain(rpm, rpm_rel, rpm_sq)
    d.connect(cube, bp.in_port(0))
    d.connect(rpm_sq, bp.in_port(1))
    d.chain(bp, bp_bar, p_bp, p_sensor)
    d.chain(bp_bar, eb_torque)
    d.connect(driver.out_port(1), drive_nm)
    d.connect(drive_nm, net.in_port(0))
    d.connect(eb_torque, net.in_port(1))
    d.connect(friction, net.in_port(2))
    d.connect(driver.out_port(2), minus_clutch)
    d.chain(minus_clutch, not_clutch)
    d.connect(net, at_wheels.in_port(0))
    d.connect(not_clutch, at_wheels.in_port(1))
    d.chain(at_wheels, force)
    d.chain(speed, v_sq, aero)
    d.connect(force, f_sum.in_port(0))
    d.connect(grade, f_sum.in_port(1))
    d.connect(resist, f_sum.in_port(2))
    d.connect(aero, f_sum.in_port(3))
    d.chain(f_sum, accel, speed, rpm)
    scope = d.add(Scope(num_inputs=2), name="back_pressure")
    d.connect(p_bp, scope.in_port(0))
    d.connect(ecu.out_port(2), scope.in_port(1))
    d.connect(speed, d.add(Scope(), name="speed"))
    d.connect(valve, d.add(Scope(), name="valve"))
    _place(d, {
        "driver": (0, 200), "ECU": (220, 200), "valve_stroke": (440, 200), "valve_position": (600, 200),
        "x_cubed": (760, 200), "rpm_over_2000": (600, 340), "rpm_squared": (760, 340), "bp_shape": (920, 260),
        "bp_above_ambient": (1080, 260), "back_pressure_bar": (1240, 200), "pressure_sensor": (1400, 120),
        "exhaust_brake_nm": (1240, 360), "drive_nm": (1080, 460), "friction_nm": (1240, 560),
        "engine_nm": (1400, 440), "minus_clutch": (1080, 660), "clutch_closed": (1240, 660),
        "through_clutch": (1560, 480), "wheel_force_n": (1720, 480), "downhill_force_n": (1720, 600),
        "rolling_n": (1720, 700), "aero_n": (1720, 800), "v_squared": (1880, 800), "net_force_n": (1880, 560),
        "accel_kmh_per_s": (2040, 560), "speed_kmh": (2200, 560), "engine_rpm": (2360, 560),
        "back_pressure": (1400, 0), "speed": (2360, 440), "valve": (760, 80),
    })  # fmt: skip
    _make_room(d, "ECU", 200)
    d.tests = [
        TestCase(
            "the back pressure follows the stage",
            "Stage 3 holds 4.5 bar within 0.3 bar while the engine speed changes; stage 1 holds 2.5 bar",
            checks=[
                Check("bounds", "back_pressure_bar", {"lower": 4.2, "upper": 4.8, "t_from": 6.0, "t_to": 19.9}),
                Check("bounds", "back_pressure_bar", {"lower": 2.2, "upper": 2.8, "t_from": 48.0}),
                Check("max", "back_pressure_bar", {"value": 5.0}),
            ],
        ),
        TestCase(
            "the clutch and the accelerator open it at once",
            "Within 0.5 s of pressing the clutch or the accelerator the back pressure is below 1.5 bar",
            checks=[
                Check("bounds", "back_pressure_bar", {"upper": 1.5, "t_from": 20.5, "t_to": 21.5}),
                Check("bounds", "back_pressure_bar", {"upper": 1.5, "t_from": 30.5, "t_to": 32.0}),
            ],
        ),
        TestCase(
            "simply shut: the valve float guard",
            "Without the pressure control the back pressure reaches the valve float limit, and the guard opens the "
            "valve",
            parameters={"regulate": 0.0},
            checks=[
                Check("reaches", "back_pressure_bar", {"value": 5.5, "before": 6.0}),
                Check("reaches", "ECU/guard_out", {"value": 0.0, "direction": "below", "before": 6.0}),
            ],
        ),
    ]
    return d


def main() -> SimResult:
    d = build()
    save(d, HERE / "exhaust_brake.nervus")
    res = simulate(d)
    for when in (2.0, 5.0, 15.0, 21.0, 31.0, 44.0, 60.0):
        k = int(np.argmin(abs(res.t - when)))
        print(f"t = {when:4.1f} s: speed {res['speed_kmh'][k]:5.1f} km/h, {res['engine_rpm'][k]:4.0f} rpm, back pressure "
              f"{res['back_pressure_bar'][k]:.2f} bar, valve {res['valve_position'][k]:.2f}")  # fmt: skip
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
