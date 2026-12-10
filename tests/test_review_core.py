"""Fixes from the review of the model core: a dangling physical link is a clear error (F-0079), the structure
check is linear in the number of connections (F-0080), and auto layout handles long chains (F-0081)."""

import time

import pytest

from nervus import Diagram
from nervus.blocks import (
    ConnectionPort,
    ElectricalReference,
    Gain,
    Resistor,
    Sum,
    UnitDelay,
    VoltageSource,
    create_block,
)
from nervus.core import ModelError
from nervus.core.diagram import Severity
from nervus.core.layout import auto_layout
from nervus.sim import compile_diagram


def _ports(block):  # type: ignore[no-untyped-def]
    return [n for n, _dom in block.physical_ports()]


def _circuit() -> tuple[Diagram, object, object]:
    """A Voltage Source outside, linked to a subsystem's Connection Port p1 with a resistor inside."""
    d = Diagram("m")
    sub = d.add(create_block("ports.subsystem"), name="sub")
    for b in list(sub.system.blocks):
        sub.system.remove(b)
    cp = sub.system.add(ConnectionPort(), name="p1")
    r = sub.system.add(Resistor(), name="R")
    gnd = sub.system.add(ElectricalReference(), name="gnd")
    sub.system.link((cp, _ports(cp)[0]), (r, "p"))
    sub.system.link((r, "n"), (gnd, _ports(gnd)[0]))
    v = d.add(VoltageSource(), name="V")
    ref = d.add(ElectricalReference(), name="ref")
    d.link((v, "p"), (sub, "p1"))
    d.link((v, "n"), (ref, _ports(ref)[0]))
    return d, sub, cp


def test_a_renamed_connection_port_is_a_clear_error() -> None:
    d, sub, cp = _circuit()
    compile_diagram(d)
    sub.system.rename(cp, "p2")
    errors = [i for i in d.check() if i.severity is Severity.ERROR]
    assert any("no physical port 'p1'" in i.message and i.blocks == ("sub",) for i in errors)
    with pytest.raises(ModelError, match="no physical port 'p1'"):
        compile_diagram(d)


def test_the_structure_check_finds_open_ports_and_is_fast() -> None:
    d = Diagram("chain")
    blocks = [d.add(Gain(), name=f"g{k}") for k in range(3000)]
    d.chain(*blocks)
    started = time.perf_counter()
    issues = d.check()
    assert time.perf_counter() - started < 2.0  # quadratic: tens of seconds
    messages = {i.message for i in issues}
    assert "input 0 of 'g0' is not connected" in messages
    assert "output 0 of 'g2999' is not connected" in messages
    assert len(issues) == 2


def test_auto_layout_handles_a_long_chain_and_loops() -> None:
    d = Diagram("long")
    blocks = [d.add(Gain(), name=f"g{k}") for k in range(2500)]  # deeper than the recursion limit
    d.chain(*blocks)
    d.connect(blocks[-1], d.add(Sum(signs="++"), name="loop").in_port(0))
    d.connect(d.block("loop"), d.add(UnitDelay(), name="delay"))
    d.connect(d.block("delay"), d.block("loop").in_port(1))  # a feedback loop
    assert auto_layout(d) == 2502
    xs = [blocks[k].meta["position"][0] for k in (0, 1, 2, 2499)]
    assert xs == sorted(xs) and len(set(xs)) == 4  # one column further for every block of the chain
    loop_x, delay_x = d.block("loop").meta["position"][0], d.block("delay").meta["position"][0]
    assert blocks[-1].meta["position"][0] < loop_x < delay_x
