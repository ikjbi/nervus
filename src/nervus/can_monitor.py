"""A CAN bus monitor: what is on a real bus, frame by frame and per identifier, decoded with a DBC file.

:class:`BusMonitor` keeps, for every identifier, the last data, which bytes changed, how often it came and its
cycle time; a trace of the last frames; the bus load; and the latest value (and a short history) of every DBC
signal. It knows nothing of the hardware: give it frames (``feed``), from python-can or from a log::

    mon = BusMonitor(load_dbc("car.dbc"), bitrate=500_000)
    mon.feed(0.010, 0x100, False, bytes([1, 2, 3]))
    mon.rows()[0].cycle      # the mean time between frames of 0x100, in seconds
    mon.decode(0x100, False, bytes([1, 2, 3]))   # {"EngineSpeed": (812.5, "rpm", ""), ...}

The CAN Monitor window (Tools → CAN Monitor) shows it live, sends frames (once or periodically), replays a log
onto the bus and records the bus to BLF, ASC or MF4 through python-can.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from nervus.can import CanMessage, present, unpack, unpack_raw

TRACE = 5000
"""Frames kept in the trace."""
HISTORY = 20000
"""Samples kept per plotted signal."""


@dataclass
class FrameStats:
    """One identifier on the bus."""

    can_id: int
    extended: bool
    name: str = ""
    count: int = 0
    first: float = 0.0
    last: float = 0.0
    data: bytes = b""
    changed: list[float] = field(default_factory=list)
    """For each data byte: when it last changed (``-inf``: never)."""
    cycle: float | None = None
    """The mean time between its frames, in seconds (an exponential average)."""
    direction: str = "rx"

    @property
    def label(self) -> str:
        return f"{self.can_id:08X}" if self.extended else f"{self.can_id:03X}"


def frame_bits(n_bytes: int, extended: bool) -> int:
    """The bits of a classic CAN frame on the wire without bit stuffing (for the bus load estimate)."""
    return (67 if extended else 47) + 8 * n_bytes


def _matcher(part: str) -> Callable[[int], bool]:
    if "-" in part:
        a, b = (int(x, 16) for x in part.split("-", 1))
        return lambda i: a <= i <= b
    if part.endswith("*"):
        prefix = part[:-1]
        int(prefix, 16)  # hex digits, or ValueError
        return lambda i: f"{i:x}".startswith(prefix) or f"{i:03x}".startswith(prefix)
    v = int(part, 16)
    return lambda i: i == v


def parse_filter(text: str) -> Callable[[int], bool]:
    """A filter of identifiers: ``7E8-7EF, 100, 18DAF1*`` shows those; ``!200`` or ``!300-3FF`` hides those;
    empty shows everything. Hex, as the identifiers are shown."""
    show: list[Callable[[int], bool]] = []
    hide: list[Callable[[int], bool]] = []
    for part in [p.strip() for p in text.replace(";", ",").split(",") if p.strip()]:
        target = hide if part.startswith("!") else show
        part = part.lstrip("!").strip().lower().removeprefix("0x")
        try:
            target.append(_matcher(part))
        except ValueError as exc:
            raise ValueError(f"not an identifier or a range in hex: {part!r}") from exc

    def keep(can_id: int) -> bool:
        if any(h(can_id) for h in hide):
            return False
        return not show or any(s(can_id) for s in show)

    return keep


class BusMonitor:
    """The state of a bus from the frames it carried (thread-safe: a reader thread can feed it)."""

    def __init__(self, dbc: Mapping[str, CanMessage] | None = None, bitrate: int = 500_000,
                 trace_size: int = TRACE) -> None:  # fmt: skip
        self._lock = threading.Lock()
        self.bitrate = bitrate
        self.frames: dict[tuple[int, bool], FrameStats] = {}
        self.trace: deque[tuple[float, int, bool, bytes, str]] = deque(maxlen=trace_size)
        """(time, identifier, extended, data, "rx" or "tx") of the last frames."""
        self.errors = 0
        self.total = 0
        self._recent: deque[tuple[float, int]] = deque()
        self.values: dict[str, tuple[float, float]] = {}
        """The latest value of every decoded signal: name → (time, value)."""
        self.history: dict[str, tuple[deque[float], deque[float]]] = {}
        """Times and values of the signals being plotted (see :meth:`watch`)."""
        self.set_dbc(dbc)

    def set_dbc(self, dbc: Mapping[str, CanMessage] | None) -> None:
        """Decode with these messages (by identifier); signals named ``Message.Signal`` where a name repeats."""
        with self._lock:
            self.messages = {(m.frame_id, m.is_extended): m for m in (dbc or {}).values()}
            count: dict[str, int] = {}
            for m in self.messages.values():
                for s in m.signals:
                    count[s.name] = count.get(s.name, 0) + 1
            self._unique = {s.name for s in (s for m in self.messages.values() for s in m.signals)
                            if count[s.name] == 1}  # fmt: skip
            for st in self.frames.values():
                found = self.messages.get((st.can_id, st.extended))
                st.name = found.name if found is not None else ""

    def signal_name(self, message: CanMessage, signal: str) -> str:
        return signal if signal in self._unique else f"{message.name}.{signal}"

    def signals(self) -> list[tuple[str, str]]:
        """Every DBC signal (name, unit), for choosing what to plot."""
        return sorted((self.signal_name(m, s.name), s.unit) for m in self.messages.values() for s in m.signals)

    def watch(self, names: Iterable[str]) -> None:
        """Keep a history of these signals (for plots); others keep only their latest value."""
        with self._lock:
            keep = set(names)
            self.history = {n: h for n, h in self.history.items() if n in keep}
            for n in keep:
                self.history.setdefault(n, (deque(maxlen=HISTORY), deque(maxlen=HISTORY)))

    def clear(self) -> None:
        with self._lock:
            self.frames.clear()
            self.trace.clear()
            self._recent.clear()
            self.values.clear()
            self.errors = self.total = 0
            for ts, vs in self.history.values():
                ts.clear()
                vs.clear()

    def feed(self, t: float, can_id: int, extended: bool, data: bytes, error: bool = False,
             direction: str = "rx") -> None:  # fmt: skip
        """One frame (or an error frame) seen on the bus at time *t* (seconds)."""
        with self._lock:
            self.total += 1
            if error:
                self.errors += 1
                return
            data = bytes(data)
            self.trace.append((t, can_id, extended, data, direction))
            self._recent.append((t, frame_bits(len(data), extended)))
            while self._recent and self._recent[0][0] < t - 1.0:
                self._recent.popleft()
            key = (can_id, extended)
            st = self.frames.get(key)
            if st is None:
                m = self.messages.get(key)
                st = self.frames[key] = FrameStats(can_id, extended, m.name if m else "", first=t, direction=direction)
            else:
                gap = t - st.last
                if gap > 0:
                    st.cycle = gap if st.cycle is None else 0.8 * st.cycle + 0.2 * gap
            if len(st.changed) < len(data):
                st.changed += [-np.inf] * (len(data) - len(st.changed))
            for k, b in enumerate(data):
                if st.count and (k >= len(st.data) or st.data[k] != b):
                    st.changed[k] = t
            st.count += 1
            st.last = t
            st.data = data
            m = self.messages.get(key)
            if m is not None:
                for name, (value, _unit, _label) in self._decode(m, data).items():
                    self.values[name] = (t, value)
                    h = self.history.get(name)
                    if h is not None:
                        h[0].append(t)
                        h[1].append(value)

    def _decode(self, m: CanMessage, data: bytes) -> dict[str, tuple[float, str, str]]:
        payload = np.frombuffer(data, dtype=np.uint8).astype(float)
        mux = m.multiplexer
        mux_value = unpack_raw(mux, payload) if mux is not None else None
        out = {}
        for s in m.signals:
            if s.length > 8 * len(data) or not present(s, mux_value):
                continue
            value = unpack(s, payload)
            out[self.signal_name(m, s.name)] = (value, s.unit, s.label(unpack_raw(s, payload)))
        return out

    def decode(self, can_id: int, extended: bool, data: bytes) -> dict[str, tuple[float, str, str]]:
        """The DBC signals of a frame: name → (value, unit, value-table text)."""
        m = self.messages.get((can_id, extended))
        return self._decode(m, bytes(data)) if m is not None else {}

    def rows(self, keep: Callable[[int], bool] | None = None) -> list[FrameStats]:
        """The identifiers seen, in order (standard ones first), those *keep* accepts."""
        with self._lock:
            rows = [st for st in self.frames.values() if keep is None or keep(st.can_id)]
        return sorted(rows, key=lambda st: (st.extended, st.can_id))

    def load(self) -> float:
        """The bus load over the last second, 0 … 1 (an estimate: bit stuffing is not counted)."""
        with self._lock:
            bits = sum(b for _t, b in self._recent)
        return bits / self.bitrate if self.bitrate else 0.0

    def rate(self) -> float:
        """Frames per second over the last second."""
        with self._lock:
            if len(self._recent) < 2:
                return float(len(self._recent))
            span = self._recent[-1][0] - self._recent[0][0]
            return len(self._recent) / max(span, 1e-3) if span > 0.5 else float(len(self._recent))


# ---------------------------------------------------------------------------------------------- sending


def parse_data(text: str) -> bytes:
    """Data bytes written as hex: ``01 02 0A``, ``01020A`` or ``01-02-0A`` (at most 64, CAN FD)."""
    compact = re.sub(r"[\s,:\-]", "", text.strip())
    if len(compact) % 2:
        raise ValueError(f"an odd number of hex digits: {text!r}")
    try:
        data = bytes.fromhex(compact)
    except ValueError as exc:
        raise ValueError(f"not hex bytes: {text!r}") from exc
    if len(data) > 64:
        raise ValueError("at most 64 data bytes (CAN FD)")
    return data


@dataclass
class Transmit:
    """A frame to send: once, or every *period* seconds."""

    can_id: int
    data: bytes
    extended: bool = False
    period: float = 0.0
    """Seconds between frames; 0: once."""
    message: str = ""
    """The DBC message it was made from (its signal values are in *values*)."""
    values: dict[str, float] = field(default_factory=dict)

    def frame(self) -> Any:
        import can

        return can.Message(arbitration_id=self.can_id, data=self.data, is_extended_id=self.extended,
                           is_fd=len(self.data) > 8)  # fmt: skip


def replay(bus: Any, path: str | Path, stop: threading.Event, speed: float = 1.0,
           on_frame: Callable[[Any], None] | None = None) -> int:  # fmt: skip
    """Send the frames of a log (BLF, ASC, TRC, candump .log, python-can CSV) onto *bus* with their timing
    (*speed* × real time) until the end or *stop*. Returns the number of frames sent."""
    import can

    sent = 0
    start_wall = time.monotonic()
    start_log: float | None = None
    for msg in can.LogReader(str(path)):
        if stop.is_set():
            break
        if msg.is_error_frame or msg.is_remote_frame:
            continue
        if start_log is None:
            start_log = msg.timestamp
        wait = (msg.timestamp - start_log) / max(speed, 1e-6) - (time.monotonic() - start_wall)
        if wait > 0 and stop.wait(wait):
            break
        out = can.Message(arbitration_id=msg.arbitration_id, data=msg.data, is_extended_id=msg.is_extended_id,
                          is_fd=msg.is_fd)  # fmt: skip
        bus.send(out)
        sent += 1
        if on_frame is not None:
            on_frame(out)
    return sent


RECORD_SUFFIXES = (".blf", ".asc", ".log", ".csv", ".mf4")
"""What python-can's Logger writes (``.mf4`` needs asammdf)."""
