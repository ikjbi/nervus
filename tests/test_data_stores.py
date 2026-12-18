"""Data stores: a named variable shared by Read and Write blocks, like a global variable in ECU code."""

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import (
    Constant,
    DataStoreMemory,
    DataStoreRead,
    DataStoreWrite,
    Inport,
    Outport,
    Pulse,
    Scope,
    Subsystem,
    Sum,
)
from nervus.core.errors import ModelError
from nervus.io import load, save


def counter(d: Diagram, period: float = 0.1) -> None:
    """read -> +1 -> write: counts the steps (a read gives the value at the start of the step: no loop)."""
    d.add(DataStoreMemory(store="n", sample_time=period), name="mem")
    plus = d.add(Sum(signs="++"), name="plus")
    d.connect(d.add(DataStoreRead(store="n"), name="read"), (plus, 0))
    d.connect(d.add(Constant(value=1.0)), (plus, 1))
    d.connect(plus, d.add(DataStoreWrite(store="n", sample_time=period), name="write"))
    d.connect(d.add(DataStoreRead(store="n"), name="seen"), d.add(Scope()))


def test_read_add_write_counts() -> None:
    d = Diagram()
    counter(d)
    r = simulate(d, 1.0)
    at = lambda x: r["seen"][int(np.argmin(abs(r.t - x)))]  # noqa: E731
    assert at(0.05) == 0.0  # the value at the start of the first step; 1 is written at its end
    assert at(0.15) == 1.0
    assert at(0.95) == 9.0
    assert r["mem"][-1] == 10.0  # the store's value is logged under its own name


def test_reads_and_writes_inside_subsystems() -> None:
    """A store is seen by the Read and Write blocks of its subsystem and of the subsystems inside it."""
    writer = Diagram()
    writer.connect(writer.add(Inport(port=1)), writer.add(DataStoreWrite(store="learned", sample_time=0.1)))
    reader = Diagram()
    reader.chain(reader.add(DataStoreRead(store="learned"), name="r"), reader.add(Outport(port=1)))
    d = Diagram()
    d.add(DataStoreMemory(store="learned", initial=5.0))
    w = d.add(Subsystem(system=writer), name="w")
    d.connect(d.add(Constant(value=7.0)), w)
    d.connect(d.add(Subsystem(system=reader), name="rd"), d.add(Scope()))
    r = simulate(d, 0.3)
    assert r["rd/r"][0] == 5.0 and r["rd/r"][-1] == 7.0


def test_a_writer_that_is_switched_off_writes_nothing() -> None:
    inner = Diagram()
    inner.connect(inner.add(Constant(value=9.0)), inner.add(DataStoreWrite(store="x", sample_time=0.1)))
    d = Diagram()
    d.add(DataStoreMemory(store="x"))
    gated = d.add(Subsystem(system=inner, enable_port=True), name="gated")
    d.connect(d.add(Pulse(period=2.0, duty=50.0, delay=1.0, sample_time=0.1)), gated)  # on from t = 1
    d.connect(d.add(DataStoreRead(store="x"), name="x"), d.add(Scope()))
    r = simulate(d, 1.5)
    at = lambda x: r["x"][int(np.argmin(abs(r.t - x)))]  # noqa: E731
    assert at(0.9) == 0.0
    assert at(1.25) == 9.0


def test_the_last_writer_in_a_step_wins_and_vectors() -> None:
    d = Diagram()
    d.add(DataStoreMemory(store="v", initial=[0.0, 0.0]))
    d.connect(d.add(Constant(value=[1.0, 2.0])), d.add(DataStoreWrite(store="v", sample_time=0.1), name="a"))
    d.connect(d.add(Constant(value=[3.0, 4.0])), d.add(DataStoreWrite(store="v", sample_time=0.1), name="b"))
    d.connect(d.add(DataStoreRead(store="v"), name="v"), d.add(Scope()))
    assert simulate(d, 0.3)["v"][-1].tolist() == [3.0, 4.0]


@pytest.mark.parametrize(("build", "message"), [
    (lambda d: d.connect(d.add(DataStoreRead(store="nope"), name="r"), d.add(Scope())),
     "r: no Data Store Memory named 'nope'"),
    (lambda d: (d.add(DataStoreMemory(store="n"), name="m1"), d.add(DataStoreMemory(store="n"), name="m2")),
     "two Data Store Memory blocks are named 'n': m1 and m2"),
    (lambda d: (d.add(DataStoreMemory(store="n")),
                d.connect(d.add(Constant(value=[1.0, 2.0])), d.add(DataStoreWrite(store="n", sample_time=0.1),
                                                                      name="w"))),
     "w writes a signal of width 2 into a store of width 1"),
])  # fmt: skip
def test_mistakes_are_named(build, message: str) -> None:  # type: ignore[no-untyped-def]
    d = Diagram()
    build(d)
    with pytest.raises(ModelError, match=message):
        simulate(d, 0.1)


def test_read_suggests_the_stores_it_can_see() -> None:
    d = Diagram()
    d.add(DataStoreMemory(store="outer"))
    inner = Diagram()
    inner.add(DataStoreMemory(store="inner"))
    read = inner.add(DataStoreRead())
    d.add(Subsystem(system=inner))
    assert read.suggestions("store") == ["inner", "outer"]


def test_saved_and_opened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    d = Diagram()
    counter(d)
    save(d, tmp_path / "m.nervus")
    assert simulate(load(tmp_path / "m.nervus"), 1.0)["mem"][-1] == 10.0


def test_c_code_matches_the_simulation(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.codegen.sil import back_to_back, find_compiler

    if find_compiler() is None:
        pytest.skip("no C compiler")
    d = Diagram("stores")
    counter(d, period=0.01)
    d.connect(d.add(DataStoreRead(store="n"), name="out"), d.add(Outport(port=1), name="y"))
    d.add(DataStoreMemory(store="never_written", initial=[1.0, 2.0]))
    d.connect(d.add(DataStoreRead(store="never_written")), d.add(Outport(port=2), name="z"))
    d.connect(d.add(Inport(port=1, sample_time=0.01), name="u"), d.add(Scope()))
    res = back_to_back(d, {"u": np.zeros(20)}, 20, tolerance=1e-12, folder=tmp_path)
    assert res.passed, res.summary()
    assert res.c["y"][-1, 0] == 19.0
    assert res.c["z"][-1].tolist() == [1.0, 2.0]
