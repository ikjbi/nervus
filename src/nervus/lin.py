"""LIN: the slow single-wire bus of a car's body electronics (windows, mirrors, seats, wipers, rain and light
sensors). One master asks, by a schedule, for each frame; the node that publishes the frame answers with its
data. The frames and their signals are described in an **LDF file** (LIN Description File, LIN 2.x), as a DBC
file describes a CAN bus::

    ldf = load_ldf("body.ldf")
    ldf.frames["DoorStatus"].decode(bytes([0x50, 0x01]))      # {'WindowPos': 40.0, 'WindowFault': 0}
    data = ldf.frames["BCM_Command"].encode({"WindowCmd": "up"})
    frames = simulate(ldf, 2.0, values={"WindowPos": lambda t: 20 * t})   # the master's schedule, for 2 s
    channels = decode(ldf, frames)          # name -> (times, values, unit), for the Data Inspector
    check_schedule(ldf)                     # slots too short for their frame

A frame on the wire: the master's header (break, sync 0x55 and the *protected identifier*: the 6-bit
identifier with two parity bits), then the publisher's 1 to 8 data bytes and a checksum: *classic* over the data
(LIN 1.x, and the diagnostic frames 0x3C and 0x3D), *enhanced* over the protected identifier and the data
(LIN 2.x). Signals are packed least significant bit first, from their bit offset in the frame.

Logs of LIN frames are CSV files with the columns ``time``, ``id`` and ``data`` (hex bytes; a ``checksum`` column
is checked when there is one), as logic analyzers and LIN interfaces export them: read them with
``read_log(path, dbc="body.ldf")``, or open them in the Data Inspector. From the command line::

    python -m nervus.lin show body.ldf               # the frames, signals and schedules
    python -m nervus.lin simulate body.ldf --seconds 5 --out frames.csv
"""

from __future__ import annotations

import argparse
import csv
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from nervus.core.errors import NervusError

DIAGNOSTIC_IDS = (0x3C, 0x3D)
"""The master request and slave response frames: always the classic checksum."""


class LinError(NervusError):
    pass


# ---------------------------------------------------------------------- the wire


def protected_id(frame_id: int) -> int:
    """The identifier with its parity bits, as the master sends it: P0 = ID0^ID1^ID2^ID4, P1 = ¬(ID1^ID3^ID4^ID5)."""
    if not 0 <= frame_id <= 0x3F:
        raise LinError(f"a LIN identifier is 0 to 63 (0x3F), not {frame_id}")
    bit = [(frame_id >> k) & 1 for k in range(6)]
    p0 = bit[0] ^ bit[1] ^ bit[2] ^ bit[4]
    p1 = 1 - (bit[1] ^ bit[3] ^ bit[4] ^ bit[5])
    return frame_id | p0 << 6 | p1 << 7


def checksum(frame_id: int, data: bytes, enhanced: bool = True) -> int:
    """The checksum byte: the inverted sum with carry of the data (classic) or of the protected identifier and
    the data (enhanced; never for the diagnostic frames)."""
    total = protected_id(frame_id) if enhanced and frame_id not in DIAGNOSTIC_IDS else 0
    for b in data:
        total += b
        if total > 0xFF:
            total -= 0xFF
    return ~total & 0xFF


def frame_time(n_bytes: int, bitrate: float) -> tuple[float, float]:
    """(nominal, longest allowed) seconds of a frame with *n_bytes* of data: a 34-bit header and 10 bits per data
    and checksum byte; a frame may take 40 % longer than nominal."""
    nominal = (34 + 10 * (n_bytes + 1)) / bitrate
    return nominal, 1.4 * nominal


# ---------------------------------------------------------------------- the description


@dataclass
class Encoding:
    """How raw values read: physical ranges (``raw * scale + offset`` in a unit) and logical values (texts)."""

    name: str
    physical: list[tuple[int, int, float, float, str]] = field(default_factory=list)
    """(min raw, max raw, scale, offset, unit)."""
    logical: dict[int, str] = field(default_factory=dict)

    def value(self, raw: int) -> float:
        for lo, hi, scale, offset, _unit in self.physical:
            if lo <= raw <= hi:
                return raw * scale + offset
        return float(raw)

    def text(self, raw: int) -> str:
        if raw in self.logical:
            return self.logical[raw]
        for lo, hi, _s, _o, unit in self.physical:
            if lo <= raw <= hi:
                return f"{self.value(raw):g} {unit}".strip()
        return str(raw)

    def raw(self, value: float | str) -> int:
        if isinstance(value, str):
            for raw, text in self.logical.items():
                if text == value:
                    return raw
            raise LinError(f"{self.name}: no logical value {value!r} ({', '.join(self.logical.values())})")
        for lo, hi, scale, offset, _unit in self.physical:
            raw = round((value - offset) / scale) if scale else lo
            if lo <= raw <= hi:
                return int(raw)
        return round(value)

    @property
    def unit(self) -> str:
        return self.physical[0][4] if self.physical else ""


