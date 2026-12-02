"""TunerPro XDF definitions: where the values, curves and maps of a car's ECU image are, for the many cars that
have no A2L file. They are turned into an A2L description, so the Calibration window reads and edits the image
offline (*Offline: a memory image*, with a ``.bin`` file) as it does with an A2L file::

    a2l = load_xdf("ecu.xdf")                 # an A2lFile, as load_a2l gives
    Path("ecu.a2l").write_text(xdf_to_a2l(Path("ecu.xdf").read_text()))  # or kept as an A2L file

What is read: the constants (``XDFCONSTANT``: VALUE) and tables (``XDFTABLE``: a CURVE with one row or one column,
else a MAP), with their address (``EMBEDDEDDATA``; the header's ``BASEOFFSET`` added or subtracted), the element
size, signed, LSB first, floating point and column order (``mmedtypeflags`` 0x01, 0x02, 0x10000, 0x04), the
formula (``MATH``: ``X*0.75-40``), the unit, the range, and the axes: read from the image where they have an
address, else the axis labels as fixed points. Flags (``XDFFLAG``), patches and tables with gaps between their
elements (strides) are left out; :func:`xdf_to_a2l` lists what was left out in a comment at the top.

This is for reading and editing images; it never undoes emission or safety functions on your behalf.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from nervus.a2l import A2lFile, parse_a2l
from nervus.core.errors import NervusError

SIGNED, LSB_FIRST, COLUMN_MAJOR, FLOAT = 0x01, 0x02, 0x04, 0x10000


class XdfError(NervusError):
    pass


def _int(text: str | None, default: int = 0) -> int:
    if text is None or not text.strip():
        return default
    text = text.strip()
    try:
        return int(text, 16) if text.lower().startswith("0x") else int(float(text))
    except ValueError:
        return default


def _num(text: str | None, default: float | None = None) -> float | None:
    try:
        return float(text) if text is not None and text.strip() else default
    except ValueError:
        return default


def _text(el: Any, tag: str) -> str:
    found = el.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _datatype(bits: int, flags: int) -> str | None:
    if flags & FLOAT:
        return {32: "FLOAT32_IEEE", 64: "FLOAT64_IEEE"}.get(bits)
    signed = bool(flags & SIGNED)
    return {8: "SBYTE" if signed else "UBYTE", 16: "SWORD" if signed else "UWORD",
            32: "SLONG" if signed else "ULONG"}.get(bits)  # fmt: skip


def _raw_range(dtype: str) -> tuple[float, float]:
    return {"UBYTE": (0, 255), "SBYTE": (-128, 127), "UWORD": (0, 65535), "SWORD": (-32768, 32767),
            "ULONG": (0, 4294967295), "SLONG": (-2147483648, 2147483647)}.get(dtype, (-1e30, 1e30))  # fmt: skip


def _formula_range(dtype: str, formula: str) -> tuple[float, float]:
    """The physical range of a data type's raw values through *formula* (A2L FORM syntax), or the raw range."""
    lo, hi = _raw_range(dtype)
    if formula:
        from nervus.a2l import _formula as evaluate

        try:
            ends = [evaluate(formula, float(lo), "range"), evaluate(formula, float(hi), "range")]
            if all(math.isfinite(e) for e in ends):
                return min(ends), max(ends)
        except Exception:  # a formula that cannot be evaluated at the ends: the raw range
            return lo, hi
    return lo, hi


def _formula(el: Any) -> str:
    """The element's MATH equation in A2L FORM syntax (X1 for the raw value), or "" for none / plain X."""
    math = el.find("MATH")
    equation = (math.get("equation", "") if math is not None else "").strip()
    if not equation or equation.upper() == "X":
        return ""
    return re.sub(r"\bX\b", "X1", equation.replace("^", "**"), flags=re.IGNORECASE)


