"""The interface of a component: what goes in, what comes out, at which rates, and which parameters it has, so a
work group can agree on it (and review it) before the inside is built.

>>> itf = interface(model.block("controller"))    # a subsystem, a Model Reference, or a whole model
>>> itf.inputs[0].name, itf.inputs[0].width, itf.inputs[0].data_type, itf.inputs[0].rate
>>> print(itf.markdown())                          # tables to paste into a review or a ticket

Widths, data types and rates are those the model resolves (the component is checked on its own, like the
generated code sees it); if it cannot be checked yet, they are shown as unknown and :attr:`Interface.problem`
says why.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from nervus.blocks.ports import Inport, Outport, PortProxy, Subsystem
from nervus.core.block import Block
from nervus.core.diagram import Diagram
from nervus.core.errors import NervusError
from nervus.core.sample_time import SampleTime

UNKNOWN = "?"


@dataclass(frozen=True)
class Port:
    port: int
    name: str
    width: str
    data_type: str
    rate: str
    signal: str = ""
    """The data dictionary signal on the port's line, if it has one."""
    unit: str = ""
    range: str = ""
    description: str = ""


@dataclass(frozen=True)
class Parameter:
    name: str
    value: str
    unit: str
    data_type: str
    calibratable: bool
    description: str


@dataclass
class Interface:
    name: str
    inputs: list[Port] = field(default_factory=list)
    outputs: list[Port] = field(default_factory=list)
    parameters: list[Parameter] = field(default_factory=list)
    rates: list[str] = field(default_factory=list)
    """The rates the component runs at (``10 ms``, ``continuous``)."""
    tasks: list[tuple[str, str]] = field(default_factory=list)
    """(path, rate) of the subsystems inside that have a rate of their own (its tasks)."""
    problem: str = ""
    """Why widths, types and rates are unknown ("" when they are known)."""

    def markdown(self) -> str:
        lines = [f"## Interface of {self.name}", ""]
        if self.problem:
            lines += [f"> Widths, types and rates are not known yet: {self.problem}", ""]
        for title, ports in (("Inputs", self.inputs), ("Outputs", self.outputs)):
            lines += [f"### {title}", ""]
            if not ports:
                lines += ["None.", ""]
                continue
            lines += ["| Port | Name | Width | Type | Rate | Signal | Unit | Range | Description |",
                      "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
            lines += [f"| {p.port} | {p.name} | {p.width} | {p.data_type} | {p.rate} | {p.signal} | {p.unit} | "
                      f"{p.range} | {p.description} |" for p in ports]  # fmt: skip
            lines.append("")
        lines += ["### Parameters", ""]
        if self.parameters:
            lines += ["| Name | Value | Unit | Type | Calibratable | Description |", "|---|---|---|---|---|---|"]
            lines += [f"| {p.name} | {p.value} | {p.unit} | {p.data_type} | {'yes' if p.calibratable else 'no'} | "
                      f"{p.description} |" for p in self.parameters]  # fmt: skip
        else:
            lines.append("None.")
        lines += ["", "### Rates", "", ", ".join(self.rates) or UNKNOWN]
        if self.tasks:
            lines += ["", "Tasks: " + ", ".join(f"{path} ({rate})" for path, rate in self.tasks)]
        return "\n".join(lines) + "\n"


def _rate_text(st: Any) -> str:
    if st is None:
        return UNKNOWN
    if st.is_continuous:
        return "continuous"
    if st.is_constant:
        return "constant"
    if st.is_inherited:
        return "inherited"
    ms = st.period * 1000
    text = f"{ms:g} ms" if ms < 1000 else f"{st.period:g} s"
    return text + (f" (offset {st.offset:g} s)" if st.offset else "")


def _value_text(value: Any) -> str:
    from nervus.core.expressions import format_value

    text = format_value(value)
    return text if len(text) <= 40 else text[:39] + "…"


def interface(target: Diagram | Block) -> Interface:
    """The interface of a model, a subsystem or a Model Reference."""
    system = getattr(target, "system", None)
    diagram = system if isinstance(system, Diagram) else target
    if not isinstance(diagram, Diagram):
        raise TypeError("interface() needs a model, a Subsystem or a Model Reference")
    name = target.name if isinstance(target, Block) else diagram.name
    out = Interface(name or "model")
    model, out.problem = _compiled(target, diagram)
    root = diagram.root
    for kind, ports in ((Inport, out.inputs), (Outport, out.outputs)):
        blocks = sorted((b for b in diagram.blocks if isinstance(b, kind)), key=lambda b: int(b.params["port"]))
        for b in blocks:
            ports.append(_port(b, model, root, kind is Inport))
    out.parameters = _parameters(target, diagram)
    if model is not None:
        rates = [_rate_text(r) for r in model.rates]
        continuous = any(k.name == "CONTINUOUS" and not isinstance(b, Inport | Outport | PortProxy)
                         for k, b in zip(model.kinds, model.blocks, strict=True))  # fmt: skip
        out.rates = rates + (["continuous"] if continuous else [])
    for path, inner in diagram.walk():
        if isinstance(inner, Subsystem) and "sample_time" in inner.params and not inner.sample_time().is_inherited:
            out.tasks.append((path, _rate_text(inner.sample_time())))
    return out


def _compiled(target: Diagram | Block, diagram: Diagram) -> tuple[Any, str]:
    from nervus.sim import compile_diagram

    rate = None
    if isinstance(target, Subsystem):
        st = target.sample_time()
        rate = None if st.is_inherited else st
    try:
        return compile_diagram(diagram, default_rate=rate), ""
    except (NervusError, ValueError) as exc:
        return None, str(exc).splitlines()[0]


def _port(b: Block, model: Any, root: Diagram, is_input: bool) -> Port:
    from nervus.core.dictionary import signal_names

    width = data_type = rate = UNKNOWN
    if model is not None:
        try:
            i = model.index_of(b)
        except (KeyError, ValueError, NervusError):
            i = -1
        if i >= 0:
            if is_input:
                width, dtype = str(model.out_widths[i][0]), model.out_types[i][0]
            else:
                s, p = model.inputs[i][0]
                width, dtype = str(model.out_widths[s][p]), model.out_types[s][p]
            data_type = dtype.name
            rate = _node_rate(model, i)
            if is_input and SampleTime.from_value(b.params["sample_time"]).is_inherited:  # the rate it is read at
                readers = sorted({_node_rate(model, j) for j, ins in enumerate(model.inputs) if (i, 0) in ins})
                rate = ", ".join(readers) or rate
    signal = ""
    if is_input:
        signal = signal_names(b).get(0, "")
    elif b.diagram is not None:
        line = next((c for c in b.diagram.connections if c.dst is b), None)
        signal = signal_names(line.src).get(line.src_port, "") if line is not None else ""
    obj = root.signals.get(signal) if signal else None
    rng = ""
    if obj is not None and (obj.min is not None or obj.max is not None):
        rng = f"{'' if obj.min is None else f'{obj.min:g}'} … {'' if obj.max is None else f'{obj.max:g}'}"
    return Port(int(b.params["port"]), b.name, width, data_type, rate, signal, obj.unit if obj else "", rng,
                obj.description if obj else "")  # fmt: skip


def _node_rate(model: Any, i: int) -> str:
    ri = model.rate_index[i]
    if ri >= 0:
        return _rate_text(model.rates[ri])
    return "constant" if model.kinds[i].name == "CONSTANT" else "continuous"


def _parameters(target: Diagram | Block, diagram: Diagram) -> list[Parameter]:
    if isinstance(target, Diagram):
        variables = list(target.workspace.variables)
    else:
        mask = getattr(target, "mask", None)
        if mask is not None and len(list(mask.variables)):
            variables = list(mask.variables)
        else:  # the model's variables that are used inside
            root = diagram.root
            prefix = diagram.path + "/"
            variables = [v for v in root.workspace.variables
                         if any(p.startswith(prefix) for p, _what in root.usages(v.name))]  # fmt: skip
    return [Parameter(v.name, _value_text(v.value), v.unit, v.data_type, bool(v.calibratable), v.description)
            for v in variables]  # fmt: skip
