"""Manufacturer PIDs: values a car's ECUs give beyond the standard OBD-II list (mode 22 and 21).

The standard (mode 01) PIDs stop at what emissions law asks for. The gear, the oil temperature, the battery's
state of charge, the soot in the particulate filter and much more are only in the makers' own data
identifiers, read with mode 22 (*read data by identifier*, two-byte identifiers) or mode 21 (one byte, older
cars), often from a particular ECU. Apps such as Torque and Car Scanner define them by a request, the ECU's
address and a formula over the answer's bytes; Nervus reads the same definitions::

    oil = CustomPid("oil_temp_22", 0x22, 0x1310, "A-40", "°C", header="7E0")
    oil.decode(bytes([130]))                       # 90.0
    pids = import_torque_csv("my_car.csv")         # Torque's custom PID export
    save_pids(pids, "my_car.nervpid")

**Formulas** use the answer's data bytes as ``A``, ``B``, ``C``, … (``AA``, ``AB``, … after ``Z``), with
``+ - * / // % **``, comparisons, parentheses and the functions ``signed(x)`` (a byte as -128 … 127),
``signed16(x)``, ``bit(x, n)``, ``abs``, ``min``, ``max`` and ``round``; Torque's ``{A:7}`` (bit 7 of ``A``)
and ``Signed(A)`` are understood too. A formula is never run as code: it is evaluated from its syntax.

Reading manufacturer PIDs is a read request like the standard ones. The identifiers and formulas differ for
every make and often every model year: they come from the community (forums, the apps' shared lists) or the
maker's documentation, so check a value against what the car shows before trusting it.
"""

from __future__ import annotations

import ast
import csv
import json
import math
import operator
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SUFFIX = ".nervpid"
MODES = (0x22, 0x21, 0x01)


@dataclass(frozen=True)
class CustomPid:
    """One manufacturer (or any) PID: request ``mode`` + ``pid`` to the ECU at ``header``, value = ``formula``."""

    name: str
    mode: int
    pid: int
    formula: str
    unit: str = ""
    header: str = ""
    """The CAN identifier the request is sent to (``7E0`` the engine, ``7E1`` the gearbox, ...); empty: the
    adapter's usual one (7DF, every emissions ECU)."""
    lo: float = 0.0
    hi: float = 100.0
    description: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z_][\w ()%/.\-]*", self.name):
            raise ValueError(f"a PID name needs letters, digits and _: {self.name!r}")
        if self.mode not in MODES:
            raise ValueError(f"mode {self.mode:02X}: only 22, 21 and 01 are read")
        if self.header and not re.fullmatch(r"[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8}", self.header):
            raise ValueError(f"the header {self.header!r} is not a CAN identifier (3, 6 or 8 hex digits)")
        compile_formula(self.formula)  # raises ValueError for a formula that cannot be evaluated

    @property
    def pid_bytes(self) -> int:
        return 2 if self.mode == 0x22 else 1

    @property
    def request(self) -> str:
        """The request as the adapter sends it: ``221310``."""
        return f"{self.mode:02X}{self.pid:0{2 * self.pid_bytes}X}"

    @property
    def reply_prefix(self) -> bytes:
        """The first bytes of a positive answer: ``62 13 10``."""
        return bytes([0x40 + self.mode]) + self.pid.to_bytes(self.pid_bytes, "big")

    def decode(self, data: bytes) -> float:
        """The value from the answer's data bytes (after the reply prefix); NaN if the formula needs more bytes."""
        try:
            return float(compile_formula(self.formula)(data))
        except (IndexError, ZeroDivisionError, OverflowError, ValueError):
            return math.nan

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CustomPid:
        return cls(str(d["name"]), int(d["mode"]), int(d["pid"]), str(d["formula"]), str(d.get("unit", "")),
                   str(d.get("header", "")), float(d.get("lo", 0.0)), float(d.get("hi", 100.0)),
                   str(d.get("description", "")))  # fmt: skip


# ---------------------------------------------------------------------------------------------- formulas

_BINARY: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
}
_COMPARE: dict[type, Callable[[Any, Any], Any]] = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "signed": lambda x: x - 256 if x >= 128 else x,
    "signed16": lambda x: x - 65536 if x >= 32768 else x,
    "bit": lambda x, n: (int(x) >> int(n)) & 1,
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
}


