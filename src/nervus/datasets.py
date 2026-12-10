"""Calibration data sets: memory images (Intel HEX, Motorola S-records) and calibration files (DAMOS DCM, ASAM CDF).

An ECU's calibration lives in its memory. A **memory image** is that memory as a file: Intel HEX (``.hex``) or
Motorola S-records (``.s19``, ``.s28``, ``.s37``, ``.srec``), as a compiler writes it and a flashing tool loads it.
A **data set** is the same calibration by name: every characteristic with its physical values and axis points,
as INCA and CANape save it in a **DCM** file (DAMOS, ``.dcm``) or a **CDF** file (ASAM CDF 2.0, XML,
``.cdfx``). The A2L file connects the two: where each characteristic is in memory and how its bytes become values::

    from nervus.a2l import load_a2l
    from nervus.datasets import MemoryImage, read_dcm, write_dcm, from_image, apply, compare

    a2l = load_a2l("ecu.a2l")
    image = MemoryImage.load("ecu.hex")
    data = from_image(image, a2l)                # {"idle_rpm": Value(VALUE, 800.0), "spark": Value(MAP, ...)}
    write_dcm(data, "ecu.dcm", a2l)              # for INCA, CANape, or a colleague
    tuned = read_dcm("tuned.dcm")
    for d in compare(data, tuned):               # what changed, and by how much
        print(d)
    written = apply(image, a2l, tuned)           # the tuned values into the image (limits checked)
    image.save("ecu_tuned.hex")                  # or .s19

From the command line: ``python -m nervus.datasets info|convert|read|write|compare|merge`` (``--help``).

Values outside the limits of the A2L file are not written (``apply`` reports them), and only memory that the image
already has is changed.
"""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from nervus.core.errors import NervusError

HEX_SUFFIXES = (".hex", ".ihex", ".ihx")
SREC_SUFFIXES = (".s19", ".s28", ".s37", ".srec", ".mot", ".sx")
BIN_SUFFIXES = (".bin", ".ori", ".rom")
MAX_BIN_GAP = 64 << 20
"""The most filler a raw binary may need (images far apart, e.g. flash and RAM, would make a huge file)."""
"""Raw images (a read-out of the whole flash, as tuning tools use): the file's bytes from address 0."""


class DataSetError(NervusError):
    pass


class MemoryLike(Protocol):
    """Memory that a data set is read from and written to: a :class:`MemoryImage`, or an ECU over XCP."""

    def read(self, address: int, n: int) -> bytes: ...

    def write(self, address: int, data: bytes, extend: bool = False) -> None: ...


# ---------------------------------------------------------------------------------------------- memory images