@dataclass
class Signal:
    name: str
    size: int
    """Bits (1 to 16 for a scalar, a multiple of 8 up to 64 for a byte array)."""
    init: int
    publisher: str
    subscribers: list[str]
    encoding: Encoding | None = None

    @property
    def unit(self) -> str:
        return self.encoding.unit if self.encoding else ""


@dataclass
class Frame:
    name: str
    frame_id: int
    publisher: str
    length: int
    signals: list[tuple[int, Signal]]
    """(bit offset, signal)."""

    def unpack(self, data: bytes) -> dict[str, int]:
        """The raw value of each signal (least significant bit first)."""
        word = int.from_bytes(bytes(data).ljust(self.length, b"\0")[: self.length], "little")
        return {s.name: (word >> offset) & ((1 << s.size) - 1) for offset, s in self.signals}

    def decode(self, data: bytes) -> dict[str, float]:
        """The physical value of each signal (the raw value where it has no physical encoding)."""
        raw = self.unpack(data)
        return {s.name: s.encoding.value(raw[s.name]) if s.encoding else float(raw[s.name]) for _o, s in self.signals}

    def encode(self, values: Mapping[str, float | str] | None = None) -> bytes:
        """The frame's data: *values* (physical, or a logical value's text) and the other signals' initial values."""
        values = dict(values or {})
        unknown = set(values) - {s.name for _o, s in self.signals}
        if unknown:
            raise LinError(f"{self.name} has no signal {', '.join(sorted(unknown))}")
        word = 0
        for offset, s in self.signals:
            v = values.get(s.name)
            raw = s.init if v is None else (s.encoding.raw(v) if s.encoding else round(float(v)))
            word |= (raw & ((1 << s.size) - 1)) << offset
        return word.to_bytes(self.length, "little")


@dataclass
class Ldf:
    protocol: str = ""
    bitrate: float = 19200.0
    master: str = ""
    time_base: float = 0.005
    slaves: list[str] = field(default_factory=list)
    signals: dict[str, Signal] = field(default_factory=dict)
    frames: dict[str, Frame] = field(default_factory=dict)
    schedules: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    """Schedule table -> (frame, seconds until the next slot)."""
    encodings: dict[str, Encoding] = field(default_factory=dict)

    @property
    def enhanced(self) -> bool:
        """Whether the frames use the enhanced checksum (LIN 2.x)."""
        return not self.protocol.startswith("1.")

    def frame_by_id(self, frame_id: int) -> Frame | None:
        return next((f for f in self.frames.values() if f.frame_id == frame_id), None)


# ---------------------------------------------------------------------- reading an LDF file


@dataclass
class _Block:
    header: str
    items: list[str | _Block] = field(default_factory=list)

    def statements(self) -> list[str]:
        return [i for i in self.items if isinstance(i, str)]

    def blocks(self) -> list[_Block]:
        return [i for i in self.items if isinstance(i, _Block)]


