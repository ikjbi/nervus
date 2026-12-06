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


@dataclass
class ErrorState:
    """The controller's error state, as error frames report it (SocketCAN, and interfaces that send the same)."""

    state: str = "active"
    """``active``, ``warning`` (a counter past 96), ``passive`` (past 127: it no longer sends error frames) or
    ``bus off`` (past 255: it stopped sending)."""
    tx: int | None = None
    """The transmit error counter, when the frame carries it."""
    rx: int | None = None
    last: str = ""
    """What the last error frame said."""

    def text(self) -> str:
        counters = f" (TX {self.tx}, RX {self.rx})" if self.tx is not None and self.rx is not None else ""
        return f"error {self.state}{counters}" if self.state != "active" or counters else ""


_ERROR_CLASSES = ((0x001, "TX timeout"), (0x002, "lost arbitration"), (0x008, "protocol violation"),
                  (0x010, "transceiver fault"), (0x020, "no acknowledge (no other node?)"), (0x040, "bus off"),
                  (0x080, "bus error"), (0x100, "controller restarted"))  # fmt: skip


def read_error_frame(can_id: int, data: bytes, state: ErrorState | None = None) -> ErrorState:
    """The error state after an error frame: the class bits of its identifier, the controller's state in byte 1
    and the counters in bytes 6 and 7 (the SocketCAN layout)."""
    st = state or ErrorState()
    kinds = [name for bit, name in _ERROR_CLASSES if can_id & bit]
    data = bytes(data).ljust(8, b"\x00")
    if can_id & 0x004:  # controller problems
        ctrl = data[1]
        if ctrl & 0x40:
            st.state = "active"
            kinds.append("back to error active")
        elif ctrl & 0x30:
            st.state = "passive"
            kinds.append("error passive")
        elif ctrl & 0x0C:
            st.state = "warning"
            kinds.append("error warning")
        if ctrl & 0x03:
            kinds.append("buffer overflow")
    if can_id & 0x040:
        st.state = "bus off"
    if can_id & 0x100 and st.state == "bus off":
        st.state = "active"
    if can_id & 0x200:  # the counters are given
        st.tx, st.rx = data[6], data[7]
    st.last = ", ".join(kinds) or "error frame"
    return st


def bus_state(bus: Any) -> str | None:
    """The state the interface reports (``active``, ``passive`` or ``bus off``), or None if it cannot."""
    try:
        state = bus.state
    except (NotImplementedError, AttributeError, OSError):
        return None
    name = getattr(state, "name", str(state)).upper()
    return {"ACTIVE": "active", "PASSIVE": "passive", "ERROR": "bus off"}.get(name)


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
        self.error_state = ErrorState()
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
            self.error_state = ErrorState()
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
                read_error_frame(can_id, data, self.error_state)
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


# ---------------------------------------------------------------------------------------------- protocols

_OBD_IDS = range(0x7DF, 0x7F0)
"""Where diagnostic requests (7DF, 7E0-7E7) and answers (7E8-7EF) go on an 11-bit OBD-II bus."""
SERVICES = {0x01: "OBD live data", 0x02: "OBD freeze frame", 0x03: "OBD stored codes", 0x04: "OBD clear codes",
            0x06: "OBD test results", 0x07: "OBD pending codes", 0x09: "OBD vehicle info", 0x0A: "OBD permanent codes",
            0x10: "session", 0x11: "ECU reset", 0x14: "clear codes", 0x18: "KWP codes", 0x19: "read codes",
            0x1A: "KWP identification", 0x21: "read local id", 0x22: "read data", 0x23: "read memory",
            0x27: "security access", 0x28: "communication control", 0x2E: "write data", 0x2F: "I/O control",
            0x31: "routine", 0x34: "request download", 0x36: "transfer data", 0x37: "transfer exit",
            0x3E: "tester present", 0x85: "DTC setting"}  # fmt: skip
"""Diagnostic services by their identifier (an answer is the identifier + 0x40)."""


def describe_payload(payload: bytes) -> str:
    """A diagnostic message's meaning: ``read data F190 (VIN)``, ``answer: engine speed = 2000 rpm``."""
    from nervus.obd import BY_NUMBER
    from nervus.uds import DIDS, NRC

    if not payload:
        return ""
    sid = payload[0]
    if sid == 0x7F and len(payload) >= 3:
        name = SERVICES.get(payload[1], f"service {payload[1]:02X}")
        return f"refused {name}: {NRC.get(payload[2], f'code {payload[2]:02X}')}"
    answer = 0x40 <= sid < 0x80 or sid in (0xC1, 0xC3, 0xC7)
    base = sid - 0x40 if answer else sid
    name = SERVICES.get(base, f"service {base:02X}")
    detail = ""
    if base == 0x01 and len(payload) >= 2:
        spec = BY_NUMBER.get(payload[1])
        if spec is not None:
            detail = f" {spec.description.lower()}"
            value = spec.value(payload[2:]) if answer else None
            if value is not None:
                detail += f" = {value:g} {spec.unit}"
    elif base in (0x22, 0x2E) and len(payload) >= 3:
        did = int.from_bytes(payload[1:3], "big")
        detail = f" {did:04X}" + (f" ({DIDS[did]})" if did in DIDS else "")
    return ("answer: " if answer else "") + name + detail


class IsoTp:
    """Joins diagnostic messages split over several CAN frames (ISO 15765-2), per identifier."""

    def __init__(self) -> None:
        self._open: dict[int, tuple[int, bytearray]] = {}

    def feed(self, can_id: int, data: bytes) -> tuple[str, bytes | None]:
        """(what the frame is, the whole message when it is complete)."""
        if not data:
            return "", None
        kind = data[0] >> 4
        if kind == 0:  # single frame
            n = data[0] & 0x0F
            return "", bytes(data[1 : 1 + n])
        if kind == 1 and len(data) >= 2:  # first frame
            n = ((data[0] & 0x0F) << 8) | data[1]
            self._open[can_id] = (n, bytearray(data[2:]))
            return f"first frame of {n} bytes", None
        if kind == 2:  # consecutive frame
            if can_id not in self._open:
                return "consecutive frame", None
            n, buf = self._open[can_id]
            buf += data[1:]
            if len(buf) >= n:
                del self._open[can_id]
                return "last frame", bytes(buf[:n])
            return f"consecutive frame {data[0] & 0x0F}", None
        if kind == 3:
            return "flow control", None
        return "", None


def describe_frame(can_id: int, data: bytes, isotp: IsoTp) -> str:
    """The meaning of a diagnostic frame (OBD-II, UDS, KWP2000 on 7DF and 7E0-7EF), or ''."""
    if can_id not in _OBD_IDS:
        return ""
    what, payload = isotp.feed(can_id, bytes(data))
    if payload is None:
        return what
    text = describe_payload(payload)
    return f"{what}: {text}" if what else text
