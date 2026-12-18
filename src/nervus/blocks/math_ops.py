"""Math operation blocks."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from nervus.blocks.registry import register
from nervus.core.block import Block, Width, broadcast_widths
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind, output_type_param
from nervus.core.types import Array, as_signal

CATEGORY = "Math Operations"


class _Math(Block):
    category = CATEGORY


@register
class Gain(_Math):
    """Multiplies the input by a constant.

    ![The three ways a Gain multiplies its input](figures/gain_modes.png)

    With *multiplication* = ``elementwise`` each element is multiplied by the matching gain element (a scalar
    gain multiplies every element). With ``matrix`` the output is the matrix product of the gain matrix *K* and
    the input vector:

    $$ y_i = k_i\\,u_i \\qquad\\qquad y = K\\,u $$
    """

    ARITHMETIC = True
    type_id = "math.gain"
    label = "Gain"
    PARAMS = (
        Param("gain", 1.0, ParamKind.ARRAY, "Gain value (scalar, vector or matrix)"),
        Param(
            "multiplication",
            "elementwise",
            ParamKind.CHOICE,
            "Multiplication",
            choices=("elementwise", "matrix"),
        ),
        output_type_param(),
    )

    def validate_params(self) -> None:
        if self.params["multiplication"] == "matrix" and np.ndim(self.params["gain"]) != 2:
            raise ParameterError("matrix multiplication needs a 2-D gain matrix")

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        g = np.asarray(self.params["gain"])
        if self.params["multiplication"] == "matrix":
            return [g.shape[0]]
        return [broadcast_widths([in_widths[0], g.size])]

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        g = np.asarray(self.params["gain"], dtype=np.float64)
        if self.params["multiplication"] == "matrix" and g.shape[1] != in_widths[0]:
            raise ValueError(f"gain matrix has {g.shape[1]} columns but the input has width {in_widths[0]}")
        self._matrix = self.params["multiplication"] == "matrix"
        self._g = g if self._matrix else as_signal(g)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        if self._matrix:
            return [self._g @ u[0]]
        return [self._g * u[0]]


@register
class Sum(_Math):
    """Adds and subtracts its inputs.

    ![signs = "+-+"](figures/sum_signs.png)

    *signs* holds one ``+`` or ``-`` per input, e.g. ``"+-"`` gives ``u0 - u1``. ``|`` characters are ignored
    (for spacing, as in Simulink).

    $$ y = \\sum_i s_i\\,u_i, \\quad s_i \\in \\{+1, -1\\} $$
    """

    ARITHMETIC = True
    type_id = "math.sum"
    label = "Sum"
    PARAMS = (
        Param("signs", "++", ParamKind.STR, "One + or - per input", symbols=("+", "-"),
              hint="Set the number of inputs, then click an input's sign to switch it between + and -. As text (in "
              "a script): ++ adds two inputs; +- subtracts the second from the first; +-+ has three inputs, and so "
              "on. | only adds space between the ports, e.g. |+-."),
        output_type_param(),
    )  # fmt: skip

    def _signs(self) -> str:
        return self.params["signs"].replace("|", "").replace(" ", "")

    def validate_params(self) -> None:
        s = self._signs()
        if not s or set(s) - {"+", "-"}:
            raise ParameterError("signs must contain only '+', '-' (and optionally '|')")

    def num_inputs(self) -> int:
        return len(self._signs())

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        y = np.zeros(self.out_widths[0])
        for s, ui in zip(self._signs(), u, strict=True):
            y = y + ui if s == "+" else y - ui
        return [y]


@register
class Product(_Math):
    """Multiplies and divides its inputs elementwise.

    *ops* holds one ``*`` or ``/`` per input, e.g. ``"*/"`` gives ``u0 / u1``.

    $$ y = \\prod_i u_i^{\\,p_i}, \\quad p_i \\in \\{+1, -1\\} $$
    """

    ARITHMETIC = True
    type_id = "math.product"
    label = "Product"
    PARAMS = (
        Param("ops", "**", ParamKind.STR, "One * or / per input", symbols=("*", "/"),
              hint="Set the number of inputs, then click an input's operation to switch it between * and /. As text "
              "(in a script): ** multiplies two inputs; */ divides the first by the second; **/ has three inputs "
              "(u0·u1/u2), and so on."),
        output_type_param(),
    )  # fmt: skip

    def validate_params(self) -> None:
        s = self.params["ops"]
        if not s or set(s) - {"*", "/"}:
            raise ParameterError("ops must contain only '*' and '/'")

    def num_inputs(self) -> int:
        return len(self.params["ops"])

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        y = np.ones(self.out_widths[0])
        for op, ui in zip(self.params["ops"], u, strict=True):
            y = y * ui if op == "*" else y / ui
        return [y]


@register
class Abs(_Math):
    """Absolute value, ``|u|``."""

    type_id = "math.abs"
    label = "Abs"

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        if self.mode is not None:
            return [self.mode * u[0]]
        return [np.abs(u[0])]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return u[0]

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.where(u[0] < 0, -1.0, 1.0)


@register
class Saturation(_Math):
    """Limits the input to the range [*lower*, *upper*]:

    $$ y = \\min(\\max(u, \\mathrm{lower}), \\mathrm{upper}) $$

    ![Saturation characteristic and time response](figures/saturation.png)
    """

    type_id = "math.saturation"
    label = "Saturation"
    category = "Discontinuities"
    PARAMS = (
        Param("upper", 0.5, ParamKind.FLOAT, "Upper limit"),
        Param("lower", -0.5, ParamKind.FLOAT, "Lower limit"),
    )

    def validate_params(self) -> None:
        if self.params["lower"] > self.params["upper"]:
            raise ParameterError("lower limit must be <= upper limit")

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        lo, hi = self.params["lower"], self.params["upper"]
        if self.mode is not None:
            return [np.where(self.mode > 0, hi, np.where(self.mode < 0, lo, u[0]))]
        return [np.minimum(np.maximum(u[0], lo), hi)]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.concatenate([u[0] - self.params["upper"], u[0] - self.params["lower"]])

    def coverage_outcomes(self) -> list[str]:
        return ["below lower", "within limits", "above upper"]

    def coverage_hits(self, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
        x = u[0]
        hits = []
        if np.any(x < self.params["lower"]):
            hits.append("below lower")
        if np.any(x > self.params["upper"]):
            hits.append("above upper")
        if np.any((x >= self.params["lower"]) & (x <= self.params["upper"])):
            hits.append("within limits")
        return hits

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        x = np.broadcast_to(u[0], (self.out_widths[0],))
        return np.where(x > self.params["upper"], 1.0, np.where(x < self.params["lower"], -1.0, 0.0))


_FUNCTIONS: dict[str, Callable[[Array], Array]] = {
    "exp": np.exp,
    "log": np.log,
    "log10": np.log10,
    "sqrt": np.sqrt,
    "square": np.square,
    "reciprocal": np.reciprocal,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
    "sign": np.sign,
    "floor": np.floor,
    "ceil": np.ceil,
    "round": np.round,
    "fix": np.trunc,
}


def _mod(a: Array, b: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b == 0, a, a - np.floor(a / np.where(b == 0, 1.0, b)) * b)


def _rem(a: Array, b: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b == 0, a, a - np.trunc(a / np.where(b == 0, 1.0, b)) * b)


def _pow(a: Array, b: Array) -> Array:
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        return np.power(a, b)


_BINARY: dict[str, Callable[[Array, Array], Array]] = {
    "atan2": np.arctan2,
    "hypot": np.hypot,
    "pow": _pow,
    "mod": _mod,
    "rem": _rem,
}
"""The functions of two inputs: ``f(u1, u2)``."""


@register
class MathFunction(_Math):
    r"""Applies a mathematical function elementwise.

    - one input: ``exp``, ``log``, ``log10``, ``sqrt``, ``square``, ``reciprocal``; the trigonometric ``sin``,
      ``cos``, ``tan``, ``asin``, ``acos``, ``atan``, ``sinh``, ``cosh``, ``tanh`` (angles in radians); ``sign``
      (−1, 0 or 1); and the rounding ``floor``, ``ceil``, ``round`` (to the nearest, a half to the even one) and
      ``fix`` (towards zero);
    - two inputs, $y = f(u_1, u_2)$: ``atan2`` (the angle of the point $(u_2, u_1)$, −π to π), ``hypot``
      ($\sqrt{u_1^2 + u_2^2}$), ``pow`` ($u_1^{u_2}$), ``mod`` (the remainder with the sign of $u_2$, as MATLAB's
      ``mod``) and ``rem`` (with the sign of $u_1$, as C's ``fmod``). ``mod`` and ``rem`` by 0 give $u_1$.

    Simulink's Trigonometric Function, Rounding Function and Sign blocks are this block.
    """

    type_id = "math.function"
    ALSO_KNOWN_AS = (
        "Sign",
        "Signum",
        "Rounding Function",
        "Trigonometric Function",
        "atan2",
        "mod",
        "power",
        "sqrt",
        "floor",
    )
    label = "Math Function"
    TYPE_RULE = "double"
    PARAMS = (Param("function", "exp", ParamKind.CHOICE, "Function", choices=(*_FUNCTIONS, *_BINARY)),)

    def num_inputs(self) -> int:
        return 2 if self.params["function"] in _BINARY else 1

    def input_names(self) -> list[str]:
        return ["u1", "u2"] if self.num_inputs() == 2 else []

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [broadcast_widths(in_widths)]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        fn = self.params["function"]
        if fn in _BINARY:
            w = self.out_widths[0]
            return [_BINARY[fn](np.broadcast_to(u[0], (w,)), np.broadcast_to(u[1], (w,)))]
        if self.mode is not None and fn == "sign":
            return [self.mode.copy()]
        return [_FUNCTIONS[fn](u[0])]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return u[0] if self.params["function"] == "sign" else None

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.sign(u[0]) if self.params["function"] == "sign" else None


@register
class MinMax(_Math):
    """Smallest or largest value.

    With one input: the min/max over the elements of the input vector (scalar output). With several inputs:
    elementwise min/max across the inputs.

    $$ y = \\min(u_0, u_1, \\dots) \\quad \text{or} \\quad y = \\max(u_0, u_1, \\dots) $$
    """

    type_id = "math.minmax"
    label = "MinMax"
    PARAMS = (
        Param("function", "min", ParamKind.CHOICE, "min or max", choices=("min", "max")),
        Param("num_inputs", 2, ParamKind.INT, "Number of inputs", min=1),
    )

    def num_inputs(self) -> int:
        return int(self.params["num_inputs"])

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        if self.num_inputs() == 1:
            return [1]
        return [broadcast_widths(in_widths)]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        fn = np.min if self.params["function"] == "min" else np.max
        if len(u) == 1:
            return [np.array([fn(u[0])])]
        w = self.out_widths[0]
        return [fn(np.array([np.broadcast_to(x, (w,)) for x in u]), axis=0)]


@register
class Bias(_Math):
    """Adds a constant: ``y = u + bias``."""

    ARITHMETIC = True
    type_id = "math.bias"
    label = "Bias"
    PARAMS = (Param("bias", 0.0, ParamKind.ARRAY, "Value added to the input"), output_type_param())

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [broadcast_widths([in_widths[0], as_signal(self.params["bias"]).size])]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [u[0] + as_signal(self.params["bias"])]