class MemoryImage:
    """Memory as a set of contiguous segments (address -> bytes), read from and written to HEX and S-record files.

    ``image.read(0x8000, 4)``, ``image.write(0x8000, b"\\x01\\x02")``, ``image.segments`` (sorted (start, data)),
    ``image.save("out.hex")``. Reading memory the image does not have raises :class:`DataSetError`."""

    def __init__(self, segments: Iterable[tuple[int, bytes]] = (), start: int | None = None) -> None:
        self._segs: list[tuple[int, bytearray]] = []
        self.start = start
        """The start address (entry point) of the program, if the file had one."""
        for address, data in segments:
            self.write(address, data, extend=True)

    # ---- access

    @property
    def segments(self) -> list[tuple[int, bytes]]:
        return [(a, bytes(d)) for a, d in self._segs]

    @property
    def size(self) -> int:
        return sum(len(d) for _a, d in self._segs)

    def _find(self, address: int, n: int) -> tuple[int, bytearray] | None:
        for a, d in self._segs:
            if a <= address and address + n <= a + len(d):
                return a, d
        return None

    def covers(self, address: int, n: int) -> bool:
        return self._find(address, n) is not None

    def read(self, address: int, n: int) -> bytes:
        found = self._find(address, n)
        if found is None:
            raise DataSetError(f"the image has no data at 0x{address:X}..0x{address + n - 1:X}")
        a, d = found
        return bytes(d[address - a : address - a + n])

    def write(self, address: int, data: bytes, extend: bool = False) -> None:
        """Write *data* at *address*. Without *extend*, only memory the image already has can be written (an
        image of an ECU's flash is not made bigger by a calibration)."""
        data = bytes(data)
        if not data:
            return
        found = self._find(address, len(data))
        if found is not None:
            a, d = found
            d[address - a : address - a + len(data)] = data
            return
        if not extend:
            raise DataSetError(f"the image has no data at 0x{address:X}..0x{address + len(data) - 1:X}")
        end = address + len(data)
        touching = [(a, d) for a, d in self._segs if a <= end and address <= a + len(d)]  # overlap or touch
        keep = [(a, d) for a, d in self._segs if not (a <= end and address <= a + len(d))]
        lo = min([address] + [a for a, _d in touching])
        hi = max([end] + [a + len(d) for a, d in touching])
        merged = bytearray(hi - lo)
        for a, d in touching:
            merged[a - lo : a - lo + len(d)] = d
        merged[address - lo : address - lo + len(data)] = data
        self._segs = sorted([*keep, (lo, merged)], key=lambda s: s[0])

    def differences(self, other: MemoryImage) -> list[tuple[int, int]]:
        """The address ranges (start, length) whose bytes differ between two images (also where only one has
        data)."""
        out: list[tuple[int, int]] = []
        addresses = sorted({a for a, _d in self._segs} | {a for a, _d in other._segs})
        if not addresses:
            return out
        lo = min(addresses)
        hi = max([a + len(d) for a, d in self._segs] + [a + len(d) for a, d in other._segs])

        def byte(img: MemoryImage, addr: int) -> int | None:
            found = img._find(addr, 1)
            return None if found is None else found[1][addr - found[0]]

        run: int | None = None
        for addr in range(lo, hi + 1):
            same = addr == hi or byte(self, addr) == byte(other, addr)
            if not same and run is None:
                run = addr
            elif same and run is not None:
                out.append((run, addr - run))
                run = None
        return out

    # ---- files

    @classmethod
    def load(cls, path: str | Path, base: int = 0) -> MemoryImage:
        """A HEX or S-record file, or a raw binary (``.bin``, ``.ori``, ``.rom``) at the address *base* (the start
        of the ECU's flash: see :func:`bin_base`)."""
        p = Path(path)
        suffix = p.suffix.lower()
        if suffix in BIN_SUFFIXES:
            return cls([(base, p.read_bytes())])
        text = p.read_text(encoding="ascii", errors="replace")
        if suffix in HEX_SUFFIXES or (suffix not in SREC_SUFFIXES and text.lstrip().startswith(":")):
            return cls.from_hex(text)
        if suffix in SREC_SUFFIXES or text.lstrip().startswith("S"):
            return cls.from_srec(text)
        raise DataSetError(f"{p.name}: not an Intel HEX or Motorola S-record file")

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        if p.suffix.lower() in BIN_SUFFIXES:
            p.write_bytes(self.to_bin())
            return p
        text = self.to_srec() if p.suffix.lower() in SREC_SUFFIXES else self.to_hex()
        p.write_text(text, encoding="ascii")
        return p

    def to_bin(self, fill: int = 0xFF, base: int | None = None) -> bytes:
        """The image as raw bytes from *base* (default: its lowest address, as a flash read-out starts at the
        flash's first byte), gaps filled with *fill* as erased flash. Raises :class:`DataSetError` if that needs
        more than :data:`MAX_BIN_GAP` bytes of filler or *base* is above the image's start."""
        if not self._segs:
            return b""
        lo = min(a for a, _d in self._segs) if base is None else base
        if lo > min(a for a, _d in self._segs):
            raise DataSetError(f"the image starts below 0x{lo:X}")
        end = max(a + len(d) for a, d in self._segs)
        if end - lo - sum(len(d) for _a, d in self._segs) > MAX_BIN_GAP:
            raise DataSetError(f"the image's parts are too far apart for a raw binary (0x{lo:X}..0x{end:X}): save it "
                               "as Intel HEX or S-records")  # fmt: skip
        out = bytearray([fill]) * (end - lo)
        for a, d in self._segs:
            out[a - lo : a - lo + len(d)] = d
        return bytes(out)

    @classmethod
    def from_hex(cls, text: str) -> MemoryImage:
        """An Intel HEX file (records 00 data, 01 end, 02/04 extended addresses, 03/05 start addresses)."""
        chunks: list[tuple[int, bytearray]] = []
        base = 0
        start = None
        for k, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            if not line.startswith(":"):
                raise DataSetError(f"Intel HEX line {k}: does not start with ':'")
            try:
                rec = bytes.fromhex(line[1:])
            except ValueError as exc:
                raise DataSetError(f"Intel HEX line {k}: not hexadecimal") from exc
            if len(rec) < 5 or len(rec) != rec[0] + 5:
                raise DataSetError(f"Intel HEX line {k}: wrong length")
            if sum(rec) & 0xFF:
                raise DataSetError(f"Intel HEX line {k}: wrong checksum")
            n, offset, kind, data = rec[0], int.from_bytes(rec[1:3], "big"), rec[3], rec[4 : 4 + rec[0]]
            if kind == 0x00:
                address = base + offset
                if chunks and chunks[-1][0] + len(chunks[-1][1]) == address:
                    chunks[-1][1].extend(data)
                else:
                    chunks.append((address, bytearray(data)))
            elif kind == 0x01:
                break
            elif kind == 0x02 and n == 2:
                base = int.from_bytes(data, "big") << 4
            elif kind == 0x04 and n == 2:
                base = int.from_bytes(data, "big") << 16
            elif kind == 0x03 and n == 4:
                start = (int.from_bytes(data[:2], "big") << 4) + int.from_bytes(data[2:], "big")
            elif kind == 0x05 and n == 4:
                start = int.from_bytes(data, "big")
        return cls(((a, bytes(d)) for a, d in chunks), start)

    def to_hex(self, width: int = 16) -> str:
        """The image as Intel HEX (extended linear addresses for memory above 64 KiB)."""

        def record(kind: int, offset: int, data: bytes) -> str:
            rec = bytes([len(data)]) + offset.to_bytes(2, "big") + bytes([kind]) + data
            return ":" + (rec + bytes([(-sum(rec)) & 0xFF])).hex().upper()

        lines = []
        upper = 0
        for a, d in self._segs:
            k = 0
            while k < len(d):
                address = a + k
                if address >> 16 != upper:
                    upper = address >> 16
                    lines.append(record(0x04, 0, upper.to_bytes(2, "big")))
                n = min(width, len(d) - k, 0x10000 - (address & 0xFFFF))  # a record does not cross 64 KiB
                lines.append(record(0x00, address & 0xFFFF, bytes(d[k : k + n])))
                k += n
        if self.start is not None:
            lines.append(record(0x05, 0, self.start.to_bytes(4, "big")))
        lines.append(record(0x01, 0, b""))
        return "\n".join(lines) + "\n"

    @classmethod
    def from_srec(cls, text: str) -> MemoryImage:
        """Motorola S-records (S1/S2/S3 data, S7/S8/S9 start address; S0, S5 and S6 are skipped)."""
        chunks: list[tuple[int, bytearray]] = []
        start = None
        for k, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            if len(line) < 4 or line[0] != "S" or not line[1].isdigit():
                raise DataSetError(f"S-record line {k}: does not start with S0..S9")
            kind = int(line[1])
            try:
                rec = bytes.fromhex(line[2:])
            except ValueError as exc:
                raise DataSetError(f"S-record line {k}: not hexadecimal") from exc
            if len(rec) != rec[0] + 1:
                raise DataSetError(f"S-record line {k}: wrong length")
            if (sum(rec[:-1]) + rec[-1]) & 0xFF != 0xFF:
                raise DataSetError(f"S-record line {k}: wrong checksum")
            alen = {1: 2, 2: 3, 3: 4, 7: 4, 8: 3, 9: 2}.get(kind)
            if alen is None:
                continue
            address = int.from_bytes(rec[1 : 1 + alen], "big")
            data = rec[1 + alen : -1]
            if kind in (7, 8, 9):
                start = address
                continue
            if chunks and chunks[-1][0] + len(chunks[-1][1]) == address:
                chunks[-1][1].extend(data)
            else:
                chunks.append((address, bytearray(data)))
        return cls(((a, bytes(d)) for a, d in chunks), start)

    def to_srec(self, width: int = 16, header: str = "nervus") -> str:
        """The image as S-records: S1, S2 or S3 by the highest address, with a count and a start record."""
        top = max((a + len(d) for a, d in self._segs), default=0)
        kind = 1 if top <= 0x10000 else 2 if top <= 0x1000000 else 3
        alen = kind + 1

        def record(t: int, address: int, data: bytes, n_addr: int) -> str:
            body = address.to_bytes(n_addr, "big") + data
            rec = bytes([len(body) + 1]) + body
            return f"S{t}" + (rec + bytes([0xFF - (sum(rec) & 0xFF)])).hex().upper()

        lines = [record(0, 0, header.encode("ascii", errors="replace")[:60], 2)]
        count = 0
        for a, d in self._segs:
            for k in range(0, len(d), width):
                lines.append(record(kind, a + k, bytes(d[k : k + width]), alen))
                count += 1
        lines.append(record(5, count, b"", 2) if count <= 0xFFFF else record(6, count, b"", 3))
        lines.append(record(10 - kind, self.start or 0, b"", alen))  # S9, S8 or S7
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------- data sets


