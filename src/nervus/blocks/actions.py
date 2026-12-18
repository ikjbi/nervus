"""If, Switch Case, action subsystems and Merge: one branch of the logic runs, as an ``if``/``else`` or ``switch``
in ECU code.

The If and Switch Case blocks output 1 on the port of the branch that is taken and 0 on the others. An action
subsystem is a subsystem with an enable input (runs only while it is 1); a Merge passes on the output of the one
that ran. When the model is flattened a Merge becomes a :class:`MergeNode` that also reads the enable signals of
the subsystems in front of it.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Sequence
from dataclasses import replace

import numpy as np

from nervus.blocks.ports import CATEGORY, Subsystem
from nervus.blocks.registry import register
from nervus.core.block import Block, Width
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind
from nervus.core.sample_time import SampleTime
from nervus.core.types import Array

# ---------------------------------------------------------------------------- conditions


_FUNCTIONS: dict[str, tuple[Callable[..., float], str]] = {
    "abs": (abs, "fabs"),
    "min": (min, "fmin"),
    "max": (max, "fmax"),
}
_CMP: dict[type, tuple[Callable[[float, float], bool], str]] = {
    ast.Lt: (lambda a, b: a < b, "<"),
    ast.LtE: (lambda a, b: a <= b, "<="),
    ast.Gt: (lambda a, b: a > b, ">"),
    ast.GtE: (lambda a, b: a >= b, ">="),
    ast.Eq: (lambda a, b: a == b, "=="),
    ast.NotEq: (lambda a, b: a != b, "!="),
}
_ARITH: dict[type, tuple[Callable[[float, float], float], str]] = {
    ast.Add: (lambda a, b: a + b, "+"),
    ast.Sub: (lambda a, b: a - b, "-"),
    ast.Mult: (lambda a, b: a * b, "*"),
    ast.Div: (lambda a, b: a / b if b else (np.inf if a > 0 else -np.inf if a < 0 else np.nan), "/"),
}


def _called(n: ast.Call) -> str:
    """The function a checked call calls (a name in _FUNCTIONS)."""
    assert isinstance(n.func, ast.Name)
    return n.func.id


def _python(text: str) -> str:
    """Simulink's spelling (``~=``, ``&&``, ``||``, ``~``, ``!``) as Python's."""
    out = text.replace("~=", "!=").replace("&&", " and ").replace("||", " or ")
    return re.sub(r"[~!](?!=)", " not ", out).strip()


class Condition:
    """A condition on the inputs ``u1``, ``u2`` …: comparisons (``<``, ``<=``, ``==``, ``!=`` …), ``and``/``&&``,
    ``or``/``||``, ``not``/``~``/``!``, ``+ - * /``, numbers and ``abs``, ``min``, ``max``. Evaluated in the
    simulation and written as C, the same."""

    def __init__(self, text: str, n_inputs: int) -> None:
        self.text = text.strip()
        try:
            self.tree = ast.parse(_python(self.text), mode="eval").body
        except SyntaxError as exc:
            raise ParameterError(f"cannot read the condition {self.text!r}") from exc
        self.n_inputs = n_inputs
        self._check(self.tree)

    def _check(self, n: ast.AST) -> None:
        if isinstance(n, ast.BoolOp | ast.Compare):
            if isinstance(n, ast.Compare) and any(type(op) not in _CMP for op in n.ops):
                raise ParameterError(f"{self.text!r}: only < <= > >= == != compare")
            for child in n.values if isinstance(n, ast.BoolOp) else [n.left, *n.comparators]:
                self._check(child)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not | ast.USub | ast.UAdd):
            self._check(n.operand)
        elif isinstance(n, ast.BinOp) and type(n.op) in _ARITH:
            self._check(n.left)
            self._check(n.right)
        elif isinstance(n, ast.Name):
            m = re.fullmatch(r"u(\d+)", n.id)
            if m is None or not 1 <= int(m.group(1)) <= self.n_inputs:
                inputs = ", ".join(f"u{k + 1}" for k in range(self.n_inputs)) or "none"
                raise ParameterError(f"{self.text!r}: {n.id!r} is not an input (the inputs: {inputs})")
        elif isinstance(n, ast.Constant) and isinstance(n.value, int | float):
            pass
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCTIONS and not n.keywords:
            for a in n.args:
                self._check(a)
        else:
            raise ParameterError(f"{self.text!r}: {ast.unparse(n)!r} is not allowed in a condition")

    def __call__(self, u: Sequence[float]) -> bool:
        return bool(self._eval(self.tree, u))

    def _eval(self, n: ast.AST, u: Sequence[float]) -> float:
        if isinstance(n, ast.BoolOp):
            values = (bool(self._eval(v, u)) for v in n.values)
            return float(all(values) if isinstance(n.op, ast.And) else any(values))
        if isinstance(n, ast.Compare):
            left = self._eval(n.left, u)
            for op, right_node in zip(n.ops, n.comparators, strict=True):
                right = self._eval(right_node, u)
                if not _CMP[type(op)][0](left, right):
                    return 0.0
                left = right
            return 1.0
        if isinstance(n, ast.UnaryOp):
            v = self._eval(n.operand, u)
            return float(not v) if isinstance(n.op, ast.Not) else -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            return _ARITH[type(n.op)][0](self._eval(n.left, u), self._eval(n.right, u))
        if isinstance(n, ast.Name):
            return float(u[int(n.id[1:]) - 1])
        if isinstance(n, ast.Call):
            return float(_FUNCTIONS[_called(n)][0](*(self._eval(a, u) for a in n.args)))
        return float(n.value)  # type: ignore[attr-defined]

    def c(self, inputs: Sequence[str]) -> str:
        """The condition as a C expression of the *inputs* (C names of u1, u2 …)."""
        return self._c(self.tree, inputs)

    def _c(self, n: ast.AST, inputs: Sequence[str]) -> str:
        from nervus.codegen.generator import c_float

        if isinstance(n, ast.BoolOp):
            joiner = " && " if isinstance(n.op, ast.And) else " || "
            return "(" + joiner.join(self._truth(v, inputs) for v in n.values) + ")"
        if isinstance(n, ast.Compare):
            parts, left = [], n.left
            for op, right in zip(n.ops, n.comparators, strict=True):
                parts.append(f"({self._c(left, inputs)} {_CMP[type(op)][1]} {self._c(right, inputs)})")
                left = right
            return parts[0] if len(parts) == 1 else "(" + " && ".join(parts) + ")"
        if isinstance(n, ast.UnaryOp):
            if isinstance(n.op, ast.Not):
                return f"(!{self._truth(n.operand, inputs)})"
            return f"(-{self._c(n.operand, inputs)})" if isinstance(n.op, ast.USub) else self._c(n.operand, inputs)
        if isinstance(n, ast.BinOp):
            return f"({self._c(n.left, inputs)} {_ARITH[type(n.op)][1]} {self._c(n.right, inputs)})"
        if isinstance(n, ast.Name):
            return inputs[int(n.id[1:]) - 1]
        if isinstance(n, ast.Call):
            args = ", ".join(self._c(a, inputs) for a in n.args)
            return f"{_FUNCTIONS[_called(n)][1]}({args})"
        return c_float(float(n.value))  # type: ignore[attr-defined]

    def _truth(self, n: ast.AST, inputs: Sequence[str]) -> str:
        """A C truth value: comparisons and logic as they are, numbers compared with 0."""
        if isinstance(n, ast.BoolOp | ast.Compare) or (isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not)):
            return self._c(n, inputs)
        return f"({self._c(n, inputs)} != 0.0)"

    def c_truth(self, inputs: Sequence[str]) -> str:
        return self._truth(self.tree, inputs)


def split_top_level(text: str, separators: str = ",;") -> list[str]:
    """Split at the separators that are not inside brackets: ``u1 > max(u2, 3); u1 < 0`` gives two parts."""
    parts, depth, current = [], 0, ""
    for ch in text:
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch in separators and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return [p.strip() for p in parts if p.strip()]


class _Branches(Block):
    """A block with one output per branch: 1 on the branch taken, 0 on the others."""

    category = CATEGORY
    TYPE_RULE = "boolean"
    SHOWS_PORT_NAMES = True

    def branch(self, u: Sequence[float]) -> int:
        raise NotImplementedError

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        if any(w != 1 for w in in_widths):
            raise ValueError("its inputs must be scalar")

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [1] * self.num_outputs()

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        taken = self.branch([float(x[0]) for x in u])
        return [np.array([1.0 if k == taken else 0.0]) for k in range(self.num_outputs())]


@register
class If(_Branches):
    """Takes one branch of an ``if`` / ``elseif`` / ``else``: outputs 1 on the port of the first condition that is
    true (or on *else*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

    ![If, action subsystems and Merge](figures/if_action.png)

    The conditions use the inputs ``u1``, ``u2`` …: ``u1 > 0``, ``u1 >= 2 && u2 ~= 0``, ``abs(u1) < 0.5``
    (comparisons, ``and``/``&&``, ``or``/``||``, ``not``/``~``, ``+ - * /``, numbers, ``abs``, ``min``, ``max``).
    In the generated C code the block is an ``if``/``else if``/``else`` around the action subsystems.
    """

    type_id = "ports.if"
    label = "If"
    PARAMS = (
        Param("num_inputs", 1, ParamKind.INT, "Number of inputs (u1, u2 …)", min=1),
        Param("if_expression", "u1 > 0", ParamKind.STR, "The condition of the if branch",
              hint="A condition on the inputs u1, u2 …, e.g. u1 > 0, u1 >= 2 && u2 ~= 0, abs(u1) < 0.5. Comparisons, "
              "and/&&, or/||, not/~, + - * /, numbers, abs, min, max."),
        Param("elseif_expressions", "", ParamKind.STR, "The conditions of the elseif branches, separated by ;",
              hint="Empty: no elseif. Else one condition per branch, separated by ;, e.g. u1 > 10; u2 < 0. Each gets "
              "an output, below the if branch's."),
        Param("show_else", True, ParamKind.BOOL, "An else output: 1 when no condition is true"),
    )  # fmt: skip

    def conditions(self) -> list[Condition]:
        n = int(self.params["num_inputs"])
        texts = [str(self.params["if_expression"]), *split_top_level(str(self.params["elseif_expressions"]), ";")]
        return [Condition(text, n) for text in texts]

    def validate_params(self) -> None:
        self.conditions()

    def num_inputs(self) -> int:
        return int(self.params["num_inputs"])

    def input_names(self) -> list[str]:
        return [f"u{k + 1}" for k in range(self.num_inputs())]

    def num_outputs(self) -> int:
        return len(self.conditions()) + bool(self.params["show_else"])

    def output_names(self) -> list[str]:
        names = [f"{'if' if k == 0 else 'elseif'} {c.text}" for k, c in enumerate(self.conditions())]
        return names + ["else"] * bool(self.params["show_else"])

    def branch(self, u: Sequence[float]) -> int:
        conditions = self.conditions()
        return next((k for k, c in enumerate(conditions) if c(u)), len(conditions))


def _case_values(text: str) -> list[list[int]]:
    """Simulink's case conditions, ``{1, [2 3], 4}``: the values of each case."""
    inner = text.strip()
    if inner.startswith("{") and inner.endswith("}"):
        inner = inner[1:-1]
    cases = []
    for part in split_top_level(inner, ",;"):
        values = [float(v) for v in re.split(r"[\s,]+", part.strip("[] ")) if v]
        if not values or any(not v.is_integer() for v in values):
            raise ParameterError(f"case {part!r}: whole numbers, e.g. 1 or [2 3]")
        cases.append([int(v) for v in values])
    if not cases:
        raise ParameterError("at least one case, e.g. {1, [2 3], 4}")
    return cases


@register
class SwitchCase(_Branches):
    """Takes one branch of a ``switch``: outputs 1 on the port of the case that holds the input's value (or on
    *default*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

    ![If, action subsystems and Merge](figures/if_action.png)

    *cases* lists the values of each case: ``{1, [2 3], 4}`` has three cases, the second for 2 and 3. The input is
    cut to a whole number first (2.7 is 2, -2.7 is -2), as C does. In the generated code it is a ``switch``.
    """

    type_id = "ports.switch_case"
    label = "Switch Case"
    PARAMS = (
        Param("cases", "{1, 2}", ParamKind.STR, "The values of each case",
              hint="In braces, one case per value or [list], e.g. {1, [2 3], 4}: three cases, the second for 2 and 3. "
              "Each case gets an output."),
        Param("show_default", True, ParamKind.BOOL, "A default output: 1 when no case holds the value"),
    )  # fmt: skip

    def cases(self) -> list[list[int]]:
        return _case_values(str(self.params["cases"]))

    def validate_params(self) -> None:
        cases = self.cases()
        flat = [v for c in cases for v in c]
        twice = sorted({v for v in flat if flat.count(v) > 1})
        if twice:
            raise ParameterError(f"the value {twice[0]} is in two cases")

    def input_names(self) -> list[str]:
        return ["u1"]

    def num_outputs(self) -> int:
        return len(self.cases()) + bool(self.params["show_default"])

    def output_names(self) -> list[str]:
        names = [f"case {c[0] if len(c) == 1 else c}".replace(",", "") for c in self.cases()]
        return names + ["default"] * bool(self.params["show_default"])

    def branch(self, u: Sequence[float]) -> int:
        value = int(u[0]) if np.isfinite(u[0]) else None  # cut towards zero, as C does
        cases = self.cases()
        return next((k for k, c in enumerate(cases) if value in c), len(cases))


@register
class ActionSubsystem(Subsystem):
    """A subsystem that runs only in the time steps when its **action** input is 1: connect it to an output of an
    If or Switch Case block. Otherwise it is a subsystem with an enable input (see Subsystem): when it does not
    run its outputs and states are held, or its states start again (*when_enabled* = ``reset``). A Merge passes on
    the output of whichever action subsystem ran.

    ![If, action subsystems and Merge](figures/if_action.png)
    """

    type_id = "ports.action_subsystem"
    label = "Action Subsystem"
    ENABLE_LABEL = "▶ action"
    PARAMS = tuple(replace(p, default=True) if p.name == "enable_port" else p for p in Subsystem.PARAMS)  # type: ignore[assignment]


@register
class Merge(Block):
    """Passes on the input from the action subsystem (or enabled subsystem) that ran in this time step; when none
    ran, the output of the one that ran last (before any has run, *initial*).

    ![If, action subsystems and Merge](figures/if_action.png)

    Each input must come from a subsystem with an action or enable input: that is how the Merge knows which one
    ran. When several ran in the same step, the first input wins. In a continuous-time model nothing is held: when
    none ran the output is *initial*, so give the If an else branch there (or the Merge a *sample_time*).
    """

    type_id = "ports.merge"
    label = "Merge"
    category = CATEGORY
    PARAMS = (
        Param("num_inputs", 2, ParamKind.INT, "Number of inputs", min=1),
        Param("initial", 0.0, ParamKind.ARRAY, "The output before any of its subsystems has run"),
        Param("sample_time", -1.0, ParamKind.SAMPLE_TIME, "How often it is computed (-1: the rate of its inputs)", "s"),
    )

    def num_inputs(self) -> int:
        return int(self.params["num_inputs"])

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        raise RuntimeError("a Merge is replaced by a merge node when the model is flattened")


class MergeNode(Block):
    """Internal: a Merge in the flattened model. Its inputs are the data inputs and then the enable signals
    (*gates*) of the subsystem in front of each; its state is the index of the input that was taken last."""

    type_id = "ports.merge_node"
    label = "Merge"
    CAN_BE_CONSTANT = False

    def __init__(self, name: str, n_data: int, gates: list[list[int]], initial: Array, sample_time: SampleTime) -> None:
        super().__init__(name)
        self.n_data = n_data
        self.gates = gates
        """For each data input, the indices (among this node's inputs) of the enable signals it needs > 0."""
        self.initial = initial
        self._sample_time = sample_time

    def num_inputs(self) -> int:
        return self.n_data + sum(len(g) for g in self.gates)

    def sample_time(self) -> SampleTime:
        return self._sample_time

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        known = {w for w in in_widths[: self.n_data] if w is not None}
        if len(known) > 1:
            raise ValueError(f"its inputs must have one width, not {sorted(known)}")
        return [known.pop() if known else None]

    def initial_discrete_state(self) -> Array:
        rate = self.resolved_sample_time
        if rate is not None and not rate.is_discrete:
            return np.zeros(0)  # continuous: nothing is held (with an else branch one subsystem always runs)
        return np.array([-1.0])

    def taken(self, u: Sequence[Array]) -> int | None:
        """The data input whose subsystem ran in this step (the first), or ``None``."""
        return next((k for k, g in enumerate(self.gates) if all(u[j][0] > 0 for j in g)), None)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        k = self.taken(u)
        if k is None:
            k = int(xd[0]) if xd.size else -1
        if k < 0:
            return [np.broadcast_to(self.initial, (self.out_widths[0],)).copy() if self.out_widths else self.initial]
        return [u[k].copy()]

    def update(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array:
        k = self.taken(u)
        return xd.copy() if k is None else np.array([float(k)])
