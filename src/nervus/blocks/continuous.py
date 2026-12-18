"""Continuous-time blocks (with continuous states)."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from nervus.blocks.registry import register
from nervus.core.block import Block, Width
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind
from nervus.core.sample_time import CONTINUOUS
from nervus.core.types import Array, as_signal, widened

CATEGORY = "Continuous"


class _Continuous(Block):
    category = CATEGORY
    DEFAULT_SAMPLE_TIME = CONTINUOUS
    TYPE_RULE = "double"


@register
class Integrator(_Continuous):
    """Integrates its input:

    $$ y(t) = y_0 + \\int_0^t u(\\tau)\\,d\\tau $$

    where y₀ is *initial*.

    ![Integrator with and without limits](figures/integrator_limits.png)

    The output is limited to [*lower*, *upper*]. At a limit the integration stops (no wind-up).
    A vector *initial* gives a vector integrator; a scalar *initial* expands to the input width.

    *external_reset* adds a second input, **reset**. When it fires, the state jumps back to *initial* and the
    solver restarts from there: ``rising`` (reset goes from ≤ 0 to > 0), ``falling``, ``either``, or ``level``
    (held at *initial* while reset ≠ 0). Variable-step solvers stop exactly at the edge (zero crossing).
    Typical use: restart an integral when a mode starts, e.g. the fuel consumed since the engine started.

    *initial_source* ``external`` adds an input **x0** (the last port): the initial value comes from that
    signal at the start and at every reset, e.g. a temperature that starts at the measured ambient
    temperature. *saturation_port* adds a second output: +1 at the upper limit, −1 at the lower limit, 0
    in between (e.g. to tell a controller that its integral is saturated).
    """

    type_id = "continuous.integrator"
    label = "Integrator"
    DIRECT_FEEDTHROUGH = False
    PARAMS = (
        Param("initial", 0.0, ParamKind.ARRAY, "Initial condition"),
        Param("upper", math.inf, ParamKind.FLOAT, "Upper saturation limit"),
        Param("lower", -math.inf, ParamKind.FLOAT, "Lower saturation limit"),
        Param(
            "external_reset",
            "none",
            ParamKind.CHOICE,
            "Add a reset input that sets the state back to the initial value",
            choices=("none", "rising", "falling", "either", "level"),
        ),
        Param(
            "initial_source",
            "internal",
            ParamKind.CHOICE,
            "Where the initial value comes from: the parameter, or an extra input x0",
            choices=("internal", "external"),
        ),
        Param("saturation_port", False, ParamKind.BOOL, "Add an output: +1 at the upper limit, -1 at the lower"),
    )

    def validate_params(self) -> None:
        if self.params["lower"] > self.params["upper"]:
            raise ParameterError("lower limit must be <= upper limit")

    @property
    def _reset(self) -> str:
        return str(self.params.get("external_reset", "none"))

    @property
    def _external_x0(self) -> bool:
        return self.params.get("initial_source", "internal") == "external"

    def num_inputs(self) -> int:
        return 1 + (self._reset != "none") + self._external_x0

    def num_outputs(self) -> int:
        return 2 if self.params.get("saturation_port") else 1

    def input_names(self) -> list[str]:
        return [
            "u",
            *([f"reset ({self._reset})"] if self._reset != "none" else []),
            *(["x0"] if self._external_x0 else []),
        ]

    def feedthrough_ports(self) -> list[int]:
        return [self.num_inputs() - 1] if self._external_x0 else []  # x0 sets the output in the first step

    def _x0(self, u: Sequence[Array] | None = None) -> Array:
        source = u[-1] if self._external_x0 and u is not None else as_signal(self.params["initial"])
        x0 = np.broadcast_to(source, (self.out_widths[0],)).copy()
        return np.clip(x0, self.params["lower"], self.params["upper"])

    def _at_start(self, t: float) -> bool:
        return t <= self.t_start + 1e-12 * max(1.0, abs(self.t_start))

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        n = as_signal(self.params["initial"]).size
        w = n if n > 1 else in_widths[0] if in_widths[0] is not None else 1
        return [w] * self.num_outputs()

    def initial_continuous_state(self) -> Array:
        """The integrator state, plus the reset input at the last major step (derivative 0) with a reset."""
        x0 = self._x0()
        return x0 if self._reset == "none" else np.concatenate([x0, [0.0]])

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        if in_widths[0] not in (1, out_widths[0]):
            raise ValueError(f"input width {in_widths[0]} does not match the initial condition width {out_widths[0]}")
        self._limited = bool(np.isfinite(self.params["lower"]) or np.isfinite(self.params["upper"]))

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        x = self._x0(u) if self._external_x0 and self._at_start(t) else xc[: self.out_widths[0]]
        y = np.minimum(np.maximum(x, self.params["lower"]), self.params["upper"]) if self._limited else x.copy()
        if not self.params.get("saturation_port"):
            return [y]
        sat = np.where(y >= self.params["upper"], 1.0, np.where(y <= self.params["lower"], -1.0, 0.0))
        return [y, sat]

    def _rate(self, u: Sequence[Array], x: Array) -> Array:
        du = widened(u[0], x.shape)
        if self._reset == "level" and float(np.ravel(u[1])[0]) != 0:
            return np.zeros_like(x)  # held at the initial value while the reset is active
        if not self._limited:
            return du
        if self.mode is not None:  # frozen: held at a limit (+1/-1) or free (0)
            du[self.mode != 0] = 0.0
            return du
        du[(x >= self.params["upper"]) & (du > 0)] = 0.0
        du[(x <= self.params["lower"]) & (du < 0)] = 0.0
        return du

    def derivatives(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        w = self.out_widths[0]
        du = self._rate(u, xc[:w])
        return du if self._reset == "none" else np.concatenate([du, [0.0]])

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        x = xc[: self.out_widths[0]]
        parts = []
        if self._limited:
            lo, hi = self.params["lower"], self.params["upper"]
            parts.append(np.broadcast_to(u[0], x.shape))  # leaving a limit: the input changes sign
            if np.isfinite(hi):
                parts.append(x - hi)
            if np.isfinite(lo):
                parts.append(x - lo)
        if self._reset != "none":
            parts.append(np.ravel(u[1])[:1])  # stop exactly where the reset signal crosses zero
        return np.concatenate(parts) if parts else None

    def major_step(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        w = self.out_widths[0]
        if self._external_x0 and self._at_start(t):  # start from the x0 input
            new = xc.copy()
            new[:w] = self._x0(u)
            if self._reset != "none":
                new[w] = float(np.ravel(u[1])[0])
            return new
        if self._reset == "none":
            return None
        r, prev = float(np.ravel(u[1])[0]), float(xc[w])
        rising, falling = prev <= 0 < r, prev > 0 >= r
        fire = {"rising": rising, "falling": falling, "either": rising or falling, "level": r != 0}[self._reset]
        if not fire and r == prev:
            return None
        new = xc.copy()
        new[w] = r
        if fire:
            new[:w] = self._x0(u)
        return new

    def coverage_outcomes(self) -> list[str]:
        p = self.params
        if not (np.isfinite(p["lower"]) or np.isfinite(p["upper"])):
            return []
        return [
            *(["at upper limit"] if np.isfinite(p["upper"]) else []),
            *(["at lower limit"] if np.isfinite(p["lower"]) else []),
            "between limits",
        ]

    def coverage_hits(self, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
        p, out = self.params, y[0]
        return [
            h
            for h, c in (
                ("at upper limit", np.any(out >= p["upper"])),
                ("at lower limit", np.any(out <= p["lower"])),
                ("between limits", np.any((out > p["lower"]) & (out < p["upper"]))),
            )
            if c
        ]

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        if not self._limited:
            return None
        lo, hi = self.params["lower"], self.params["upper"]
        x = xc[: self.out_widths[0]]
        tol = 1e-9 * max(1.0, float(np.max(np.abs(np.nan_to_num(x)))) if x.size else 1.0)
        du = np.broadcast_to(u[0], x.shape)
        return np.where((x >= hi - tol) & (du >= 0), 1.0, np.where((x <= lo + tol) & (du <= 0), -1.0, 0.0))


@register
class Derivative(_Continuous):
    """Approximate time derivative of the input.

    An exact derivative cannot be simulated robustly, so this block uses the filtered derivative

    $$ Y(s) = \\frac{s}{\\tau s + 1} U(s) $$

    with a small *time_constant* τ. Smaller τ is more exact but noisier and stiffer. The filter starts at rest,
    so a non-zero input at t = 0 gives an initial spike.
    """

    type_id = "continuous.derivative"
    label = "Derivative"
    PARAMS = (Param("time_constant", 1e-3, ParamKind.FLOAT, "Filter time constant τ", "s"),)

    def validate_params(self) -> None:
        if self.params["time_constant"] <= 0:
            raise ParameterError("time_constant must be > 0")

    def initial_continuous_state(self) -> Array:
        return np.zeros(self.out_widths[0])

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [(u[0] - xc) / self.params["time_constant"]]

    def derivatives(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        return (u[0] - xc) / self.params["time_constant"]


def _check_ss(a: Array, b: Array, c: Array, d: Array) -> None:
    n = a.shape[0]
    if a.shape != (n, n):
        raise ParameterError("A must be square")
    if b.shape[0] != n or c.shape[1] != n:
        raise ParameterError("B must have as many rows, and C as many columns, as A")
    if d.shape != (c.shape[0], b.shape[1]):
        raise ParameterError(f"D must be {c.shape[0]}x{b.shape[1]}")


def _tf_to_ss(num: Array, den: Array) -> tuple[Array, Array, Array, Array]:
    num, den = np.atleast_1d(num).astype(float), np.atleast_1d(den).astype(float)
    den = np.trim_zeros(den, "f")
    num = np.trim_zeros(num, "f") if np.any(num) else np.zeros(1)
    if den.size == 0:
        raise ParameterError("denominator cannot be zero")
    if num.size > den.size:
        raise ParameterError("transfer function must be proper (numerator order <= denominator order)")
    if den.size == 1:  # a static gain: no states
        return np.zeros((0, 0)), np.zeros((0, 1)), np.zeros((1, 0)), np.array([[num[-1] / den[0]]])
    from scipy import signal as sps  # here: importing scipy.signal takes half a second, at start-up too

    a, b, c, d = sps.tf2ss(num, den)
    return (
        np.atleast_2d(np.asarray(a, float)).reshape(den.size - 1, den.size - 1),
        np.asarray(b, float).reshape(den.size - 1, 1),
        np.asarray(c, float).reshape(1, den.size - 1),
        np.asarray(d, float).reshape(1, 1),
    )


class _StateSpaceBase(Block):
    """Shared implementation of x' = Ax + Bu, y = Cx + Du (continuous) or x[k+1] = Ax + Bu (discrete)."""

    DISCRETE = False

    def matrices(self) -> tuple[Array, Array, Array, Array]:
        raise NotImplementedError

    def initial_state_param(self) -> Array:
        return np.zeros(0)

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [self.matrices()[2].shape[0]]

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        a, b, c, d = self.matrices()
        if in_widths[0] != b.shape[1]:
            raise ValueError(f"input width is {in_widths[0]} but the system expects {b.shape[1]} input(s)")
        self._abcd = (a, b, c, d)

    def direct_feedthrough(self) -> bool:
        return bool(np.any(self.matrices()[3]))

    def _x0(self) -> Array:
        n = self.matrices()[0].shape[0]
        x0 = self.initial_state_param()
        if x0.size in (0, 1):
            return np.full(n, float(x0[0]) if x0.size else 0.0)
        if x0.size != n:
            raise ValueError(f"initial state must have {n} elements")
        return x0.copy()

    def initial_continuous_state(self) -> Array:
        return np.zeros(0) if self.DISCRETE else self._x0()

    def initial_discrete_state(self) -> Array:
        return self._x0() if self.DISCRETE else np.zeros(0)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        _a, _b, c, d = self._abcd
        x = xd if self.DISCRETE else xc
        return [c @ x + d @ u[0]]

    def derivatives(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        a, b, _c, _d = self._abcd
        return a @ xc + b @ u[0]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        a, b, _c, _d = self._abcd
        return a @ xd + b @ u[0]


@register
class TransferFunction(_StateSpaceBase, _Continuous):
    """Continuous SISO transfer function

    ![Step responses of a first- and a second-order transfer function](figures/transfer_function.png)

    $$ G(s) = \\frac{b_0 s^m + \\dots + b_m}{a_0 s^n + \\dots + a_n} $$

    *numerator* and *denominator* are coefficient lists in descending powers of *s*, e.g. ``[1]`` and ``[0.5, 1]``
    for ``1 / (0.5 s + 1)``. The initial state is zero.
    """

    type_id = "continuous.transfer_function"
    label = "Transfer Fcn"
    PARAMS = (
        Param("numerator", [1.0], ParamKind.ARRAY, "Numerator coefficients (descending powers of s)"),
        Param(
            "denominator",
            [1.0, 1.0],
            ParamKind.ARRAY,
            "Denominator coefficients (descending powers of s)",
        ),
    )

    def validate_params(self) -> None:
        _tf_to_ss(self.params["numerator"], self.params["denominator"])

    def matrices(self) -> tuple[Array, Array, Array, Array]:
        return _tf_to_ss(self.params["numerator"], self.params["denominator"])


@register
class StateSpace(_StateSpaceBase, _Continuous):
    """Continuous linear state-space system

    $$ \\dot x = A x + B u, \\qquad y = C x + D u $$

    The input width must equal the number of columns of *B*; the output width is the number of rows of *C*.
    """

    type_id = "continuous.state_space"
    label = "State-Space"
    PARAMS = (
        Param("A", [[-1.0]], ParamKind.ARRAY, "State matrix (n×n)"),
        Param("B", [[1.0]], ParamKind.ARRAY, "Input matrix (n×m)"),
        Param("C", [[1.0]], ParamKind.ARRAY, "Output matrix (p×n)"),
        Param("D", [[0.0]], ParamKind.ARRAY, "Feedthrough matrix (p×m)"),
        Param("initial", 0.0, ParamKind.ARRAY, "Initial state (scalar or n-vector)"),
    )

    def validate_params(self) -> None:
        _check_ss(*self.matrices())

    def matrices(self) -> tuple[Array, Array, Array, Array]:
        return tuple(np.atleast_2d(np.asarray(self.params[k], float)) for k in "ABCD")  # type: ignore[return-value]

    def initial_state_param(self) -> Array:
        return as_signal(self.params["initial"])


@register
class TransportDelay(Block):
    """Delays the signal by a time: a pipe, a conveyor, a gas travelling from the engine to the lambda sensor.

    $$ y(t) = \\begin{cases} \\text{initial} & \\text{if } t < t_0 + T \\\\ u(t - T) & \\text{otherwise} \\end{cases} $$

    with the *delay* $T$ in seconds. In a continuous model the input is kept at every time step and read back
    in between by linear interpolation (a delay shorter than a step gives the last input). With a discrete
    sample time (its own, or inherited) it is a delay of $N = \\mathrm{round}(T / T_s)$ samples, as in ECU code:
    the C code needs a discrete sample time.
    """

    type_id = "continuous.transport_delay"
    ALSO_KNOWN_AS = ("dead time", "time delay")
    label = "Transport Delay"
    category = CATEGORY
    DIRECT_FEEDTHROUGH = False
    C_NEEDS_DISCRETE_RATE = True
    PARAMS = (
        Param("delay", 1.0, ParamKind.FLOAT, "Delay time T", "s", min=0.0),
        Param("initial", 0.0, ParamKind.ARRAY, "Output before the first input arrives"),
        Param("sample_time", -1.0, ParamKind.SAMPLE_TIME, "Sample period (-1 = inherit, 0 = continuous)", "s"),
    )

    def __init__(self, name: str = "", **params: object) -> None:
        super().__init__(name, **params)
        self._times: list[float] = []
        self._values: list[Array] = []

    def validate_params(self) -> None:
        if self.params["delay"] <= 0:
            raise ParameterError("delay must be > 0 (no delay: leave the block out)")

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        n = as_signal(self.params["initial"]).size
        return [n if n > 1 else in_widths[0] if in_widths[0] is not None else 1]

    def _discrete(self) -> bool:
        st = self.resolved_sample_time
        return st is not None and st.is_discrete

    def samples(self) -> int:
        """The delay in samples of the discrete sample time."""
        n = round(self.params["delay"] / self.period())
        if n < 1:
            raise ParameterError(f"delay {self.params['delay']:g} s is less than half the sample time "
                                 f"{self.period():g} s")  # fmt: skip
        return n

    def initial_discrete_state(self) -> Array:
        if not self._discrete():
            return np.zeros(0)
        w = self.out_widths[0]
        return np.tile(np.broadcast_to(as_signal(self.params["initial"]), (w,)), self.samples()).astype(float)

    def start(self) -> None:
        self._times, self._values = [], []

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        w = self.out_widths[0]
        if xd.size:  # discrete: the oldest of the kept inputs
            return [xd[:w].copy()]
        initial = np.broadcast_to(as_signal(self.params["initial"]), (w,)).astype(float)
        times = self._times
        back = t - self.params["delay"]
        if not times or back < times[0]:
            return [initial]
        if back >= times[-1]:
            return [self._values[-1].copy()]
        k = int(np.searchsorted(times, back, side="right")) - 1
        t0, t1 = times[k], times[k + 1]
        a = (back - t0) / (t1 - t0) if t1 > t0 else 1.0
        return [(1 - a) * self._values[k] + a * self._values[k + 1]]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        w = self.out_widths[0]
        return np.concatenate([xd[w:], np.broadcast_to(u[0], (w,))])

    def major_step(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        if self._discrete():
            return None
        value = np.broadcast_to(u[0], (self.out_widths[0],)).astype(float)
        if self._times and t <= self._times[-1]:  # the same step again (after an event): the newer input
            self._values[-1] = value
            return None
        self._times.append(t)
        self._values.append(value)
        keep = t - self.params["delay"]
        if len(self._times) > 64 and self._times[32] < keep:  # forget what is no longer needed, now and then
            k = int(np.searchsorted(self._times, keep, side="right")) - 2
            if k > 0:
                del self._times[:k], self._values[:k]
        return None
