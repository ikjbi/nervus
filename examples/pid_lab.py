"""PID control by example: 24 plants from different fields of engineering, one for each tutorial of the
*PID control by example* series (``docs/tutorials/pid-*.md``).

Every model has the same shape, so what is learned in one carries over to the next: a setpoint, a PID Controller
whose gains are the workspace variables ``Kp``, ``Ki`` and ``Kd`` (``Kp_in`` … for the inner loop of a cascade),
the plant, a disturbance, a Scope with the setpoint, the measured value and the controller output, and test cases
that say what good control is for that plant. The gains saved are a tuning that passes the tests; each tutorial
starts by setting them to a P controller and builds them up again with the Tune panel.

    uv run python examples/pid_lab.py           # save every model (pid_oven.nervus …) and print its numbers
    uv run python examples/pid_lab.py oven      # one of them
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    PID,
    Bias,
    Constant,
    DeadZone,
    Gain,
    Integrator,
    Lookup1D,
    MathFunction,
    Product,
    Pulse,
    Ramp,
    RateLimiter,
    Saturation,
    Scope,
    SensorModel,
    Sine,
    StateSpace,
    Step,
    Sum,
    TransferFunction,
)
from nervus.core import Block, Check, TestCase, Variable
from nervus.core.layout import auto_layout
from nervus.step_response import StepInfo, step_info

HERE = Path(__file__).parent


class Lab:
    """A model being built: a Diagram with short helpers for the parts every PID model has."""

    def __init__(self, name: str, t_final: float, max_step: float | None = None) -> None:
        self.d = Diagram(name)
        self.d.settings.t_final = t_final
        if max_step is not None:
            self.d.settings.max_step = max_step

    def var(self, name: str, value: float, unit: str, description: str) -> str:
        self.d.workspace.add(Variable(name, value, description, unit))
        return name

    def add(self, block: Block, name: str) -> Block:
        return self.d.add(block, name=name)

    def wire(self, src: Block, dst: Block, port: int = 0) -> None:
        self.d.connect(src, dst.in_port(port))

    def chain(self, *blocks: Block) -> Block:
        self.d.chain(*blocks)
        return blocks[-1]

    def sum(self, name: str, signs: str, *inputs: Block) -> Block:
        s = self.add(Sum(signs=signs), name)
        for k, b in enumerate(inputs):
            self.wire(b, s, k)
        return s

    def product(self, name: str, *inputs: Block, ops: str = "") -> Block:
        p = self.add(Product(ops=ops or "*" * len(inputs)), name)
        for k, b in enumerate(inputs):
            self.wire(b, p, k)
        return p

    def pid(
        self, name: str, setpoint: Block, measured: Block, *, gains: tuple[str, str, str] = ("Kp", "Ki", "Kd"),
        n: float = 100.0, upper: float = math.inf, lower: float = -math.inf, anti_windup: str = "clamping",
        error: str = "", initial: float = 0.0,
    ) -> Block:  # fmt: skip
        """error = setpoint − measured → PID (gains are workspace variable names; *n*: its D filter; *initial*: its
        output at the start, the integral's initial value, so a model can start in balance)."""
        err = self.sum(error or f"{name}_error", "+-", setpoint, measured)
        pid = self.add(PID(P=gains[0], I=gains[1], D=gains[2], N=n, upper=upper, lower=lower,
                           anti_windup=anti_windup, initial_integrator=initial), name)  # fmt: skip
        self.wire(err, pid)
        return pid

    def scope(self, name: str, *signals: Block) -> Block:
        s = self.add(Scope(num_inputs=len(signals)), name)
        for k, b in enumerate(signals):
            self.wire(b, s, k)
        return s

    def test(self, name: str, description: str, *checks: Check) -> None:
        self.d.tests.append(TestCase(name, description, stop_time=self.d.settings.t_final, checks=list(checks)))


def within(signal: str, lower: float, upper: float, t_from: float | None = None, t_to: float | None = None) -> Check:
    args: dict[str, Any] = {"lower": lower, "upper": upper}
    if t_from is not None:
        args["t_from"] = t_from
    if t_to is not None:
        args["t_to"] = t_to
    return Check("bounds", signal, args)


def below(signal: str, upper: float, t_from: float | None = None) -> Check:
    args: dict[str, Any] = {"upper": upper}
    if t_from is not None:
        args["t_from"] = t_from
    return Check("bounds", signal, args)


def above(signal: str, lower: float, t_from: float | None = None) -> Check:
    args: dict[str, Any] = {"lower": lower}
    if t_from is not None:
        args["t_from"] = t_from
    return Check("bounds", signal, args)


# ====================================================================== thermal


def oven() -> Lab:
    """Electric oven: 3 kW heater, 2 kJ/K, 0.1 K/W to the room; the thermocouple lags 20 s. A door opened."""
    lab = Lab("pid_oven", 1500.0)
    lab.var("Kp", 300.0, "W/K", "Proportional gain")
    lab.var("Ki", 1.5, "W/(K·s)", "Integral gain")
    lab.var("Kd", 3000.0, "W·s/K", "Derivative gain")
    lab.var("C_oven", 2000.0, "J/K", "Heat capacity of the oven")
    lab.var("R_oven", 0.1, "K/W", "Thermal resistance to the room")
    sp = lab.add(Step(time=10.0, initial=20.0, final=180.0), "setpoint")
    lag = lab.add(TransferFunction(numerator=[1.0], denominator=[20.0, 1.0]), "thermocouple_lag")
    sensor = lab.chain(lag, lab.add(Bias(bias=20.0), "thermocouple"))  # lags the rise above the room
    heater = lab.pid("heater", sp, sensor, n=0.5, upper=3000.0, lower=0.0)
    door = lab.add(Pulse(amplitude=1000.0, period=1e6, duty=60 / 1e4, delay=900.0), "door_open")
    loss = lab.add(Gain(gain="1 / R_oven"), "loss")
    net = lab.sum("net_heat", "+--", heater, loss, door)
    temp = lab.chain(net, lab.add(Gain(gain="1 / C_oven"), "1/C"), lab.add(Integrator(initial=20.0), "temperature"))
    above_room = lab.add(Bias(bias=-20.0), "above_room")
    lab.chain(temp, above_room, loss)
    lab.wire(above_room, lag)
    lab.scope("scope", sp, temp, heater)
    lab.test("Bakes at 180 °C", "At most 5 °C over, within ±3 °C after 10 minutes, and back within ±5 °C two "
             "minutes after the door was open for a minute",
             below("temperature", 185.0), within("temperature", 177.0, 183.0, 600.0, 900.0),
             within("temperature", 175.0, 185.0, 1080.0))  # fmt: skip
    return lab


def shower() -> Lab:
    """Shower: a mixing valve (0 = cold, 1 = hot) and 2 s of pipe between the valve and the skin (dead time)."""
    lab = Lab("pid_shower", 60.0, max_step=0.02)
    lab.var("Kp", 0.008, "1/K", "Proportional gain")
    lab.var("Ki", 0.006, "1/(K·s)", "Integral gain")
    lab.var("Kd", 0.0, "s/K", "Derivative gain")
    sp = lab.add(Step(time=1.0, initial=15.0, final=38.0), "setpoint")
    hot = lab.add(Step(time=30.0, initial=60.0, final=50.0), "hot_supply")  # someone else opens a hot tap
    cold = lab.add(Constant(value=15.0), "cold_supply")
    measured = lab.add(SensorModel(delay=100, sample_time=0.02), "at_the_skin")  # 2 s of pipe
    valve_cmd = lab.pid("valve", sp, measured, upper=1.0, lower=0.0)
    valve = lab.chain(valve_cmd, lab.add(TransferFunction(numerator=[1.0], denominator=[0.5, 1.0]), "valve_lag"))
    span = lab.sum("hot_minus_cold", "+-", hot, cold)
    mixed = lab.sum("mixed", "++", cold, lab.product("hot_share", valve, span))
    lab.wire(mixed, measured)
    lab.scope("scope", sp, measured, valve_cmd)
    lab.test("A comfortable shower", "38 °C ±1 after 15 s, never above 42 °C (scalding), and back within ±1.5 °C "
             "15 s after the hot supply dropped",
             below("at_the_skin", 42.0), within("at_the_skin", 37.0, 39.0, 15.0, 30.0),
             within("at_the_skin", 36.5, 39.5, 45.0))  # fmt: skip
    return lab


def greenhouse() -> Lab:
    """Greenhouse over a day: outdoor temperature and sunshine follow the sun, a 40 kW heater holds 20 °C."""
    lab = Lab("pid_greenhouse", 86400.0, max_step=60.0)
    lab.var("Kp", 8000.0, "W/K", "Proportional gain")
    lab.var("Ki", 4.0, "W/(K·s)", "Integral gain")
    lab.var("Kd", 0.0, "W·s/K", "Derivative gain")
    lab.var("UA", 1500.0, "W/K", "Heat loss of the glass")
    lab.var("C_house", 3e6, "J/K", "Heat capacity of air, soil and plants")
    sp = lab.add(Constant(value=20.0), "setpoint")
    outdoor = lab.add(Sine(amplitude=6.0, frequency=2 * math.pi / 86400, phase=-math.pi / 2, bias=2.0), "outdoor")
    sun_raw = lab.add(Sine(amplitude=12000.0, frequency=2 * math.pi / 86400, phase=-math.pi / 2), "sun_wave")
    sun = lab.chain(sun_raw, lab.add(Saturation(upper=1e9, lower=0.0), "sunshine"))
    temp = lab.add(Integrator(initial=20.0), "temperature")
    heater = lab.pid("heater", sp, temp, upper=40000.0, lower=0.0)
    loss = lab.chain(lab.sum("indoor_minus_outdoor", "+-", temp, outdoor), lab.add(Gain(gain="UA"), "loss"))
    lab.chain(lab.sum("net_heat", "++-", heater, sun, loss), lab.add(Gain(gain="1 / C_house"), "1/C"), temp)
    lab.scope("scope", sp, temp, heater)
    lab.scope("weather", outdoor, sun)
    lab.test("Plants kept at 20 °C", "Within ±1 °C all day, through the cold night and the sunny afternoon",
             within("temperature", 19.0, 21.0, 3600.0))  # fmt: skip
    return lab


def hotend() -> Lab:
    """3D printer hot end: a 40 W cartridge, 8 J/K, a thermistor that lags 2 s, and a part-cooling fan."""
    lab = Lab("pid_hotend", 400.0, max_step=0.1)
    lab.var("Kp", 4.0, "W/K", "Proportional gain")
    lab.var("Ki", 0.3, "W/(K·s)", "Integral gain")
    lab.var("Kd", 12.0, "W·s/K", "Derivative gain")
    sp = lab.add(Step(time=5.0, initial=25.0, final=210.0), "setpoint")
    fan = lab.add(Step(time=200.0, initial=0.0, final=0.03), "fan")  # W/K more loss with the fan on
    temp = lab.add(Integrator(initial=25.0), "temperature")
    rise = lab.add(Bias(bias=-25.0), "above_room")
    lab.wire(temp, rise)
    lag = lab.add(TransferFunction(numerator=[1.0], denominator=[2.0, 1.0]), "thermistor_lag")
    lab.wire(rise, lag)
    sensor = lab.chain(lag, lab.add(Bias(bias=25.0), "thermistor"))  # lags the rise above the room
    heater = lab.pid("heater", sp, sensor, n=2.0, upper=40.0, lower=0.0)
    conductance = lab.add(Bias(bias=1 / 6), "conductance")  # 6 K/W without the fan
    lab.wire(fan, conductance)
    loss = lab.product("loss", rise, conductance)
    lab.chain(lab.sum("net_heat", "+-", heater, loss), lab.add(Gain(gain=1 / 8), "1/C"), temp)
    lab.scope("scope", sp, sensor, heater)
    lab.test("Prints at 210 °C", "At most 3 °C over (filament burns), within ±1 °C two minutes after the start, and "
             "within ±2 °C when the fan starts",
             below("thermistor", 213.0), within("thermistor", 209.0, 211.0, 125.0, 200.0),
             within("thermistor", 208.0, 212.0, 200.0))  # fmt: skip
    return lab


def battery_cooling() -> Lab:
    """Battery cooling: a pump moves coolant through the pack; heat removed is flow × (cell − coolant)."""
    lab = Lab("pid_battery_cooling", 900.0, max_step=0.5)
    lab.var("Kp", -0.4, "1/K", "Proportional gain (negative: more flow cools)")
    lab.var("Ki", -0.02, "1/(K·s)", "Integral gain")
    lab.var("Kd", 0.0, "s/K", "Derivative gain")
    sp = lab.add(Constant(value=35.0), "setpoint")
    load = lab.add(Pulse(amplitude=3000.0, period=300.0, duty=50.0, delay=60.0), "pack_heat_pulses")
    base = lab.add(Constant(value=500.0), "pack_heat_base")
    temp = lab.add(Integrator(initial=30.0), "cell_temperature")
    pump = lab.pid("pump", sp, temp, upper=1.0, lower=0.05)
    above = lab.add(Bias(bias=-25.0), "above_coolant")
    lab.wire(temp, above)
    removed = lab.chain(lab.product("flow_x_dT", pump, above), lab.add(Gain(gain=600.0), "heat_removed"))
    lab.chain(lab.sum("net_heat", "++-", base, load, removed), lab.add(Gain(gain=1 / 20000), "1/C"), temp)
    lab.scope("scope", sp, temp, pump)
    lab.test(
        "Cells kept cool",
        "Never above 38 °C under the heavy pulses, and within ±1.5 °C of 35 °C after warming up",
        below("cell_temperature", 38.0),
        within("cell_temperature", 33.5, 36.5, 200.0),
    )
    return lab


# ====================================================================== motion and mechanics


def conveyor() -> Lab:
    """Conveyor belt: speed from the motor voltage (0–48 V), slowed by the boxes put on it."""
    lab = Lab("pid_conveyor", 30.0, max_step=0.02)
    lab.var("Kp", 60.0, "V/(m/s)", "Proportional gain")
    lab.var("Ki", 120.0, "V/m", "Integral gain")
    lab.var("Kd", 0.0, "V·s/m", "Derivative gain")
    sp = lab.add(Step(time=1.0, initial=0.0, final=1.5), "setpoint")
    boxes = lab.add(Pulse(amplitude=8.0, period=10.0, duty=50.0, delay=8.0), "boxes")  # V lost to the load
    speed = lab.add(TransferFunction(numerator=[0.05], denominator=[0.8, 1.0]), "speed")
    motor = lab.pid("motor", sp, speed, upper=48.0, lower=0.0)
    lab.wire(lab.sum("effective_voltage", "+-", motor, boxes), speed)
    lab.scope("scope", sp, speed, motor)
    lab.test("Steady belt", "1.5 m/s ±2 % after 4 s, and back within ±2 % 1.5 s after boxes arrive or leave",
             within("speed", 1.47, 1.53, 4.0, 8.0), within("speed", 1.47, 1.53, 9.5, 13.0),
             within("speed", 1.47, 1.53, 14.5, 18.0), below("speed", 1.6))  # fmt: skip
    return lab


def hydraulic() -> Lab:
    """Hydraulic cylinder: the valve sets the piston's speed (an integrating plant), with a dead band ±5 %."""
    lab = Lab("pid_hydraulic", 12.0, max_step=0.005)
    lab.var("Kp", 25.0, "1/m", "Proportional gain")
    lab.var("Ki", 0.0, "1/(m·s)", "Integral gain")
    lab.var("Kd", 0.0, "s/m", "Derivative gain")
    lab.var("dead_band", 0.05, "", "Valve dead band (fraction of full opening)")
    sp = lab.add(Step(time=0.5, initial=0.0, final=0.2), "setpoint")
    pos = lab.add(Integrator(), "position")
    valve = lab.pid("valve", sp, pos, upper=1.0, lower=-1.0)
    dz = lab.add(DeadZone(start="-dead_band", end="dead_band"), "dead_band_zone")
    lag = lab.add(TransferFunction(numerator=[1.0], denominator=[0.03, 1.0]), "spool")
    lab.chain(valve, dz, lag, lab.add(Gain(gain=0.5), "flow_to_speed"), pos)  # 0.5 m/s at full opening
    lab.scope("scope", sp, pos, valve)
    lab.test("Moves to 200 mm and stays", "Within ±2.5 mm after 2 s, no overshoot over 5 mm, and still: the "
             "valve does not hunt in its dead band", within("position", 0.1975, 0.2025, 2.5),
             below("position", 0.205))  # fmt: skip
    return lab


def robot_arm() -> Lab:
    """Robot arm joint: gravity pulls with m·g·l·sin θ; the motor gives ±25 N·m; a payload is picked up."""
    lab = Lab("pid_robot_arm", 10.0, max_step=0.005)
    lab.var("Kp", 120.0, "N·m/rad", "Proportional gain")
    lab.var("Ki", 150.0, "N·m/(rad·s)", "Integral gain")
    lab.var("Kd", 18.0, "N·m·s/rad", "Derivative gain")
    lab.var("J_arm", 0.6, "kg·m²", "Inertia of the arm")
    sp = lab.add(Step(time=0.5, initial=0.0, final=math.pi / 2), "setpoint")
    payload = lab.add(Step(time=5.0, initial=1.0, final=2.0), "mass")  # kg at the end, picked up at 5 s
    angle = lab.add(Integrator(), "angle")
    rate = lab.add(Integrator(), "rate")
    torque = lab.pid("motor", sp, angle, upper=25.0, lower=-25.0)
    sin = lab.add(MathFunction(function="sin"), "sin")
    lab.wire(angle, sin)
    gravity = lab.chain(lab.product("m_sin", payload, sin), lab.add(Gain(gain=9.81 * 0.5), "gravity"))
    friction = lab.add(Gain(gain=0.5), "friction")
    lab.wire(rate, friction)
    lab.chain(lab.sum("net_torque", "+--", torque, gravity, friction), lab.add(Gain(gain="1 / J_arm"), "1/J"),
              rate, angle)  # fmt: skip
    lab.scope("scope", sp, angle, torque)
    lab.test("Reaches 90° and holds the payload", "Within ±0.02 rad after 2.5 s, overshoot under 0.1 rad, and "
             "within ±0.03 rad 1.5 s after picking up the payload",
             below("angle", math.pi / 2 + 0.1), within("angle", math.pi / 2 - 0.02, math.pi / 2 + 0.02, 2.5, 5.0),
             within("angle", math.pi / 2 - 0.03, math.pi / 2 + 0.03, 6.5))  # fmt: skip
    return lab


def maglev() -> Lab:
    """Magnetic levitation: a steel ball under an electromagnet, unstable (it falls or sticks) without control."""
    lab = Lab("pid_maglev", 1.0, max_step=1e-4)
    lab.var("Kp", 300.0, "A/m", "Proportional gain")
    lab.var("Ki", 3000.0, "A/(m·s)", "Integral gain")
    lab.var("Kd", 6.0, "A·s/m", "Derivative gain")
    # Linearized at a 10 mm gap: x'' = 1960 x + 30 Δi (x: up from there, towards the magnet, in m; Δi in A).
    # Closer to the magnet it pulls harder (the 1960 x): unstable.
    step = lab.add(Step(time=0.2, initial=0.0, final=0.002), "new_gap")  # 2 mm higher
    # A step would kick the ball (and the D term): the new gap is approached smoothly, in about 0.1 s.
    sp = lab.chain(step, lab.add(TransferFunction(numerator=[1.0], denominator=[0.03, 1.0]), "setpoint"))
    knock = lab.add(Pulse(amplitude=0.3, period=10.0, duty=0.05, delay=0.6), "knock")  # m/s² for 5 ms
    pos = lab.add(Integrator(), "gap_change")
    vel = lab.add(Integrator(), "velocity")
    coil = lab.pid("coil", sp, pos, n=500.0, upper=2.0, lower=-2.0, error="error")
    lag = lab.add(TransferFunction(numerator=[30.0], denominator=[0.002, 1.0]), "coil_lag")
    lab.wire(coil, lag)
    unstable = lab.add(Gain(gain=1960.0), "magnet_pull")
    lab.wire(pos, unstable)
    lab.chain(lab.sum("acceleration", "+++", lag, unstable, knock), vel, pos)
    lab.scope("scope", sp, pos, coil)
    lab.test("Floats where it is told", "Within ±0.1 mm of the new gap after 0.25 s, overshoot under 0.5 mm, "
             "and back within ±0.1 mm 0.2 s after the knock",
             within("gap_change", 0.0019, 0.0021, 0.45, 0.6), below("gap_change", 0.0025),
             within("gap_change", 0.0019, 0.0021, 0.8))  # fmt: skip
    return lab


def ball_beam() -> Lab:
    """Ball and beam: the outer PID tilts the beam to roll the ball; an inner P loop turns the beam's motor."""
    lab = Lab("pid_ball_beam", 20.0, max_step=0.002)
    lab.var("Kp", 2.0, "rad/m", "Outer (ball position) proportional gain")
    lab.var("Ki", 0.1, "rad/(m·s)", "Outer integral gain")
    lab.var("Kd", 1.2, "rad·s/m", "Outer derivative gain")
    lab.var("Kp_in", 40.0, "1/s", "Inner (beam angle) proportional gain")
    lab.var("Ki_in", 0.0, "1/s²", "Inner integral gain")
    lab.var("Kd_in", 0.0, "", "Inner derivative gain")
    sp = lab.add(Step(time=1.0, initial=0.0, final=0.3), "setpoint")  # m along the beam
    ball = lab.add(Integrator(), "ball_position")
    ball_v = lab.add(Integrator(), "ball_velocity")
    angle = lab.add(Integrator(), "beam_angle")
    angle_ref = lab.pid("tilt", sp, ball, n=20.0, upper=0.25, lower=-0.25)
    motor = lab.pid("beam_motor", angle_ref, angle, gains=("Kp_in", "Ki_in", "Kd_in"), upper=3.0, lower=-3.0)
    lab.wire(motor, angle)  # rad/s
    lab.chain(angle, lab.add(Gain(gain=9.81 * 5 / 7), "rolling"), ball_v, ball)
    lab.scope("scope", sp, ball, angle_ref)
    lab.scope("inner_loop", angle_ref, angle, motor)
    lab.test(
        "Ball rolls to 30 cm",
        "Within ±1 cm after 7 s, overshoot under 3 cm",
        within("ball_position", 0.29, 0.31, 8.0),
        below("ball_position", 0.33),
    )
    return lab


# ====================================================================== process control


def flow_valve() -> Lab:
    """Flow through a control valve, measured by a noisy flow meter: why D is often left out."""
    lab = Lab("pid_flow", 40.0, max_step=0.01)
    lab.var("Kp", 0.6, "%/(L/s)", "Proportional gain")
    lab.var("Ki", 1.5, "%/L", "Integral gain")
    lab.var("Kd", 0.0, "%·s/(L/s)", "Derivative gain")
    sp = lab.add(Step(time=2.0, initial=20.0, final=30.0), "setpoint")
    valve = lab.add(StateSpace(A=[[-1.0]], B=[[1.0]], C=[[1.0]], D=[[0.0]], initial=40.0), "valve_position")  # 1 s
    pressure = lab.add(Step(time=25.0, initial=0.5, final=0.42), "flow_per_percent")  # supply pressure drops
    flow = lab.product("flow", valve, pressure)
    meter = lab.add(SensorModel(noise=0.4, sample_time=0.01, seed=3), "flow_meter")
    lab.wire(flow, meter)
    cmd = lab.pid("controller", sp, meter, n=10.0, upper=100.0, lower=0.0, initial=40.0)  # starts at 20 L/s
    lab.wire(cmd, valve)
    lab.scope("scope", sp, meter, cmd)
    lab.test(
        "Steady flow",
        "Within ±1 L/s after 8 s and again 6 s after the supply pressure dropped",
        within("flow", 29.0, 31.0, 10.0, 24.9),
        within("flow", 29.0, 31.0, 31.0),
    )
    return lab


def pressure_tank() -> Lab:
    """Compressed-air receiver: a compressor's inlet valve against what the workshop's tools take out."""
    lab = Lab("pid_pressure", 300.0, max_step=0.1)
    lab.var("Kp", 1.5, "1/bar", "Proportional gain")
    lab.var("Ki", 0.08, "1/(bar·s)", "Integral gain")
    lab.var("Kd", 0.0, "s/bar", "Derivative gain")
    sp = lab.add(Constant(value=7.0), "setpoint")
    use = lab.add(Pulse(amplitude=0.12, period=120.0, duty=40.0, delay=60.0), "tools")  # bar/s taken
    base = lab.add(Constant(value=0.05), "leaks_and_base")
    pressure = lab.add(Integrator(initial=6.0), "pressure")
    inlet = lab.pid("inlet", sp, pressure, upper=1.0, lower=0.0)
    lab.chain(lab.sum("net_flow", "+--", lab.chain(inlet, lab.add(Gain(gain=0.3), "compressor")), use, base),
              pressure)  # fmt: skip
    lab.scope("scope", sp, pressure, inlet)
    lab.test("Pressure for the tools", "Between 6.6 and 7.4 bar from 30 s on, whatever the tools take",
             within("pressure", 6.6, 7.4, 30.0))  # fmt: skip
    return lab


def surge_tank() -> Lab:
    """Surge tank: its job is to smooth the flow to the next process, so the level may wander (averaging control)."""
    lab = Lab("pid_surge_tank", 1200.0, max_step=0.5)
    lab.var("Kp", -0.04, "(m³/s)/m", "Proportional gain (negative: a higher level opens the outlet)")
    lab.var("Ki", -0.00005, "(m³/s)/(m·s)", "Integral gain")
    lab.var("Kd", 0.0, "m²", "Derivative gain")
    sp = lab.add(Constant(value=2.0), "setpoint")  # m, half full
    batches = lab.add(Pulse(amplitude=0.06, period=200.0, duty=30.0, delay=50.0), "batches")
    steady = lab.add(Constant(value=0.02), "steady_inflow")
    level = lab.add(Integrator(initial=2.0, lower=0.0, upper=4.0), "level")
    outlet = lab.pid("outlet", sp, level, upper=0.1, lower=0.0)
    outflow = lab.add(Bias(bias=0.0), "outflow")
    lab.wire(outlet, outflow)
    lab.chain(lab.sum("net_flow", "++-", steady, batches, outflow), lab.add(Gain(gain=1 / 10), "1/area"), level)
    lab.scope("scope", sp, level, outflow)
    lab.test("Smooth outflow, tank never over- or underflows", "Level between 1 and 3 m, outflow between 0.02 "
             "and 0.05 m³/s once settled (the batches come in at 0.08)",
             within("level", 1.0, 3.0), within("outflow", 0.02, 0.05, 300.0))  # fmt: skip
    return lab


def ph() -> Lab:
    """pH neutralization: base is dosed into an acid stream; the titration curve makes the gain vary 100-fold."""
    lab = Lab("pid_ph", 600.0, max_step=0.2)
    lab.var("Kp", 0.3, "1/pH", "Proportional gain")
    lab.var("Ki", 0.02, "1/(pH·s)", "Integral gain")
    lab.var("Kd", 0.0, "s/pH", "Derivative gain")
    sp = lab.add(Step(time=300.0, initial=7.0, final=8.0), "setpoint")
    acid = lab.add(Step(time=150.0, initial=1.0, final=1.2), "acid_load")
    excess = lab.add(TransferFunction(numerator=[1.0], denominator=[30.0, 1.0]), "excess_base")
    dose = lab.pid("dosing", sp, lab.add(Bias(bias=0.0), "pH_meter"), upper=2.0, lower=0.0, initial=1.0)
    lab.wire(lab.sum("base_minus_acid", "+-", dose, acid), excess)
    curve = lab.add(Lookup1D(breakpoints=[-1.0, -0.3, -0.1, -0.03, -0.01, 0.0, 0.01, 0.03, 0.1, 0.3, 1.0],
                             table=[2.0, 2.6, 3.1, 3.6, 4.2, 7.0, 9.8, 10.4, 10.9, 11.4, 12.0]), "titration")  # fmt: skip
    lab.chain(excess, curve, lab.d.block("pH_meter"))
    lab.scope("scope", sp, curve, dose)
    lab.test(
        "Neutral water out",
        "pH 7 ±0.3 before the setpoint change, never below 5.5 when the acid load grows "
        "(and back within ±0.3 in a minute), 8 ±0.3 at the end",
        within("titration", 6.7, 7.3, 100.0, 150.0),
        above("titration", 5.5, 100.0),
        within("titration", 6.7, 7.3, 210.0, 300.0),
        within("titration", 7.7, 8.3, 500.0),
    )
    return lab


def heat_exchanger() -> Lab:
    """Steam heat exchanger in cascade: the outer PID sets the steam flow, the inner PID holds it."""
    lab = Lab("pid_heat_exchanger", 900.0, max_step=0.2)
    lab.var("Kp", 0.05, "(kg/s)/K", "Outer (temperature) proportional gain")
    lab.var("Ki", 0.001, "(kg/s)/(K·s)", "Outer integral gain")
    lab.var("Kd", 0.0, "kg/K", "Outer derivative gain")
    lab.var("Kp_in", 1.0, "1/(kg/s)", "Inner (steam flow) proportional gain")
    lab.var("Ki_in", 2.0, "1/kg", "Inner integral gain")
    lab.var("Kd_in", 0.0, "s/(kg/s)", "Inner derivative gain")
    sp = lab.add(Step(time=20.0, initial=60.0, final=70.0), "setpoint")
    supply = lab.add(Step(time=450.0, initial=1.0, final=0.85), "steam_pressure")  # the boiler drops
    flow = lab.add(StateSpace(A=[[-0.5]], B=[[0.5]], C=[[1.0]], D=[[0.0]], initial=0.5), "steam_flow")  # 2 s lag
    flow_ref = lab.add(Bias(bias=0.5), "flow_setpoint")  # around the operating point
    outer = lab.pid("temperature_ctrl", sp, lab.add(Bias(bias=60.0), "temp_meter"), upper=0.5, lower=-0.5)
    lab.wire(outer, flow_ref)
    valve = lab.pid("flow_ctrl", flow_ref, flow, gains=("Kp_in", "Ki_in", "Kd_in"), upper=1.0, lower=0.0,
                    initial=0.5)  # fmt: skip
    lab.wire(lab.product("steam_through_valve", valve, supply), flow)
    # 40 K per kg/s of steam with a 60 s lag, starting at the balance of 0.5 kg/s: 20 K over the inlet.
    heat = lab.add(StateSpace(A=[[-1 / 60]], B=[[40 / 60]], C=[[1.0]], D=[[0.0]], initial=20.0), "heating")
    lab.wire(flow, heat)
    outlet = lab.chain(heat, lab.add(Bias(bias=40.0), "outlet"))  # inlet water 40 °C
    meter = lab.add(SensorModel(delay=25, sample_time=0.2), "temp_sensor")  # 5 s transport to the sensor
    lab.chain(outlet, lab.add(Bias(bias=-60.0), "from_60"), meter, lab.d.block("temp_meter"))  # reads 60 at first
    lab.scope("scope", sp, outlet, outer)
    lab.scope("inner_loop", flow_ref, flow, valve)
    lab.test("Hot water at 70 °C", "Within ±1 °C after 4 minutes, overshoot under 2 °C, within ±1.5 °C when "
             "the boiler pressure drops", below("outlet", 72.0), within("outlet", 69.0, 71.0, 260.0, 450.0),
             within("outlet", 68.5, 71.5, 450.0))  # fmt: skip
    return lab


# ====================================================================== electrical and power


def grid_frequency() -> Lab:
    """Grid frequency: a power plant's governor answers a load step (droop), the integral brings back 50 Hz."""
    lab = Lab("pid_grid_frequency", 120.0, max_step=0.05)
    lab.var("Kp", 20.0, "pu/pu", "Proportional gain (1/droop: 5 %)")
    lab.var("Ki", 1.0, "pu/(pu·s)", "Integral gain (secondary control)")
    lab.var("Kd", 0.0, "pu·s/pu", "Derivative gain")
    sp = lab.add(Constant(value=0.0), "setpoint")
    load = lab.add(Step(time=2.0, initial=0.0, final=0.1), "load_step")  # 10 % more load
    dev = lab.add(Integrator(), "freq_deviation")
    gov = lab.pid("governor", sp, dev, upper=0.3, lower=-0.3)
    turbine = lab.chain(gov, lab.add(TransferFunction(numerator=[1.0], denominator=[0.2, 1.0]), "valve"),
                        lab.add(TransferFunction(numerator=[1.0], denominator=[6.0, 1.0]), "turbine"))  # fmt: skip
    damping = lab.add(Gain(gain=1.0), "load_damping")
    lab.wire(dev, damping)
    lab.chain(lab.sum("power_balance", "+--", turbine, load, damping), lab.add(Gain(gain=1 / 10), "1/2H"), dev)
    hz = lab.chain(dev, lab.add(Gain(gain=50.0), "to_hz"), lab.add(Bias(bias=50.0), "frequency"))
    lab.scope("scope", lab.add(Constant(value=50.0), "nominal"), hz, gov)
    lab.test(
        "Frequency held",
        "Never below 49.1 Hz (load shedding starts at 49.0), and back within ±0.02 Hz of 50 after a minute",
        above("frequency", 49.1),
        within("frequency", 49.98, 50.02, 70.0),
    )
    return lab


def battery_charger() -> Lab:
    """CC/CV charger: one PI on the voltage, its output limit is the charging current (constant current)."""
    lab = Lab("pid_battery_charger", 900.0, max_step=0.5)
    lab.var("Kp", 20.0, "A/V", "Proportional gain")
    lab.var("Ki", 5.0, "A/(V·s)", "Integral gain")
    lab.var("Kd", 0.0, "A·s/V", "Derivative gain")
    lab.var("I_max", 2.0, "A", "Charging current (the CC phase)")
    sp = lab.add(Constant(value=4.2), "setpoint")  # V, a Li-ion cell
    voltmeter = lab.add(TransferFunction(numerator=[1.0], denominator=[0.5, 1.0]), "voltmeter")
    current = lab.pid("charger", sp, voltmeter, upper=2.0, lower=0.0,
                      anti_windup="back_calculation")  # fmt: skip
    soc = lab.add(Integrator(initial=0.2, upper=1.0), "state_of_charge")
    lab.chain(current, lab.add(Gain(gain=1 / (3600 * 0.25)), "1/capacity"), soc)  # a small 0.25 Ah cell
    ocv = lab.add(Lookup1D(breakpoints=[0.0, 0.1, 0.5, 0.9, 1.0], table=[3.0, 3.5, 3.75, 4.05, 4.2]), "open_circuit")
    lab.wire(soc, ocv)
    drop = lab.add(Gain(gain=0.06), "internal_resistance")
    lab.wire(current, drop)
    terminal = lab.sum("terminal_voltage", "++", ocv, drop)
    lab.wire(terminal, voltmeter)
    lab.scope("scope", sp, terminal, current)
    lab.test(
        "Charged safely",
        "Never above 4.22 V, the current never above 2 A, and 4.2 V ±10 mV at the end",
        below("terminal_voltage", 4.22),
        below("charger", 2.0),
        within("terminal_voltage", 4.19, 4.21, 800.0),
    )
    return lab


def motor_cascade() -> Lab:
    """DC motor in cascade: an inner PI holds the current (torque), an outer PI the speed, against a load."""
    lab = Lab("pid_motor_cascade", 1.0, max_step=1e-4)
    lab.var("Kp", 0.5, "A/(rad/s)", "Outer (speed) proportional gain")
    lab.var("Ki", 10.0, "A/rad", "Outer integral gain")
    lab.var("Kd", 0.0, "A·s/rad", "Outer derivative gain")
    lab.var("Kp_in", 2.0, "V/A", "Inner (current) proportional gain")
    lab.var("Ki_in", 1000.0, "V/(A·s)", "Inner integral gain")
    lab.var("Kd_in", 0.0, "V·s/A", "Inner derivative gain")
    sp = lab.add(Step(time=0.05, initial=0.0, final=100.0), "setpoint")  # rad/s
    load = lab.add(Step(time=0.6, initial=0.0, final=0.3), "load_torque")
    current = lab.add(Integrator(), "current")
    speed = lab.add(Integrator(), "speed")
    i_ref = lab.pid("speed_ctrl", sp, speed, upper=10.0, lower=-10.0)
    volts = lab.pid("current_ctrl", i_ref, current, gains=("Kp_in", "Ki_in", "Kd_in"), upper=24.0, lower=-24.0)
    back_emf = lab.add(Gain(gain=0.05), "back_emf")
    lab.wire(speed, back_emf)
    resistance = lab.add(Gain(gain=1.0), "resistance")
    lab.wire(current, resistance)
    lab.chain(lab.sum("coil_voltage", "+--", volts, back_emf, resistance), lab.add(Gain(gain=1 / 0.002), "1/L"),
              current)  # fmt: skip
    torque = lab.add(Gain(gain=0.05), "torque_constant")
    lab.wire(current, torque)
    lab.chain(lab.sum("net_torque", "+-", torque, load), lab.add(Gain(gain=1 / 2e-4), "1/J"), speed)
    lab.scope("scope", sp, speed, i_ref)
    lab.scope("inner_loop", i_ref, current, volts)
    lab.test("Speed held under load", "100 rad/s ±2 % after 0.2 s, current within ±10 A, back within ±2 % 0.15 s "
             "after the load", within("speed", 98.0, 102.0, 0.25, 0.6), within("current", -10.5, 10.5),
             within("speed", 98.0, 102.0, 0.75))  # fmt: skip
    return lab


def buck_converter() -> Lab:
    """Buck converter (averaged): 12 V in, 5 V out through an LC filter, with a load step."""
    lab = Lab("pid_buck_converter", 0.01, max_step=2e-6)
    lab.var("Kp", 0.015, "1/V", "Proportional gain")
    lab.var("Ki", 800.0, "1/(V·s)", "Integral gain")
    lab.var("Kd", 8e-06, "s/V", "Derivative gain")
    sp = lab.add(Step(time=0.0005, initial=0.0, final=5.0), "setpoint")
    load = lab.add(Step(time=0.006, initial=0.5, final=1.0), "load_conductance")  # 2 Ω → 1 Ω
    duty = lab.pid("duty_ctrl", sp, lab.add(Bias(bias=0.0), "vout_sense"), n=20000.0, upper=0.95, lower=0.0)
    current = lab.add(Integrator(), "inductor_current")
    vout = lab.add(Integrator(), "vout")
    vin = lab.chain(duty, lab.add(Gain(gain=12.0), "switch_node"))
    lab.chain(lab.sum("across_L", "+-", vin, vout), lab.add(Gain(gain=1 / 22e-6), "1/L"), current)
    load_i = lab.product("load_current", vout, load)
    lab.chain(lab.sum("into_C", "+-", current, load_i), lab.add(Gain(gain=1 / 100e-6), "1/C"), vout)
    lab.wire(vout, lab.d.block("vout_sense"))
    lab.scope("scope", sp, vout, duty)
    lab.test("5 V for the electronics", "Within ±2 % after 2.5 ms, never above 5.5 V, and within ±3 % after the "
             "load step", below("vout", 5.5), within("vout", 4.9, 5.1, 0.003, 0.006),
             within("vout", 4.85, 5.15, 0.0075))  # fmt: skip
    return lab


# ====================================================================== vehicles, ships and aircraft


def drone_altitude() -> Lab:
    """Quadcopter altitude: thrust against gravity (a double integrator), with a hover feed-forward. It hovers at 2 m
    and is told to climb to 10 m."""
    lab = Lab("pid_drone_altitude", 25.0, max_step=0.005)
    lab.var("Kp", 8.0, "N/m", "Proportional gain")
    lab.var("Ki", 0.3, "N/(m·s)", "Integral gain")
    lab.var("Kd", 7.0, "N·s/m", "Derivative gain")
    lab.var("hover", 11.77, "N", "Feed-forward: the thrust that holds the drone's weight (0 to leave it to I)")
    sp = lab.add(Step(time=1.0, initial=2.0, final=10.0), "setpoint")  # from hovering at 2 m
    height = lab.add(Integrator(initial=2.0), "height")
    climb = lab.add(Integrator(), "climb_rate")
    pid = lab.pid("altitude", sp, height, upper=17.6, lower=-11.7)
    thrust = lab.chain(lab.sum("thrust_cmd", "++", pid, lab.add(Constant(value="hover"), "hover_thrust")),
                       lab.add(Saturation(upper=29.4, lower=0.0), "thrust"))  # fmt: skip
    weight = lab.add(Constant(value=1.2 * 9.81), "weight")
    downdraft = lab.add(Step(time=14.0, initial=0.0, final=2.5), "downdraft")
    drag = lab.add(Gain(gain=0.3), "drag")
    lab.wire(climb, drag)
    lab.chain(lab.sum("net_force", "+---", thrust, weight, drag, downdraft), lab.add(Gain(gain=1 / 1.2), "1/m"),
              climb, height)  # fmt: skip
    lab.scope("scope", sp, height, thrust)
    lab.test("Climbs to 10 m and holds it", "Overshoot under 1 m, within ±0.3 m 10 s after the start, back within "
             "±0.3 m 5 s after the downdraft", below("height", 11.0), within("height", 9.7, 10.3, 11.0, 14.0),
             within("height", 9.7, 10.3, 19.0))  # fmt: skip
    return lab


def quad_attitude() -> Lab:
    """Quadcopter roll in cascade: an inner PI on the gyro's roll rate, an outer P on the roll angle."""
    lab = Lab("pid_quad_attitude", 3.0, max_step=5e-4)
    lab.var("Kp", 8.0, "1/s", "Outer (angle) proportional gain")
    lab.var("Ki", 0.0, "1/s²", "Outer integral gain")
    lab.var("Kd", 0.0, "", "Outer derivative gain")
    lab.var("Kp_in", 0.2, "N·m/(rad/s)", "Inner (rate) proportional gain")
    lab.var("Ki_in", 2.0, "N·m/rad", "Inner integral gain")
    lab.var("Kd_in", 0.002, "N·m·s/rad", "Inner derivative gain")
    sp = lab.add(Step(time=0.2, initial=0.0, final=0.3), "setpoint")  # rad
    gust = lab.add(Step(time=1.5, initial=0.0, final=0.05), "gust_torque")
    angle = lab.add(Integrator(), "roll_angle")
    rate = lab.add(Integrator(), "roll_rate")
    gyro = lab.add(SensorModel(noise=0.02, sample_time=0.002, seed=5), "gyro")
    lab.wire(rate, gyro)
    rate_ref = lab.pid("angle_ctrl", sp, angle, upper=4.0, lower=-4.0)
    torque_cmd = lab.pid("rate_ctrl", rate_ref, gyro, gains=("Kp_in", "Ki_in", "Kd_in"), n=50.0, upper=0.5,
                         lower=-0.5)  # fmt: skip
    motors = lab.add(TransferFunction(numerator=[1.0], denominator=[0.02, 1.0]), "motors")
    lab.wire(torque_cmd, motors)
    lab.chain(lab.sum("net_torque", "+-", motors, gust), lab.add(Gain(gain=1 / 0.01), "1/J"), rate, angle)
    lab.scope("scope", sp, angle, rate_ref)
    lab.scope("inner_loop", rate_ref, gyro, torque_cmd)
    lab.test("Rolls 0.3 rad and holds against the gust", "Within ±0.015 rad after 0.6 s, overshoot under "
             "0.05 rad, back within ±0.02 rad 0.5 s after the gust",
             below("roll_angle", 0.35), within("roll_angle", 0.285, 0.315, 0.8, 1.5),
             within("roll_angle", 0.28, 0.32, 2.0))  # fmt: skip
    return lab


def ship_heading() -> Lab:
    """Ship autopilot: the rudder turns the ship (Nomoto model), the heading integrates the turn rate."""
    lab = Lab("pid_ship_heading", 500.0, max_step=0.1)
    lab.var("Kp", 6.0, "°/°", "Proportional gain")
    lab.var("Ki", 0.02, "1/s", "Integral gain")
    lab.var("Kd", 90.0, "s", "Derivative gain")
    sp = lab.add(Step(time=10.0, initial=0.0, final=30.0), "setpoint")  # degrees
    current = lab.add(Step(time=150.0, initial=0.0, final=0.3), "sea_current")  # °/s of drift
    heading = lab.add(Integrator(), "heading")
    rudder_cmd = lab.pid("autopilot", sp, heading, n=1.0, upper=35.0, lower=-35.0)
    rudder = lab.chain(rudder_cmd, lab.add(RateLimiter(rising_rate=3.0, falling_rate=-3.0, sample_time=0.05), "rudder"))
    turn = lab.add(TransferFunction(numerator=[0.08], denominator=[25.0, 1.0]), "turn_rate")
    lab.wire(rudder, turn)
    lab.chain(lab.sum("drift", "++", turn, current), heading)
    lab.scope("scope", sp, heading, rudder)
    lab.test("Holds the new course", "Overshoot under 3°, within ±1° 100 s after the order, never more than 3° "
             "off when the current sets in, and within ±0.5° (no lasting error) 250 s later",
             below("heading", 33.0), within("heading", 29.0, 31.0, 110.0, 150.0), within("heading", 27.0, 33.0, 150.0),
             within("heading", 29.5, 30.5, 400.0))  # fmt: skip
    return lab


def lane_keeping() -> Lab:
    """Lane keeping: the steering turns the car, the heading moves it sideways; gains depend on the speed."""
    lab = Lab("pid_lane_keeping", 12.0, max_step=0.002)
    lab.var("v", 25.0, "m/s", "Vehicle speed (90 km/h)")  # first: the gains may be written in terms of it
    lab.var("Kp", 0.04, "rad/m", "Proportional gain")
    lab.var("Ki", 0.01, "rad/(m·s)", "Integral gain")
    lab.var("Kd", 0.04, "rad·s/m", "Derivative gain")
    sp = lab.add(Step(time=1.0, initial=0.0, final=0.5), "setpoint")  # move 0.5 m to the left in the lane
    wind = lab.add(Step(time=7.0, initial=0.0, final=0.3), "crosswind")  # m/s sideways
    offset = lab.add(Integrator(), "lateral_offset")
    heading = lab.add(Integrator(), "heading")
    steer = lab.pid("steering", sp, offset, n=20.0, upper=0.05, lower=-0.05)
    actuator = lab.add(TransferFunction(numerator=[1.0], denominator=[0.1, 1.0]), "steering_actuator")
    lab.wire(steer, actuator)
    lab.chain(actuator, lab.add(Gain(gain="v / 2.7"), "yaw_from_steering"), heading)  # wheelbase 2.7 m
    side = lab.add(Gain(gain="v"), "sideways_speed")
    lab.wire(heading, side)
    lab.chain(lab.sum("lateral_speed", "++", side, wind), offset)
    lab.scope("scope", sp, offset, steer)
    lab.test("Stays in the lane", "Overshoot under 0.15 m, within ±5 cm after 4 s, and within ±10 cm in the "
             "crosswind", below("lateral_offset", 0.65), within("lateral_offset", 0.45, 0.55, 5.0, 7.0),
             within("lateral_offset", 0.4, 0.6, 7.0))  # fmt: skip
    return lab


def wind_turbine() -> Lab:
    """Wind turbine above rated wind: blade pitch holds the rotor speed; the aerodynamic gain grows with the wind."""
    lab = Lab("pid_wind_turbine", 120.0, max_step=0.02)
    lab.var("Kp", 15.0, "°/(rad/s)", "Proportional gain")
    lab.var("Ki", 5.0, "°/rad", "Integral gain")
    lab.var("Kd", 0.0, "°·s/(rad/s)", "Derivative gain")
    sp = lab.add(Constant(value=1.6), "setpoint")  # rad/s rated rotor speed
    wind = lab.add(Lookup1D(breakpoints=[0.0, 20.0, 25.0, 60.0, 65.0, 120.0], table=[13.0, 13.0, 17.0, 17.0, 23.0,
                                                                                         23.0]), "wind")  # fmt: skip
    clock_src = lab.add(Ramp(slope=1.0), "clock")
    lab.wire(clock_src, wind)
    speed = lab.add(Integrator(initial=1.6), "rotor_speed")
    pitch_cmd = lab.pid("pitch_ctrl", lab.add(Gain(gain=-1.0), "neg_setpoint"), lab.add(Gain(gain=-1.0),
                        "neg_speed"), upper=30.0, lower=0.0)  # fmt: skip
    lab.wire(sp, lab.d.block("neg_setpoint"))
    lab.wire(speed, lab.d.block("neg_speed"))
    pitch = lab.chain(pitch_cmd, lab.add(RateLimiter(rising_rate=8.0, falling_rate=-8.0, sample_time=0.02), "pitch"))
    # Aerodynamic torque: a·V² at zero pitch, less with pitch; the sensitivity to pitch grows with V².
    v2 = lab.product("wind_squared", wind, wind)
    blade = lab.chain(pitch, lab.add(Gain(gain=-1 / 25.0), "pitch_effect"), lab.add(Bias(bias=1.0), "lift_share"))
    aero = lab.chain(lab.product("aero", v2, blade), lab.add(Gain(gain=1 / 169.0), "per_rated"))
    gen = lab.add(Constant(value=1.0), "generator_torque")  # pu: rated
    lab.chain(lab.sum("net_torque", "+-", aero, gen), lab.add(Gain(gain=1 / 4.0), "1/J"), speed)
    lab.scope("scope", sp, speed, pitch)
    lab.scope("weather", wind)
    lab.test("Rotor at rated speed in every wind", "1.6 rad/s ±10 % at 17 m/s and at 23 m/s once the pitch has "
             "caught up, never over 2.0", below("rotor_speed", 2.0), within("rotor_speed", 1.44, 1.76, 40.0, 60.0),
             within("rotor_speed", 1.44, 1.76, 85.0))  # fmt: skip
    return lab


# ====================================================================== the list


@dataclass(frozen=True)
class Model:
    build: Callable[[], Lab]
    response: str
    """The measured value the step response numbers are for."""
    steps: tuple[tuple[str, str], ...]
    """The tutorial's steps: (label, gains as ``Kp=300 Ki=0``; "" for the saved tuning). The figure and
    :func:`report` show them."""
    setpoint: str = "setpoint"
    quiet: float | None = None
    """When the first disturbance comes: the step response numbers are taken before it."""


MODELS: dict[str, Model] = {
    "oven": Model(
        oven, "temperature", (("P: Kp 300", "Ki=0 Kd=0"), ("PI: + Ki 1.5", "Kd=0"), ("PID: + Kd 3000", "")), quiet=900.0
    ),
    "shower": Model(
        shower,
        "at_the_skin",
        (("P: Kp 0.008", "Ki=0"), ("PI: + Ki 0.006", ""), ("PI, impatient: Kp 0.03, Ki 0.02", "Kp=0.03 Ki=0.02")),
        quiet=30.0,
    ),
    "greenhouse": Model(
        greenhouse, "temperature", (("P: Kp 8000", "Ki=0"), ("PI: + Ki 4", ""), ("PI, slow I: Ki 0.5", "Ki=0.5"))
    ),
    "hotend": Model(
        hotend, "thermistor", (("P: Kp 4", "Ki=0 Kd=0"), ("PI: + Ki 0.3", "Kd=0"), ("PID: + Kd 12", "")), quiet=200.0
    ),
    "battery_cooling": Model(
        battery_cooling,
        "cell_temperature",
        (("P: Kp −0.4", "Ki=0"), ("PI: + Ki −0.02", ""), ("PI ×5: Kp −2, Ki −0.1", "Kp=-2 Ki=-0.1")),
    ),
    "conveyor": Model(
        conveyor, "speed", (("P: Kp 60", "Ki=0"), ("PI: + Ki 120", ""), ("PI, too much I: Ki 600", "Ki=600")), quiet=8.0
    ),
    "hydraulic": Model(
        hydraulic, "position", (("P: Kp 25", ""), ("PI: + Ki 100", "Ki=100"), ("P, weak: Kp 8", "Kp=8"))
    ),
    "robot_arm": Model(
        robot_arm, "angle", (("P: Kp 120", "Ki=0 Kd=0"), ("PD: + Kd 18", "Ki=0"), ("PID: + Ki 150", "")), quiet=5.0
    ),
    "maglev": Model(
        maglev,
        "gap_change",
        (("PD: Kp 300, Kd 6", "Ki=0"), ("PID: + Ki 3000", ""), ("PID, Kp too low: 60", "Kp=60")),
        "new_gap",
        quiet=0.6,
    ),
    "ball_beam": Model(
        ball_beam,
        "ball_position",
        (
            ("P: Kp 2", "Ki=0 Kd=0"),
            ("PD: + Kd 1.2", "Ki=0"),
            ("PID: + Ki 0.1", ""),
            ("PID, slow inner loop: Kp_in 5", "Kp_in=5"),
        ),
    ),
    "flow": Model(
        flow_valve, "flow", (("P: Kp 0.6", "Ki=0"), ("PI: + Ki 1.5", ""), ("PID: + Kd 0.3", "Kd=0.3")), quiet=24.9
    ),
    "pressure": Model(
        pressure_tank,
        "pressure",
        (("P: Kp 1.5", "Ki=0"), ("PI: + Ki 0.08", ""), ("PI, tight: Kp 8, Ki 1", "Kp=8 Ki=1")),
    ),
    "surge_tank": Model(
        surge_tank,
        "level",
        (
            ("Averaging: Kp −0.04", ""),
            ("Tight: Kp −1, Ki −0.01", "Kp=-1 Ki=-0.01"),
            ("Too loose: Kp −0.01, no I", "Kp=-0.01 Ki=0"),
        ),
    ),
    "ph": Model(
        ph,
        "titration",
        (("PI: Kp 0.1, Ki 0.01", "Kp=0.1 Ki=0.01"), ("PI: Kp 0.3, Ki 0.02", ""), ("PI: Kp 1, Ki 0.1", "Kp=1 Ki=0.1")),
    ),
    "heat_exchanger": Model(
        heat_exchanger,
        "outlet",
        (
            ("Cascade", ""),
            ("Slow inner loop", "Kp_in=0.2 Ki_in=0.1"),
            ("Very slow inner loop", "Kp_in=0.05 Ki_in=0.02"),
        ),
        quiet=450.0,
    ),
    "grid_frequency": Model(
        grid_frequency, "frequency", (("Droop only: Kp 20", "Ki=0"), ("+ Ki 1", ""), ("+ Ki 5", "Ki=5")), "nominal"
    ),
    "battery_charger": Model(
        battery_charger,
        "terminal_voltage",
        (
            ("Back-calculation", ""),
            ("Clamping", "@charger.anti_windup=clamping"),
            ("No anti-windup", "@charger.anti_windup=none"),
        ),
    ),
    "motor_cascade": Model(
        motor_cascade,
        "speed",
        (("Cascade", ""), ("Outer loop P only", "Ki=0"), ("Slow inner loop", "Kp_in=0.2 Ki_in=50")),
        quiet=0.6,
    ),
    "buck_converter": Model(
        buck_converter,
        "vout",
        (("PI: no Kd", "Kd=0"), ("PID: + Kd 8e-6", ""), ("PID, Kp 0.05", "Kp=0.05")),
        quiet=0.006,
    ),
    "drone_altitude": Model(
        drone_altitude,
        "height",
        (
            ("PD, no feed-forward", "hover=0 Ki=0"),
            ("PID, no feed-forward", "hover=0"),
            ("PD + feed-forward", "Ki=0"),
            ("PID + feed-forward", ""),
        ),
        quiet=14.0,
    ),
    "quad_attitude": Model(
        quad_attitude,
        "roll_angle",
        (("Inner P", "Ki_in=0"), ("Inner PID", ""), ("Outer Kp 30", "Kp=30"), ("Inner Kp 0.05", "Kp_in=0.05")),
        quiet=1.5,
    ),
    "ship_heading": Model(
        ship_heading,
        "heading",
        (("P: Kp 6", "Ki=0 Kd=0"), ("PD: + Kd 90", "Ki=0"), ("PID: + Ki 0.02", ""), ("PID, Kd 30", "Kd=30")),
        quiet=150.0,
    ),
    "lane_keeping": Model(
        lane_keeping,
        "lateral_offset",
        (("90 km/h", ""), ("126 km/h", "v=35"), ("43 km/h", "v=12"), ("No D", "Kd=0")),
        quiet=7.0,
    ),
    "wind_turbine": Model(
        wind_turbine,
        "rotor_speed",
        (("Kp 4, Ki 1.5", "Kp=4 Ki=1.5"), ("Kp 15, Ki 5", ""), ("Kp 60, Ki 20", "Kp=60 Ki=20")),
    ),
}


def build(name: str, gains: str = "") -> Diagram:
    """The model *name* with the gains of a tutorial step (``"Kp=300 Ki=0"``; ``@block.param=value`` for a block
    parameter)."""
    d = MODELS[name].build().d
    for item in gains.split():
        key, value = item.split("=")
        if key.startswith("@"):
            block, param = key[1:].split(".")
            d.block(block).set_params({param: value})
        else:
            d.workspace.variable(key).value = float(value)
    return d


def numbers(name: str, res: SimResult) -> StepInfo | None:
    """The step response numbers of a run, before the first disturbance."""
    m = MODELS[name]
    keep = res.t <= m.quiet if m.quiet is not None else res.t == res.t
    sp = res[m.setpoint][keep] if m.setpoint in res else None
    return step_info(res.t[keep], res[m.response][keep], sp)


def report(name: str) -> dict[str, SimResult]:
    """Run each step of the tutorial, print its step response numbers and which tests fail."""
    from nervus.testing import evaluate_check

    out = {}
    for label, gains in MODELS[name].steps:
        d = build(name, gains)
        res = simulate(d)
        info = numbers(name, res)
        failed = [c for c in d.tests[0].checks if not evaluate_check(c, res).passed]
        text = "" if info is None else (
            f"overshoot {info.overshoot:5.1f} %, settling "
            + (f"{info.settling_time:.3g} s" if info.settling_time is not None else "—")
            + f", error left {info.error:.3g}"
        )  # fmt: skip
        verdict = "passes" if not failed else f"{len(failed)} of {len(d.tests[0].checks)} checks fail"
        print(f"  {label:36} {text:52} {verdict}")
        out[label] = res
    return out


def main(names: list[str] | None = None, write: bool = True) -> None:
    for name in names or list(MODELS):
        d = MODELS[name].build().d
        if write:
            auto_layout(d)
            save(d, HERE / f"{d.name}.nervus")
        print(d.name)
        report(name)


if __name__ == "__main__":
    main(sys.argv[1:] or None)