class _Builder:
    def __init__(self, base: int, lsb_default: bool) -> None:
        self.base, self.lsb_default = base, lsb_default
        self.lines: list[str] = []
        self.compu: dict[tuple[str, str, str], str] = {}
        self.layouts: dict[str, str] = {}
        self.names: set[str] = set()
        self.skipped: list[str] = []

    def name(self, title: str) -> str:
        base = re.sub(r"\W+", "_", title).strip("_") or "unnamed"
        if base[0].isdigit():
            base = "_" + base
        name, k = base, 2
        while name in self.names:
            name, k = f"{base}_{k}", k + 1
        self.names.add(name)
        return name

    def conversion(self, formula: str, unit: str, inverse: str = "") -> str:
        if not formula and not unit:
            return "NO_COMPU_METHOD"
        key = (formula, unit, inverse)
        if key not in self.compu:
            name = f"CM_{len(self.compu) + 1}"
            self.compu[key] = name
            inv = f" FORMULA_INV {_quote(inverse)}" if inverse else ""
            body = f"/begin FORMULA {_quote(formula)}{inv} /end FORMULA" if formula else "1 0"
            kind = "FORM" if formula else "LINEAR"
            coeffs = " COEFFS_LINEAR 1 0" if not formula else ""
            self.lines.append(f"/begin COMPU_METHOD {name} \"\" {kind} \"%.6g\" {_quote(unit)}"
                              f"{' ' + body if formula else coeffs} /end COMPU_METHOD")  # fmt: skip
        return self.compu[key]

    def layout(self, dtype: str, column: bool = False, axis: bool = False) -> str:
        name = f"RL_{'AX_' if axis else ''}{dtype}{'_COL' if column else ''}"
        if name not in self.layouts:
            item = (f"AXIS_PTS_X 1 {dtype} INDEX_INCR DIRECT" if axis
                    else f"FNC_VALUES 1 {dtype} {'COLUMN_DIR' if column else 'ROW_DIR'} DIRECT")  # fmt: skip
            self.layouts[name] = f"/begin RECORD_LAYOUT {name} {item} /end RECORD_LAYOUT"
        return name

    def document(self, source: str, title: str, lsb: bool) -> str:
        """The A2L text of what was built: *source* and what was left out in a comment at the top."""
        note = "".join(f"\n   left out: {s}" for s in self.skipped)
        module = re.sub(r"\W+", "_", title).strip("_") or "ECU"
        if module[0].isdigit():
            module = "_" + module
        body = "\n".join([*self.layouts.values(), *self.lines])
        return (
            f"/* {f'From {source} by Nervus.{note}'.replace('*/', '* /')} */\nASAP2_VERSION 1 71\n"
            f'/begin PROJECT {module} ""\n/begin MODULE {module} {_quote(title)}\n'
            f'/begin MOD_COMMON "" BYTE_ORDER {"MSB_LAST" if lsb else "MSB_FIRST"} /end MOD_COMMON\n'
            f"{body}\n/end MODULE\n/end PROJECT\n"
        )

    def data(self, el: Any, what: str) -> tuple[int, str, int, str] | None:
        """(address, data type, flags, byte order) of an element's EMBEDDEDDATA, or None (skipped, with why)."""
        emb = el.find("EMBEDDEDDATA")
        if emb is None or emb.get("mmedaddress") is None:
            self.skipped.append(f"{what}: no address")
            return None
        flags = _int(emb.get("mmedtypeflags"), LSB_FIRST if self.lsb_default else 0)
        bits = _int(emb.get("mmedelementsizebits"), 8)
        if _int(emb.get("mmedmajorstridebits")) or _int(emb.get("mmedminorstridebits")):
            self.skipped.append(f"{what}: gaps between the elements (strides)")
            return None
        dtype = _datatype(bits, flags)
        if dtype is None:
            self.skipped.append(f"{what}: {bits}-bit elements")
            return None
        return self.base + _int(emb.get("mmedaddress")), dtype, flags, "MSB_LAST" if flags & LSB_FIRST else "MSB_FIRST"

    def limits(self, el: Any, dtype: str, formula: str) -> tuple[float, float]:
        low, high = _num(_text(el, "rangelow")), _num(_text(el, "rangehigh"))
        if low is not None and high is not None and low < high:
            return low, high
        return _formula_range(dtype, formula)

    def constant(self, el: Any) -> None:
        title = _text(el, "title") or "constant"
        found = self.data(el, title)
        if found is None:
            return
        address, dtype, _flags, order = found
        formula = _formula(el)
        cm = self.conversion(formula, _text(el, "units"))
        lo, hi = self.limits(el, dtype, formula)
        self.lines.append(f"/begin CHARACTERISTIC {self.name(title)} {_quote(title)} VALUE 0x{address:X} "
                          f"{self.layout(dtype)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order} /end CHARACTERISTIC")  # fmt: skip

    def axis(self, table: str, ax: Any, letter: str, count: int) -> str | None:
        """An AXIS_DESCR of a table's axis: from the image (AXIS_PTS) or its labels (fixed points)."""
        formula = _formula(ax)
        unit = _text(ax, "units")
        emb = ax.find("EMBEDDEDDATA")
        if emb is not None and emb.get("mmedaddress"):
            found = self.data(ax, f"{table}, axis {letter}")
            if found is None:
                return None
            address, dtype, _flags, order = found
            cm = self.conversion(formula, unit)
            lo, hi = self.limits(ax, dtype, formula)
            pts = self.name(f"{table}_{letter}_axis")
            self.lines.append(f"/begin AXIS_PTS {pts} {_quote(f'{table}: {letter} axis')} 0x{address:X} NO_INPUT_QUANTITY "
                              f"{self.layout(dtype, axis=True)} 0 {cm} {count} {lo:.9g} {hi:.9g} BYTE_ORDER {order} "
                              "/end AXIS_PTS")  # fmt: skip
            return (f"/begin AXIS_DESCR COM_AXIS NO_INPUT_QUANTITY {cm} {count} {lo:.9g} {hi:.9g} "
                    f"AXIS_PTS_REF {pts} /end AXIS_DESCR")  # fmt: skip
        labels = sorted(((_int(lb.get("index")), _num(lb.get("value"), 0.0) or 0.0)
                         for lb in ax.findall("LABEL")), key=lambda p: p[0])  # fmt: skip
        values = [v for _i, v in labels][:count] or [float(i) for i in range(count)]
        values += [values[-1] + i + 1 for i in range(count - len(values))]
        cm = self.conversion("", unit) if unit else "NO_COMPU_METHOD"
        return (f"/begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {count} {min(values):.9g} {max(values):.9g} "
                f"/begin FIX_AXIS_PAR_LIST {' '.join(f'{v:.9g}' for v in values)} /end FIX_AXIS_PAR_LIST "
                "/end AXIS_DESCR")  # fmt: skip

    def table(self, el: Any) -> None:
        title = _text(el, "title") or "table"
        axes = {ax.get("id", ""): ax for ax in el.findall("XDFAXIS")}
        z = axes.get("z")
        if z is None:
            self.skipped.append(f"{title}: no values (z axis)")
            return
        found = self.data(z, title)
        if found is None:
            return
        address, dtype, flags, order = found
        emb = z.find("EMBEDDEDDATA")
        rows = max(1, _int(emb.get("mmedrowcount"), 1))
        cols = max(1, _int(emb.get("mmedcolcount"), 1))
        x, y = axes.get("x"), axes.get("y")
        cols = max(cols, _int(_text(x, "indexcount"), 1) if x is not None and rows * cols == 1 else 1)
        formula = _formula(z)
        cm = self.conversion(formula, _text(z, "units"))
        lo, hi = self.limits(z, dtype, formula)
        name = self.name(title)
        column = bool(flags & COLUMN_MAJOR)
        if rows == 1 and cols == 1:
            self.lines.append(f"/begin CHARACTERISTIC {name} {_quote(title)} VALUE 0x{address:X} "
                              f"{self.layout(dtype)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order} /end CHARACTERISTIC")  # fmt: skip
            return
        if rows == 1 or cols == 1:  # a curve: along x (one row) or along y (one column)
            along, n = (x, cols) if rows == 1 else (y, rows)
            descr = self.axis(title, along, "x" if rows == 1 else "y", n) if along is not None else None
            if descr is None:
                descr = self.axis(title, ElementTree.Element("XDFAXIS"), "x", n)
            self.lines.append(f"/begin CHARACTERISTIC {name} {_quote(title)} CURVE 0x{address:X} "
                              f"{self.layout(dtype)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order} {descr} "
                              "/end CHARACTERISTIC")  # fmt: skip
            return
        dx = self.axis(title, x if x is not None else ElementTree.Element("XDFAXIS"), "x", cols)
        dy = self.axis(title, y if y is not None else ElementTree.Element("XDFAXIS"), "y", rows)
        if dx is None or dy is None:
            return
        # TunerPro keeps a map row by row (x changing fastest), A2L calls that ROW_DIR; column order is COLUMN_DIR
        self.lines.append(f"/begin CHARACTERISTIC {name} {_quote(title)} MAP 0x{address:X} "
                          f"{self.layout(dtype, column=column)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order} "
                          f"{dx} {dy} /end CHARACTERISTIC")  # fmt: skip


