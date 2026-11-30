"""Recording triggers: start and stop a recording when a condition on the measured values holds.

A :class:`Trigger` has a start and a stop condition, written like a computed signal of the Data Inspector
(``rpm > 3000``, ``{speed} > 50 and throttle > 80``), and the seconds to keep from before the start and to go
on recording after the stop. A :class:`TriggerGate` applies it to samples as they arrive::

    gate = TriggerGate(Trigger(start="rpm > 3000", stop="rpm < 1000", before=2.0))
    for t, values in samples:
        for kept_t, kept in gate.feed(t, values, values):
            ...                       # the samples to keep (those from before the start come in a burst)
        if gate.done:
            break
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from nervus.inspector_project import evaluate

WAITING, RECORDING, STOPPING, DONE = "waiting", "recording", "stopping", "done"


@dataclass
class Trigger:
    """When to record. Empty conditions: start at once, stop only with Stop or the duration."""

    start: str = ""
    """Recording starts when this holds (``rpm > 3000``)."""
    stop: str = ""
    """Recording stops when this holds, after it started (``speed < 1``)."""
    before: float = 0.0
    """Seconds kept from before the start condition held (the lead-up)."""
    after: float = 0.0
    """Seconds still recorded after the stop condition held."""

    @property
    def active(self) -> bool:
        return bool(self.start.strip() or self.stop.strip())

    def check(self, names: Iterable[str]) -> None:
        """Raise ``ValueError`` if a condition is not an expression of *names* (the recorded signals)."""
        known = set(names)
        for label, text in (("start", self.start), ("stop", self.stop)):
            if text.strip():
                try:
                    evaluate(text, np.zeros(1), lambda n: np.ones(1) if n in known else None)
                except ValueError as exc:
                    raise ValueError(f"the {label} condition: {exc}") from exc
        if self.before < 0 or self.after < 0:
            raise ValueError("the seconds before and after cannot be negative")

    def describe(self) -> str:
        parts = []
        if self.start.strip():
            parts.append(
                f"starts when {self.start.strip()}" + (f" (with {self.before:g} s before)" if self.before else "")
            )
        if self.stop.strip():
            parts.append(f"stops when {self.stop.strip()}" + (f" (and {self.after:g} s after)" if self.after else ""))
        return ", ".join(parts) or "records at once"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Trigger:
        return cls(str(data.get("start", "")), str(data.get("stop", "")), float(data.get("before", 0.0)),
                   float(data.get("after", 0.0)))  # fmt: skip


def holds(condition: str, t: float, values: Mapping[str, float]) -> bool:
    """Whether *condition* is true (nonzero, not NaN) for one sample. A value not measured yet is NaN, so a
    comparison with it is false (names are checked when the recording starts: :meth:`Trigger.check`)."""
    out = evaluate(condition, np.array([t]), lambda n: np.array([values.get(n, np.nan)], dtype=float))
    v = float(out[0])
    return bool(np.isfinite(v) and v != 0.0)


class TriggerGate:
    """Applies a :class:`Trigger` to samples as they arrive: says which to keep and when the recording is done."""

    def __init__(self, trigger: Trigger | None = None) -> None:
        self.trigger = trigger or Trigger()
        self.state = WAITING if self.trigger.start.strip() else RECORDING
        self.started: float | None = None
        """The time the recording started (the start condition held), or None while waiting."""
        self.stopped: float | None = None
        self._before: deque[tuple[float, Any]] = deque()

    @property
    def done(self) -> bool:
        return self.state == DONE

    @property
    def waiting(self) -> bool:
        return self.state == WAITING

    def finish(self) -> None:
        """Stop now (the Stop button, or the duration is over)."""
        self.state = DONE

    def feed(self, t: float, values: Mapping[str, float], item: Any = None) -> list[tuple[float, Any]]:
        """One sample at time *t*: the samples to keep now, as (time, item) pairs (*item* defaults to *values*)."""
        item = values if item is None else item
        trig = self.trigger
        if self.state == DONE:
            return []
        if self.state == WAITING:
            if not holds(trig.start, t, values):
                self._before.append((t, item))
                while self._before and self._before[0][0] < t - trig.before:
                    self._before.popleft()
                return []
            self.state, self.started = RECORDING, t
            kept = [(at, x) for at, x in self._before if at >= t - trig.before - 1e-9] + [(t, item)]
            self._before.clear()
            return kept
        if self.started is None:
            self.started = t
        if self.state == RECORDING and trig.stop.strip() and holds(trig.stop, t, values):
            self.stopped = t
            self.state = STOPPING
        if self.state == STOPPING and self.stopped is not None and t - self.stopped >= trig.after:
            self.state = DONE  # this sample is the last one kept
        return [(t, item)]
