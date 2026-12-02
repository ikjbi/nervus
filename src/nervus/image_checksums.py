"""Checksums inside an ECU's memory image: many ECUs keep a checksum over their calibration (or their whole flash)
and refuse to start, or set a fault, when it does not match. After editing an image offline, the checksums are
corrected before it is saved; which ranges, where each checksum is kept and how it is computed are described in a
small JSON file (``.nervsum``), one block each::

    [{"name": "Calibration", "start": "0x100", "end": "0x5FF", "store": "0xFFE",
      "algorithm": "sum16", "byte_order": "big", "form": "plain"}]

    blocks = load_blocks("demo_ecu.nervsum")
    check(image, blocks)          # [('Calibration', True, 0x1A2B, 0x1A2B)]: name, matches, stored, computed
    correct(image, blocks)        # writes the computed checksums; returns the names that changed

The algorithms: ``sum8``, ``sum16`` and ``sum32`` (the bytes added, kept to 8, 16 or 32 bits), ``sum16w`` and
``sum32w`` (16- or 32-bit words added, in *byte_order*), ``xor8`` (the bytes XORed), ``crc16`` (CCITT, initial
0xFFFF) and ``crc32`` (as zlib). *form*: ``plain`` keeps the result, ``complement`` its bits inverted, ``negate``
its two's complement (the range and the checksum then add up to zero). When the checksum lies inside its own
range, its bytes count as zero. The ECU maker's scheme is often secret; the descriptions come from the community
of each ECU, or from comparing images. Like the rest, this is for images you may change; it never removes a
protection on your behalf.
"""

from __future__ import annotations

import argparse
import binascii
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from nervus.core.errors import NervusError

ALGORITHMS = {"sum8": 1, "sum16": 2, "sum32": 4, "sum16w": 2, "sum32w": 4, "xor8": 1, "crc16": 2, "crc32": 4}
"""Algorithm -> the checksum's size in bytes."""
FORMS = ("plain", "complement", "negate")


class ChecksumError(NervusError):
    pass


@dataclass
class ChecksumBlock:
    name: str
    start: int
    end: int
    """The last address of the range (included)."""
    store: int
    """Where the checksum is kept."""
    algorithm: str = "sum16"
    byte_order: str = "big"
    form: str = "plain"

    def __post_init__(self) -> None:
        if self.algorithm not in ALGORITHMS:
            raise ChecksumError(f"{self.name}: the algorithm is one of {', '.join(ALGORITHMS)}, not {self.algorithm!r}")
        if self.form not in FORMS:
            raise ChecksumError(f"{self.name}: the form is one of {', '.join(FORMS)}, not {self.form!r}")
        if self.byte_order not in ("big", "little"):
            raise ChecksumError(f"{self.name}: the byte order is big or little")
        if self.end < self.start:
            raise ChecksumError(f"{self.name}: the range ends before it starts")

    @property
    def size(self) -> int:
        return ALGORITHMS[self.algorithm]

    def compute(self, image: Any) -> int:
        """The checksum of the range in *image* (a MemoryImage), the stored checksum's bytes counted as zero."""
        data = bytearray(image.read(self.start, self.end - self.start + 1))
        for k in range(self.size):  # the checksum inside its own range: counted as zero
            if self.start <= self.store + k <= self.end:
                data[self.store + k - self.start] = 0
        bits = 8 * self.size
        mask = (1 << bits) - 1
        alg = self.algorithm
        if alg in ("sum8", "sum16", "sum32"):
            value = sum(data) & mask
        elif alg in ("sum16w", "sum32w"):
            if len(data) % self.size:
                raise ChecksumError(f"{self.name}: the range is not a whole number of {self.size}-byte words")
            order: Any = self.byte_order
            value = sum(int.from_bytes(data[i : i + self.size], order)
                        for i in range(0, len(data), self.size)) & mask  # fmt: skip
        elif alg == "xor8":
            value = 0
            for b in data:
                value ^= b
        elif alg == "crc16":
            value = binascii.crc_hqx(bytes(data), 0xFFFF)
        else:
            value = binascii.crc32(bytes(data)) & 0xFFFFFFFF
        if self.form == "complement":
            value = ~value & mask
        elif self.form == "negate":
            value = (-value) & mask
        return value

    def stored(self, image: Any) -> int:
        order: Any = self.byte_order
        return int.from_bytes(image.read(self.store, self.size), order)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for key in ("start", "end", "store"):
            d[key] = f"0x{d[key]:X}"
        return d


