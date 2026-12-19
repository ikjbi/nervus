"""Finding a car's manufacturer PIDs: which identifiers its ECUs answer, and what their bytes mean.

The car maker's own values (the gear, oil temperature, DPF soot …) are read with *read data by identifier*
(service ``22``, two-byte identifiers, most cars since about 2008) or *read data by local identifier* (``21``,
one byte, older Hyundai/Kia and others). Which identifiers an ECU has, and how to turn the answer into a value,
is not published. This module finds out, with only an OBD adapter, in three steps:

1. :func:`scan` asks one ECU (``7E0`` the engine, ``7E1`` the gearbox …) for every identifier in some ranges and
   keeps those that answer. It sends only these two read services, nothing that changes the car.
2. :func:`record_drive` reads them again and again during a drive, together with the standard OBD-II values the
   car reports (engine speed, coolant temperature, boost …).
3. :func:`match` fits every byte and pair of bytes of each answer to every standard value (the CAN Monitor's
   Reverse tab does the same with CAN messages): an answer whose bytes follow coolant temperature exactly is a
   coolant temperature, with the factor and offset of the fit. :func:`changes` finds the bytes that change when
   you do something (shift gear, switch the A/C on) and nothing else.

What is found becomes manufacturer PIDs (:class:`nervus.obd_custom.CustomPid`) and goes into a car profile
(:mod:`nervus.car_file`). Check each against what the car shows before trusting it.
"""

from __future__ import annotations

import gzip
import json
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from nervus.can_reverse import Candidate, Fit, find_action, fit_signal
from nervus.obd_custom import CustomPid, byte_name

SERVICES = {
    0x22: "read data by identifier (UDS, two-byte identifiers: most cars since about 2008)",
    0x21: "read data by local identifier (KWP2000, one-byte identifiers: older Hyundai, Kia and others)",
}
RANGES: dict[str, list[tuple[int, int]]] = {
    "common": [(0x0100, 0x01FF), (0x1000, 0x13FF), (0x2000, 0x20FF), (0xF400, 0xF4FF)],
    "wide": [(0x0000, 0x2FFF), (0xD000, 0xD0FF), (0xE000, 0xE0FF), (0xF100, 0xF1FF), (0xF400, 0xF4FF)],
    "local": [(0x00, 0xFF)],
}
"""Ranges to scan: *common* (about 1600 identifiers, a few minutes with a Bluetooth adapter), *wide* (about
13 600, half an hour or more), *local* (the 256 local identifiers of service 21)."""
ECUS = {"7E0": "engine", "7E1": "gearbox", "7E2": "hybrid / other", "7E3": "other", "7E4": "battery / body",
        "7E5": "other", "7E6": "other", "7E7": "other"}  # fmt: skip
MIN_R2 = 0.98
"""How closely an answer's field must follow a standard value to be suggested (1: exactly)."""
SETTLE = 5
"""Sweeps of a drive after which an answer that never changed is read less often."""
SLOW_EVERY = 10
"""How often (every so many sweeps) an answer that never changed is read."""
STEADY = 0.03
"""A standard value is *steady* at a reading when it changed by less than this share of its whole range since the
reading before and until the one after (:func:`match` compares fast values only at such moments)."""
MIN_STEADY = 30
"""Answers at steady moments needed to compare a fast value at all."""
STEADY_SPREAD = 0.15
"""The share of a fast value's whole range its steady moments must span (a value steady only at idle proves
nothing)."""


@dataclass(frozen=True)
class Found:
    """An identifier an ECU answered, with the data bytes of its first answer."""

    service: int
    identifier: int
    header: str
    data: bytes

    @property
    def key(self) -> int:
        """One number for the identifier, the service and the ECU (to sort answers by, as CAN identifiers are)."""
        return (int(self.header or "7DF", 16) << 24) | (self.service << 16) | self.identifier

    @property
    def request(self) -> str:
        return f"{self.service:02X} {self.identifier:0{4 if self.service == 0x22 else 2}X}"

    @property
    def label(self) -> str:
        return f"{self.request} @{self.header}"


@dataclass
class Drive:
    """Answers recorded over time (as frames: time, key, False, data) with the standard values beside them."""

    frames: list[tuple[float, int, bool, bytes]] = field(default_factory=list)
    references: dict[str, tuple[np.ndarray, np.ndarray, str]] = field(default_factory=dict)
    found: dict[int, Found] = field(default_factory=dict)


DRIVE_SUFFIX = ".nervdrive"
DRIVE_FORMAT = "nervus-discovery-drive"


