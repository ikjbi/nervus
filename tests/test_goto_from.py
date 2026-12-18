"""Goto and From: signals by tag instead of lines, locally in a subsystem or globally in the model."""

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import Constant, From, Gain, Goto, Inport, Outport, Scope, Sine, Subsystem
from nervus.core.errors import ModelError
from nervus.io import load, save


def test_local_goto_from_is_a_line() -> None:
    d = Diagram()
    d.connect(d.add(Sine(), name="s"), d.add(Goto(tag="x"), name="g"))
    d.chain(d.add(From(tag="x"), name="f1"), d.add(Gain(gain=2.0), name="twice"))
    d.connect(d.add(From(tag="x"), name="f2"), d.add(Scope(), name="scope"))
    r = simulate(d, 1.0, solver="rk4", step=0.01)
    assert np.allclose(r["twice"], 2 * np.sin(r.t))
    assert np.allclose(r["f2"], r["s"])


def _inner(tag: str) -> Subsystem:
    inner = Diagram()
    inner.chain(inner.add(From(tag=tag), name="f"), inner.add(Gain(gain=3.0), name="k"), inner.add(Outport(port=1)))
    return Subsystem(system=inner)


def test_global_goto_reaches_into_subsystems() -> None:
    d = Diagram()
    d.connect(d.add(Constant(value=2.0)), d.add(Goto(tag="speed", visibility="global")))
    sub = d.add(_inner("speed"), name="sub")
    d.connect(sub, d.add(Scope()))
    r = simulate(d, 0.1)
    assert r["sub/k"][-1] == pytest.approx(6.0)


def test_local_goto_is_not_seen_in_a_subsystem() -> None:
    d = Diagram()
    d.connect(d.add(Constant(value=2.0)), d.add(Goto(tag="speed")))
    d.connect(d.add(_inner("speed"), name="sub"), d.add(Scope()))
    with pytest.raises(ModelError, match="sub/f: no Goto with the tag 'speed'"):
        simulate(d, 0.1)


def test_local_goto_wins_over_a_global_one() -> None:
    d = Diagram()
    d.connect(d.add(Constant(value=2.0)), d.add(Goto(tag="v", visibility="global")))
    sub = _inner("v")
    sub.system.connect(sub.system.add(Constant(value=5.0)), sub.system.add(Goto(tag="v")))
    d.connect(d.add(sub, name="sub"), d.add(Scope()))
    assert simulate(d, 0.1)["sub/k"][-1] == pytest.approx(15.0)


def test_two_gotos_with_one_tag_are_an_error() -> None:
    d = Diagram()
    d.connect(d.add(Constant()), d.add(Goto(tag="x"), name="g1"))
    d.connect(d.add(Constant()), d.add(Goto(tag="x"), name="g2"))
    d.connect(d.add(From(tag="x")), d.add(Scope()))
    with pytest.raises(ModelError, match="two local Goto blocks have the tag 'x': g1 and g2"):
        simulate(d, 0.1)


def test_from_suggests_the_tags_it_can_see() -> None:
    d = Diagram()
    d.add(Goto(tag="here"))
    d.add(Goto(tag="everywhere", visibility="global"))
    sub = d.add(_inner("x"), name="sub")
    sub.system.add(Goto(tag="inner"))
    assert d.add(From()).suggestions("tag") == ["everywhere", "here"]
    assert sub.system.blocks[0].suggestions("tag") == ["everywhere", "inner"]


def test_saved_and_opened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    d = Diagram()
    d.connect(d.add(Constant(value=4.0)), d.add(Goto(tag="t", visibility="global")))
    d.connect(d.add(From(tag="t"), name="f"), d.add(Scope()))
    save(d, tmp_path / "m.nervus")
    back = load(tmp_path / "m.nervus")
    assert simulate(back, 0.1)["f"][-1] == 4.0


def test_c_code_matches_the_simulation(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.codegen.sil import back_to_back, find_compiler

    if find_compiler() is None:
        pytest.skip("no C compiler")
    d = Diagram("goto_from")
    d.connect(d.add(Inport(port=1, sample_time=0.01), name="u"), d.add(Goto(tag="u", visibility="global")))
    sub = d.add(_inner("u"), name="sub")
    d.connect(sub, d.add(Outport(port=1), name="y"))
    k = np.arange(50)
    res = back_to_back(d, {"u": np.sin(0.1 * k)}, 50, tolerance=1e-12, folder=tmp_path)
    assert res.passed, res.summary()
    assert np.allclose(res.c["y"][:, 0], 3 * np.sin(0.1 * k))
