"""Model templates: a model to start from instead of an empty page (**File ▸ New from Template**).

>>> from nervus.templates import TEMPLATES, new_from_template
>>> [t.key for t in TEMPLATES]
['ecu_tasks', 'closed_loop', 'test_harness', 'state_machine']
>>> model = new_from_template("closed_loop")       # a new, unsaved model

Your own templates are model files in a folder (the editor's **Save as Template…** puts the model there); a new
model made from one is a copy, saved under a name of its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from nervus.blocks import (
    DiscretePID,
    Gain,
    Inport,
    MovingAverage,
    Outport,
    Relay,
    Saturation,
    Scope,
    Sine,
    StateChart,
    Step,
    Subsystem,
    Sum,
    TransferFunction,
    TransportDelay,
    ZeroOrderHold,
)
from nervus.core import Check, Diagram, Signal, TestCase, Variable
from nervus.core.errors import NervusError


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    description: str
    build: Callable[[], Diagram]


def _place(d: Diagram, positions: dict[str, tuple[float, float]]) -> None:
    for name, (x, y) in positions.items():
        d.block(name).meta["position"] = [float(x), float(y)]


def _vars(d: Diagram, *variables: Variable) -> None:
    for v in variables:
        d.workspace.add(v)


# ---------------------------------------------------------------------------- ECU software with two tasks


def ecu_tasks() -> Diagram:
    """An ECU subsystem with a 10 ms and a 100 ms task, its calibration parameters in the workspace, driven by test
    signals. Generate C code for the subsystem *ecu*."""
    fast = Diagram()
    rpm = fast.add(Inport(port=1), name="rpm")
    target = fast.add(Inport(port=2), name="target_rpm")
    err = fast.add(Sum(signs="-+"), name="error")
    fast.connect(rpm, (err, 0))
    fast.connect(target, (err, 1))
    fast.chain(err, fast.add(DiscretePID(P="Kp", I="Ki", D=0.0, sample_time=-1), name="idle_pi"),
               fast.add(Saturation(upper=100.0, lower=0.0), name="limit"), fast.add(Outport(port=1), name="throttle"))  # fmt: skip
    _place(fast, {"rpm": (0, 0), "target_rpm": (0, 90), "error": (140, 30), "idle_pi": (280, 30), "limit": (430, 30),
                  "throttle": (580, 30)})  # fmt: skip
    slow = Diagram()
    slow.chain(slow.add(Inport(port=1), name="coolant_temp"),
               slow.add(MovingAverage(length=10, sample_time=-1), name="filter"),
               slow.add(Relay(on_point="fan_on", off_point="fan_off", sample_time=-1), name="fan_relay"),
               slow.add(Outport(port=1), name="fan"))  # fmt: skip
    _place(slow, {"coolant_temp": (0, 0), "filter": (150, 0), "fan_relay": (300, 0), "fan": (450, 0)})
    ecu = Diagram()
    t10 = ecu.add(Subsystem(system=fast, sample_time=0.01), name="task_10ms")
    t100 = ecu.add(Subsystem(system=slow, sample_time=0.1), name="task_100ms")
    ecu.connect(ecu.add(Inport(port=1), name="rpm"), (t10, 0))
    ecu.connect(ecu.add(Inport(port=2), name="target_rpm"), (t10, 1))
    ecu.connect(ecu.add(Inport(port=3), name="coolant_temp"), t100)
    ecu.connect(t10, ecu.add(Outport(port=1), name="throttle"))
    ecu.connect(t100, ecu.add(Outport(port=2), name="fan"))
    _place(ecu, {"rpm": (0, 0), "target_rpm": (0, 90), "coolant_temp": (0, 220), "task_10ms": (180, 30),
                 "task_100ms": (180, 220), "throttle": (420, 30), "fan": (420, 220)})  # fmt: skip
    d = Diagram("ecu_tasks")
    box = d.add(Subsystem(system=ecu), name="ecu")
    d.connect(d.add(Sine(amplitude=40.0, frequency=1.0, bias=780.0), name="engine_rpm"), (box, 0))
    d.connect(d.add(Step(time=5.0, initial=800.0, final=850.0), name="idle_target"), (box, 1))
    d.connect(d.add(Sine(amplitude=6.0, frequency=0.3, bias=95.0), name="coolant_sensor"), (box, 2))
    d.connect((box, 0), d.add(Scope(), name="throttle_cmd"))
    d.connect((box, 1), d.add(Scope(), name="fan_on_off"))
    _place(d, {"engine_rpm": (0, 0), "idle_target": (0, 100), "coolant_sensor": (0, 200), "ecu": (220, 70),
               "throttle_cmd": (440, 40), "fan_on_off": (440, 160)})  # fmt: skip
    _vars(d, Variable("Kp", 0.04, "Idle speed controller: proportional gain", "%/rpm"),
          Variable("Ki", 0.03, "Idle speed controller: integral gain", "%/(rpm*s)"),
          Variable("fan_on", 98.0, "Coolant temperature that switches the fan on", "°C"),
          Variable("fan_off", 92.0, "Coolant temperature that switches the fan off", "°C"))  # fmt: skip
    d.settings.t_final = 20.0
    return d


# ---------------------------------------------------------------------------- closed loop


def closed_loop() -> Diagram:
    """A discrete PID controller on a first-order plant with a dead time, the gains in the workspace."""
    d = Diagram("closed_loop")
    setpoint = d.add(Step(time=1.0, initial=0.0, final=1.0), name="setpoint")
    err = d.add(Sum(signs="+-"), name="error")
    pid = d.add(DiscretePID(P="Kp", I="Ki", D="Kd", sample_time="Ts"), name="controller")
    actuator = d.add(Saturation(upper=2.0, lower=-2.0), name="actuator")
    plant = d.add(TransferFunction(numerator="[K]", denominator="[tau, 1]"), name="plant")
    delay = d.add(TransportDelay(delay="dead_time"), name="dead_time")
    scope = d.add(Scope(num_inputs=2), name="response")
    d.connect(setpoint, (err, 0))
    d.chain(err, pid, actuator, plant, delay)
    d.connect(delay, (err, 1))
    d.connect(setpoint, (scope, 0))
    d.connect(delay, (scope, 1))
    _place(d, {"setpoint": (0, 0), "error": (140, 0), "controller": (270, 0), "actuator": (420, 0), "plant": (560, 0),
               "dead_time": (720, 0), "response": (880, -40)})  # fmt: skip
    _vars(d, Variable("Kp", 1.2, "Controller: proportional gain"), Variable("Ki", 0.8, "Controller: integral gain", "1/s"),
          Variable("Kd", 0.0, "Controller: derivative gain", "s"), Variable("Ts", 0.01, "Controller sample time", "s"),
          Variable("K", 1.0, "Plant: gain"), Variable("tau", 2.0, "Plant: time constant", "s"),
          Variable("dead_time", 0.3, "Plant: dead time", "s"))  # fmt: skip
    d.settings.t_final = 15.0
    return d


# ---------------------------------------------------------------------------- test harness


def test_harness() -> Diagram:
    """A component (a subsystem) between In and Out blocks, with test cases that drive the inputs and check the
    outputs: put your component inside, then Run All Tests (Test Manager)."""
    inner = Diagram()
    inner.chain(inner.add(Inport(port=1), name="u"), inner.add(Gain(gain=2.0), name="gain"),
                inner.add(Outport(port=1), name="y"))  # fmt: skip
    _place(inner, {"u": (0, 0), "gain": (150, 0), "y": (300, 0)})
    d = Diagram("test_harness")
    comp = d.add(Subsystem(system=inner), name="component")
    d.connect(d.add(Inport(port=1), name="u"), comp)
    d.connect(comp, d.add(Outport(port=1), name="y"))
    d.connect(comp, d.add(Scope(), name="output"))
    _place(d, {"u": (0, 0), "component": (150, 0), "y": (330, 0), "output": (330, 90)})
    d.tests = [
        TestCase("step response", "A step of 1 at 1 s: the output settles at 2",
                 inputs={"u": Signal(np.array([0.0, 1.0, 5.0]), np.array([[0.0], [1.0], [1.0]]), "hold")}, stop_time=5.0,
                 checks=[Check("final_value", "y", {"value": 2.0, "tolerance": 0.01})]),
        TestCase("stays in range", "A ramp from -1 to 1: the output stays within ±2.5",
                 inputs={"u": Signal(np.array([0.0, 5.0]), np.array([[-1.0], [1.0]]), "linear")}, stop_time=5.0,
                 checks=[Check("bounds", "y", {"lower": -2.5, "upper": 2.5})]),
    ]  # fmt: skip
    d.settings.t_final = 5.0
    return d


# ---------------------------------------------------------------------------- state machine


CHART = """
input temperature
output fan = 0
param fan_on, fan_off