@dataclass
class Value:
    """A characteristic's calibration: *values* (a number, a list, a list of rows ``values[x][y]`` for a MAP, or
    a text) and the points of its axes."""

    kind: str
    """VALUE, VAL_BLK, CURVE, MAP, AXIS_PTS or ASCII."""
    values: Any
    axes: list[list[float]] = field(default_factory=list)
    unit: str = ""
    axis_units: list[str] = field(default_factory=list)
    description: str = ""
    text: str | None = None
    """A verbal value (TAB_VERB conversion), e.g. ``"Drive"``."""

    def flat(self) -> list[float]:
        """Every number of the values, in one list."""
        v = self.values
        if isinstance(v, str):
            return []
        if isinstance(v, (int, float)):
            return [float(v)]
        out: list[float] = []
        for x in v:
            if isinstance(x, list):
                out.extend(float(y) for y in x)
            else:
                out.append(float(x))
        return out


DataSet = dict[str, Value]


@dataclass
class Difference:
    """How a characteristic differs between two data sets."""

    name: str
    what: str
    """'only in first', 'only in second', 'shape', 'values', 'axes' or 'text'."""
    max_delta: float = 0.0
    changed: int = 0
    """How many values differ."""

    def __str__(self) -> str:
        if self.what in ("values", "axes"):
            return f"{self.name}: {self.changed} {self.what} differ, by up to {self.max_delta:.6g}"
        return f"{self.name}: {self.what}"


