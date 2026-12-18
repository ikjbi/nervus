"""Where a simulation spends its time: the time in each block and in each subsystem.

>>> result, prof = profile(model)            # simulates the model (normally, not accelerated) and measures
>>> print(prof.table(10))                    # the 10 slowest blocks
>>> prof.subsystems()                        # [(path, seconds), ...], the slowest first

A block's time is what its own code takes (outputs, derivatives, updates, zero crossings) over the whole run. The
rest of the run (the solver, logging, moving signals between blocks) is :attr:`Profile.engine_seconds`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from nervus.blocks.ports import PortProxy

if TYPE_CHECKING:
    from nervus.core.diagram import Diagram
    from nervus.sim import CompiledModel, SimResult

_METHODS = ("outputs", "derivatives", "update", "major_step", "zero_crossings", "compute_mode")
"""The block methods the engine calls during a run (each is timed)."""


@dataclass(frozen=True)
class BlockTime:
    path: str
    label: str
    """The kind of block (``Gain``, ``Transfer Fcn``)."""
    seconds: float
    calls: int

    @property
    def microseconds_per_call(self) -> float:
        return 1e6 * self.seconds / self.calls if self.calls else 0.0


@dataclass
class Profile:
    total_seconds: float
    """The whole run, wall clock."""
    blocks: list[BlockTime] = field(default_factory=list)
    """Every block that ran, the slowest first."""

    @property
    def block_seconds(self) -> float:
        return sum(b.seconds for b in self.blocks)

    @property
    def engine_seconds(self) -> float:
        """The time outside the blocks: the solver, logging, passing signals."""
        return max(0.0, self.total_seconds - self.block_seconds)

    def share(self, seconds: float) -> float:
        """*seconds* as a fraction of the whole run."""
        return seconds / self.total_seconds if self.total_seconds > 0 else 0.0

    def subsystems(self) -> list[tuple[str, float]]:
        """The time of each subsystem (the blocks inside it, at every depth), the slowest first."""
        totals: dict[str, float] = {}
        for b in self.blocks:
            parts = b.path.split("/")
            for k in range(1, len(parts)):
                prefix = "/".join(parts[:k])
                totals[prefix] = totals.get(prefix, 0.0) + b.seconds
        return sorted(totals.items(), key=lambda kv: -kv[1])

    def table(self, rows: int = 20) -> str:
        """The slowest blocks as text."""
        lines = [f"{'block':40} {'type':22} {'ms':>9} {'share':>6} {'calls':>8} {'µs/call':>8}"]
        for b in self.blocks[:rows]:
            lines.append(f"{b.path[:40]:40} {b.label[:22]:22} {1e3 * b.seconds:9.2f} {100 * self.share(b.seconds):5.1f}% "
                         f"{b.calls:8d} {b.microseconds_per_call:8.1f}")  # fmt: skip
        lines.append(f"{'(solver, logging, signals)':63} {1e3 * self.engine_seconds:9.2f} "
                     f"{100 * self.share(self.engine_seconds):5.1f}%")  # fmt: skip
        lines.append(f"{'total':63} {1e3 * self.total_seconds:9.2f}")
        return "\n".join(lines)


class Profiler:
    """Times the blocks of a compiled model while it runs (``with Profiler(model) as p: simulate(model)``)."""

    def __init__(self, model: CompiledModel) -> None:
        self.model = model
        self.seconds = [0.0] * len(model.blocks)
        self.calls = [0] * len(model.blocks)
        self._started = 0.0
        self._wall = 0.0
        self._wrapped: list[tuple[Any, str]] = []

    def __enter__(self) -> Profiler:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def start(self) -> None:
        for i, b in enumerate(self.model.blocks):
            if isinstance(b, PortProxy):
                continue
            for name in _METHODS:
                original = getattr(b, name)
                setattr(b, name, self._timed(i, original, counts=name == "outputs"))
                self._wrapped.append((b, name))
        self._started = time.perf_counter()

    def stop(self) -> None:
        if self._started:
            self._wall = time.perf_counter() - self._started
            self._started = 0.0
        for b, name in self._wrapped:
            b.__dict__.pop(name, None)  # back to the class's method
        self._wrapped.clear()

    def _timed(self, i: int, method: Any, counts: bool) -> Any:
        seconds, calls, clock = self.seconds, self.calls, time.perf_counter

        def timed(*args: Any) -> Any:
            t0 = clock()
            try:
                return method(*args)
            finally:
                seconds[i] += clock() - t0
                if counts:
                    calls[i] += 1

        return timed

    def result(self) -> Profile:
        m = self.model
        rows = [BlockTime(m.names[i], b.label or b.type_id or type(b).__name__, self.seconds[i], self.calls[i])
                for i, b in enumerate(m.blocks) if not isinstance(b, PortProxy) and self.calls[i]]  # fmt: skip
        return Profile(self._wall, sorted(rows, key=lambda r: -r.seconds))


def profile(diagram: Diagram, **simulate_args: Any) -> tuple[SimResult, Profile]:
    """Simulate *diagram* (with :func:`nervus.simulate`'s arguments) and measure where the time goes. The run is a
    normal one: an accelerated run is compiled C, with no blocks to time."""
    from nervus.sim import compile_diagram, simulate

    model = compile_diagram(diagram)
    settings = replace(simulate_args.pop("settings", None) or diagram.settings, mode="normal")
    with Profiler(model) as p:
        result = simulate(model, settings=settings, **simulate_args)
    return result, p.result()