def save_drive(drive: Drive, path: str | Path, marks: dict[str, tuple[float, float]] | None = None) -> Path:
    """Keep a discovery drive (the answers, the standard values beside them, the identifiers and the quiet and
    action marks) to match again later: gzip-compressed JSON, nothing in it is ever run. It holds the raw answers,
    which can include the car's VIN: keep it to yourself (the car profile is the file to share)."""
    p = Path(path)
    if not p.suffix:
        p = p.with_suffix(DRIVE_SUFFIX)
    doc = {
        "format": DRIVE_FORMAT,
        "schema_version": 1,
        "found": [
            {"service": f.service, "identifier": f.identifier, "header": f.header, "data": f.data.hex()}
            for f in drive.found.values()
        ],
        "frames": [[round(t, 4), key, data.hex()] for t, key, _ext, data in drive.frames],
        "references": {
            name: {"t": np.round(t, 4).tolist(), "v": np.asarray(v, dtype=float).tolist(), "unit": unit}
            for name, (t, v, unit) in drive.references.items()
        },
        "marks": {k: list(v) for k, v in (marks or {}).items()},
    }
    tmp = p.with_name(p.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    tmp.replace(p)
    return p


def load_drive(path: str | Path) -> tuple[Drive, dict[str, tuple[float, float]]]:
    """A drive kept with :func:`save_drive`, and its marks. Raises ValueError for anything else."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, EOFError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"{Path(path).name} is not a discovery drive: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("format") != DRIVE_FORMAT:
        raise ValueError(f"{Path(path).name} is not a discovery drive")
    try:
        found = [Found(int(f["service"]), int(f["identifier"]), str(f["header"]), bytes.fromhex(f["data"]))
                 for f in doc["found"]]  # fmt: skip
        drive = Drive(
            frames=[(float(t), int(key), False, bytes.fromhex(data)) for t, key, data in doc["frames"]],
            references={
                str(n): (np.asarray(r["t"], dtype=float), np.asarray(r["v"], dtype=float), str(r["unit"]))
                for n, r in doc["references"].items()
            },
            found={f.key: f for f in found},
        )
        marks = {str(k): (float(v[0]), float(v[1])) for k, v in doc.get("marks", {}).items()}
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{Path(path).name}: a damaged discovery drive ({exc})") from exc
    return drive, marks


@dataclass
class Suggestion:
    """A field of an answer that follows a standard value: what it probably is, and its formula."""

    found: Found
    reference: str
    unit: str
    fit: Fit
    steady: bool = False
    """Compared only at the moments the standard value was steady (it changes faster than the answers are read)."""

    @property
    def formula(self) -> str:
        """The formula in the manufacturer-PID language: ``(A*256+B)*0.25-40``."""
        f = self.fit
        letters = [byte_name(f.start + k) for k in range(f.length // 8)]  # A, B, … Z, AA, AB …
        if len(letters) == 1:
            raw = f"signed({letters[0]})" if f.signed else letters[0]
        else:
            high, low = (letters[1], letters[0]) if f.little_endian else (letters[0], letters[1])
            raw = f"({high}*256+{low})"
            if f.signed:
                raw = f"signed16{raw}"
        factor, offset = _round(f.factor, relative=True), _round(f.offset)
        text = raw if factor == 1 else f"{raw}*{factor:g}"
        if offset:
            text += f"{'+' if offset > 0 else '-'}{abs(offset):g}"
        return text

    @property
    def field_text(self) -> str:
        """Which bytes: ``byte 1``, ``bytes 0-1 Motorola``."""
        return _field(self.fit)

    def describe(self) -> str:
        return (f"{self.found.label} {_field(self.fit)}: follows {self.reference} (R² {self.fit.r2:.4f}"
                f"{', when steady' if self.steady else ''}), {self.formula}")  # fmt: skip

    def custom_pid(self, name: str | None = None, lo: float = 0.0, hi: float = 100.0) -> CustomPid:
        """The manufacturer PID this suggests."""
        return CustomPid(name or f"{self.reference}_{self.found.identifier:X}", self.found.service,
                         self.found.identifier, self.formula, self.unit, self.found.header, lo, hi,
                         f"found by Nervus: follows {self.reference} (R² {self.fit.r2:.4f}"
                         f"{', when steady' if self.steady else ''})")  # fmt: skip


def _round(x: float, relative: bool = False) -> float:
    """A factor or offset as it was meant: 0.25 rather than 0.2500003, 40 rather than 39.99998. A *relative* one
    (a factor) keeps its digits however small it is: 0.0015259, not 0.0015."""
    tolerance = 1e-4 * (abs(x) if relative else max(1.0, abs(x)))
    for digits in range(0, 10):
        r = round(x, digits)
        if abs(r - x) <= tolerance:
            return r
    return x


def _field(f: Fit) -> str:
    where = f"byte {f.start}" if f.length == 8 else f"bytes {f.start}-{f.start + 1}"
    order = "" if f.length == 8 else " Intel" if f.little_endian else " Motorola"
    return where + order + (" signed" if f.signed else "")


def _identifiers(ranges: Iterable[tuple[int, int]]) -> list[int]:
    return [i for lo, hi in ranges for i in range(lo, hi + 1)]


def scan(client: Any, header: str = "7E0", service: int = 0x22, ranges: Iterable[tuple[int, int]] | None = None,
         progress: Callable[[float, int], None] | None = None,
         should_stop: Callable[[], bool] | None = None) -> list[Found]:  # fmt: skip
    """The identifiers the ECU at *header* answers with *service* (22 or 21) in *ranges* (default: the common
    ones, or every local identifier for 21). *progress(fraction, found so far)* hears about it."""
    if service not in SERVICES:
        raise ValueError(f"service {service:02X}: only the read services 22 and 21 are sent")
    ids = _identifiers(ranges if ranges is not None else RANGES["common" if service == 0x22 else "local"])
    top = 0xFFFF if service == 0x22 else 0xFF
    found: list[Found] = []
    for k, identifier in enumerate(ids):
        if should_stop is not None and should_stop():
            break
        if not 0 <= identifier <= top:
            continue
        data = client.read_identifier(service, identifier, header)
        if data:
            found.append(Found(service, identifier, header, bytes(data)))
        if progress is not None and (k % 16 == 0 or k == len(ids) - 1):
            progress((k + 1) / len(ids), len(found))
    return found


def record_drive(client: Any, found: Sequence[Found], standard: Sequence[Any], duration: float,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 interval: float = 0.0, should_stop: Callable[[], bool] | None = None,
                 on_sweep: Callable[[float], None] | None = None, settle: int = SETTLE,
                 slow_every: int = SLOW_EVERY) -> Drive:  # fmt: skip
    """Read every identifier in *found* and the standard PIDs (:class:`nervus.obd.Pid`) again and again for
    *duration* seconds (0: until *should_stop*); drive, idle, warm up, shift meanwhile, so the values change.

    An answer that has not changed in the first *settle* sweeps (a part number, a date, a value that waits for
    something) is read again only every *slow_every* sweeps, and as often as the others again once it changes:
    the identifiers that do change are then read more often, which fast values (engine speed, the pedal) need."""
    drive = Drive(found={f.key: f for f in found})
    series: dict[str, tuple[list[float], list[float], str]] = {p.name: ([], [], p.unit) for p in standard}
    last: dict[int, bytes] = {}
    changed: set[int] = set()
    t0 = clock()
    sweep = 0
    while True:
        t = clock() - t0
        if (duration and t >= duration) or (should_stop is not None and should_stop()):
            break
        values = client.read_many(list(standard)) if standard else {}
        for p in standard:
            v = values.get(p.name)
            if v is not None and np.isfinite(v):
                series[p.name][0].append(t)
                series[p.name][1].append(float(v))
        for f in found:
            if sweep >= settle and f.key not in changed and sweep % slow_every:
                continue
            data = client.read_identifier(f.service, f.identifier, f.header)
            if data:
                data = bytes(data)
                if f.key in last and last[f.key] != data:
                    changed.add(f.key)
                last[f.key] = data
                drive.frames.append((clock() - t0, f.key, False, data))
        sweep += 1
        if on_sweep is not None:
            on_sweep(t)
        if interval:
            sleep(interval)
    drive.references = {n: (np.asarray(ts), np.asarray(vs), u) for n, (ts, vs, u) in series.items() if len(ts) >= 5}
    return drive


NICE_FACTORS = (
    1.0,
    0.5,
    0.25,
    0.2,
    0.125,
    0.1,
    0.05,
    0.03125,
    0.025,
    0.02,
    0.01,
    0.005,
    0.001,
    2.0,
    4.0,
    5.0,
    10.0,
    100.0,
    100 / 255,
    100 / 128,
    1 / 255,
    1 / 256,
    1 / 1024,
    0.0078125,
    0.75,
    100 / 65535,
)
"""The scales ECUs use: a suggestion takes one of them when it fits about as well as the exact fit."""


def _field_values(frames: list[tuple[float, int, bool, bytes]], key: int, fit: Fit, at: np.ndarray) -> np.ndarray:
    """The raw number of the fit's field in the answer nearest to each time in *at*."""
    rows = [(t, d) for t, k, _e, d in frames if k == key]
    times = np.array([t for t, _d in rows])
    idx = np.clip(np.searchsorted(times, at), 0, len(rows) - 1)
    out = []
    for i in idx:
        d = rows[i][1]
        if fit.length == 8:
            x = d[fit.start] if fit.start < len(d) else 0
            x = x - 256 if fit.signed and x >= 128 else x
        else:
            a, b = (d[fit.start], d[fit.start + 1]) if fit.start + 1 < len(d) else (0, 0)
            x = b * 256 + a if fit.little_endian else a * 256 + b
            x = x - 65536 if fit.signed and x >= 32768 else x
        out.append(float(x))
    return np.asarray(out)


def _snap(frames: list[tuple[float, int, bool, bytes]], key: int, fit: Fit, t: np.ndarray, v: np.ndarray) -> Fit:
    """The fit with a factor ECUs use, if one within 10 % fits about as well (its R² at most 0.01 lower: the two
    values are often rounded differently), with the offset that goes with it (a whole number if close to one)."""
    x = _field_values(frames, key, fit, t)
    best = fit
    for nice in NICE_FACTORS:
        if abs(fit.factor / nice - 1) > 0.10:
            continue
        offset = float(np.median(v - nice * x))
        whole = round(offset)
        offset = float(whole) if abs(offset - whole) <= 0.05 * max(1.0, abs(nice)) else _round(offset)
        resid = v - (nice * x + offset)
        r2 = 1 - float(np.sum(resid**2)) / max(float(np.sum((v - v.mean()) ** 2)), 1e-12)
        if r2 >= fit.r2 - 0.01 and (best is fit or r2 > best.r2):
            best = Fit(fit.can_id, fit.extended, fit.start, fit.length, fit.little_endian, fit.signed, nice, offset,
                       max(r2, 0.0), fit.bit)  # fmt: skip
    return best


def _steady(drive: Drive, key: int, t: np.ndarray, v: np.ndarray) -> tuple[list[Any], np.ndarray, np.ndarray]:
    """The answers of *key* read while the reference was steady (no more change than :data:`STEADY` of its range
    from the reading before them to the one after), and the steady readings of the reference."""
    step = np.abs(np.diff(v))
    calm = step < STEADY * float(np.ptp(v))
    steady = np.zeros(len(v), dtype=bool)
    steady[1:-1] = calm[:-1] & calm[1:]
    frames = []
    for frame in drive.frames:
        if frame[1] != key or not t[0] < frame[0] < t[-1]:
            continue
        j = int(np.searchsorted(t, frame[0]))
        if steady[j - 1] and steady[j]:
            frames.append(frame)
    return frames, t[steady], v[steady]


def match(drive: Drive, min_r2: float = MIN_R2) -> list[Suggestion]:
    """For each answer, the standard values one of its fields follows (R² at least *min_r2*), the best first. A
    reference that did not change during the drive (speed when parked) proves nothing and is skipped.

    A value that changes faster than the answers are read (engine speed, the pedal) is seldom read at the same
    moment as the answer that has it, and so does not follow it closely; when nothing else fits, it is compared
    again at only the moments it was steady (the suggestion's :attr:`Suggestion.steady`)."""
    out: list[Suggestion] = []
    for key, found in drive.found.items():
        for name, (t, v, unit) in drive.references.items():
            if len(v) < 5 or np.ptp(v) < 1e-9:
                continue
            frames, steady = drive.frames, False
            fits = fit_signal(frames, key, t, v, False, top=1)
            if not fits or fits[0].r2 < min_r2:
                calm, ts, vs = _steady(drive, key, t, v)
                if len(calm) >= MIN_STEADY and np.ptp(vs) >= STEADY_SPREAD * np.ptp(v):
                    t = np.array([frame[0] for frame in calm])  # the reference at each steady answer
                    frames, steady, v = calm, True, np.interp(t, ts, vs)
                    fits = fit_signal(calm, key, t, v, False, top=1)
            if fits and fits[0].r2 >= min_r2:
                snapped = _snap(frames, key, fits[0], t, v)
                out.append(Suggestion(found, name, unit, snapped if snapped.r2 >= min_r2 else fits[0], steady))
    out.sort(key=lambda s: (s.steady, -round(s.fit.r2, 4), s.found.key))
    return out


def changes(drive: Drive, quiet: tuple[float, float], action: tuple[float, float]) -> list[tuple[Found, Candidate]]:
    """The bits that changed while you did something (*action*) but not while nothing happened (*quiet*): a gear,
    a switch, the A/C. Times are seconds from the start of the drive."""
    return [(drive.found[c.can_id], c) for c in find_action(drive.frames, quiet, action) if c.can_id in drive.found]


__all__ = ["ECUS", "MIN_R2", "RANGES", "SERVICES", "Drive", "Found", "Suggestion", "changes", "match", "record_drive",
           "scan"]  # fmt: skip
