"""Tracing a signal through subsystems, Goto/From, buses and data stores."""

from nervus import Diagram
from nervus.blocks import (
    BusCreator,
    BusSelector,
    Constant,
    DataStoreMemory,
    DataStoreRead,
    DataStoreWrite,
    From,
    Gain,
    Goto,
    Inport,
    Outport,
    Scope,
    Sine,
    Subsystem,
)
from nervus.trace import End, trace_signal


def test_through_a_subsystem_and_its_branches() -> None:
    inner = Diagram()
    u = inner.add(Inport(port=1), name="u")
    k = inner.add(Gain(gain=2.0), name="k")
    inner.chain(u, k, inner.add(Outport(port=1), name="y"))
    inner.connect(u, inner.add(Scope(), name="look"))
    d = Diagram("m")
    s = d.add(Sine(), name="sine")
    sub = d.add(Subsystem(system=inner), name="ctrl")
    line = d.connect(s, sub)
    d.connect(s, d.add(Scope(), name="scope"))
    d.connect(sub, d.add(Scope(), name="after"))
    t = trace_signal(inner.connections[0])  # the line from u to k inside: traced out to the sine and its branches
    assert t.sources == [End("sine", 0)]
    assert set(t.destinations) == {End("ctrl/k", 0), End("ctrl/look", 0), End("scope", 0)}
    assert t.has_line(line) and len(t.lines) == 4
    assert {"ctrl", "ctrl/u"} <= set(t.through)
    assert "after" not in t.blocks()  # k makes another signal
    assert t.summary().startswith("From sine to ")


def test_goto_from_and_a_data_store() -> None:
    d = Diagram("m")
    c = d.add(Constant(value=3.0), name="c")
    d.connect(c, d.add(Goto(tag="x"), name="goto"))
    d.connect(d.add(From(tag="x"), name="from"), d.add(DataStoreWrite(store="v"), name="write"))
    d.add(DataStoreMemory(store="v"), name="mem")
    d.connect(d.add(DataStoreRead(store="v"), name="read"), d.add(Scope(), name="scope"))
    t = trace_signal(d.connections[-1])  # from the read back to the constant
    assert t.sources == [End("c", 0)] and t.destinations == [End("scope", 0)]
    assert {"goto", "from", "write", "mem", "read"} <= set(t.through)


def test_one_element_of_a_bus() -> None:
    d = Diagram("m")
    rpm, speed = d.add(Constant(value=1.0), name="rpm"), d.add(Constant(value=2.0), name="speed")
    bc = d.add(BusCreator(elements="rpm, speed"), name="bus")
    d.connect(rpm, (bc, 0))
    d.connect(speed, (bc, 1))
    outer = d.add(BusCreator(elements="engine"), name="outer")
    d.connect(bc, outer)
    sel = d.add(BusSelector(elements="engine.speed, engine.rpm, engine"), name="sel")
    d.connect(outer, sel)
    for k, name in enumerate(["s_speed", "s_rpm", "s_engine"]):
        d.connect((sel, k), d.add(Scope(), name=name))
    t = trace_signal(d.connections[0])  # the rpm line: out of the selector as engine.rpm, and inside engine
    assert t.sources == [End("rpm", 0)]
    assert set(t.destinations) == {End("s_rpm", 0), End("s_engine", 0)}
    back = trace_signal(next(c for c in d.connections if c.dst.name == "s_speed"))
    assert back.sources == [End("speed", 0)] and "rpm" not in back.blocks()
    whole = trace_signal(next(c for c in d.connections if c.dst is sel))  # the bus itself: every element
    assert set(whole.sources) == {End("rpm", 0), End("speed", 0)} and len(whole.destinations) == 3


def test_an_unconnected_start_goes_downstream() -> None:
    d = Diagram("m")
    inner = Diagram()
    inner.connect(inner.add(Inport(port=1), name="u"), inner.add(Scope(), name="s"))
    sub = d.add(Subsystem(system=inner), name="sub")
    assert sub.num_inputs() == 1
    t = trace_signal(inner.connections[0])  # nothing goes into the subsystem: the In block is all there is
    assert t.sources == [] and t.destinations == [End("sub/s", 0)]
    assert "nothing (no line into it)" in t.summary()