def _blocks(text: str) -> _Block:
    """The LDF's text as nested blocks (``header { ... }``) and statements (``...;``), comments removed."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", " ", text)
    root = _Block("")
    stack = [root]
    buf: list[str] = []
    in_string = False
    for ch in text:
        if ch == '"':
            in_string = not in_string
        if in_string:
            buf.append(ch)
            continue
        if ch == "{":
            block = _Block(" ".join("".join(buf).split()))
            stack[-1].items.append(block)
            stack.append(block)
            buf = []
        elif ch == "}":
            rest = " ".join("".join(buf).split())
            if rest:
                stack[-1].items.append(rest)
            if len(stack) == 1:
                raise LinError("the LDF file has a '}' too many")
            stack.pop()
            buf = []
        elif ch == ";":
            stmt = " ".join("".join(buf).split())
            if stmt:
                stack[-1].items.append(stmt)
            buf = []
        else:
            buf.append(ch)
    if len(stack) != 1:
        raise LinError(f"the LDF file ends inside {stack[-1].header!r}: a '}}' is missing")
    return root


def _int(text: str) -> int:
    text = text.strip()
    return int(text, 16) if text.lower().startswith("0x") else int(float(text))


def _seconds(text: str) -> float:
    """``10 ms`` or ``10``: seconds."""
    number = re.match(r"\s*([\d.]+)", text)
    if number is None:
        raise LinError(f"not a time: {text!r}")
    return float(number.group(1)) / 1000.0


def _parts(text: str) -> list[str]:
    return [p.strip() for p in re.split(r",(?![^{]*\})", text)]


def _encoding(block: _Block) -> Encoding:
    enc = Encoding(block.header.strip())
    for stmt in block.statements():
        parts = _parts(stmt)
        kind = parts[0].lower()
        if kind == "physical_value" and len(parts) >= 5:
            unit = parts[5].strip('"') if len(parts) > 5 else ""
            enc.physical.append((_int(parts[1]), _int(parts[2]), float(parts[3]), float(parts[4]), unit))
        elif kind == "logical_value" and len(parts) >= 2:
            enc.logical[_int(parts[1])] = parts[2].strip('"') if len(parts) > 2 else parts[1]
    return enc


def parse_ldf(text: str) -> Ldf:
    """An LDF file's text (see the module docs). Sporadic and event-triggered frames, node attributes and
    diagnostic addresses are read past."""
    root = _blocks(text)
    ldf = Ldf()
    for stmt in root.statements():
        key, _, value = stmt.partition("=")
        key, value = key.strip(), value.strip().strip('"')
        if key == "LIN_protocol_version":
            ldf.protocol = value
        elif key == "LIN_speed":
            number = re.match(r"([\d.]+)\s*(k?)bps", value.replace(" ", ""), flags=re.IGNORECASE)
            if number is not None:
                ldf.bitrate = float(number.group(1)) * (1000 if number.group(2) else 1)
    sections = {b.header.split(":")[0].strip(): b for b in root.blocks()}
    nodes = sections.get("Nodes")
    if nodes is not None:
        for stmt in nodes.statements():
            key, _, value = stmt.partition(":")
            parts = _parts(value)
            if key.strip() == "Master" and parts:
                ldf.master = parts[0]
                if len(parts) > 1:
                    ldf.time_base = _seconds(parts[1])
            elif key.strip() == "Slaves":
                ldf.slaves = [p for p in parts if p]
    for section in ("Signals", "Diagnostic_signals"):
        for stmt in sections[section].statements() if section in sections else []:
            name, _, value = stmt.partition(":")
            parts = _parts(value)
            if len(parts) < 2:
                continue
            init = parts[1]
            init_value = _int(init.strip("{} ").split(",")[0]) if init.strip() else 0
            ldf.signals[name.strip()] = Signal(name.strip(), _int(parts[0]), init_value,
                                               parts[2] if len(parts) > 2 else "", parts[3:])  # fmt: skip
    for section in ("Signal_encoding_types",):
        for block in sections[section].blocks() if section in sections else []:
            enc = _encoding(block)
            ldf.encodings[enc.name] = enc
    if "Signal_representation" in sections:
        for stmt in sections["Signal_representation"].statements():
            enc_name, _, names = stmt.partition(":")
            for name in _parts(names):
                if name in ldf.signals and enc_name.strip() in ldf.encodings:
                    ldf.signals[name].encoding = ldf.encodings[enc_name.strip()]
    for section in ("Frames", "Diagnostic_frames"):
        for block in sections[section].blocks() if section in sections else []:
            name, _, value = block.header.partition(":")
            parts = _parts(value)
            frame_id = _int(parts[0])
            members: list[tuple[int, Signal]] = []
            for stmt in block.statements():
                sig_name, _, offset = stmt.partition(",")
                sig = ldf.signals.get(sig_name.strip())
                if sig is None:
                    raise LinError(f"frame {name.strip()}: no signal {sig_name.strip()!r} in Signals")
                members.append((_int(offset), sig))
            length = _int(parts[2]) if len(parts) > 2 else (8 if frame_id in DIAGNOSTIC_IDS else
                                                             max(((o + s.size + 7) // 8 for o, s in members), default=1))  # fmt: skip
            publisher = parts[1] if len(parts) > 1 else ldf.master
            ldf.frames[name.strip()] = Frame(name.strip(), frame_id, publisher, length, members)
    if "Schedule_tables" in sections:
        for block in sections["Schedule_tables"].blocks():
            slots = []
            for stmt in block.statements():
                m = re.match(r"(.+?)\s+delay\s+(.+)", stmt)
                if m is not None:
                    slots.append((m.group(1).strip(), _seconds(m.group(2))))
            ldf.schedules[block.header.strip()] = slots
    if not ldf.frames:
        raise LinError("the LDF file describes no frames")
    return ldf


def load_ldf(path: str | Path) -> Ldf:
    """An LDF file (see the module docs)."""
    return parse_ldf(Path(path).read_text(encoding="utf-8", errors="replace"))


# ---------------------------------------------------------------------- schedules and the simulated bus


def check_schedule(ldf: Ldf, table: str | None = None) -> list[str]:
    """What is wrong with a schedule table (the first if *table* is not given): slots shorter than their frame
    may take, slots that are not a multiple of the master's time base, frames the LDF does not have."""
    name = table or next(iter(ldf.schedules), "")
    if name not in ldf.schedules:
        return [f"no schedule table {name!r}" if name else "the LDF file has no schedule table"]
    problems = []
    for frame_name, delay in ldf.schedules[name]:
        frame = ldf.frames.get(frame_name)
        if frame is None:
            problems.append(f"{frame_name}: not a frame of the LDF file")
            continue
        _nominal, longest = frame_time(frame.length, ldf.bitrate)
        if delay < longest:
            problems.append(f"{frame_name}: a {delay * 1000:g} ms slot, but the frame may take {longest * 1000:.1f} ms")
        steps = delay / ldf.time_base
        if ldf.time_base > 0 and abs(steps - round(steps)) > 1e-6:
            problems.append(f"{frame_name}: {delay * 1000:g} ms is not a multiple of the time base "
                            f"({ldf.time_base * 1000:g} ms)")  # fmt: skip
    return problems


