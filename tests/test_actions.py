"""If, Switch Case, action subsystems and Merge: one branch runs, as an if/else or switch in ECU code."""

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import (
    ActionSubsystem,
    Constant,
    Counter,
    Gain,
    If,
    Inport,
    Merge,
    Outport,
    Scope,
    Sine,
    Subsystem,
    SwitchCase,
    ZeroOrderHold,
)
from nervus.blocks.actions import Condition
from nervus.core.errors import ModelError, ParameterError
from nervus.io import load, save


def action(gain: float, name: str) -> ActionSubsystem:
    """u * gain, and a counter of the steps it ran."""
    inner = Diagram()
    u = inner.add(Inport(port=1), name="u")
    inner.chain(u, inner.add(Gain(gain=gain), name="k"), inner.add(Outport(port=1), name="y"))
    one = inner.add(Constant(value=1.0))
    inner.chain(one, inner.add(Counter(limit=1000), name="runs"), inner.add(Outport(port=2), name="n"))
    return ActionSubsystem(system=inner)


def if_model(elseif: str = "", show_else: bool = True) -> Diagram:
    """y = 2u when u > 0.5, -u when u < -0.5 (elseif), 0.1u otherwise (else)."""
    d = Diagram("if_model")
    u = d.add(ZeroOrderHold(sample_time=0.01), name="u")
    d.connect(d.add(Sine(frequency=2.0)), u)
    cond = d.add(If(if_expression="u1 > 0.5", elseif_expressions=elseif, show_else=show_else), name="if")
    d.connect(u, cond)
    gains = [2.0, -1.0, 0.1][: cond.num_outputs()]
    merge = d.add(Merge(num_inputs=len(gains)), name="merge")
    for k, g in enumerate(gains):
        a = d.add(action(g, f"a{k}"), name=f"a{k}")
        d.connect(u, (a, 0))
        d.connect((cond, k), (a, 1))
        d.connect((a, 0), (merge, k))
        d.connect((a, 1), d.add(Scope()))
    d.connect(merge, d.add(Outport(port=1), name="y"))
    return d


def test_if_elseif_else_and_merge() -> None:
    r = simulate(if_model("u1 < -0.5"), 3.0)
    u, y = r["u"], r["merge"]
    want = np.where(u > 0.5, 2 * u, np.where(u < -0.5, -u, 0.1 * u))
    assert np.allclose(y, want)
    runs = sum(r[f"a{k}/runs"][-1] for k in range(3))
    assert runs == len(r.t) - 3  # one branch ran in every step (each counter shows the runs before this step)


def test_without_else_the_merge_holds() -> None:
    r = simulate(if_model(show_else=False), 3.0)
    u, y = r["u"], r["merge"]
    first = int(np.argmax(u > 0.5))
    assert np.all(y[:first] == 0.0)  # the initial value until the if branch first ran
    later = np.arange(len(u)) > first
    assert np.all((u[later] > 0.5) <= np.isclose(y[later], 2 * u[later]))
    ran = np.where(u > 0.5)[0]
    for i in range(first, len(u)):  # between its runs: the value from the last step it ran
        assert y[i] == pytest.approx(2 * u[ran[ran <= i][-1]])


def test_switch_case() -> None:
    d = Diagram()
    sw = d.add(SwitchCase(cases="{1, [2 3]}"), name="sw")
    d.connect(d.add(Constant(value=2.7)), sw)  # cut to 2: the second case
    for k in range(3):
        d.connect((sw, k), d.add(Scope()))
    r = simulate(d, 0.1)
    assert [r.signal("sw", k)[-1] for k in range(3)] == [0.0, 1.0, 0.0]
    assert sw.output_names() == ["case 1", "case [2 3]", "default"]


@pytest.mark.parametrize(("text", "u", "want"), [
    ("u1 > 0", [1.0], True), ("u1 >= 2 && u2 ~= 0", [2.0, 1.0], True), ("u1 >= 2 && u2 ~= 0", [2.0, 0.0], False),
    ("~(u1 > 0) || u2", [1.0, 3.0], True), ("abs(u1) < 0.5", [-0.2], True), ("0 < u1 < 1", [1.5], False),
    ("max(u1, u2) / 2 == 3", [1.0, 6.0], True), ("!u1", [0.0], True),
])  # fmt: skip
def test_conditions(text: str, u: list[float], want: bool) -> None:
    assert Condition(text, len(u))(u) is want


@pytest.mark.parametrize(("text", "message"), [
    ("u3 > 0", "'u3' is not an input"), ("x > 0", "'x' is not an input"), ("u1 >", "cannot read"),
    ("open('f')", "is not allowed"), ("u1 in [1, 2]", "only < <= > >= == != compare"),
])  # fmt: skip
def test_bad_conditions(text: str, message: str) -> None:
    with pytest.raises(ParameterError, match=message):
        If(num_inputs=2, if_expression=text)


def test_merge_needs_action_subsystems() -> None:
    d = Diagram()
    m = d.add(Merge(), name="m")
    d.connect(d.add(Constant()), (m, 0))
    d.connect(d.add(Constant()), (m, 1))
    d.connect(m, d.add(Scope()))
    with pytest.raises(ModelError, match="m: input 1 does not come from an action subsystem"):
        simulate(d, 0.1)


def test_an_action_subsystem_is_a_subsystem_with_an_action_input() -> None:
    a = ActionSubsystem()
    assert isinstance(a, Subsystem) and a.has_enable and a.num_inputs() == 2


def test_saved_and_opened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    d = if_model("u1 < -0.5")
    save(d, tmp_path / "m.nervus")
    back = load(tmp_path / "m.nervus")
    assert isinstance(back.block("a0"), ActionSubsystem)
    assert np.allclose(simulate(back, 1.0)["merge"], simulate(d, 1.0)["merge"])


def branches(show_else: bool) -> Diagram:
    """An If with an elseif (and an else), its action subsystems and a Merge, and a Switch Case: discrete, for C."""
    d = Diagram("branches")
    u = d.add(Inport(port=1, sample_time=0.01), name="u")
    cond = d.add(If(if_expression="u1 > 0.5", elseif_expressions="u1 < -0.5", show_else=show_else), name="if")
    d.connect(u, cond)
    merge = d.add(Merge(num_inputs=cond.num_outputs()), name="merge")
    for k, g in enumerate([2.0, -1.0, 0.1][: cond.num_outputs()]):
        a = d.add(action(g, f"a{k}"), name=f"a{k}")
        d.connect(u, (a, 0))
        d.connect((cond, k), (a, 1))
        d.connect((a, 0), (merge, k))
        d.connect((a, 1), d.add(Outport(port=k + 2), name=f"runs{k}"))
    d.connect(merge, d.add(Outport(port=1), name="y"))
    sw = d.add(SwitchCase(cases="{-1, [0 1]}"), name="sw")
    d.connect(u, sw)
    for k in range(3):
        d.connect((sw, k), d.add(Outport(port=10 + k), name=f"case{k}"))
    return d


@pytest.mark.parametrize("show_else", [True, False])
def test_c_code_matches_the_simulation(show_else: bool, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.codegen.sil import back_to_back, find_compiler

    if find_compiler() is None:
        pytest.skip("no C compiler")
    d = branches(show_else)
    k = np.arange(80)
    res = back_to_back(d, {"u": 1.5 * np.sin(0.1 * k)}, 80, tolerance=1e-12, folder=tmp_path)
    assert res.passed, res.summary()