def xdf_to_a2l(text: str, name: str = "XDF") -> str:
    """The A2L description of an XDF file's text (see the module docs)."""
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise XdfError(f"not an XDF file ({exc})") from exc
    if root.tag != "XDFFORMAT":
        raise XdfError(f"not an XDF file (it starts with <{root.tag}>, not <XDFFORMAT>)")
    header = root.find("XDFHEADER")
    base = 0
    lsb = False
    title = name
    if header is not None:
        title = _text(header, "deftitle") or name
        off = header.find("BASEOFFSET")
        if off is not None:
            base = _int(off.get("offset"))
            if off.get("subtract", "0") not in ("0", ""):
                base = -base
        defaults = header.find("DEFAULTS")
        if defaults is not None:
            lsb = defaults.get("lsbfirst", "0") not in ("0", "")
    b = _Builder(base, lsb)
    for el in root.findall("XDFCONSTANT"):
        b.constant(el)
    for el in root.findall("XDFTABLE"):
        b.table(el)
    b.skipped += [f"{_text(f, 'title') or 'a flag'}: flags are not read" for f in root.findall("XDFFLAG")]
    if not any(line.startswith("/begin CHARACTERISTIC") for line in b.lines):
        raise XdfError("the XDF file describes nothing Nervus can read" +
                       (f" ({'; '.join(b.skipped[:5])})" if b.skipped else ""))  # fmt: skip
    return b.document(f"the TunerPro definition {title!r}", title, lsb)


def load_xdf(path: str | Path) -> A2lFile:
    """An XDF file as an :class:`~nervus.a2l.A2lFile` (see the module docs); ``skipped`` lists what was left out."""
    p = Path(path)
    text = xdf_to_a2l(p.read_text(encoding="utf-8", errors="replace"), p.stem)
    return parse_with_skipped(text)


def parse_with_skipped(text: str) -> A2lFile:
    """The A2L text built from a tuning tool's definition, parsed; ``skipped`` lists what was left out."""
    a2l = parse_a2l(text)
    a2l.skipped = [line.strip()[len("left out: "):] for line in text.split("*/", 1)[0].splitlines()  # type: ignore[attr-defined]
                   if line.strip().startswith("left out: ")]  # fmt: skip
    return a2l