@dataclass
class LinFrame:
    t: float
    frame_id: int
    data: bytes
    checksum: int | None = None

    def valid(self, enhanced: bool = True) -> bool:
        return self.checksum is None or self.checksum == checksum(self.frame_id, self.data, enhanced)


def simulate(ldf: Ldf, seconds: float, values: Mapping[str, float | str | Callable[[float], Any]] | None = None,
             table: str | None = None) -> list[LinFrame]:  # fmt: skip
    """The frames on the bus while the master runs a schedule table (the first if *table* is not given) for
    *seconds*: each publisher answers with its signals' *values* (a number, a logical value's text, or a
    function of the time), the initial values for the rest."""
    name = table or next(iter(ldf.schedules), "")
    slots = ldf.schedules.get(name)
    if not slots:
        raise LinError(f"no schedule table {name!r}" if name else "the LDF file has no schedule table")
    values = dict(values or {})
    out: list[LinFrame] = []
    t = 0.0
    while t < seconds:
        for frame_name, delay in slots:
            if t >= seconds:
                break
            frame = ldf.frames.get(frame_name)
            if frame is not None:
                now = {}
                for _o, s in frame.signals:
                    if s.name in values:
                        v = values[s.name]
                        now[s.name] = v(t) if callable(v) else v
                data = frame.encode(now)
                out.append(LinFrame(round(t, 9), frame.frame_id, data, checksum(frame.frame_id, data, ldf.enhanced)))
            t += delay
    return out


# ---------------------------------------------------------------------- decoding and logs


def decode(ldf: Ldf, frames: Sequence[LinFrame]) -> dict[str, tuple[np.ndarray, np.ndarray, str]]:
    """Every signal in *frames*: name -> (times, values, unit). Frames with a wrong checksum, and identifiers the
    LDF file does not have, are left out; ``decode.errors`` counts the checksum errors."""
    samples: dict[str, tuple[list[float], list[float], str]] = {}
    errors = 0
    by_id = {f.frame_id: f for f in ldf.frames.values()}
    for fr in frames:
        frame = by_id.get(fr.frame_id)
        if frame is None:
            continue
        if not fr.valid(ldf.enhanced):
            errors += 1
            continue
        for name, value in frame.decode(fr.data).items():
            sig = ldf.signals[name]
            ts, vs, _u = samples.setdefault(name, ([], [], sig.unit))
            ts.append(fr.t)
            vs.append(value)
    decode.errors = errors  # type: ignore[attr-defined]
    return {n: (np.array(ts), np.array(vs), u) for n, (ts, vs, u) in samples.items()}


