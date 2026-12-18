"""The everyday blocks: two-input math functions, Transport Delay, Backlash, Coulomb friction, bitwise and shift
operations, Random Number, Chirp, PWM and Display. In the simulation, and in C code as the simulation does it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import (
    PWM,
    Backlash,
    BitwiseOperator,
    Chirp,
    Constant,
    CoulombFriction,
    Display,
    Inport,
    MathFunction,
    Outport,
    RandomNumber,
    Scope,
    ShiftArithmetic,
    Sine,
    TransportDelay,
)
from nervus.codegen.generator import CodegenError
from nervus.codegen.sil import back_to_back, find_compiler
from nervus.core.errors import ModelError, ParameterError

needs_cc = pytest.mark.skipif(find_compiler() is None, reason="needs a C compiler")
TS = 0.01


def one_block(block, inputs: int = 1, output_type: str = "double") -> Diagram:  # type: ignore[no-untyped-def]
    """In blocks (discrete, 10 ms) -> block -> Out."""
    d = Diagram("dut")
    b = d.add(block, name="dut")
    for k in range(inputs):
        d.connect(d.add(Inport(port=k + 1, sample_time=TS, output_type=output_type), name=f"u{k}"), (b, k))
    d.connect(b, d.add(Outport(port=1), name="y"))
    return d


def sil(d: Diagram, inputs: dict[str, np.ndarray], tmp_path: Path, integer_only: bool = False) -> None:
    if find_compiler() is None:
        pytest.skip("no C compiler")
    steps = len(next(iter(inputs.values()))) if inputs else 200
    res = back_to_back(d, inputs, steps, tolerance=1e-12, folder=tmp_path, integer_only=integer_only)
    assert res.passed, res.summary()


# ---------------------------------------------------------------------------- Math Function


@pytest.mark.parametrize(("fn", "want"), [
    ("atan2", np.arctan2), ("hypot", np.hypot), ("pow", np.power),
    ("mod", lambda a, b: np.where(b == 0, a, a - np.floor(a / np.where(b == 0, 1, b)) * b)),
    ("rem", lambda a, b: np.where(b == 0, a, np.fmod(a, np.where(b == 0, 1, b)))),
])  # fmt: skip
def test_two_input_functions(fn, want, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    d = one_block(MathFunction(function=fn), inputs=2)
    assert d.block("dut").num_inputs() == 2
    rng = np.random.default_rng(1)
    a = rng.uniform(-5, 5, 60) if fn != "pow" else rng.uniform(0.1, 3, 60)
    b = np.round(rng.uniform(-3, 3, 60), 1)
    b[::7] = 0.0
    r = simulate(d, 0.59, inputs={"u0": (np.arange(60) * TS, a), "u1": (np.arange(60) * TS, b)})
    got = r["y"] if "y" in r.signals else r.signal("dut", 0)
    with np.errstate(all="ignore"):
        assert np.allclose(got[: len(a)], want(a, b)[: len(got)], equal_nan=True)
    sil(d, {"u0": a, "u1": b}, tmp_path)


def test_fix_rounds_towards_zero() -> None:
    d = Diagram()
    c = d.add(Constant(value=[-2.7, -0.5, 0.5, 2.7]))
    f = d.add(MathFunction(function="fix"), name="f")
    d.chain(c, f, d.add(Scope()))
    assert list(simulate(d, 0.1)["f"][-1]) == [-2.0, -0.0, 0.0, 2.0]


# ---------------------------------------------------------------------------- Transport Delay


def test_transport_delay_continuous() -> None:
    d = Diagram()
    s = d.add(Sine(frequency=2.0), name="s")
    td = d.add(TransportDelay(delay=0.5, initial=0.3), name="td")
    d.chain(s, td, d.add(Scope()))
    r = simulate(d, 3.0, solver="rk4", step=0.001)
    want = np.where(r.t < 0.5, 0.3, np.sin(2 * (r.t - 0.5)))
    assert np.max(np.abs(r["td"] - want)) < 1e-5


def test_transport_delay_discrete_and_c(tmp_path: Path) -> None:
    d = one_block(TransportDelay(delay=0.05, initial=-1.0))
    u = np.arange(40, dtype=float)
    r = simulate(d, 0.39, inputs={"u0": (np.arange(40) * TS, u)})
    assert d.block("dut").samples() == 5
    assert list(r["y"][:7]) == [-1.0] * 5 + [0.0, 1.0]
    sil(d, {"u0": u}, tmp_path)


def test_transport_delay_mistakes() -> None:
    with pytest.raises(ParameterError, match="delay must be > 0"):
        TransportDelay(delay=0.0)
    d = one_block(TransportDelay(delay=0.001))  # less than half a sample
    with pytest.raises(ModelError, match="less than half the sample time"):
        simulate(d, 0.1)
    from nervus.codegen import generate_c

    cont = Diagram("cont")
    cont.chain(cont.add(Sine()), cont.add(TransportDelay(), name="td"),
               cont.add(Outport(port=1), name="y"))  # fmt: skip
    cont.add(Inport(port=1, sample_time=0.01), name="u")
    with pytest.raises(CodegenError, match="td: Transport Delay runs continuously; give it a sample time"):
        generate_c(cont)


# ---------------------------------------------------------------------------- Backlash, Coulomb friction


def triangle(n: int) -> np.ndarray:
    return np.concatenate([np.linspace(0, 3, n // 2), np.linspace(3, 0, n - n // 2)])


def test_backlash(tmp_path: Path) -> None:
    d = one_block(Backlash(width=1.0))
    u = triangle(100)
    y = simulate(d, 0.99, inputs={"u0": (np.arange(100) * TS, u)})["y"]
    assert y[0] == 0.0 and y[49] == pytest.approx(2.5)  # follows half the play behind
    turn = 50 + int(np.argmax(y[50:] < 2.5))
    assert u[turn] < 2.0 and np.all(y[50:turn] == y[49])  # in the play after turning back: it stays
    assert y[-1] == pytest.approx(0.5)
    sil(d, {"u0": u}, tmp_path)


def test_backlash_continuous() -> None:
    d = Diagram()
    s = d.add(Sine(amplitude=2.0), name="s")
    b = d.add(Backlash(width=1.0), name="b")
    d.chain(s, b, d.add(Scope()))
    r = simulate(d, 6.3, solver="rk4", step=0.001)
    assert np.max(r["b"]) == pytest.approx(1.5, abs=1e-3) and np.min(r["b"]) == pytest.approx(-1.5, abs=1e-3)
    top = np.argmax(r["b"])
    assert np.all(np.abs(r["b"][top : top + 100] - 1.5) < 1e-3)  # held while the input crosses the play


def test_coulomb_friction(tmp_path: Path) -> None:
    d = one_block(CoulombFriction(offset=2.0, gain=0.5))
    u = np.array([-2.0, -0.1, 0.0, 0.1, 4.0])
    y = simulate(d, 0.04, inputs={"u0": (np.arange(5) * TS, u)})["y"]
    assert list(y) == [-3.0, -2.05, 0.0, 2.05, 4.0]
    sil(d, {"u0": np.linspace(-3, 3, 61)}, tmp_path)


def test_coulomb_friction_finds_the_jump() -> None:
    d = Diagram()
    d.chain(d.add(Sine()), d.add(CoulombFriction(), name="f"), d.add(Scope()))
    r = simulate(d, 4.0)  # variable step: a zero crossing at t = pi
    k = int(np.argmin(np.abs(r.t - np.pi)))
    assert abs(r.t[k] - np.pi) < 1e-6


# ---------------------------------------------------------------------------- Bitwise and shift


def test_bitwise_and_shift_values() -> None:
    d = Diagram()
    c = d.add(Constant(value=0x5A, output_type="uint8"), name="c")
    blocks = {"and": BitwiseOperator(mask=0x0F), "or": BitwiseOperator(operator="OR", mask=0x81),
              "not": BitwiseOperator(operator="NOT"), "xor": BitwiseOperator(operator="XOR", mask=0xFF)}  # fmt: skip
    for name, b in blocks.items():
        d.connect(c, d.add(b, name=name))
        d.connect(b, d.add(Scope()))
    two = d.add(BitwiseOperator(operator="AND", use_mask=False), name="two")
    d.connect(c, (two, 0))
    d.connect(d.add(Constant(value=0x0F, output_type="uint8")), (two, 1))
    d.connect(two, d.add(Scope()))
    n = d.add(Constant(value=-5, output_type="int8"), name="n")
    for name, b in {"right": ShiftArithmetic(direction="right"), "left": ShiftArithmetic(bits=5)}.items():
        d.connect(n, d.add(b, name=name))
        d.connect(b, d.add(Scope()))
    r = simulate(d, 0.1)
    got = {k: r[k][-1] for k in ["and", "or", "not", "xor", "two", "right", "left"]}
    assert got == {"and": 0x0A, "or": 0xDB, "not": 0xA5, "xor": 0xA5, "two": 0x0A, "right": -3, "left": 96}


def test_bitwise_needs_unsigned_integers() -> None:
    d = Diagram()
    d.chain(d.add(Constant(value=3.0)), d.add(BitwiseOperator(), name="b"), d.add(Scope()))
    with pytest.raises(ModelError, match=r"b: Bitwise Operator needs an unsigned integer .* not double"):
        simulate(d, 0.1)
    d2 = Diagram()
    d2.chain(d2.add(Constant(value=3, output_type="uint8")), d2.add(BitwiseOperator(mask=0x1FF), name="b"),
             d2.add(Scope()))  # fmt: skip
    with pytest.raises(ModelError, match="mask 0x1ff has more bits than the input type uint8"):
        simulate(d2, 0.1)


@pytest.mark.parametrize("integer_only", [False, True])
@pytest.mark.parametrize("block", [
    lambda: BitwiseOperator(mask=0x3C), lambda: BitwiseOperator(operator="NOT"),
    lambda: BitwiseOperator(operator="XOR", use_mask=False), lambda: ShiftArithmetic(bits=3),
    lambda: ShiftArithmetic(direction="right", bits=2),
])  # fmt: skip
def test_bitwise_and_shift_in_c(block, integer_only: bool, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    b = block()
    signed = isinstance(b, ShiftArithmetic)
    d = one_block(b, inputs=b.num_inputs(), output_type="int16" if signed else "uint16")
    rng = np.random.default_rng(3)
    lo, hi = (-30000, 30000) if signed else (0, 65535)
    sil(d, {f"u{k}": rng.integers(lo, hi, 80).astype(float) for k in range(b.num_inputs())}, tmp_path, integer_only)


# ---------------------------------------------------------------------------- Random Number


def test_random_numbers_repeat_and_have_their_statistics() -> None:
    d = Diagram()
    n = d.add(RandomNumber(mean=1.0, variance=4.0, seed=5, sample_time=0.001), name="n")
    u = d.add(RandomNumber(distribution="uniform", minimum=2.0, maximum=3.0, seed=9, sample_time=0.001), name="u")
    for b in (n, u):
        d.connect(b, d.add(Scope()))
    r = simulate(d, 20.0, solver="rk4", step=0.001)
    x, y = r["n"], r["u"]
    assert abs(x.mean() - 1.0) < 0.05 and abs(x.var() - 4.0) < 0.15
    assert y.min() > 2.0 and y.max() < 3.0 and abs(y.mean() - 2.5) < 0.01
    assert np.array_equal(simulate(d, 1.0, solver="rk4", step=0.001)["n"], x[:1001])
    with pytest.raises(ParameterError, match="needs a sample time > 0"):
        RandomNumber(sample_time=0.0)


@pytest.mark.parametrize("distribution", ["normal", "uniform"])
def test_random_numbers_in_c(distribution: str, tmp_path: Path) -> None:
    d = Diagram("noise")
    d.connect(d.add(RandomNumber(distribution=distribution, seed=42, sample_time=TS), name="r"),
              d.add(Outport(port=1), name="y"))  # fmt: skip
    d.connect(d.add(Inport(port=1, sample_time=TS), name="u"), d.add(Outport(port=2), name="u_out"))
    sil(d, {"u": np.zeros(300)}, tmp_path)


# ---------------------------------------------------------------------------- Chirp, PWM


def test_chirp() -> None:
    d = Diagram()
    d.chain(d.add(Chirp(initial_frequency=1.0, target_frequency=5.0, target_time=10.0), name="c"), d.add(Scope()))
    r = simulate(d, 10.0, solver="rk4", step=0.001)
    assert np.allclose(r["c"], np.sin(2 * np.pi * (r.t + 0.2 * r.t**2)))


def test_pwm_continuous_edges() -> None:
    d = Diagram()
    d.chain(d.add(Constant(value=0.3)), d.add(PWM(frequency=10.0), name="p"), d.add(Scope()))
    r = simulate(d, 1.0)
    on = r["p"] > 0.5
    falls = r.t[1:][on[:-1] & ~on[1:]]
    rises = r.t[1:][~on[:-1] & on[1:]]
    assert np.allclose(falls, 0.03 + 0.1 * np.arange(len(falls)), atol=1e-9) and len(falls) == 10
    assert np.allclose(rises, 0.1 * np.arange(1, len(rises) + 1), atol=1e-9)


def test_pwm_discrete_in_c(tmp_path: Path) -> None:
    d = one_block(PWM(frequency=5.0, amplitude=12.0))
    duty = np.repeat([0.1, 0.5, 0.9], 40)
    y = simulate(d, 1.19, inputs={"u0": (np.arange(120) * TS, duty)})["y"]
    assert list(y[:20]) == [12.0] * 2 + [0.0] * 18  # 10 % of a 20-sample period
    sil(d, {"u0": duty}, tmp_path)


@needs_cc
def test_accelerated() -> None:
    d = Diagram("acc")
    d.chain(d.add(Chirp(target_time=2.0), name="c"), d.add(Scope()))
    d.chain(d.add(Constant(value=0.4)), d.add(PWM(frequency=3.0), name="p"), d.add(Scope()))
    d.chain(d.add(Sine()), d.add(CoulombFriction(), name="f"), d.add(Scope()))
    td = d.add(TransportDelay(delay=0.3), name="td")
    d.chain(d.block("c"), td, d.add(Scope(), name="td_scope"))
    d.settings = replace(d.settings, mode="accelerated")
    fast = simulate(d, 2.0, solver="rk4", step=0.001)
    assert "accelerated" not in fast.stats.solver  # the continuous Transport Delay has no C code: simulated normally
    assert any("td: Transport Delay runs continuously" in w for w in fast.stats.warnings)
    d.remove(td)
    d.remove(d.block("td_scope"))
    fast = simulate(d, 2.0, solver="rk4", step=0.001)
    d.settings = replace(d.settings, mode="normal")
    normal = simulate(d, 2.0, solver="rk4", step=0.001)
    assert "accelerated" in fast.stats.solver
    for k in ("c", "f"):
        assert np.allclose(fast[k], normal[k], atol=1e-9)
    assert np.mean(fast["p"] != normal["p"]) < 0.01  # an edge may land one step apart


# ---------------------------------------------------------------------------- Display


def test_display_text_and_live_values(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    disp = Display()
    assert disp.text(np.array([3.14159265])) == "3.1416"
    assert Display(format="long").text(np.array([1 / 3])) == "0.333333333333333"
    assert Display(format="hex").text(np.array([255.0])) == "0xFF"
    assert Display(format="integer").text(np.array([2.6])) == "3"
    assert disp.text(np.arange(6.0)) == "[0, 1, 2, 3, …]"
    d = Diagram()
    d.chain(d.add(Sine(), name="s"), d.add(Display(), name="show"))
    snaps: list = []
    import nervus.sim.simulator as simulator

    monkeypatch.setattr(simulator, "LIVE_INTERVAL", 0.0)
    r = simulate(d, 1.0, live=snaps.append)
    assert snaps and "show" in snaps[-1].input_keys
    assert r.inputs("show")[0][-1] == pytest.approx(np.sin(1.0))
