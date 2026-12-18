"""The interface of a component: ports with widths, types and rates, parameters, tasks; as Markdown."""

from pathlib import Path

from nervus import Diagram
from nervus.blocks import Gain, Inport, ModelReference, Outport, Scope, Sine, Subsystem, Sum
from nervus.core import Variable
from nervus.core.dictionary import SignalObject
from nervus.interface import interface
from nervus.io import save
from nervus.templates import new_from_template


def test_a_subsystem_with_tasks() -> None:
    d = new_from_template("ecu_tasks")
    itf = interface(d.block("ecu"))
    assert [(p.name, p.rate) for p in itf.inputs] == [("rpm", "10 ms"), ("target_rpm", "10 ms"),
                                                       ("coolant_temp", "100 ms")]  # fmt: skip
    assert [(p.name, p.width, p.data_type, p.rate) for p in itf.outputs] == [
        ("throttle", "1", "double", "10 ms"), ("fan", "1", "double", "100 ms")]  # fmt: skip
    assert {p.name for p in itf.parameters} == {"Kp", "Ki", "fan_on", "fan_off"}
    assert itf.rates == ["10 ms", "100 ms"] and ("task_10ms", "10 ms") in itf.tasks
    text = itf.markdown()
    assert "## Interface of ecu" in text and "| 1 | throttle | 1 | double | 10 ms |" in text and "| Kp | 0.04 |" in text


def test_a_model_reference_and_its_signals(tmp_path: Path) -> None:
    comp = Diagram("controller")
    comp.workspace.add(Variable("K", 3.0, "The gain", "V/rad"))
    u = comp.add(Inport(port=1, sample_time=0.01, output_type="int16"), name="angle")
    comp.chain(u, comp.add(Gain(gain="K"), name="k"), comp.add(Outport(port=1), name="voltage"))
    comp.signals.add(SignalObject("angle_raw", "int16", "rad", -3.0, 3.0, "Measured angle"))
    comp.name_signal(u, 0, "angle_raw")
    save(comp, tmp_path / "controller.nervus")
    top = Diagram("top")
    top.source_path = str(tmp_path / "top.nervus")
    ref = top.add(ModelReference(), name="ctrl")
    ref.set_param("model_file", "controller.nervus")
    itf = interface(ref)
    angle = itf.inputs[0]
    assert (angle.data_type, angle.rate, angle.signal) == ("int16", "10 ms", "angle_raw")
    assert [(p.name, p.value, p.unit) for p in itf.parameters] == [("K", "3.0", "V/rad")]


def test_an_unfinished_component_and_the_whole_model() -> None:
    inner = Diagram()
    s = inner.add(Sum(signs="++"), name="add")
    inner.connect(inner.add(Inport(port=1), name="a"), (s, 0))  # input 2 of the sum is not connected yet
    inner.connect(s, inner.add(Outport(port=1), name="y"))
    d = Diagram("m")
    sub = d.add(Subsystem(system=inner), name="sub")
    d.chain(d.add(Sine()), sub, d.add(Scope()))
    itf = interface(sub)
    assert itf.problem and itf.inputs[0].width == "?" and "not known yet" in itf.markdown()
    whole = interface(d)
    assert whole.name == "m" and whole.inputs == [] and "None." in whole.markdown()