def compare(a: DataSet, b: DataSet, tolerance: float = 0.0) -> list[Difference]:
    """The characteristics that differ between two data sets (values differing by more than *tolerance*)."""
    out = []
    for name in sorted(set(a) | set(b)):
        if name not in b:
            out.append(Difference(name, "only in first"))
            continue
        if name not in a:
            out.append(Difference(name, "only in second"))
            continue
        va, vb = a[name], b[name]
        if isinstance(va.values, str) or isinstance(vb.values, str):
            if va.values != vb.values:
                out.append(Difference(name, "text"))
            continue
        fa, fb = va.flat(), vb.flat()
        if len(fa) != len(fb):
            out.append(Difference(name, "shape"))
            continue
        deltas = [abs(x - y) for x, y in zip(fa, fb, strict=True)]
        changed = sum(d > tolerance for d in deltas)
        if changed:
            out.append(Difference(name, "values", max(deltas), changed))
            continue
        axa = [p for ax in va.axes for p in ax]
        axb = [p for ax in vb.axes for p in ax]
        if len(axa) != len(axb):
            out.append(Difference(name, "shape"))
        elif axa and axb:
            deltas = [abs(x - y) for x, y in zip(axa, axb, strict=True)]
            changed = sum(d > tolerance for d in deltas)
            if changed:
                out.append(Difference(name, "axes", max(deltas), changed))
    return out


def merge(base: DataSet, other: DataSet, names: Iterable[str] | None = None) -> DataSet:
    """*base* with the characteristics of *other* (all, or only *names*) taken over."""
    out = dict(base)
    for name in list(names) if names is not None else list(other):
        if name not in other:
            raise DataSetError(f"the second data set has no {name!r}")
        out[name] = other[name]
    return out


# ---------------------------------------------------------------------------------------------- with an A2L file


def from_image(image: MemoryLike, a2l: Any, names: Iterable[str] | None = None) -> DataSet:
    """The data set in a memory image: every characteristic (and axis-points object) of the A2L file that the
    image has the memory of (or only *names*)."""
    wanted = set(names) if names is not None else None
    com = _com_axes(image, a2l)
    out: DataSet = {}
    for name, ap in a2l.axis_pts.items():
        if wanted is not None and name not in wanted:
            continue
        if name in com:
            out[name] = Value("AXIS_PTS", list(com[name]), [], a2l.unit(ap.conversion), description=ap.description)
    for name, c in a2l.characteristics.items():
        if wanted is not None and name not in wanted:
            continue
        try:
            raw = image.read(c.address, c.size(a2l))
            got = c.decode(raw, a2l, com)
        except (DataSetError, NervusError, KeyError, IndexError, ValueError):
            continue  # not in the image, or a type Nervus does not decode (ASCII, CUBOID, ...)
        values = got["values"]
        cm = a2l.compu(c.conversion)
        if c.type == "VALUE":
            value: Value = Value("VALUE", values[0], [], c.unit, description=c.description)
            label = cm.label(cm.to_raw(values[0])) if cm.kind == "TAB_VERB" else ""
            value.text = label or None
        else:
            value = Value(c.type, values, got["axes"], c.unit,
                          [a2l.unit(ax.conversion) for ax in c.axes], c.description)  # fmt: skip
        out[name] = value
    return out


def _com_axes(image: MemoryLike, a2l: Any) -> dict[str, list[float]]:
    out = {}
    for name, ap in a2l.axis_pts.items():
        try:
            out[name] = ap.decode(image.read(ap.address, ap.size(a2l)), a2l)
        except (DataSetError, NervusError, KeyError, IndexError, ValueError):
            continue
    return out


@dataclass
class Applied:
    """What :func:`apply` did."""

    written: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    """Not in the A2L file."""
    outside: list[str] = field(default_factory=list)
    """A value outside the limits of the A2L file: nothing of this characteristic was written."""
    failed: list[tuple[str, str]] = field(default_factory=list)
    """Not written, and why (not in the image, another shape, a write-protected segment, ...)."""
    axes_kept: list[str] = field(default_factory=list)
    """Written, but its axis points differ from the data set's: the axes in memory were kept."""


def apply(image: MemoryLike, a2l: Any, data: DataSet, names: Iterable[str] | None = None) -> Applied:
    """Write a data set (or only *names*) into a memory image. A characteristic with any value outside the
    limits of the A2L file is not written; nor is one outside a calibration (DATA) memory segment."""
    result = Applied()
    com = _com_axes(image, a2l)
    for name in list(names) if names is not None else list(data):
        v = data[name]
        if v.kind == "AXIS_PTS":
            ap = a2l.axis_pts.get(name)
            if ap is None:
                result.unknown.append(name)
                continue
            result.failed.append((name, "axis-points objects are not written (only function values)"))
            continue
        c = a2l.characteristics.get(name)
        if c is None:
            result.unknown.append(name)
            continue
        cm = a2l.compu(c.conversion)
        if v.kind == "VALUE" and v.text and cm.kind == "TAB_VERB":  # a verbal value: its number from the table
            raw_of = {label: float(lo) for lo, _hi, label in cm.ranges}  # a range: its lowest raw value
            raw_of.update({label: r for r, label in cm.labels.items()})
            if v.text not in raw_of:
                result.failed.append((name, f"{v.text!r} is not one of {', '.join(raw_of)}"))
                continue
            v = Value("VALUE", float(raw_of[v.text]), [], v.unit)
        numbers = v.flat()
        lo, hi = c.lower, c.upper
        if any(not (lo - 1e-9 * max(1.0, abs(lo)) <= x <= hi + 1e-9 * max(1.0, abs(hi))) for x in numbers):
            result.outside.append(name)
            continue
        try:
            if not a2l.writable(c.address, c.size(a2l)):
                raise DataSetError("not in a calibration memory segment")
            raw = image.read(c.address, c.size(a2l))
            now = c.decode(raw, a2l, com)
            values = [v.values] if c.type == "VALUE" else v.values
            new = c.encode(values, a2l, raw)
            image.write(c.address, new)
        except (DataSetError, NervusError, KeyError, IndexError, ValueError, TypeError) as exc:
            result.failed.append((name, str(exc)))
            continue
        result.written.append(name)
        if (
            v.axes
            and now["axes"]
            and any(
                len(x) != len(y) or any(abs(p - q) > 1e-9 * max(1.0, abs(p)) for p, q in zip(x, y, strict=False))
                for x, y in zip(v.axes, now["axes"], strict=False)
            )
        ):
            result.axes_kept.append(name)
    return result