def _byte_index(name: str) -> int | None:
    """``A`` → 0, ``Z`` → 25, ``AA`` → 26, ``AZ`` → 51 (Torque's names of the data bytes), and on: ``BA`` → 52 …
    ``ZZ`` → 701 (long answers, e.g. of service 21)."""
    if re.fullmatch(r"[A-Z]", name):
        return ord(name) - ord("A")
    if re.fullmatch(r"[A-Z][A-Z]", name):
        return 26 * (ord(name[0]) - ord("A") + 1) + ord(name[1]) - ord("A")
    return None


def byte_name(index: int) -> str:
    """The name of data byte *index* in a formula: 0 → ``A``, 26 → ``AA``, 52 → ``BA`` (see :func:`_byte_index`)."""
    if not 0 <= index < 702:
        raise ValueError(f"byte {index} has no name (bytes 0 to 701)")
    if index < 26:
        return chr(ord("A") + index)
    return chr(ord("A") + index // 26 - 1) + chr(ord("A") + index % 26)


_CACHE: dict[str, Callable[[bytes], float]] = {}


def compile_formula(formula: str) -> Callable[[bytes], float]:
    """A function of the data bytes for a formula such as ``(A*256+B)/10``. Raises ValueError if it is not
    one (only numbers, byte names, operators and the functions listed in the module docs are allowed)."""
    if formula in _CACHE:
        return _CACHE[formula]
    text = re.sub(r"\{([A-Z]{1,2}):(\d+)\}", r"bit(\1, \2)", formula.strip())  # Torque's {A:7}
    text = re.sub(r"\bSigned\(", "signed(", text)
    if not text:
        raise ValueError("an empty formula")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"not a formula: {formula!r}") from exc

    def check(node: ast.AST) -> None:
        if isinstance(node, ast.Expression):
            check(node.body)
        elif isinstance(node, ast.Constant):
            if not isinstance(node.value, int | float) or isinstance(node.value, bool):
                raise ValueError(f"only numbers in a formula: {formula!r}")
        elif isinstance(node, ast.Name):
            if _byte_index(node.id) is None:
                raise ValueError(f"unknown name {node.id!r} in {formula!r}: the data bytes are A, B, C, …")
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in _BINARY:
                raise ValueError(f"operator not allowed in {formula!r}")
            check(node.left)
            check(node.right)
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, ast.USub | ast.UAdd):
                raise ValueError(f"operator not allowed in {formula!r}")
            check(node.operand)
        elif isinstance(node, ast.Compare):
            if any(type(o) not in _COMPARE for o in node.ops):
                raise ValueError(f"comparison not allowed in {formula!r}")
            check(node.left)
            for c in node.comparators:
                check(c)
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS or node.keywords:
                raise ValueError(f"unknown function in {formula!r}; allowed: {', '.join(_FUNCTIONS)}")
            for a in node.args:
                check(a)
        else:
            raise ValueError(f"not allowed in a formula: {formula!r}")

    check(tree)

    def value(node: ast.AST, data: bytes) -> Any:
        if isinstance(node, ast.Expression):
            return value(node.body, data)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return data[_byte_index(node.id)]  # type: ignore[index]
        if isinstance(node, ast.BinOp):
            right = value(node.right, data)
            if isinstance(node.op, ast.Pow) and abs(right) > 64:
                raise OverflowError("exponent too large")
            if isinstance(node.op, ast.LShift | ast.RShift) and not 0 <= right <= 64:
                raise OverflowError("shift count must be 0 to 64")
            return _BINARY[type(node.op)](value(node.left, data), right)
        if isinstance(node, ast.UnaryOp):
            v = value(node.operand, data)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.Compare):
            left = value(node.left, data)
            for op, c in zip(node.ops, node.comparators, strict=True):
                right = value(c, data)
                if not _COMPARE[type(op)](left, right):
                    return 0
                left = right
            return 1
        if isinstance(node, ast.Call):
            assert isinstance(node.func, ast.Name)
            return _FUNCTIONS[node.func.id](*(value(a, data) for a in node.args))
        raise ValueError("not allowed")

    def run(data: bytes) -> float:
        return float(value(tree, bytes(data)))

    _CACHE[formula] = run
    return run