state off
  entry: fan = 0

state on
  entry: fan = 1

transition off -> on: temperature > fan_on
transition on -> off: temperature < fan_off
"""


def state_machine() -> Diagram:
    """A State Chart (a fan switched by a temperature, with hysteresis) running every 10 ms; double-click it to edit
    its states and transitions."""
    d = Diagram("state_machine")
    temp = d.add(Sine(amplitude=10.0, frequency=0.5, bias=95.0), name="temperature")
    z = d.add(ZeroOrderHold(sample_time=0.01), name="sample_10ms")
    chart = d.add(StateChart(definition=CHART, sample_time=0.01), name="fan_control")
    d.chain(temp, z, chart)
    d.connect((chart, 0), d.add(Scope(), name="fan"))
    d.connect(temp, d.add(Scope(), name="temperature_scope"))
    _place(d, {"temperature": (0, 0), "sample_10ms": (150, 0), "fan_control": (300, 0), "fan": (480, 0),
               "temperature_scope": (150, 110)})  # fmt: skip
    chart.meta["chart_layout"] = {"off": [0.0, 0.0, 150.0, 70.0], "on": [320.0, 0.0, 150.0, 70.0]}
    _vars(d, Variable("fan_on", 100.0, "Temperature that switches the fan on", "°C"),
          Variable("fan_off", 92.0, "Temperature that switches the fan off", "°C"))  # fmt: skip
    d.settings.t_final = 20.0
    return d


TEMPLATES: list[Template] = [
    Template("ecu_tasks", "ECU software with two tasks",
             "An ECU subsystem with a 10 ms and a 100 ms task and calibration parameters, ready for C code", ecu_tasks),
    Template("closed_loop", "Closed loop: controller and plant",
             "A discrete PID controller on a plant with a dead time, the gains in the workspace", closed_loop),
    Template("test_harness", "Test harness for a component",
             "A component between In and Out blocks, with test cases that drive and check it", test_harness),
    Template("state_machine", "State machine",
             "A State Chart with two states and hysteresis, running every 10 ms", state_machine),
]  # fmt: skip


def new_from_template(key: str) -> Diagram:
    """A new model from a built-in template (*key*: one of :data:`TEMPLATES`)."""
    for t in TEMPLATES:
        if t.key == key:
            return t.build()
    raise NervusError(f"no template {key!r}; the templates are: {', '.join(t.key for t in TEMPLATES)}")


def user_templates(folder: str | Path) -> list[Path]:
    """The model files in a templates folder, by name."""
    p = Path(folder)
    return sorted(p.glob("*.nervus"), key=lambda f: f.stem.lower()) if p.is_dir() else []