# ---------------------------------------------------------------------------------------------- DCM files


_DCM_KINDS = {
    "FESTWERT": "VALUE", "FESTWERTEBLOCK": "VAL_BLK", "KENNLINIE": "CURVE", "FESTKENNLINIE": "CURVE",
    "GRUPPENKENNLINIE": "CURVE", "KENNFELD": "MAP", "FESTKENNFELD": "MAP", "GRUPPENKENNFELD": "MAP",
    "STUETZSTELLENVERTEILUNG": "AXIS_PTS", "TEXTSTRING": "ASCII",
}  # fmt: skip
_DCM_NAMES = {"VALUE": "FESTWERT", "VAL_BLK": "FESTWERTEBLOCK", "CURVE": "KENNLINIE", "MAP": "KENNFELD",
              "AXIS_PTS": "STUETZSTELLENVERTEILUNG", "ASCII": "TEXTSTRING"}  # fmt: skip
_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)')


def _tokens(line: str) -> list[str]:
    return [m.group(1) if m.group(1) is not None else m.group(2) for m in _TOKEN.finditer(line)]


def read_dcm(path: str | Path) -> DataSet:
    """A DAMOS DCM file (version 2): FESTWERT (a value, or TEXT for a verbal one), FESTWERTEBLOCK,
    KENNLINIE / FESTKENNLINIE / GRUPPENKENNLINIE, KENNFELD / FESTKENNFELD / GRUPPENKENNFELD,
    STUETZSTELLENVERTEILUNG and TEXTSTRING."""
    return parse_dcm(Path(path).read_text(encoding="latin-1"))


def parse_dcm(text: str) -> DataSet:
    out: DataSet = {}
    block: list[list[str]] | None = None
    head: list[str] = []
    for k, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("*", "!", ".")):
            continue
        tok = _tokens(line)
        if block is None:
            if tok[0] in _DCM_KINDS:
                head, block = tok, []
            continue  # KONSERVIERUNG_FORMAT, FUNKTIONEN, VARIANTENKODIERUNG, ...: not needed
        if tok[0] == "END":
            try:
                name, value = _dcm_value(head, block)
            except (ValueError, IndexError) as exc:
                raise DataSetError(f"DCM line {k}: {head[0]} {head[1] if len(head) > 1 else ''}: {exc}") from exc
            out[name] = value
            block = None
            continue
        block.append(tok)
    if block is not None:
        raise DataSetError(f"DCM: {head[0]} {head[1] if len(head) > 1 else ''} has no END")
    return out


def _dcm_value(head: list[str], body: list[list[str]]) -> tuple[str, Value]:
    kind = _DCM_KINDS[head[0]]
    name = head[1]
    get: dict[str, list[str]] = {}
    xs: list[float] = []
    ys: list[float] = []
    rows: list[list[float]] = []  # KENNFELD: one row of values per ST/Y
    values: list[float] = []
    text: str | None = None
    for tok in body:
        key, rest = tok[0], tok[1:]
        if key == "ST/X":
            xs += [float(x) for x in rest]
        elif key == "ST/Y":
            ys += [float(y) for y in rest]
            rows.append([])
        elif key == "WERT":
            numbers = [float(x) for x in rest]
            if kind == "MAP" and rows:
                rows[-1] += numbers
            else:
                values += numbers
        elif key == "TEXT":
            text = " ".join(rest)
        else:
            get[key] = rest
    unit = (get.get("EINHEIT_W") or [""])[0]
    axis_units = [(get.get(f"EINHEIT_{a}") or [""])[0] for a in "XY"]
    description = (get.get("LANGNAME") or [""])[0]
    if kind == "VALUE":
        return name, Value(kind, values[0] if values else math.nan, [], unit, [], description, text)
    if kind == "ASCII":
        return name, Value(kind, text or "", [], unit, [], description)
    if kind == "AXIS_PTS":
        return name, Value(kind, xs, [], unit or axis_units[0], [], description)
    if kind == "VAL_BLK":
        return name, Value(kind, values, [], unit, [], description)
    if kind == "CURVE":
        if xs and len(values) != len(xs):
            raise ValueError(f"{len(values)} values for {len(xs)} axis points")
        return name, Value(kind, values, [xs], unit, axis_units[:1], description)
    nx, ny = len(xs), len(ys)
    if any(len(r) != nx for r in rows):
        raise ValueError(f"every row needs {nx} values")
    grid = [[rows[j][i] for j in range(ny)] for i in range(nx)]  # values[x][y]
    return name, Value(kind, grid, [xs, ys], unit, axis_units, description)