def _int(value: Any, what: str) -> int:
    try:
        return int(value, 0) if isinstance(value, str) else int(value)
    except (TypeError, ValueError) as exc:
        raise ChecksumError(f"{what}: not a number ({value!r})") from exc


def parse_blocks(data: Any) -> list[ChecksumBlock]:
    """Checksum blocks from parsed JSON (a list of objects; see the module docs)."""
    if not isinstance(data, list):
        raise ChecksumError("a checksum file is a list of blocks")
    out = []
    for k, d in enumerate(data, 1):
        if not isinstance(d, dict):
            raise ChecksumError(f"block {k} is not an object")
        name = str(d.get("name") or f"block {k}")
        out.append(ChecksumBlock(name, _int(d.get("start"), f"{name}: start"), _int(d.get("end"), f"{name}: end"),
                                 _int(d.get("store"), f"{name}: store"), str(d.get("algorithm", "sum16")),
                                 str(d.get("byte_order", "big")), str(d.get("form", "plain"))))  # fmt: skip
    return out


def load_blocks(path: str | Path) -> list[ChecksumBlock]:
    """A ``.nervsum`` file (see the module docs)."""
    p = Path(path)
    try:
        return parse_blocks(json.loads(p.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise ChecksumError(f"{p.name}: not JSON ({exc})") from exc


def save_blocks(blocks: Sequence[ChecksumBlock], path: str | Path) -> Path:
    p = Path(path).with_suffix(".nervsum")
    p.write_text(json.dumps([b.to_dict() for b in blocks], indent=2) + "\n", encoding="utf-8")
    return p


def check(image: Any, blocks: Sequence[ChecksumBlock]) -> list[tuple[str, bool, int, int]]:
    """(name, whether it matches, stored, computed) of each block."""
    out = []
    for b in blocks:
        computed, stored = b.compute(image), b.stored(image)
        out.append((b.name, computed == stored, stored, computed))
    return out


def correct(image: Any, blocks: Sequence[ChecksumBlock]) -> list[str]:
    """Write each block's computed checksum into *image*, in order (a later block may cover an earlier one's
    checksum); returns the names of those that changed."""
    changed = []
    for b in blocks:
        value = b.compute(image)
        if value != b.stored(image):
            order: Any = b.byte_order
            image.write(b.store, value.to_bytes(b.size, order))
            changed.append(b.name)
    return changed


def _main(argv: Sequence[str] | None = None) -> int:
    from nervus.datasets import DataSetError, MemoryImage

    ap = argparse.ArgumentParser(prog="python -m nervus.image_checksums",
                                 description="Check or correct the checksums in an ECU's memory image")  # fmt: skip
    ap.add_argument("command", choices=("check", "correct"))
    ap.add_argument("image", help="the image (.hex, .s19, .bin)")
    ap.add_argument("blocks", help="the checksum description (.nervsum)")
    ap.add_argument("--out", help="correct: where to write the image (default: over it)")
    args = ap.parse_args(argv)
    try:
        image = MemoryImage.load(args.image)
        blocks = load_blocks(args.blocks)
        for name, ok, stored, computed in check(image, blocks):
            print(f"{name}: {'matches' if ok else 'WRONG'} (stored 0x{stored:X}, computed 0x{computed:X})")
        if args.command == "correct":
            changed = correct(image, blocks)
            out = image.save(args.out or args.image)
            print(f"corrected {', '.join(changed) or 'nothing'}; wrote {out}")
            return 0
        return 0 if all(ok for _n, ok, _s, _c in check(image, blocks)) else 1
    except (ChecksumError, DataSetError, OSError) as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(_main())
