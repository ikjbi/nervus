"""Logic and comparison blocks. Boolean signals are 1.0 (true) and 0.0 (false)."""

from __future__ import annotations

import operator
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

from nervus.blocks.registry import register
from nervus.core.block import Block
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind
from nervus.core.types import Array

CATEGORY = "Logic and Bit Operations"

_RELATIONS: dict[str, Callable[[Array, Array], Array]] = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


@register
class RelationalOperator(Block):
    """Compares input 0 with input 1: ``y = (u0 OP u1)``, giving 1 when true and 0 when false.

    $$ y = \\begin{cases} 1 & \\text{if } u_0 \\ \\mathrm{op}\\ u_1 \\\\ 0 & \\text{otherwise} \\end{cases} $$

    Avoid ``==`` and ``!=`` on computed floating-point signals; compare against a tolerance instead.
    """

    type_id = "logic.relational"
    label = "Relational Operator"
    category = CATEGORY
    TYPE_RULE = "boolean"
    NUM_INPUTS = 2
    PARAMS = (Param("operator", "<=", ParamKind.CHOICE, "Comparison", choices=tuple(_RELATIONS)),)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        if self.mode is not None:
            return [self.mode.copy()]
        res = _RELATIONS[self.params["operator"]](u[0], u[1])
        return [np.broadcast_to(np.asarray(res, dtype=float), (self.out_widths[0],)).copy()]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.broadcast_to(u[0] - u[1], (self.out_widths[0],)).copy()

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        res = _RELATIONS[self.params["operator"]](u[0], u[1])
        return np.broadcast_to(np.asarray(res, dtype=float), (self.out_widths[0],)).copy()


@register
class CompareToConstant(Block):
    """Compares the input with a constant: ``y = (u OP constant)``, 1 when true, 0 when false."""

    type_id = "logic.compare_to_constant"
    label = "Compare To Constant"
    category = CATEGORY
    TYPE_RULE = "boolean"
    PARAMS = (
        Param("operator", ">=", ParamKind.CHOICE, "Comparison", choices=tuple(_RELATIONS)),
        Param("constant", 0.0, ParamKind.FLOAT, "Constant to compare with"),
    )

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        if self.mode is not None:
            return [self.mode.copy()]
        return [np.asarray(_RELATIONS[self.params["operator"]](u[0], self.params["constant"]), dtype=float)]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return u[0] - self.params["constant"]

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.asarray(_RELATIONS[self.params["operator"]](u[0], self.params["constant"]), dtype=float)


_LOGIC = ("AND", "OR", "NOT", "XOR", "NAND", "NOR")


@register
class LogicalOperator(Block):
    """Boolean logic. Inputs are true when non-zero. The output is 1 (true) or 0 (false).

    | operator | output is true when |
    |---|---|
    | AND | all inputs are true |
    | OR | any input is true |
    | NOT | the (single) input is false |
    | XOR | an odd number of inputs is true |
    | NAND | not all inputs are true |
    | NOR | no input is true |
    """

    type_id = "logic.logical"
    label = "Logical Operator"
    category = CATEGORY
    TYPE_RULE = "boolean"
    PARAMS = (
        Param("operator", "AND", ParamKind.CHOICE, "Operation", choices=_LOGIC),
        Param("num_inputs", 2, ParamKind.INT, "Number of inputs (NOT has 1)", min=1),
    )

    def validate_params(self) -> None:
        if self.params["operator"] != "NOT" and self.params["num_inputs"] < 2:
            raise ParameterError(f"{self.params['operator']} needs at least 2 inputs")

    def num_inputs(self) -> int:
        return 1 if self.params["operator"] == "NOT" else int(self.params["num_inputs"])

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        w = self.out_widths[0]
        b = np.array([np.broadcast_to(ui != 0, (w,)) for ui in u])
        op = self.params["operator"]
        if op == "NOT":
            r = ~b[0]
        elif op == "AND":
            r = b.all(axis=0)
        elif op == "OR":
            r = b.any(axis=0)
        elif op == "XOR":
            r = b.sum(axis=0) % 2 == 1
        elif op == "NAND":
            r = ~b.all(axis=0)
        else:  # NOR
            r = ~b.any(axis=0)
        return [r.astype(float)]

    def coverage_conditions(self) -> tuple[str, int] | None:
        op, n = self.params["operator"], self.num_inputs()
        return (op, n) if op != "NOT" and n >= 2 else None

    def condition_values(self, u: Sequence[Array]) -> list[tuple[bool, ...]]:
        w = self.out_widths[0]
        b = [np.broadcast_to(ui != 0, (w,)) for ui in u]
        return [tuple(bool(bi[k]) for bi in b) for k in range(w)]


_BITWISE = ("AND", "OR", "XOR", "NOT")