def bytes_needed(formula: str) -> int:
    """How many data bytes a formula reads (the highest byte name it uses, plus one)."""
    text = re.sub(r"\{([A-Z]{1,2}):\d+\}", r"\1", formula)
    found = [_byte_index(m) for m in re.findall(r"\b[A-Z]{1,2}\b", text)]
    return max((k for k in found if k is not None), default=-1) + 1


# ---------------------------------------------------------------------------------------------- answers


def parse_reply(text: str, pid: CustomPid) -> bytes | None:
    """The data bytes after ``62 13 10`` in an adapter's reply (one frame or several, from any ECU that
    answered); None for no answer or a negative one (``7F 22 31``: not supported)."""
    from nervus.obd import _responses

    prefix = pid.reply_prefix
    for r in _responses(text):
        if r[: len(prefix)] == prefix:
            return bytes(r[len(prefix) :])
    return None


# ---------------------------------------------------------------------------------------------- files


def _number(text: str, default: float) -> float:
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return default


def import_torque_csv(path: str | Path) -> list[CustomPid]:
    """The PIDs of a Torque custom PID file (``Name,ShortName,ModeAndPID,Equation,Min Value,Max Value,Units,
    Header``); the same columns are what many shared lists use. Lines that are not a mode 22, 21 or 01 PID are
    skipped; names are made unique."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.reader(text.splitlines()))
    out: list[CustomPid] = []
    taken: set[str] = set()
    for row in rows:
        cells = [c.strip() for c in row]
        if (
            len(cells) < 4
            or not cells[0]
            or cells[0].startswith("#")
            or cells[2].lower() in ("modeandpid", "mode and pid")
        ):
            continue
        code = cells[2].lower().removeprefix("0x")
        try:
            mode = int(code[:2], 16)
            pid = int(code[2:], 16)
        except ValueError:
            continue
        if mode not in MODES or not code[2:]:
            continue
        name = re.sub(r"[^\w ()%/.\-]", "_", cells[1] or cells[0]).strip() or f"pid_{code}"
        if not re.match(r"[A-Za-z_]", name):
            name = "_" + name
        base, k = name, 2
        while name in taken:
            name, k = f"{base}_{k}", k + 1
        lo = _number(cells[4], 0.0) if len(cells) > 4 else 0.0
        hi = _number(cells[5], 100.0) if len(cells) > 5 else 100.0
        header = cells[7].lower().removeprefix("0x").upper() if len(cells) > 7 else ""
        try:
            out.append(CustomPid(name, mode, pid, cells[3], cells[6] if len(cells) > 6 else "", header,
                                 lo, hi, cells[0]))  # fmt: skip
        except ValueError:
            continue  # a formula Nervus cannot evaluate: left out
        taken.add(name)
    return out


def export_torque_csv(pids: Iterable[CustomPid], path: str | Path) -> Path:
    """The PIDs as a Torque custom PID file (to load them in the app on a phone, too)."""
    p = Path(path)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Name", "ShortName", "ModeAndPID", "Equation", "Min Value", "Max Value", "Units", "Header"])
        for c in pids:
            w.writerow([c.description or c.name, c.name, f"0x{c.request}", c.formula, f"{c.lo:g}", f"{c.hi:g}",
                        c.unit, c.header])  # fmt: skip
    return p


def save_pids(pids: Iterable[CustomPid], path: str | Path) -> Path:
    p = Path(path)
    if p.suffix != SUFFIX:
        p = p.with_suffix(SUFFIX)
    data = {"format": "nervus-pids", "schema_version": 1, "pids": [c.to_dict() for c in pids]}
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def load_pids(path: str | Path) -> list[CustomPid]:
    """PIDs from a ``.nervpid`` file, or a Torque CSV file (by its suffix)."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return import_torque_csv(p)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("format") != "nervus-pids":
            raise ValueError("not a Nervus PID file")
        return [CustomPid.from_dict(d) for d in data.get("pids", [])]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError(f"{path}: not a Nervus PID file ({exc})") from exc