def _num(x: float) -> str:
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        return f"{x:.1f}"
    return f"{x:.10g}"


def _numbers(key: str, xs: Sequence[float], per_line: int = 6) -> list[str]:
    return [f"   {key}   " + "   ".join(_num(float(x)) for x in xs[k : k + per_line])
            for k in range(0, len(xs), per_line)] or [f"   {key}"]  # fmt: skip


def dcm_text(data: DataSet, comment: str = "written by Nervus") -> str:
    """A data set as the text of a DCM file (DAMOS, version 2)."""
    lines = [f"* {comment}", "", "KONSERVIERUNG_FORMAT 2.0", ""]
    for name, v in data.items():
        kw = _DCM_NAMES.get(v.kind)
        if kw is None:
            continue
        shape = ""
        if v.kind in ("VAL_BLK", "CURVE", "AXIS_PTS"):
            shape = f" {len(v.values)}"
        elif v.kind == "MAP":
            shape = f" {len(v.axes[0])} {len(v.axes[1])}"
        lines.append(f"{kw} {name}{shape}")
        if v.description:
            lines.append(f'   LANGNAME "{v.description}"')
        if v.kind in ("CURVE", "MAP") and v.axis_units:
            for letter, u in zip("XY", v.axis_units, strict=False):
                lines.append(f'   EINHEIT_{letter} "{u}"')
        if v.kind == "AXIS_PTS":
            lines.append(f'   EINHEIT_X "{v.unit}"')
        elif v.kind != "ASCII":
            lines.append(f'   EINHEIT_W "{v.unit}"')
        if v.kind == "VALUE":
            lines.append(f'   TEXT "{v.text}"' if v.text else f"   WERT {_num(float(v.values))}")
        elif v.kind == "ASCII":
            lines.append(f'   TEXT "{v.values}"')
        elif v.kind == "VAL_BLK":
            lines += _numbers("WERT", v.values)
        elif v.kind == "AXIS_PTS":
            lines += _numbers("ST/X", v.values)
        elif v.kind == "CURVE":
            lines += _numbers("ST/X", v.axes[0] if v.axes else range(len(v.values)))
            lines += _numbers("WERT", v.values)
        else:  # MAP: values[x][y]; one ST/Y and one row of values (over x) per y point
            xs, ys = v.axes[0], v.axes[1]
            lines += _numbers("ST/X", xs)
            for j, y in enumerate(ys):
                lines.append(f"   ST/Y   {_num(float(y))}")
                lines += _numbers("WERT", [v.values[i][j] for i in range(len(xs))])
        lines += ["END", ""]
    return "\n".join(lines)


def write_dcm(data: DataSet, path: str | Path, comment: str = "written by Nervus") -> Path:
    p = Path(path)
    p.write_text(dcm_text(data, comment), encoding="latin-1", errors="replace")
    return p


# ---------------------------------------------------------------------------------------------- CDF files


def read_cdf(path: str | Path) -> DataSet:
    """An ASAM CDF 2.0 file (``.cdfx``, XML): VALUE (also a text: a verbal value), VAL_BLK, CURVE, MAP, ASCII and
    axis points (COM_AXIS, CURVE_AXIS, RES_AXIS)."""
    return parse_cdf(Path(path).read_bytes())


def parse_cdf(xml: str | bytes) -> DataSet:
    from xml.etree import ElementTree as ET

    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise DataSetError(f"not a CDF file: {exc}") from exc
    out: DataSet = {}
    for inst in root.iter("SW-INSTANCE"):
        name = (inst.findtext("SHORT-NAME") or "").strip()
        category = (inst.findtext("CATEGORY") or "VALUE").strip().upper()
        if not name:
            continue
        cont = inst.find("SW-VALUE-CONT")
        unit = (cont.findtext("UNIT-DISPLAY-NAME") if cont is not None else "") or ""
        phys = cont.find("SW-VALUES-PHYS") if cont is not None else None
        axes, axis_units = [], []
        for ax in inst.iter("SW-AXIS-CONT"):
            axes.append(_cdf_numbers(ax.find("SW-VALUES-PHYS")))
            axis_units.append(ax.findtext("UNIT-DISPLAY-NAME") or "")
        description = (inst.findtext("LONG-NAME") or "").strip()
        texts = [t.text or "" for t in phys.iter("VT")] if phys is not None else []
        try:
            if category in ("VALUE", "DEPENDENT_VALUE", "BOOLEAN"):
                numbers = _cdf_numbers(phys)
                value = Value("VALUE", numbers[0] if numbers else math.nan, [], unit, [], description,
                              texts[0] if texts and not numbers else None)  # fmt: skip
            elif category == "ASCII":
                value = Value("ASCII", texts[0] if texts else "", [], unit, [], description)
            elif category in ("VAL_BLK", "VALUE_ARRAY"):
                value = Value("VAL_BLK", _cdf_numbers(phys), [], unit, [], description)
            elif category in ("CURVE", "FIX_CURVE", "COM_CURVE"):
                value = Value("CURVE", _cdf_numbers(phys), axes[:1], unit, axis_units[:1], description)
            elif category in ("MAP", "FIX_MAP", "COM_MAP"):
                groups = [_cdf_numbers(vg) for vg in phys.findall("VG")] if phys is not None else []
                value = Value("MAP", groups, axes[:2], unit, axis_units[:2], description)
            elif category in ("COM_AXIS", "CURVE_AXIS", "RES_AXIS", "AXIS_PTS"):
                points = _cdf_numbers(phys) or (axes[0] if axes else [])
                value = Value("AXIS_PTS", points, [], unit or (axis_units[0] if axis_units else ""), [], description)
            else:
                continue  # CUBOID, CUBE_4, ...: not used by Nervus
        except (ValueError, TypeError) as exc:
            raise DataSetError(f"CDF: {name}: {exc}") from exc
        out[name] = value
    return out


