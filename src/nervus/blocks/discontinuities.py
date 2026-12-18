"""Discontinuous blocks: dead zone, relay, rate limiter, quantizer, backlash, Coulomb and viscous friction
(Saturation lives in math_ops)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from nervus.blocks.registry import register
from nervus.core.block import Block, Width, broadcast_widths
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind
from nervus.core.types import Array, as_signal

CATEGORY = "Discontinuities"


def _st(default: float = -1.0) -> Param:
    return Param("sample_time", default, ParamKind.SAMPLE_TIME, "Sample period (-1 = inherit)", "s")


@register
class DeadZone(Block):
    """Zero output inside the dead zone [*start*, *end*]; outside, the input shifted by the zone edge.

    ![Dead zone characteristic](figures/dead_zone.png)

    $$ y = \\begin{cases} u - \\mathrm{end} & \\text{if } u > \\mathrm{end} \\\\ 0 & \\text{if } \\mathrm{start} \\leq u \\leq \\mathrm{end} \\\\ u - \\mathrm{start} & \\text{if } u < \\mathrm{start} \\end{cases} $$

    Typical use: ignore small pedal or sensor noise around zero.
    """

    type_id = "discontinuities.dead_zone"
    label = "Dead Zone"
    category = CATEGORY
    PARAMS = (
        Param("start", -0.5, ParamKind.FLOAT, "Lower edge of the dead zone"),
        Param("end", 0.5, ParamKind.FLOAT, "Upper edge of the dead zone"),
    )

    def validate_params(self) -> None:
        if self.params["start"] > self.params["end"]:
            raise ParameterError("start must be <= end")

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        lo, hi = self.params["start"], self.params["end"]
        x = u[0]
        m = self.mode if self.mode is not None else np.where(x > hi, 1.0, np.where(x < lo, -1.0, 0.0))
        return [np.where(m > 0, x - hi, np.where(m < 0, x - lo, 0.0))]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.concatenate([u[0] - self.params["start"], u[0] - self.params["end"]])

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        x = u[0]
        return np.where(x > self.params["end"], 1.0, np.where(x < self.params["start"], -1.0, 0.0))


@register
class Quantizer(Block):
    """Rounds the input to a multiple of *interval*, like an ADC or a fixed-resolution sensor.

    $$ y = q \\cdot \\mathrm{round}(u / q) $$
    """

    type_id = "discontinuities.quantizer"
    label = "Quantizer"
    category = CATEGORY
    PARAMS = (Param("interval", 0.5, ParamKind.FLOAT, "Quantization interval q", min=0.0),)

    def validate_params(self) -> None:
        if self.params["interval"] <= 0:
            raise ParameterError("interval must be > 0")

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        q = self.params["interval"]
        return [q * np.round(u[0] / q)]


@register
class Relay(Block):
    """Switch with hysteresis: turns **on** when the input rises to *on_point* and **off** when it falls to
    *off_point*. In between it keeps its previous state.

    ![Relay hysteresis](figures/relay.png)

    $$ s[k] = \\begin{cases} 1 & \\text{if } u[k] \\geq \\mathrm{on\\_point} \\\\ 0 & \\text{if } u[k] \\leq \\mathrm{off\\_point} \\\\ s[k-1] & \\text{otherwise} \\end{cases} $$

    The output is *on_value* when $s = 1$ and *off_value* when $s = 0$. Use it for thermostats, fan control or
    any on/off decision that must not chatter. The relay is evaluated at its sample time, so it needs a
    discrete rate (set *sample_time*, or drive it from a discrete block).
    """

    type_id = "discontinuities.relay"
    label = "Relay"
    category = CATEGORY
    TYPE_RULE = "double"
    PARAMS = (
        Param("on_point", 1.0, ParamKind.FLOAT, "Switch on when u >= on_point"),
        Param("off_point", 0.0, ParamKind.FLOAT, "Switch off when u <= off_point"),
        Param("on_value", 1.0, ParamKind.FLOAT, "Output when on"),
        Param("off_value", 0.0, ParamKind.FLOAT, "Output when off"),
        Param("initial_state", "off", ParamKind.CHOICE, "State before the first sample", choices=("off", "on")),
        _st(),
    )

    def validate_params(self) -> None:
        if self.params["off_point"] > self.params["on_point"]:
            raise ParameterError("off_point must be <= on_point")

    def initial_discrete_state(self) -> Array:
        return np.full(self.out_widths[0], 1.0 if self.params["initial_state"] == "on" else 0.0)

    def _state(self, u: Array, xd: Array) -> Array:
        p = self.params
        return np.where(u >= p["on_point"], 1.0, np.where(u <= p["off_point"], 0.0, xd))

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        s = self._state(np.broadcast_to(u[0], xd.shape), xd)
        return [np.where(s > 0.5, self.params["on_value"], self.params["off_value"])]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        return self._state(np.broadcast_to(u[0], xd.shape), xd)


@register
class RateLimiter(Block):
    """Limits how fast the signal may change, e.g. torque or throttle ramps for drivability.

    ![Rate limiter](figures/rate_limiter.png)

    $$ y[k] = \\min\\left(\\max\\left(u[k],\\ y[k-1] + R_f T\\right),\\ y[k-1] + R_r T\\right) $$

    with rising rate $R_r > 0$ and falling rate $R_f < 0$ in units per second, and sample period $T$.
    """

    type_id = "discontinuities.rate_limiter"
    label = "Rate Limiter"
    category = CATEGORY
    PARAMS = (
        Param("rising_rate", 1.0, ParamKind.FLOAT, "Maximum increase per second", "1/s", min=0.0),
        Param("falling_rate", -1.0, ParamKind.FLOAT, "Maximum decrease per second (negative)", "1/s", max=0.0),
        Param("initial", 0.0, ParamKind.ARRAY, "Output before the first sample"),
        _st(),
    )

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        n = as_signal(self.params["initial"]).size
        return [n if n > 1 else in_widths[0] if in_widths[0] is not None else 1]

    def initial_discrete_state(self) -> Array:
        return np.broadcast_to(as_signal(self.params["initial"]), (self.out_widths[0],)).copy()

    def _limit(self, u: Array, prev: Array) -> Array:
        ts = self.period()
        p = self.params
        return np.minimum(np.maximum(u, prev + p["falling_rate"] * ts), prev + p["rising_rate"] * ts)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [self._limit(np.broadcast_to(u[0], xd.shape), xd)]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        return self._limit(np.broadcast_to(u[0], xd.shape), xd)


@register
class Backlash(Block):
    r"""Play in a mechanism, like a gear train or a linkage: the output follows the input only once the input has
    taken up the play.

    ![Backlash](figures/backlash.png)

    With the play *width* $w$, the output $y$ stays where it is while the input is inside the band
    $y \pm w/2$; when the input pushes at an edge, the output moves with it:

    $$ y = \begin{cases} u - w/2 & \text{if } u - w/2 > y_0 \\ u + w/2 & \text{if } u + w/2 < y_0 \\ y_0 & \text{otherwise} \end{cases} $$

    where $y_0$ is the output before.

    *initial* is the output at the start. With a discrete sample time it decides at each sample, as in ECU code;
    in a continuous model at each time step (the C code needs a sample time).
    """

    type_id = "discontinuities.backlash"
    ALSO_KNOWN_AS = ("play", "gear lash")
    label = "Backlash"
    category = CATEGORY
    C_NEEDS_DISCRETE_RATE = True
    PARAMS = (
        Param("width", 1.0, ParamKind.FLOAT, "Width of the play", min=0.0),
        Param("initial", 0.0, ParamKind.ARRAY, "Output at the start"),
        Param("sample_time", -1.0, ParamKind.SAMPLE_TIME, "Sample period (-1 = inherit, 0 = continuous)", "s"),
    )

    def __init__(self, name: str = "", **params: object) -> None:
        super().__init__(name, **params)
        self._held: Array | None = None

    def validate_params(self) -> None:
        if self.params["width"] < 0:
            raise ParameterError("width must be >= 0")

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        n = as_signal(self.params["initial"]).size
        return [n if n > 1 else in_widths[0] if in_widths[0] is not None else 1]

    def _initial(self) -> Array:
        return np.broadcast_to(as_signal(self.params["initial"]), (self.out_widths[0],)).astype(float)

    def _discrete(self) -> bool:
        st = self.resolved_sample_time
        return st is not None and st.is_discrete

    def initial_discrete_state(self) -> Array:
        return self._initial() if self._discrete() else np.zeros(0)

    def start(self) -> None:
        self._held = None

    def _follow(self, u: Array, before: Array) -> Array:
        half = self.params["width"] / 2
        x = np.broadcast_to(u, before.shape)
        return np.where(x - half > before, x - half, np.where(x + half < before, x + half, before))

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        before = xd if xd.size else (self._held if self._held is not None else self._initial())
        return [self._follow(u[0], before)]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        return self._follow(u[0], xd)

    def major_step(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        if not self._discrete():
            self._held = self._follow(u[0], self._held if self._held is not None else self._initial())
        return None


@register
class CoulombFriction(Block):
    r"""Coulomb and viscous friction: a constant force against the motion plus one that grows with the speed.

    ![Coulomb and viscous friction](figures/coulomb_friction.png)

    $$ y = \mathrm{sign}(u) \, (F_c + c \, |u|) $$

    with the Coulomb friction *offset* $F_c$ and the viscous *gain* $c$; $y = 0$ at $u = 0$. The input is
    usually a speed, the output the friction force or torque. The jump at zero is found exactly in a continuous
    model (a zero crossing).
    """

    type_id = "discontinuities.coulomb_friction"
    ALSO_KNOWN_AS = ("friction", "stiction")
    label = "Coulomb & Viscous Friction"
    category = CATEGORY
    TYPE_RULE = "double"
    PARAMS = (
        Param("offset", 1.0, ParamKind.ARRAY, "Coulomb friction Fc (the jump at zero speed)"),
        Param("gain", 1.0, ParamKind.ARRAY, "Viscous friction c (per unit of the input)"),
    )

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        sizes = [as_signal(self.params[n]).size for n in ("offset", "gain")]
        return [broadcast_widths([in_widths[0], *sizes])]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        w = self.out_widths[0]
        x = np.broadcast_to(u[0], (w,))
        sign = self.mode if self.mode is not None else np.sign(x)
        return [sign * (as_signal(self.params["offset"]) + as_signal(self.params["gain"]) * np.abs(x))]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.broadcast_to(u[0], (self.out_widths[0],)).astype(float)

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.sign(np.broadcast_to(u[0], (self.out_widths[0],))).astype(float)


def _relay_outcomes(self: Block) -> list[str]:
    return ["on", "off"]


def _relay_hits(self: Block, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
    on = np.any(y[0] == self.params["on_value"])
    off = np.any(y[0] == self.params["off_value"])
    return [h for h, c in (("on", on), ("off", off)) if c]


def _dz_outcomes(self: Block) -> list[str]:
    return ["below dead zone", "inside dead zone", "above dead zone"]


def _dz_hits(self: Block, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
    x, lo, hi = u[0], self.params["start"], self.params["end"]
    return [
        h
        for h, c in (
            ("below dead zone", np.any(x < lo)),
            ("inside dead zone", np.any((x >= lo) & (x <= hi))),
            ("above dead zone", np.any(x > hi)),
        )
        if c
    ]


def _rl_outcomes(self: Block) -> list[str]:
    return ["rising limited", "falling limited", "not limited"]


def _rl_hits(self: Block, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
    x, out = np.broadcast_to(u[0], y[0].shape), y[0]
    return [
        h
        for h, c in (
            ("rising limited", np.any(out < x)),
            ("falling limited", np.any(out > x)),
            ("not limited", np.any(out == x)),
        )
        if c
    ]


Relay.coverage_outcomes = _relay_outcomes  # type: ignore[method-assign]
Relay.coverage_hits = _relay_hits  # type: ignore[method-assign]
DeadZone.coverage_outcomes = _dz_outcomes  # type: ignore[method-assign]
DeadZone.coverage_hits = _dz_hits  # type: ignore[method-assign]
RateLimiter.coverage_outcomes = _rl_outcomes  # type: ignore[method-assign]
RateLimiter.coverage_hits = _rl_hits  # type: ignore[method-assign]
