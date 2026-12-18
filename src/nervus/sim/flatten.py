"""Flatten a hierarchical diagram (with subsystems) into one graph of leaf blocks.

The In and Out blocks inside a subsystem become identity "port proxy" nodes, so the subsystem boundary
disappears but every signal keeps a name (``"controller/In1"``). Top-level In/Out blocks stay as they are:
they are the model's external inputs and outputs. Goto and From blocks become port proxies too, each From's input
the Goto with its tag, as if a line were drawn. A Data Store Memory becomes a store node whose inputs are its
Write blocks (writer nodes), and its Read blocks port proxies of the store's value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from nervus.blocks.actions import Merge, MergeNode
from nervus.blocks.ports import Inport, Outport, PortProxy, Subsystem
from nervus.blocks.routing import (
    DataStoreMemory,
    DataStoreRead,
    DataStoreWrite,
    From,
    Goto,
    StoreNode,
    StoreWriterNode,
)
from nervus.core.block import Block
from nervus.core.diagram import Diagram
from nervus.core.errors import ModelError, ParameterError
from nervus.core.types import as_signal


@dataclass
class FlatGraph:
    blocks: list[Block] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    """Full path name of each node, e.g. ``"controller/pid"``."""
    inputs: list[list[tuple[int, int] | None]] = field(default_factory=list)
    """For each node, for each input port: (source node, output port)."""
    origin: list[Block] = field(default_factory=list)
    """The block each node came from (the In/Out block for port proxies)."""
    enable: list[list[tuple[int, int]]] = field(default_factory=list)
    """For each node, the enable signals (source node, port) of enclosing enabled subsystems (all must be > 0)."""
    reset_on_enable: list[bool] = field(default_factory=list)
    """For each node: reset its discrete state when an enclosing subsystem is enabled again."""
    task_rate: list[Any] = field(default_factory=list)
    """For each node, the sample time of the innermost enclosing subsystem that has one (or None)."""
    trigger: list[list[tuple[int, int, str]]] = field(default_factory=list)
    """For each node, the trigger signals (source node, port, edge) of enclosing triggered subsystems."""
    links: list[tuple[int, str, int, str]] = field(default_factory=list)
    """Physical links between ports of physical blocks: (node, port, node, port)."""
    gotos: list[tuple[str, str, str, int]] = field(default_factory=list)
    """Goto blocks: (the subsystem's prefix, tag, visibility, node)."""
    froms: list[tuple[str, str, int]] = field(default_factory=list)
    """From blocks: (the subsystem's prefix, tag, node)."""
    stores: list[tuple[str, str, int]] = field(default_factory=list)
    """Data Store Memory blocks: (the subsystem's prefix, name, node)."""
    store_users: list[tuple[str, str, int]] = field(default_factory=list)
    """Data Store Read and Write blocks: (the subsystem's prefix, name, node)."""


def flatten(diagram: Diagram) -> FlatGraph:
    g = FlatGraph()
    _add(diagram, "", g, top=True)
    _join_goto_from(g)
    _join_data_stores(g)
    _join_merges(g)
    _physical_networks(g)
    return g


def _join_goto_from(g: FlatGraph) -> None:
    """Give each From the signal of its Goto: a local one in the same subsystem, else a global one."""
    local: dict[tuple[str, str], int] = {}
    shared: dict[str, int] = {}
    for prefix, tag, visibility, i in g.gotos:
        before = local.get((prefix, tag)) if visibility == "local" else shared.get(tag)
        if before is not None:
            raise ModelError(f"two {visibility} Goto blocks have the tag {tag!r}: {g.names[before]} and {g.names[i]}",
                             (g.names[before], g.names[i]))  # fmt: skip
        if visibility == "local":
            local[(prefix, tag)] = i
        else:
            shared[tag] = i
    for prefix, tag, i in g.froms:
        goto = local.get((prefix, tag), shared.get(tag))
        if goto is None:
            near = [t for p, t in local if p == prefix] + list(shared)
            known = f" (the tags here: {', '.join(sorted(set(near)))})" if near else ""
            raise ModelError(f"{g.names[i]}: no Goto with the tag {tag!r} in its subsystem or global{known}",
                             (g.names[i],))  # fmt: skip
        g.inputs[i] = [(goto, 0)]


def _join_data_stores(g: FlatGraph) -> None:
    """Make each Data Store Memory a store node fed by its writers, and give each Read the store's value. A Read or
    Write uses the store of its name in its own subsystem, else in the nearest subsystem around it."""
    stores: dict[tuple[str, str], int] = {}
    for prefix, name, i in g.stores:
        if (prefix, name) in stores:
            other = g.names[stores[(prefix, name)]]
            raise ModelError(f"two Data Store Memory blocks are named {name!r}: {other} and {g.names[i]}",
                             (other, g.names[i]))  # fmt: skip
        stores[(prefix, name)] = i
    writers: dict[int, list[int]] = {i: [] for i in stores.values()}
    readers: list[tuple[int, int]] = []
    for prefix, name, i in g.store_users:
        levels = prefix.split("/")[:-1]  # "a/b/" -> ["a", "b"]: look in a/b/, a/, then the top
        found = next((stores[(p, name)] for p in ["/".join(levels[:k]) + "/" * bool(k) for k in
                                                   range(len(levels), -1, -1)] if (p, name) in stores), None)  # fmt: skip
        if found is None:
            raise ModelError(f"{g.names[i]}: no Data Store Memory named {name!r} in its subsystem or around it",
                             (g.names[i],))  # fmt: skip
        if isinstance(g.blocks[i], StoreWriterNode):
            writers[found].append(i)
        else:
            readers.append((i, found))
    for i, ws in writers.items():
        memory = g.origin[i]
        g.blocks[i] = StoreNode(g.names[i], as_signal(memory.params["initial"]), len(ws), memory.sample_time(),
                                [g.names[w] for w in ws])  # fmt: skip
        g.inputs[i] = [(w, 0) for w in ws]
    for i, store in readers:
        g.inputs[i] = [(store, 0)]


def _join_merges(g: FlatGraph) -> None:
    """Make each Merge a merge node that also reads the enable signals of the subsystem in front of each input,
    to know which one ran."""
    for i, b in enumerate(g.blocks):
        if not isinstance(b, Merge):
            continue
        data = list(g.inputs[i])
        gates: list[list[int]] = []
        extra: list[tuple[int, int] | None] = []
        for k, src in enumerate(data):
            s = src[0] if src is not None else None
            while s is not None and not g.enable[s] and isinstance(g.blocks[s], PortProxy):
                back = g.inputs[s][0]
                s = back[0] if back is not None else None  # back through ports, Goto/From …, to the subsystem
            enable = g.enable[s] if s is not None else []
            if s is not None and not enable:
                raise ModelError(f"{g.names[i]}: input {k + 1} does not come from an action subsystem (or a "
                                 "subsystem with an enable input), so the Merge cannot tell when it ran",
                                 (g.names[i],))  # fmt: skip
            gates.append(list(range(len(data) + len(extra), len(data) + len(extra) + len(enable))))
            extra += enable
        g.blocks[i] = MergeNode(g.names[i], len(data), gates, as_signal(b.params["initial"]), b.sample_time())
        g.inputs[i] = data + extra


def _new_node(g: FlatGraph, block: Block, name: str, inputs: list[tuple[int, int] | None], like: int) -> int:
    g.blocks.append(block)
    g.inputs.append(inputs)
    g.names.append(name)
    g.origin.append(block)
    g.enable.append(list(g.enable[like]))
    g.reset_on_enable.append(g.reset_on_enable[like])
    g.trigger.append(list(g.trigger[like]))
    g.task_rate.append(g.task_rate[like])
    return len(g.blocks) - 1


def _physical_networks(g: FlatGraph) -> None:
    """Replace the physical blocks by one core node (the states) and one algebraic node per network; each
    physical block becomes a tap that passes on its sensor outputs under its own name."""
    from nervus.physical.network import NetworkAlgebraic, NetworkCore, NetworkTap, PhysicalBlock, build_networks

    if not any(isinstance(b, PhysicalBlock) for b in g.blocks):
        return
    for net, members in build_networks(g.blocks, g.names, g.links):
        try:
            net.derivatives(net.x0, np.zeros(net.n_inputs))  # a trial solve: is the network well posed?
            net.classify_outputs()
        except Exception as exc:  # e.g. a singular network
            raise ModelError(str(exc), tuple(g.names[i] for i in members)) from exc
        instant = set(net.instant_outputs)
        state_outputs = [k for k in range(net.n_outputs) if k not in instant]
        sig_inputs: list[tuple[int, int] | None] = [src for i in members for src in g.inputs[i]]
        prefix = g.names[members[0]].rpartition("/")[0]
        base = f"{prefix}/{net.name}" if prefix else net.name
        core = _new_node(g, NetworkCore(net, state_outputs), base, list(sig_inputs), members[0])
        alg = None
        if net.instant_outputs:
            alg = _new_node(g, NetworkAlgebraic(net), base + ":instant", [(core, 0), *sig_inputs], members[0])
        where = {k: (core, 1 + j) for j, k in enumerate(state_outputs)}
        if alg is not None:
            where.update({k: (alg, j) for j, k in enumerate(net.instant_outputs)})
        for m in net.members:
            i = next(i for i in members if g.names[i] == m.path)
            n_out = m.outputs.stop - m.outputs.start
            g.blocks[i] = NetworkTap(m.path, n_out)
            taps: list[tuple[int, int] | None] = [where[k] for k in range(m.outputs.start, m.outputs.stop)]
            g.inputs[i] = taps


def _add(diagram: Diagram, prefix: str, g: FlatGraph, top: bool) -> dict[int, int]:
    """Add the nodes of ``diagram``; returns block id -> node index for this level (subsystems excluded)."""
    node: dict[int, int] = {}
    subs: dict[int, tuple[Subsystem, dict[int, int]]] = {}
    spans: dict[int, range] = {}
    for b in diagram.blocks:
        name = prefix + b.name
        if isinstance(b, Subsystem):
            try:
                b.validate_ports()
            except ParameterError as exc:
                raise ModelError(f"{name}: {exc}", (name,)) from exc
            first = len(g.blocks)
            subs[id(b)] = (b, _add(b.system, name + "/", g, top=False))
            spans[id(b)] = range(first, len(g.blocks))
            rate = b.sample_time()
            if not rate.is_inherited:
                for k in spans[id(b)]:
                    if g.task_rate[k] is None:  # an inner subsystem's own rate wins
                        g.task_rate[k] = rate
            continue
        if isinstance(b, DataStoreWrite):
            g.blocks.append(StoreWriterNode(name, b.sample_time()))
            g.inputs.append([None])
            g.store_users.append((prefix, str(b.params["store"]).strip(), len(g.blocks) - 1))
        elif isinstance(b, DataStoreMemory):
            g.blocks.append(b)  # made a store node when its writers are known
            g.inputs.append([])
            g.stores.append((prefix, str(b.params["store"]).strip(), len(g.blocks) - 1))
        elif (not top and isinstance(b, Inport | Outport)) or isinstance(b, Goto | From | DataStoreRead):
            proxy = PortProxy(name)
            g.blocks.append(proxy)
            g.inputs.append([None])
            if isinstance(b, Goto):
                g.gotos.append((prefix, str(b.params["tag"]).strip(), str(b.params["visibility"]), len(g.blocks) - 1))
            elif isinstance(b, From):
                g.froms.append((prefix, str(b.params["tag"]).strip(), len(g.blocks) - 1))
            elif isinstance(b, DataStoreRead):
                g.store_users.append((prefix, str(b.params["store"]).strip(), len(g.blocks) - 1))
        else:
            g.blocks.append(b)
            g.inputs.append([None] * b.num_inputs())
        g.names.append(name)
        g.origin.append(b)
        g.enable.append([])
        g.reset_on_enable.append(False)
        g.trigger.append([])
        g.task_rate.append(None)
        node[id(b)] = len(g.blocks) - 1

    def source(b: Block, port: int) -> tuple[int, int]:
        if isinstance(b, Subsystem):
            sub, inner = subs[id(b)]
            return inner[id(sub.outports()[port])], 0
        return node[id(b)], port

    def dest(b: Block, port: int) -> tuple[int, int]:
        if isinstance(b, Subsystem):
            sub, inner = subs[id(b)]
            return inner[id(sub.inports()[port])], 0
        return node[id(b)], port

    for c in diagram.connections:
        if isinstance(c.dst, Subsystem) and c.dst_port == c.dst.trigger_index:
            s_node, s_port = source(c.src, c.src_port)  # the trigger input gates every block inside
            for k in spans[id(c.dst)]:
                g.trigger[k].append((s_node, s_port, str(c.dst.params["trigger"])))
            continue
        if isinstance(c.dst, Subsystem) and c.dst_port == c.dst.enable_index:
            src = source(c.src, c.src_port)  # the enable input gates every block inside
            reset = c.dst.params["when_enabled"] == "reset"
            for k in spans[id(c.dst)]:
                g.enable[k].append(src)
                g.reset_on_enable[k] = g.reset_on_enable[k] or reset
            continue
        d_node, d_port = dest(c.dst, c.dst_port)
        g.inputs[d_node][d_port] = source(c.src, c.src_port)

    def end(b: Block, port: str) -> tuple[int, str]:
        if isinstance(b, Subsystem):  # a physical port of a subsystem: its Connection Port block inside
            sub, inner = subs[id(b)]
            cp = next((c for c in sub.connection_ports() if c.name == port), None)
            if cp is None:  # its Connection Port was renamed or deleted after the link was made
                path = prefix + b.name
                raise ModelError(f"{path} has no physical port {port!r}: was its Connection Port renamed or deleted?",
                                 (path,))  # fmt: skip
            return inner[id(cp)], "a"
        return node[id(b)], port

    for link in diagram.links:
        g.links.append((*end(link.a, link.a_port), *end(link.b, link.b_port)))
    return node