def _cdf_numbers(el: Any) -> list[float]:
    """The numbers in an element (its V children, in order, also inside VG groups)."""
    if el is None:
        return []
    return [float((v.text or "").strip()) for v in el.iter("V") if (v.text or "").strip()]


def cdf_text(data: DataSet, name: str = "nervus") -> str:
    """A data set as an ASAM CDF 2.0 file."""
    from xml.sax.saxutils import escape

    def vs(values: Sequence[float], pad: str) -> str:
        return "".join(f"{pad}<V>{_num(float(x))}</V>\n" for x in values)

    def axis(points: Sequence[float], unit: str, pad: str) -> str:
        return (f"{pad}<SW-AXIS-CONT>\n{pad}  <CATEGORY>STD_AXIS</CATEGORY>\n"
                f"{pad}  <UNIT-DISPLAY-NAME>{escape(unit)}</UNIT-DISPLAY-NAME>\n{pad}  <SW-VALUES-PHYS>\n"
                + vs(points, pad + "    ") + f"{pad}  </SW-VALUES-PHYS>\n{pad}</SW-AXIS-CONT>\n")  # fmt: skip

    categories = {"VALUE": "VALUE", "VAL_BLK": "VALUE_ARRAY", "CURVE": "CURVE", "MAP": "MAP", "ASCII": "ASCII",
                  "AXIS_PTS": "COM_AXIS"}  # fmt: skip
    pad = "            "
    parts = []
    for key, v in data.items():
        category = categories.get(v.kind)
        if category is None:
            continue
        body = f"{pad}<SW-INSTANCE>\n{pad}  <SHORT-NAME>{escape(key)}</SHORT-NAME>\n"
        if v.description:
            body += f"{pad}  <LONG-NAME>{escape(v.description)}</LONG-NAME>\n"
        body += f"{pad}  <CATEGORY>{category}</CATEGORY>\n"
        if v.kind == "VAL_BLK":
            body += f"{pad}  <SW-ARRAYSIZE><V>{len(v.values)}</V></SW-ARRAYSIZE>\n"
        body += f"{pad}  <SW-VALUE-CONT>\n{pad}    <UNIT-DISPLAY-NAME>{escape(v.unit)}</UNIT-DISPLAY-NAME>\n"
        body += f"{pad}    <SW-VALUES-PHYS>\n"
        if v.kind == "ASCII" or (v.kind == "VALUE" and v.text):
            body += f"{pad}      <VT>{escape(str(v.text if v.kind == 'VALUE' else v.values))}</VT>\n"
        elif v.kind == "VALUE":
            body += vs([float(v.values)], pad + "      ")
        elif v.kind == "MAP":
            for row in v.values:  # one group per x axis point: values[x][y]
                body += f"{pad}      <VG>\n" + vs(row, pad + "        ") + f"{pad}      </VG>\n"
        else:
            body += vs(v.values, pad + "      ")
        body += f"{pad}    </SW-VALUES-PHYS>\n{pad}  </SW-VALUE-CONT>\n"
        if v.kind in ("CURVE", "MAP") and v.axes:
            units = list(v.axis_units) + [""] * len(v.axes)
            body += (
                f"{pad}  <SW-AXIS-CONTS>\n"
                + "".join(axis(ax, units[k], pad + "    ") for k, ax in enumerate(v.axes))
                + f"{pad}  </SW-AXIS-CONTS>\n"
            )
        parts.append(body + f"{pad}</SW-INSTANCE>\n")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE MSRSW PUBLIC "-//ASAM//DTD CALIBRATION DATA FORMAT:V2.0.0:LAI:IAI:XML:CDF200.XSD//EN" '
        '"cdf_v2.0.0.sl.dtd">\n'
        f"<MSRSW>\n  <SHORT-NAME>{escape(name)}</SHORT-NAME>\n  <CATEGORY>CDF20</CATEGORY>\n  <SW-SYSTEMS>\n"
        f"    <SW-SYSTEM>\n      <SHORT-NAME>{escape(name)}</SHORT-NAME>\n      <SW-INSTANCE-SPEC>\n"
        "        <SW-INSTANCE-TREE>\n          <SHORT-NAME>written by Nervus</SHORT-NAME>\n"
        "          <CATEGORY>NO_VCD</CATEGORY>\n"
        + "".join(parts)
        + "        </SW-INSTANCE-TREE>\n      </SW-INSTANCE-SPEC>\n    </SW-SYSTEM>\n  </SW-SYSTEMS>\n</MSRSW>\n"
    )


