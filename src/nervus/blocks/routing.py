"""Signal routing blocks."""

from __future__ import annotations

import contextlib
import re
from collections.abc import Sequence
from typing import Any

import numpy as np

from nervus.blocks.registry import register
from nervus.core.block import Block, BusLayout, Width, broadcast_widths
from nervus.core.errors import ParameterError
from nervus.core.params import Param, ParamKind, output_type_param
from nervus.core.types import Array

CATEGORY = "Signal Routing"


class _Routing(Block):
    category = CATEGORY


@register
class Mux(_Routing):
    """Combines its inputs into one vector signal, in port order.

    ![Mux and Demux](figures/mux_demux.png)
    """

    type_id = "routing.mux"
    label = "Mux"
    PARAMS = (Param("num_inputs", 2, ParamKind.INT, "Number of inputs", min=1),)

    def num_inputs(self) -> int:
        return int(self.params["num_inputs"])

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        if any(w is None for w in in_widths):
            return [None]
        return [sum(w for w in in_widths if w is not None)]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [np.concatenate(u)]


@register
class Demux(_Routing):
    """Splits a vector signal into *num_outputs* equally sized parts.

    ![Mux and Demux](figures/mux_demux.png)
    """

    type_id = "routing.demux"
    label = "Demux"
    PARAMS = (Param("num_outputs", 2, ParamKind.INT, "Number of outputs", min=1),)

    def num_outputs(self) -> int:
        return int(self.params["num_outputs"])

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        w, n = in_widths[0], self.num_outputs()
        if w is None:
            return [None] * n
        if w % n:
            raise ValueError(f"input width {w} cannot be split into {n} equal parts")
        return [w // n] * n

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [part.copy() for part in np.split(u[0], self.num_outputs())]


@register
class Switch(_Routing):
    """Passes input 0 when the control input (input 1) satisfies *criterion*, otherwise input 2:

    $$ y = \\begin{cases} u_0 & \\text{if } u_1 \\geq \\mathrm{threshold} \\\\ u_2 & \\text{otherwise} \\end{cases} $$

    ![Switch ports](figures/switch.png)

    Criteria: ``u1 >= threshold``, ``u1 > threshold`` or ``u1 != 0``. The control input must be scalar.
    """

    type_id = "routing.switch"
    BUS_THROUGH = (0, 2)
    label = "Switch"
    NUM_INPUTS = 3
    TYPE_INPUTS = (0, 2)  # the control input does not determine the output type
    PARAMS = (
        Param(
            "criterion",
            "u1 >= threshold",
            ParamKind.CHOICE,
            "Condition on the control input",
            choices=("u1 >= threshold", "u1 > threshold", "u1 != 0"),
        ),
        Param("threshold", 0.0, ParamKind.FLOAT, "Threshold"),
    )

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [broadcast_widths([in_widths[0], in_widths[2]])]

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        if in_widths[1] != 1:
            raise ValueError("the control input (input 1) must be scalar")

    def _passed(self, u: Sequence[Array]) -> bool:
        c, thr = float(u[1][0]), self.params["threshold"]
        crit = self.params["criterion"]
        return bool(c >= thr if crit == "u1 >= threshold" else c > thr if crit == "u1 > threshold" else c != 0)

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        passed = bool(self.mode[0] > 0.5) if self.mode is not None else self._passed(u)
        chosen = u[0] if passed else u[2]
        return [np.broadcast_to(chosen, (self.out_widths[0],)).copy()]

    def zero_crossings(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        if self.params["criterion"] == "u1 != 0":
            return u[1]
        return u[1] - self.params["threshold"]

    def compute_mode(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> Array | None:
        return np.array([1.0 if self._passed(u) else 0.0])

    def coverage_outcomes(self) -> list[str]:
        return ["input 0 passed", "input 2 passed"]

    def coverage_hits(self, t: float, u: Sequence[Array], y: Sequence[Array], xd: Array) -> list[str]:
        return ["input 0 passed" if self._passed(u) else "input 2 passed"]


@register
class DataTypeConversion(_Routing):
    """Converts the input to another data type, e.g. a sensor value to ``int16`` or a controller output to
    fixed point.

    ![Converting a signal to int8 and to fixed point](figures/datatype_conversion.png)

    The real-world value is kept as well as the type allows:

    $$ Q = \\mathrm{round}\\left(\\frac{u - \\mathrm{bias}}{\\mathrm{slope}}\\right), \\qquad y = \\mathrm{slope} \\cdot Q + \\mathrm{bias} $$

    *rounding*: ``nearest`` (half away from zero), ``floor``, ``ceil`` or ``zero`` (truncate). *overflow*:
    ``saturate`` limits to the type's range; ``wrap`` wraps around like C integer arithmetic. For example
    ``int8`` turns 3.6 into 4, and 200 into 127 (saturate) or -56 (wrap).
    """

    type_id = "routing.datatype_conversion"
    label = "Data Type Conversion"
    category = "Signal Attributes"
    PARAMS = (
        output_type_param("int16"),
        Param("rounding", "nearest", ParamKind.CHOICE, "Rounding", choices=("nearest", "floor", "ceil", "zero")),
        Param("overflow", "saturate", ParamKind.CHOICE, "Out-of-range values", choices=("saturate", "wrap")),
    )

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [u[0].copy()]  # the conversion itself is applied by the simulator from output_type


@register
class InitialCondition(_Routing):
    """Outputs *value* at the start of the simulation, then passes its input through:

    $$ y(t_0) = \\mathrm{value}, \\qquad y(t) = u(t) \\quad \\mathrm{for}\\ t > t_0 $$

    Use it to give a signal a defined value in the first step, for example a feedback signal that would
    otherwise start at the wrong value, or a sensor value before the first measurement. In generated C the
    block keeps a flag that is cleared after the first step.
    """

    type_id = "routing.initial_condition"
    BUS_THROUGH = (0,)
    label = "Initial Condition"
    category = "Signal Attributes"
    CAN_BE_CONSTANT = False
    PARAMS = (Param("value", 0.0, ParamKind.ARRAY, "Output at the start time"),)

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        n = np.asarray(self.params["value"]).size
        return [n if n > 1 else in_widths[0]]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        w = self.out_widths[0]
        if t <= self.t_start + 1e-12 * max(1.0, abs(self.t_start)):
            return [np.broadcast_to(np.asarray(self.params["value"], dtype=float).ravel(), (w,)).copy()]
        return [np.broadcast_to(u[0], (w,)).copy()]


GOTO_VISIBILITY = ("local", "global")


@register
class Goto(_Routing):
    """Sends its input to the From blocks with the same *tag*, without a line.

    ![Goto and From](figures/goto_from.png)

    A *local* Goto is seen by the From blocks in the same subsystem; a *global* one by the From blocks anywhere in
    the model. A From looks for a local Goto first. A tag can have one Goto (per subsystem for local ones, in the
    whole model for global ones) and any number of From blocks. When the model runs, the Goto and its From blocks
    become one signal, as if a line were drawn, in the simulation and in the generated C code.
    """

    type_id = "routing.goto"
    label = "Goto"
    NUM_OUTPUTS = 0
    PARAMS = (
        Param("tag", "A", ParamKind.STR, "The name the From blocks use",
              hint="A name such as A, engine_speed or rpm_filt. The From blocks with the same tag get this signal."),
        Param("visibility", "local", ParamKind.CHOICE, "Where the From blocks can be", choices=GOTO_VISIBILITY,
              hint="local: the From blocks in this subsystem; global: the From blocks anywhere in the model."),
    )  # fmt: skip

    def validate_params(self) -> None:
        if not str(self.params["tag"]).strip():
            raise ParameterError("tag must not be empty")

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return []

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return []  # joined to its From blocks when the model is flattened


@register
class From(_Routing):
    """Outputs the signal of the Goto block with the same *tag*.

    ![Goto and From](figures/goto_from.png)

    It looks for a local Goto in the same subsystem first, else a global one anywhere in the model.
    """

    type_id = "routing.from"
    label = "From"
    NUM_INPUTS = 0
    PARAMS = (
        Param("tag", "A", ParamKind.STR, "The tag of the Goto block to read",
              hint="The tag of a Goto in this subsystem, or of a global Goto anywhere in the model. The list shows "
              "the tags there are."),
    )  # fmt: skip

    def validate_params(self) -> None:
        if not str(self.params["tag"]).strip():
            raise ParameterError("tag must not be empty")

    def suggestions(self, param: str) -> list[str]:
        if param != "tag" or self.diagram is None:
            return []
        local = [b.params["tag"] for b in self.diagram.blocks if isinstance(b, Goto)]
        found = [b.params["tag"] for _p, b in self.diagram.root.walk()
                 if isinstance(b, Goto) and b.params["visibility"] == "global"]  # fmt: skip
        return sorted(set(local) | set(found))

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        raise RuntimeError("a From block is joined to its Goto when the model is flattened")


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _names(text: str) -> list[str]:
    return [n.strip() for n in str(text).split(",") if n.strip()]


@register
class BusCreator(_Routing):
    """Bundles its inputs into a **bus**: one line that carries several named signals.

    ![A bus from a Bus Creator to a Bus Selector](figures/bus.png)

    *elements* names the inputs, one name per input, separated by commas (``rpm, speed, coolant_temp``); the number
    of names is the number of inputs. An input that is a bus itself becomes a bus inside the bus: its elements are
    then named with a dot (``engine.rpm``). Bus Selector blocks take elements out by name, wherever the bus goes:
    into subsystems, through Goto and From, Unit Delay, Rate Transition and Switch blocks. In the simulation and in
    the generated C code a bus is the vector of its elements, one after the other, as with Mux.
    """

    type_id = "routing.bus_creator"
    SHOWS_PORT_NAMES = True  # the editor writes the element names by the ports
    label = "Bus Creator"
    PARAMS = (
        Param("elements", "signal1, signal2", ParamKind.STR, "The names of the inputs, separated by commas",
              hint="One name per input, e.g. rpm, speed, coolant_temp: the number of names is the number of inputs. "
              "Names have letters, digits and _, and start with a letter."),
    )  # fmt: skip

    def element_names(self) -> list[str]:
        return _names(self.params["elements"])

    def validate_params(self) -> None:
        names = self.element_names()
        if not names:
            raise ParameterError("elements must name at least one input")
        bad = [n for n in names if not _NAME.fullmatch(n)]
        if bad:
            raise ParameterError(f"element names have letters, digits and _ and start with a letter: {bad[0]!r}")
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ParameterError(f"element {twice[0]!r} is named twice")

    def num_inputs(self) -> int:
        return len(self.element_names())

    def input_names(self) -> list[str]:
        return self.element_names()

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        if any(w is None for w in in_widths):
            return [None]
        return [sum(w for w in in_widths if w is not None)]

    def output_buses(self, in_buses: list[BusLayout | None], in_widths: list[Width]) -> list[BusLayout | None]:
        if any(w is None for w in in_widths):
            return [None]
        layout: list[tuple[str, int]] = []
        for name, bus, w in zip(self.element_names(), in_buses, in_widths, strict=True):
            if bus is not None:
                layout += [(f"{name}.{inner}", n) for inner, n in bus]
            else:
                layout.append((name, int(w or 0)))
        return [tuple(layout)]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [np.concatenate(u)]


def _pick(bus: BusLayout, name: str) -> tuple[int, int, BusLayout | None]:
    """Where element *name* is in *bus*: (offset, width, its own bus if it is a bus inside the bus)."""
    offset = 0
    start, width, inner = -1, 0, []
    for element, w in bus:
        if element == name:
            return offset, w, None
        if element.startswith(name + "."):
            start = offset if start < 0 else start
            width += w
            inner.append((element[len(name) + 1 :], w))
        offset += w
    if start < 0:
        raise ValueError(f"the bus has no element {name!r}; it has {', '.join(bus_element_names(bus))}")
    return start, width, tuple(inner)


def bus_element_names(bus: BusLayout) -> list[str]:
    """The names a Bus Selector can pick from *bus*: every element, and every bus inside it (``engine``)."""
    out: list[str] = []
    for element, _w in bus:
        parts = element.split(".")
        for k in range(1, len(parts) + 1):
            name = ".".join(parts[:k])
            if name not in out:
                out.append(name)
    return out


@register
class BusSelector(_Routing):
    """Takes signals out of a bus by name: one output per name in *elements*.

    ![A bus from a Bus Creator to a Bus Selector](figures/bus.png)

    An element of a bus inside the bus is named with a dot (``engine.rpm``); naming the inner bus itself
    (``engine``) outputs it as a bus. In the Properties panel, **Choose…** lists the names on the bus.
    """

    type_id = "routing.bus_selector"
    SHOWS_PORT_NAMES = True  # the editor writes the element names by the ports
    label = "Bus Selector"
    PARAMS = (
        Param("elements", "signal1", ParamKind.STR, "The elements to output, separated by commas",
              pick_many=True,
              hint="One output per name, in this order, e.g. rpm, coolant_temp; Choose… lists the names on the bus. "
              "An element of a bus inside the bus is named with a dot (engine.rpm); the name of an inner bus "
              "(engine) outputs it as a bus."),
    )  # fmt: skip

    def __init__(self, name: str = "", **params: Any) -> None:
        super().__init__(name, **params)
        self._picks: list[tuple[int, int, BusLayout | None]] = []

    def element_names(self) -> list[str]:
        return _names(self.params["elements"])

    def validate_params(self) -> None:
        names = self.element_names()
        if not names:
            raise ParameterError("elements must name at least one element of the bus")
        bad = [n for n in names if not all(_NAME.fullmatch(part) for part in n.split("."))]
        if bad:
            raise ParameterError(f"{bad[0]!r} is not an element name (letters, digits, _ and dots)")

    def num_outputs(self) -> int:
        return len(self.element_names())

    def output_names(self) -> list[str]:
        return self.element_names()

    def suggestions(self, param: str) -> list[str]:
        """The names on the bus: the model is checked to find them (as far as it gets, if it has a problem)."""
        if param != "elements":
            return []
        root = self.diagram.root if self.diagram is not None else None
        if root is not None:
            from nervus.sim.compiler import compile_diagram

            with contextlib.suppress(Exception):  # e.g. an element not on the bus yet: the buses are known by then
                compile_diagram(root)
        bus = self.in_buses[0] if self.in_buses else None
        return bus_element_names(bus) if bus else []

    def _found(self) -> list[tuple[int, int, BusLayout | None] | None]:
        bus = self.in_buses[0] if self.in_buses else None
        found: list[tuple[int, int, BusLayout | None] | None] = []
        for name in self.element_names():
            try:
                found.append(_pick(bus, name) if bus is not None else None)
            except ValueError:
                found.append(None)
        return found

    def width_problem(self) -> str | None:
        bus = self.in_buses[0] if self.in_buses else None
        if bus is None:
            return "its input is not a bus: connect it to a Bus Creator, or to a line that carries a bus"
        for name in self.element_names():
            try:
                _pick(bus, name)
            except ValueError as exc:
                return str(exc)
        return None

    def output_widths(self, in_widths: list[Width]) -> list[Width]:
        return [f[1] if f is not None else None for f in self._found()]

    def output_buses(self, in_buses: list[BusLayout | None], in_widths: list[Width]) -> list[BusLayout | None]:
        return [f[2] if f is not None else None for f in self._found()]

    def configure(self, in_widths: list[int], out_widths: list[int]) -> None:
        super().configure(in_widths, out_widths)
        bus = self.in_buses[0] if self.in_buses else None
        self._picks = [_pick(bus, n) for n in self.element_names()] if bus is not None else []

    def slices(self) -> list[tuple[int, int]]:
        """(offset, width) of each output in the bus (valid after the model is compiled)."""
        return [(offset, width) for offset, width, _ in self._picks]

    def outputs(self, t: float, u: Sequence[Array], xc: Array, xd: Array) -> list[Array]:
        return [u[0][offset : offset + width].copy() for offset, width, _ in self._picks]