def is_frame_log(path: str | Path) -> bool:
    """Whether a CSV file is a log of bus frames (its header has ``id`` and ``data`` columns)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            header = f.readline().lower()
    except OSError:
        return False
    names = [c.strip().strip('"') for c in re.split(r"[,;\t]", header)]
    return "id" in names and "data" in names


def read_frames(path: str | Path) -> list[LinFrame]:
    """The frames of a CSV log with the columns ``time``, ``id`` and ``data`` (and perhaps ``checksum``)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t") if text.strip() else csv.excel
    rows = list(csv.reader(text.splitlines(), dialect))
    if not rows:
        raise LinError(f"{p.name} is empty")
    header = [c.strip().lower() for c in rows[0]]
    try:
        col_t, col_id, col_data = header.index("time"), header.index("id"), header.index("data")
    except ValueError as exc:
        raise LinError(f"{p.name}: a LIN log needs the columns time, id and data") from exc
    col_cs = header.index("checksum") if "checksum" in header else None
    out = []
    for k, row in enumerate(rows[1:], start=2):
        if len(row) <= max(col_t, col_id, col_data) or not row[col_id].strip():
            continue
        try:
            data = bytes(int(b, 16) for b in row[col_data].split())
            cs = (
                _int("0x" + row[col_cs].strip().removeprefix("0x"))
                if col_cs is not None and row[col_cs].strip()
                else None
            )
            out.append(LinFrame(float(row[col_t]), _int(row[col_id]) & 0x3F, data, cs))
        except ValueError as exc:
            raise LinError(f"{p.name}, line {k}: {exc}") from exc
    return out


def write_frames(frames: Sequence[LinFrame], path: str | Path) -> Path:
    """Frames as a CSV log that :func:`read_frames` reads."""
    p = Path(path)
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time", "id", "data", "checksum"])
        for fr in frames:
            w.writerow([f"{fr.t:.6f}", f"0x{fr.frame_id:02X}", " ".join(f"{b:02X}" for b in fr.data),
                        "" if fr.checksum is None else f"{fr.checksum:02X}"])  # fmt: skip
    return p


def read_lin_log(path: str | Path, ldf: str | Path | Ldf) -> dict[str, tuple[np.ndarray, np.ndarray, str]]:
    """The signals of a CSV log of LIN frames, decoded with an LDF file (see :func:`decode`)."""
    description = ldf if isinstance(ldf, Ldf) else load_ldf(ldf)
    channels = decode(description, read_frames(path))
    if not channels:
        raise LinError(f"no frame in {Path(path).name} matches a frame of the LDF file (or every checksum is wrong)")
    return channels


# ---------------------------------------------------------------------- the command line


def _show(ldf: Ldf) -> str:
    lines = [f"LIN {ldf.protocol or '?'} at {ldf.bitrate:g} bit/s; master {ldf.master or '?'} "
             f"(time base {ldf.time_base * 1000:g} ms), slaves {', '.join(ldf.slaves) or '-'}"]  # fmt: skip
    for f in ldf.frames.values():
        nominal, _longest = frame_time(f.length, ldf.bitrate)
        lines.append(f"  0x{f.frame_id:02X} (protected 0x{protected_id(f.frame_id):02X}) {f.name}: {f.length} bytes "
                     f"from {f.publisher}, {nominal * 1000:.1f} ms")  # fmt: skip
        for offset, s in f.signals:
            enc = (
                f" [{', '.join(f'{k}={v}' for k, v in s.encoding.logical.items())}]"
                if s.encoding and s.encoding.logical
                else ""
            )
            lines.append(
                f"      bit {offset:2}: {s.name} ({s.size} bit{'s' if s.size > 1 else ''}{', ' + s.unit if s.unit else ''}){enc}"
            )
    for name, slots in ldf.schedules.items():
        total = sum(d for _f, d in slots)
        lines.append(f"  schedule {name}: {', '.join(f for f, _d in slots)} ({total * 1000:g} ms a round)")
        lines += [f"    ! {p}" for p in check_schedule(ldf, name)]
    return "\n".join(lines)


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.lin", description="LIN description files and frame logs")
    sub = ap.add_subparsers(dest="command", required=True)
    show = sub.add_parser("show", help="the frames, signals and schedule tables of an LDF file")
    show.add_argument("ldf")
    sim = sub.add_parser("simulate", help="the frames of a schedule table, as a CSV log")
    sim.add_argument("ldf")
    sim.add_argument("--seconds", type=float, default=1.0)
    sim.add_argument("--table", help="the schedule table (default: the first)")
    sim.add_argument("--set", action="append", default=[], metavar="SIGNAL=VALUE", help="a signal's value")
    sim.add_argument("--out", default="lin_frames.csv")
    args = ap.parse_args(argv)
    try:
        ldf = load_ldf(args.ldf)
        if args.command == "show":
            print(_show(ldf))
            return 0
        values: dict[str, float | str] = {}
        for item in args.set:
            name, _, value = item.partition("=")
            try:
                values[name] = float(value)
            except ValueError:
                values[name] = value
        frames = simulate(ldf, args.seconds, values, args.table)
        print(f"Wrote {len(frames)} frames to {write_frames(frames, args.out)}")
    except (LinError, OSError) as exc:
        print(f"error: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