def write_cdf(data: DataSet, path: str | Path, name: str = "nervus") -> Path:
    p = Path(path)
    p.write_text(cdf_text(data, name), encoding="utf-8")
    return p


CDF_SUFFIXES = (".cdfx", ".cdf")


def read_data_file(path: str | Path) -> DataSet:
    """A DCM or CDF data set, by its suffix."""
    return read_cdf(path) if Path(path).suffix.lower() in CDF_SUFFIXES else read_dcm(path)


def write_data_file(data: DataSet, path: str | Path, comment: str = "written by Nervus") -> Path:
    """A data set as DCM or CDF, by the suffix of *path*."""
    if Path(path).suffix.lower() in CDF_SUFFIXES:
        return write_cdf(data, path)
    return write_dcm(data, path, comment)


def load_data(path: str | Path, a2l: Any = None) -> DataSet:
    """A data set from a DCM or CDF file, or from a memory image (HEX, S-records) with its A2L file."""
    p = Path(path)
    if p.suffix.lower() in (".dcm", *CDF_SUFFIXES):
        return read_data_file(p)
    if a2l is None:
        raise DataSetError(f"{p.name}: reading values from a memory image needs the A2L file (--a2l)")
    return from_image(MemoryImage.load(p, bin_base(a2l)), a2l)


def bin_base(a2l: Any) -> int:
    """Where a raw binary of the ECU's flash starts: the lowest FLASH (or ROM) segment of the A2L file, else 0."""
    starts = [s.address for s in getattr(a2l, "memory_segments", []) if str(s.memory).upper() in ("FLASH", "ROM")]
    return min(starts, default=0)


# ---------------------------------------------------------------------------------------------- command line


def _main(argv: Sequence[str] | None = None) -> int:
    from nervus.a2l import load_a2l

    ap = argparse.ArgumentParser(prog="python -m nervus.datasets", description="Calibration data sets: HEX, "
                                 "S-records and DCM files.")  # fmt: skip
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info", help="what a HEX, S-record, DCM or CDF file contains")
    p.add_argument("file")
    p = sub.add_parser("convert", help="HEX <-> S-records, or DCM <-> CDF")
    p.add_argument("source")
    p.add_argument("target")
    p = sub.add_parser("read", help="the data set in a memory image, as a DCM or CDF file")
    p.add_argument("image")
    p.add_argument("--a2l", required=True)
    p.add_argument("--out", required=True, help="the data set to write: .dcm or .cdfx")
    p = sub.add_parser("write", help="write a DCM or CDF data set into a memory image")
    p.add_argument("image")
    p.add_argument("dcm")
    p.add_argument("--a2l", required=True)
    p.add_argument("--out", required=True, help="the new image (.hex or .s19)")
    p = sub.add_parser("compare", help="what differs between two data sets (DCM, CDF, or images with --a2l)")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("--a2l")
    p.add_argument("--tolerance", type=float, default=0.0)
    p = sub.add_parser("merge", help="take characteristics of a second data set over into a first")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("--names", help="comma-separated (default: all of the second)")
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "info":
            if Path(args.file).suffix.lower() in (".dcm", *CDF_SUFFIXES):
                data = read_data_file(args.file)
                for name, v in data.items():
                    print(f"{v.kind:9s} {name}")
                print(f"{len(data)} characteristics")
            else:
                img = MemoryImage.load(args.file)
                for a, d in img.segments:
                    print(f"0x{a:08X} .. 0x{a + len(d) - 1:08X}  {len(d)} bytes")
                print(f"{img.size} bytes" + (f", start 0x{img.start:X}" if img.start is not None else ""))
        elif args.cmd == "convert":
            if Path(args.source).suffix.lower() in (".dcm", *CDF_SUFFIXES):  # a data set: DCM <-> CDF
                write_data_file(read_data_file(args.source), args.target)
            else:
                MemoryImage.load(args.source).save(args.target)
        elif args.cmd == "read":
            data = from_image(MemoryImage.load(args.image), load_a2l(args.a2l))
            write_data_file(data, args.out)
            print(f"{len(data)} characteristics written to {args.out}")
        elif args.cmd == "write":
            img = MemoryImage.load(args.image)
            res = apply(img, load_a2l(args.a2l), read_data_file(args.dcm))
            img.save(args.out)
            print(f"written: {len(res.written)}")
            for title, names in (("not in the A2L file", res.unknown), ("outside the A2L limits, not written",
                                 res.outside), ("axes in memory kept", res.axes_kept)):  # fmt: skip
                if names:
                    print(f"{title}: {', '.join(names)}")
            for name, why in res.failed:
                print(f"not written: {name}: {why}")
        elif args.cmd == "compare":
            a2l = load_a2l(args.a2l) if args.a2l else None
            diffs = compare(load_data(args.first, a2l), load_data(args.second, a2l), args.tolerance)
            for diff in diffs:
                print(diff)
            print(f"{len(diffs)} differences")
            return 1 if diffs else 0
        else:
            chosen = [n.strip() for n in args.names.split(",")] if args.names else None
            write_data_file(merge(read_data_file(args.first), read_data_file(args.second), chosen), args.out)
    except (DataSetError, NervusError, OSError) as exc:
        print(f"error: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
