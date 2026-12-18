"""Tracing a signal: where the signal on a line comes from and where it goes, through the blocks that only pass it
on (the ports of subsystems, Goto and From, buses and data stores).

>>> t = trace_signal(line)
>>> t.sources, t.destinations          # the blocks that make it and the blocks that use it
>>> t.lines                            # every line it is on, in every subsystem

An element of a bus is followed into the bus and out of the Bus Selectors that take it out; a whole bus is followed
to every element. The model need not be complete: the trace goes as far as the lines go.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from nervus.blocks.ports import Inport, Outport, Subsystem
from nervus.blocks.routing import (
    BusCreator,
    BusSelector,
    DataStoreMemory,
    DataStoreRead,
    DataStoreWrite,
    From,
    Goto,
)
from nervus.core.block import Block
from nervus.core.diagram import Connection, Diagram

Element = tuple[str, ...]
"""Where the traced signal is inside a bus: ``("engine", "rpm")``; empty for the whole signal."""


def block_path(block: Block) -> str:
    """The full path of a block (``"controller/pid"``), as in simulation results."""
    prefix = block.diagram.path if block.diagram is not None else ""
    return f"{prefix}/{block.name}" if prefix else block.name


@dataclass(frozen=True)
class End:
    """An end of the traced signal: a block's output (a source) or input (a destination), 0-based."""

    path: str
    port: int

    def __str__(self) -> str:
        return f"{self.path} (port {self.port + 1})"


@dataclass
class Trace:
    sources: list[End] = field(default_factory=list)
    """The outputs the signal comes from (more than one for a whole bus, or a data store written in places)."""
    destinations: list[End] = field(default_factory=list)
    """The inputs that use it."""
    lines: list[Connection] = field(default_factory=list)
    """Every line the signal is on."""
    through: list[str] = field(default_factory=list)
    """The paths of the blocks it passes through: subsystems, In and Out, Goto and From, bus and data store
    blocks."""

    def has_line(self, line: Connection) -> bool:
        return any(c is line for c in self.lines)

    def blocks(self) -> set[str]:
        """Every block on the way, the ends included."""
        return {*self.through, *(e.path for e in self.sources), *(e.path for e in self.destinations)}

    def summary(self) -> str:
        def names(ends: list[End]) -> str:
            return ", ".join(e.path for e in ends[:4]) + (f" and {len(ends) - 4} more" if len(ends) > 4 else "")

        src = names(self.sources) or "nothing (no line into it)"
        dst = names(self.destinations) or "nothing (not connected)"
        return f"From {src} to {dst}: {len(self.lines)} line{'s' * (len(self.lines) != 1)}"


def trace_signal(line: Connection) -> Trace:
    """Trace the signal on *line* (a line of the model or of a subsystem in it)."""
    return _Tracer(line).run()