def _integer_type(block: Block, in_types: list[Any], unsigned: bool) -> Any:
    """The common integer type of the inputs (``None`` while not known); an error names what is wrong."""
    from nervus.core.datatypes import common_type

    known = [t for t in in_types if t is not None]
    if not known:
        return None
    dtype = common_type(known)
    kind = "an unsigned integer (uint8, uint16, uint32)" if unsigned else "an integer (int8 … uint32)"
    if not dtype.is_integer or dtype.bits > 32 or (unsigned and dtype.signed):
        raise ValueError(f"{block.label} needs {kind} input, not {dtype.name}: convert it with a Data Type "
                         "Conversion block")  # fmt: skip
    return dtype


@register
class BitwiseOperator(Block):
    """Bit by bit logic on unsigned integers (uint8, uint16, uint32), as in ECU code that packs flags into a byte.

    ![Bitwise operator](figures/bitwise.png)

    With *use_mask* the input is combined with the constant *mask* (``0x0F``, ``0b1010`` or a number): AND keeps
    the bits of the mask (``u & 0x0F``: the low four bits), OR sets them, XOR flips them. Without it, the inputs
    are combined with each other. NOT flips every bit of its one input (``~u``, within the type: ``~0x0F`` is
    ``0xF0`` for a uint8). The output has the type of the inputs.
    """

    type_id = "logic.bitwise"
    ALSO_KNOWN_AS = ("bit mask", "AND", "OR", "XOR")
    label = "Bitwise Operator"
    category = CATEGORY
    PARAMS = (
        Param("operator", "AND", ParamKind.CHOICE, "Operation", choices=_BITWISE),
        Param("use_mask", True, ParamKind.BOOL, "Combine the input with the mask (else the inputs with each other)"),
        Param("mask", 255, ParamKind.INT, "Bit mask (0x0F, 0b1010 or a number)", min=0),
        Param("num_inputs", 2, ParamKind.INT, "Number of inputs, without a mask", min=2),
    )

    def __init__(self, name: str = "", **params: Any) -> None:
        super().__init__(name, **params)
        self.bits = 8
        """The width of the input type (known once the model is checked)."""

    def num_inputs(self) -> int:
        if self.params["operator"] == "NOT" or self.params["use_mask"]:
            return 1
        return int(self.params["num_inputs"])

    def output_types(self, in_types: list[Any]) -> list[Any]:
        dtype = _integer_type(self, in_types, unsigned=True)
        if dtype is not None:
            self.bits = dtype.bits
            if self.params["use_mask"] and self.params["operator"] != "NOT" and self.params["mask"] >= 2**dtype.bits:
                raise ValueError(f"mask {self.params['mask']:#x} has more bits than the input type {dtype.name}")
        return [dtype]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        w = self.out_widths[0]
        full = (1 << self.bits) - 1
        x = [np.broadcast_to(np.asarray(ui, dtype=np.float64), (w,)).astype(np.int64) for ui in u]
        op = self.params["operator"]
        if op == "NOT":
            return [((~x[0]) & full).astype(float)]
        if self.params["use_mask"]:
            x.append(np.full(w, int(self.params["mask"]), dtype=np.int64))
        fn = {"AND": np.bitwise_and, "OR": np.bitwise_or, "XOR": np.bitwise_xor}[op]
        r = x[0]
        for xi in x[1:]:
            r = fn(r, xi)
        return [(r & full).astype(float)]


@register
class ShiftArithmetic(Block):
    """Shifts the bits of an integer left or right, as ``u << n`` and ``u >> n`` in ECU code.

    A shift left by *bits* multiplies by $2^n$ and drops the bits that leave the type (it wraps); a shift right
    divides by $2^n$ rounding down, also for negative numbers (an arithmetic shift: ``-5 >> 1`` is −3). For
    integer types up to 32 bits; the output has the type of the input.
    """

    type_id = "logic.shift"
    ALSO_KNOWN_AS = ("Arithmetic Shift", "Bit Shift", "<<", ">>")
    label = "Shift Arithmetic"
    category = CATEGORY
    PARAMS = (
        Param("direction", "left", ParamKind.CHOICE, "Shift left or right", choices=("left", "right")),
        Param("bits", 1, ParamKind.INT, "Number of bits n", min=0, max=31),
    )

    def output_types(self, in_types: list[Any]) -> list[Any]:
        return [_integer_type(self, in_types, unsigned=False)]

    def quantization(self) -> tuple[str, str]:
        return ("floor", "wrap")

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        scale = float(2 ** int(self.params["bits"]))
        x = np.asarray(u[0], dtype=np.float64)
        return [x * scale if self.params["direction"] == "left" else np.floor(x / scale)]


def _bool_outcomes(self: Block) -> list[str]:
    return ["true", "false"]


def _bool_hits(self: Block, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
    hits = []
    if np.any(y[0] != 0):
        hits.append("true")
    if np.any(y[0] == 0):
        hits.append("false")
    return hits


for _cls in (RelationalOperator, CompareToConstant, LogicalOperator):
    _cls.coverage_outcomes = _bool_outcomes  # type: ignore[method-assign]
    _cls.coverage_hits = _bool_hits  # type: ignore[method-assign]
