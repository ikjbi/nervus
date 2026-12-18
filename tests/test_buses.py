"""Buses: Bus Creator bundles named signals into one line, Bus Selector takes them out by name, wherever the bus
goes (subsystems, Goto/From, delays, switches)."""

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import (
    BusCreator,
    BusSelector,
    Constant,
    From,
    Goto,
    Inport,
    Mux,
    Outport,
    Scope,
    Sine,
    Subsystem,
    UnitDelay,
)
from nervus.core.errors import ModelError
from nervus.io import load, save
from nervus.sim.compiler import compile_diagram


def _engine_bus(d: Diagram, name: str = "bus") -> BusCreator:
    """A bus with rpm (a sine), speed (2) and position (a vector of 2)."""
    bus = d.add(BusCreator(elements="rpm, speed, position"), name=name)
    d.connect(d.add(Sine(), name="rpm_src"), (bus, 0))
    d.connect(d.add(Constant(value=2.0)), (bus, 1))
    d.connect(d.add(Constant(value=[3.0, 4.0])), (bus, 2))
    return bus


def _select(d: Diagram, src: object, elements: str, name: str = "sel") -> BusSelector:
    sel = d.add(BusSelector(elements=elements), name=name)
    d.connect(src, sel)  # type: ignore[arg-type]
    for k in range(sel.num_outputs()):
        d.connect((sel, k), d.add(Scope()))
    return sel


def test_select_by_name_in_any_order() -> None:
    d = Diagram()
    _select(d, _engine_bus(d), "position, rpm")
    r = simulate(d, 1.0, solver="rk4", step=0.01)
    assert np.allclose(r.signal("sel", 0), [3.0, 4.0])
    assert np.allclose(r.signal("sel", 1), np.sin(r.t))
    sel = d.blocks[-3]
    assert sel.output_names() == ["position", "rpm"]


def test_a_bus_inside_a_bus() -> None:
    d = Diagram()
    outer = d.add(BusCreator(elements="engine, gear"), name="outer")
    d.connect(_engine_bus(d), (outer, 0))
    d.connect(d.add(Constant(value=5.0)), (outer, 1))
    sel = _select(d, outer, "engine.speed, gear, engine")
    compile_diagram(d)
    assert sel.suggestions("elements") == [
        "engine", "engine.rpm", "engine.speed", "engine.position", "gear",
    ]  # fmt: skip
    assert sel.out_widths == [1, 1, 4]
    r = simulate(d, 0.1)
    assert (r.signal("sel", 0)[-1], r.signal("sel", 1)[-1]) == (2.0, 5.0)


def test_an_inner_bus_selected_is_a_bus() -> None:
    d = Diagram()
    outer = d.add(BusCreator(elements="engine, gear"), name="outer")
    d.connect(_engine_bus(d), (outer, 0))
    d.connect(d.add(Constant(value=5.0)), (outer, 1))
    first = d.add(BusSelector(elements="engine"), name="first")
    d.connect(outer, first)
    _select(d, first, "speed", name="second")
    assert simulate(d, 0.1)["second"][-1] == 2.0


def test_the_bus_goes_through_subsystems_goto_from_and_delays() -> None:
    inner = Diagram()
    sel = inner.add(BusSelector(elements="speed"), name="sel")
    inner.chain(inner.add(Inport(port=1)), sel, inner.add(Outport(port=1)))
    d = Diagram()
    d.connect(_engine_bus(d), d.add(Goto(tag="engine")))
    delay = d.add(UnitDelay(sample_time=0.1), name="delay")
    d.connect(d.add(From(tag="engine")), delay)
    sub = d.add(Subsystem(system=inner), name="sub")
    d.connect(delay, sub)
    d.connect(sub, d.add(Scope()))
    r = simulate(d, 0.5)
    assert r["sub/sel"][-1] == 2.0


def test_a_selector_needs_a_bus() -> None:
    d = Diagram()
    mux = d.add(Mux(num_inputs=2))
    d.connect(d.add(Constant()), (mux, 0))
    d.connect(d.add(Constant()), (mux, 1))
    _select(d, mux, "a")
    with pytest.raises(ModelError, match="sel: its input is not a bus"):
        simulate(d, 0.1)


def test_an_unknown_element_names_the_ones_there_are() -> None:
    d = Diagram()
    _select(d, _engine_bus(d), "rpm, torque")
    with pytest.raises(ModelError, match="sel: the bus has no element 'torque'; it has rpm, speed, position"):
        simulate(d, 0.1)


@pytest.mark.parametrize(("elements", "message"), [
    ("", "at least one input"), ("rpm, rpm", "'rpm' is named twice"), ("2fast", "'2fast'"),
])  # fmt: skip
def test_bad_element_names(elements: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BusCreator(elements=elements)


def test_saved_and_opened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    d = Diagram()
    _select(d, _engine_bus(d), "speed")
    save(d, tmp_path / "m.nervus")
    assert simulate(load(tmp_path / "m.nervus"), 0.1)["sel"][-1] == 2.0


def test_c_code_matches_the_simulation(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.codegen.sil import back_to_back, find_compiler

    if find_compiler() is None:
        pytest.skip("no C compiler")
    d = Diagram("buses")
    bus = d.add(BusCreator(elements="u, k, pair"), name="bus")
    d.connect(d.add(Inport(port=1, sample_time=0.01), name="u"), (bus, 0))
    d.connect(d.add(Constant(value=2.0)), (bus, 1))
    d.connect(d.add(Constant(value=[3.0, 4.0])), (bus, 2))
    sel = d.add(BusSelector(elements="pair, u"), name="sel")
    d.connect(bus, sel)
    d.connect((sel, 0), d.add(Outport(port=1), name="pair"))
    d.connect((sel, 1), d.add(Outport(port=2), name="y"))
    k = np.arange(30)
    res = back_to_back(d, {"u": np.sin(0.1 * k)}, 30, tolerance=1e-12, folder=tmp_path)
    assert res.passed, res.summary()
    assert np.allclose(res.c["y"][:, 0], np.sin(0.1 * k))
    assert np.allclose(res.c["pair"][-1], [3.0, 4.0])