class _Tracer:
    def __init__(self, line: Connection) -> None:
        self.start = line
        diagram = line.src.diagram
        assert diagram is not None, "the line is not in a model"
        self.root = diagram.root
        self.out = Trace()
        self._seen: set[tuple[str, int, int, Element]] = set()
        self._blocks = [b for _p, b in self.root.walk()]

    def run(self) -> Trace:
        self._up(self.start.src, self.start.src_port, ())
        for end in list(self.out.sources):  # every line from the sources: the whole signal, the branches too
            block = self._block_at(end)
            for c in _outgoing(block, end.port):
                self._down(c, ())
        if not self.out.sources:  # nothing drives it: where it goes from here
            self._down(self.start, ())
        return self.out

    # ------------------------------------------------------------------ bookkeeping

    def _first(self, kind: str, block: Block, port: int, element: Element) -> bool:
        key = (kind, id(block), port, element)
        if key in self._seen:
            return False
        self._seen.add(key)
        return True

    def _line(self, c: Connection) -> None:
        if not self.out.has_line(c):
            self.out.lines.append(c)

    def _via(self, *blocks: Block) -> None:
        for b in blocks:
            p = block_path(b)
            if p not in self.out.through:
                self.out.through.append(p)

    def _end(self, ends: list[End], block: Block, port: int) -> None:
        e = End(block_path(block), port)
        if e not in ends:
            ends.append(e)

    def _block_at(self, end: End) -> Block:
        return next(b for b in self._blocks if block_path(b) == end.path)

    # ------------------------------------------------------------------ upstream: where it comes from

    def _up(self, block: Block, port: int, element: Element) -> None:
        if not self._first("up", block, port, element):
            return
        if isinstance(block, Subsystem):
            outs = block.outports()
            if port < len(outs):
                self._via(block, outs[port])
                self._up_line(outs[port], 0, element)
                return
        elif isinstance(block, Inport) and _subsystem_of(block) is not None:
            sub = _subsystem_of(block)
            assert sub is not None
            self._via(block)
            if block in sub.inports():
                self._up_line(sub, sub.inports().index(block), element)
            return
        elif isinstance(block, From):
            self._via(block)
            goto = self._goto_of(block)
            if goto is not None:
                self._via(goto)
                self._up_line(goto, 0, element)
            return
        elif isinstance(block, DataStoreRead):
            self._via(block)
            memory = _memory_of(block)
            if memory is not None:
                self._via(memory)
                for w in self._users(memory, DataStoreWrite):
                    self._via(w)
                    self._up_line(w, 0, element)
            return
        elif isinstance(block, BusSelector):
            names = block.element_names()
            self._via(block)
            if port < len(names):
                self._up_line(block, 0, tuple(names[port].split(".")) + element)
            return
        elif isinstance(block, BusCreator):
            names = block.element_names()
            self._via(block)
            if element:
                if element[0] in names:
                    self._up_line(block, names.index(element[0]), element[1:])
            else:
                for k in range(len(names)):
                    self._up_line(block, k, ())
            return
        self._end(self.out.sources, block, port)

    def _up_line(self, block: Block, port: int, element: Element) -> None:
        c = _incoming(block, port)
        if c is not None:
            self._line(c)
            self._up(c.src, c.src_port, element)

    # ------------------------------------------------------------------ downstream: where it goes

    def _down(self, c: Connection, element: Element) -> None:
        if not self._first("down", c.dst, c.dst_port, element):
            return
        self._line(c)
        block, port = c.dst, c.dst_port
        if isinstance(block, Subsystem):
            ins = block.inports()
            if port < len(ins):
                self._via(block, ins[port])
                self._down_from(ins[port], 0, element)
                return
        elif isinstance(block, Outport) and _subsystem_of(block) is not None:
            sub = _subsystem_of(block)
            assert sub is not None
            self._via(block)
            if block in sub.outports():
                self._down_from(sub, sub.outports().index(block), element)
            return
        elif isinstance(block, Goto):
            self._via(block)
            for f in self._froms_of(block):
                self._via(f)
                self._down_from(f, 0, element)
            return
        elif isinstance(block, DataStoreWrite):
            self._via(block)
            memory = _memory_of(block)
            if memory is not None:
                self._via(memory)
                for r in self._users(memory, DataStoreRead):
                    self._via(r)
                    self._down_from(r, 0, element)
            return
        elif isinstance(block, BusCreator):
            names = block.element_names()
            self._via(block)
            if port < len(names):
                self._down_from(block, 0, (names[port], *element))
            return
        elif isinstance(block, BusSelector):
            self._via(block)
            for k, name in enumerate(block.element_names()):
                picked = tuple(name.split("."))
                if element[: len(picked)] == picked:  # it takes out the traced signal, or a bus it is in
                    self._down_from(block, k, element[len(picked) :])
                elif picked[: len(element)] == element:  # it takes out a part of the traced bus
                    self._down_from(block, k, ())
            return
        self._end(self.out.destinations, block, port)

    def _down_from(self, block: Block, port: int, element: Element) -> None:
        for c in _outgoing(block, port):
            self._down(c, element)

    # ------------------------------------------------------------------ Goto/From and data stores

    def _goto_of(self, f: From) -> Goto | None:
        tag = str(f.params["tag"]).strip()
        gotos = [b for b in self._blocks if isinstance(b, Goto) and str(b.params["tag"]).strip() == tag]
        local = [g for g in gotos if g.diagram is f.diagram and g.params["visibility"] == "local"]
        shared = [g for g in gotos if g.params["visibility"] != "local"]
        found = local or shared
        return found[0] if found else None

    def _froms_of(self, goto: Goto) -> list[From]:
        tag = str(goto.params["tag"]).strip()
        froms = [b for b in self._blocks if isinstance(b, From) and str(b.params["tag"]).strip() == tag]
        return [f for f in froms if self._goto_of(f) is goto]

    def _users(self, memory: DataStoreMemory, kind: type[Block]) -> list[Block]:
        return [b for b in self._blocks if isinstance(b, kind) and _memory_of(b) is memory]


def _subsystem_of(block: Block) -> Subsystem | None:
    parent = block.diagram.parent if block.diagram is not None else None
    return parent if isinstance(parent, Subsystem) else None


def _memory_of(user: Block) -> DataStoreMemory | None:
    """The Data Store Memory a Read or Write uses: the nearest one with its name, in its subsystem or around it."""
    name = str(user.params["store"]).strip()
    d: Diagram | None = user.diagram
    while d is not None:
        for b in d.blocks:
            if isinstance(b, DataStoreMemory) and str(b.params["store"]).strip() == name:
                return b
        d = d.parent.diagram if d.parent is not None else None
    return None


def _incoming(block: Block, port: int) -> Connection | None:
    d = block.diagram
    if d is None:
        return None
    return next((c for c in d.connections if c.dst is block and c.dst_port == port), None)


def _outgoing(block: Block, port: int) -> list[Connection]:
    d = block.diagram
    if d is None:
        return []
    return [c for c in d.connections if c.src is block and c.src_port == port]
