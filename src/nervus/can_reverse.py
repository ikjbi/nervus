"""Reverse engineering a CAN bus without a DBC file: which bits change, which follow an action, which follow a value.

A car's own CAN messages are rarely documented. These tools find them from a capture (frames with their times):

* :func:`bit_activity`: how often each bit of each identifier changed (constant bits, counters and signals look
  different);
* :func:`find_action`: the bits that did not change while nothing happened (*quiet*) but did while you did
  something (*action*: press the brake, turn the wheel, switch the lights on);
* :func:`fit_signal`: every 8- and 16-bit field of an identifier (both byte orders, signed or not) against a
  reference that is known (engine speed from OBD-II, say): the field that follows it best, with its scale and
  offset;
* :func:`write_dbc`: the signals found, as a DBC file, so the CAN Monitor and the Data Inspector decode them.

::

    frames = capture                       # [(t, can_id, extended, data), ...], e.g. read_frames("drive.blf")
    find_action(frames, quiet=(0, 5), action=(5, 10))[:3]
    fit_signal(frames, 0x0C9, ref_t, ref_rpm)          # Fit(start=1, length=16, little_endian=False, ...)
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

Frame = tuple[float, int, bool, bytes]


def read_frames(path: str | Path, limit: int | None = None) -> list[Frame]:
    """The frames of a CAN log (BLF, ASC, TRC, candump .log, python-can CSV) as (time, id, extended, data); at
    most *limit* of them, if given."""
    import can

    frames: list[Frame] = []
    t0: float | None = None
    for msg in can.LogReader(str(path)):
        if msg.is_error_frame or msg.is_remote_frame:
            continue
        t0 = float(msg.timestamp) if t0 is None else t0
        frames.append((float(msg.timestamp) - t0, msg.arbitration_id, bool(msg.is_extended_id), bytes(msg.data)))
        if limit is not None and len(frames) >= limit:
            break
    return frames


def obd_references(frames: Sequence[Frame]) -> dict[str, tuple[np.ndarray, np.ndarray, str]]:
    """The OBD-II answers in a capture (a scan tool or Nervus asking the car while the capture ran), as
    references for :func:`fit_signal`: {name: (times, values, unit)}."""
    from nervus.logs import _decode_obd

    try:
        found = _decode_obd(list(frames))
    except Exception:  # no OBD-II answers in the capture
        return {}
    first = min(
        (t for t, cid, _e, data in frames if 0x7E8 <= cid <= 0x7EF and len(data) > 1 and data[1] == 0x41), default=0.0
    )  # the decoder counts from the first answer: back onto the capture's times
    return {name: (np.asarray(t, float) + first, np.asarray(v, float), unit) for name, (t, v, unit) in found.items()}


def _by_id(frames: Iterable[Frame]) -> dict[tuple[int, bool], tuple[np.ndarray, np.ndarray]]:
    """Per identifier: the times and the data as an (n, 8·bytes) bit matrix (bit 0 = the LSB of byte 0)."""
    groups: dict[tuple[int, bool], tuple[list[float], list[bytes]]] = {}
    for t, can_id, ext, data in frames:
        ts, ds = groups.setdefault((can_id, ext), ([], []))
        ts.append(t)
        ds.append(bytes(data))
    out = {}
    for key, (ts, ds) in groups.items():
        n = max(len(d) for d in ds)
        raw = np.zeros((len(ds), n), dtype=np.uint8)
        for k, d in enumerate(ds):
            raw[k, : len(d)] = np.frombuffer(d, dtype=np.uint8)
        bits = np.unpackbits(raw, axis=1, bitorder="little")
        out[key] = (np.asarray(ts, dtype=float), bits)
    return out


def bit_activity(frames: Iterable[Frame]) -> dict[tuple[int, bool], np.ndarray]:
    """For each identifier, how many times each bit changed (bit 8·byte + bit, LSB first)."""
    return {
        key: np.abs(np.diff(bits.astype(np.int8), axis=0)).sum(axis=0) for key, (_t, bits) in _by_id(frames).items()
    }


@dataclass
class Candidate:
    """A bit that changed in the action but not while it was quiet."""

    can_id: int
    extended: bool
    bit: int
    """8·byte + bit within the byte (LSB = 0)."""
    changes: int
    """How often it changed during the action."""
    busy_neighbours: bool = False
    """Bits next to it changed while it was quiet: it is likely part of a number that changes (a speed), not a
    switch."""

    @property
    def label(self) -> str:
        ident = f"{self.can_id:08X}" if self.extended else f"{self.can_id:03X}"
        return f"{ident} byte {self.bit // 8} bit {self.bit % 8}"


def find_action(frames: Sequence[Frame], quiet: tuple[float, float],
                action: tuple[float, float]) -> list[Candidate]:  # fmt: skip
    """The bits that never changed during *quiet* (t0, t1) but changed during *action* (t0, t1). Switch-like
    bits come first: those whose neighbours were quiet too (not part of a changing number), the fewest changes
    first (a lamp switch changes a bit twice)."""
    out = []
    for (can_id, ext), (t, bits) in _by_id(frames).items():
        q = (t >= quiet[0]) & (t < quiet[1]) & ~((t >= action[0]) & (t <= action[1]))  # no frame in both
        a = (t >= action[0]) & (t <= action[1])
        if q.sum() < 2 or a.sum() < 2:
            continue
        quiet_changes = np.abs(np.diff(bits[q].astype(np.int8), axis=0)).sum(axis=0)
        action_changes = np.abs(np.diff(bits[a].astype(np.int8), axis=0)).sum(axis=0)
        # a bit that differs between the quiet and the action (a switch that stays on) counts too
        flipped = (bits[q][-1] != bits[a][-1]).astype(int)
        for bit in np.flatnonzero((quiet_changes == 0) & ((action_changes > 0) | (flipped > 0))):
            byte = int(bit) // 8
            near = quiet_changes[max(0, 8 * (byte - 1)) : 8 * (byte + 2)]
            out.append(Candidate(can_id, ext, int(bit), int(action_changes[bit]) or 1, bool(near.sum() > 0)))
    return sorted(out, key=lambda c: (c.busy_neighbours, c.changes, c.can_id, c.bit))


@dataclass
class Fit:
    """A field of a frame that follows a reference: value = raw · factor + offset."""

    can_id: int
    extended: bool
    start: int
    """The first byte."""
    length: int
    """Bits (8 or 16)."""
    little_endian: bool
    signed: bool
    factor: float
    offset: float
    r2: float
    """How well it follows the reference (1: exactly)."""
    bit: int = 0
    """For a field shorter than a byte (a switch): its lowest bit within the byte."""

    @classmethod
    def switch(cls, c: Candidate) -> Fit:
        """A one-bit signal (0 off, 1 on) from a bit that *find_action* found."""
        return cls(c.can_id, c.extended, c.bit // 8, 1, True, False, 1.0, 0.0, 1.0, c.bit % 8)

    def dbc_start(self) -> int:
        """The start bit as a DBC file writes it (Intel: the LSB; Motorola: the MSB)."""
        if self.length < 8:
            return 8 * self.start + self.bit
        return 8 * self.start if self.little_endian or self.length == 8 else 8 * self.start + 7


def _fields(raw: np.ndarray) -> Iterable[tuple[int, int, bool, bool, np.ndarray]]:
    n = raw.shape[1]
    for start in range(n):
        b = raw[:, start].astype(np.int64)
        yield start, 8, True, False, b
        yield start, 8, True, True, np.where(b >= 128, b - 256, b)
        if start + 1 < n:
            hi, lo = raw[:, start].astype(np.int64), raw[:, start + 1].astype(np.int64)
            for le, v in ((False, hi * 256 + lo), (True, lo * 256 + hi)):
                yield start, 16, le, False, v
                yield start, 16, le, True, np.where(v >= 32768, v - 65536, v)


def fit_signal(frames: Sequence[Frame], can_id: int, ref_t: np.ndarray, ref_v: np.ndarray,
               extended: bool = False, top: int = 5) -> list[Fit]:  # fmt: skip
    """The fields of identifier *can_id* that follow the reference (*ref_t*, *ref_v*) best (a straight-line fit of
    the reference on each field: at the frames' times, or at the reference's own times when it is sparse, as OBD
    answers are), the best first."""
    ts, ds = [], []
    for t, cid, ext, data in frames:
        if cid == can_id and ext == extended:
            ts.append(t)
            ds.append(bytes(data))
    if len(ts) < 5:
        return []
    n = max(len(d) for d in ds)
    raw = np.zeros((len(ds), n), dtype=np.uint8)
    for k, d in enumerate(ds):
        raw[k, : len(d)] = np.frombuffer(d, dtype=np.uint8)
    times = np.asarray(ts, dtype=float)
    rt, rv = np.asarray(ref_t, dtype=float), np.asarray(ref_v, dtype=float)
    ok = np.isfinite(rv)
    if ok.sum() < 2:
        return []
    rt, rv = rt[ok], rv[ok]
    inside = (times >= rt[0]) & (times <= rt[-1])
    if inside.sum() < 5:
        return []
    if len(rt) >= 5 and len(rt) < inside.sum() / 2:
        # a sparse reference (OBD answers once a second): each answer against the frame nearest to it, not a
        # line drawn between answers (which a gear change between two of them would bend)
        after = np.clip(np.searchsorted(times, rt), 1, len(times) - 1)
        nearest = np.where(np.abs(times[after - 1] - rt) <= np.abs(times[after] - rt), after - 1, after)
        rows, y = raw[nearest], rv
    else:
        rows, y = raw[inside], np.interp(times[inside], rt, rv)
    fits = []
    for start, length, le, signed, x in _fields(rows):
        xv = x.astype(float)
        if np.ptp(xv) == 0:
            continue
        a, b = np.polyfit(xv, y, 1)
        resid = y - (a * xv + b)
        r2 = 1 - float(np.sum(resid**2)) / max(float(np.sum((y - y.mean()) ** 2)), 1e-12)
        fits.append(Fit(can_id, extended, start, length, le, signed, float(a), float(b), r2))
    fits.sort(key=lambda f: (-round(f.r2, 6), f.length, f.signed))
    return fits[:top]


@dataclass
class FoundSignal:
    """A signal to write into a DBC file."""

    name: str
    fit: Fit
    unit: str = ""


def write_dbc(
    signals: Sequence[FoundSignal], path: str | Path, lengths: dict[tuple[int, bool], int] | None = None
) -> Path:
    """The found signals as a DBC file: one message per identifier (``MSG_0C9``), its signals with their scale."""
    lengths = lengths or {}
    groups: dict[tuple[int, bool], list[FoundSignal]] = {}
    for s in signals:
        groups.setdefault((s.fit.can_id, s.fit.extended), []).append(s)
    lines = ['VERSION ""', "", "NS_ :", "", "BS_:", "", "BU_: CAR", ""]
    for (can_id, ext), sigs in sorted(groups.items()):
        dbc_id = can_id | 0x80000000 if ext else can_id
        length = lengths.get((can_id, ext), 8)
        lines.append(f"BO_ {dbc_id} MSG_{can_id:X}: {length} CAR")
        for s in sigs:
            f = s.fit
            order = "1" if f.little_endian else "0"
            sign = "-" if f.signed else "+"
            lines.append(f' SG_ {s.name} : {f.dbc_start()}|{f.length}@{order}{sign} ({f.factor:.10g},{f.offset:.10g}) '
                         f'[0|0] "{s.unit}" Vector__XXX')  # fmt: skip
        lines.append("")
    p = Path(path)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def example_capture() -> list[Frame]:
    """A made-up car: 0x0C9 carries engine speed (16 bits Motorola at byte 1, 0.25 rpm), a counter in byte 7;
    0x3E9 has the brake switch (byte 2 bit 4), pressed from 6 to 8 s; and OBD answers of engine speed."""
    frames = []
    for k in range(1000):
        t = k * 0.01
        rpm = 800 + 200 * t
        raw = int(rpm / 0.25)
        frames.append((t, 0x0C9, False, bytes([0, raw >> 8, raw & 0xFF, 0, 0, 0, 0, k & 0xFF])))
        brake = 0x10 if 6.0 <= t <= 8.0 else 0
        if k % 2 == 0:
            frames.append((t + 0.001, 0x3E9, False, bytes([0x12, 0x34, brake, 0, 0, 0, 0, 0])))
        if k % 20 == 0:  # a scan tool asking for engine speed (01 0C)
            pid = int(rpm * 4)
            frames.append((t + 0.002, 0x7E8, False, bytes([4, 0x41, 0x0C, pid >> 8, pid & 0xFF, 0, 0, 0])))
    return frames
