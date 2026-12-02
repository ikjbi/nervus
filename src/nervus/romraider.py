"""RomRaider definitions (``ecu_defs.xml``): where the values, curves and maps of a car's ECU image are, for the
many cars (Subaru first) that have no A2L file. As with TunerPro definitions (:mod:`nervus.xdf`), they are turned
into an A2L description, so the Calibration window reads and edits a raw image (``.bin``) offline::

    roms = rom_list(Path("ecu_defs.xml").read_text())       # one file describes many ROMs
    a2l = load_romraider("ecu_defs.xml", image=MemoryImage.load("car.bin"))   # the ROM whose ID the image has

One definition file describes many ROMs. Each ROM says where its ID is in the image (``internalidaddress``) and
what it reads (``internalidstring``); with an *image*, the ROM it matches is chosen, else the one named by
*xmlid*, or the only one there is. A ROM may build on another (``base="..."``): its tables are those of the base,
with the addresses (and anything else) the ROM gives.

What is read: ``1D`` tables (a VALUE), ``2D`` (a CURVE) and ``3D`` (a MAP), with their address
(``storageaddress``), storage type (``uint8`` … ``int32``, ``float``), byte order (``endian``), the first scaling
(``expression`` in ``x``, its inverse ``to_byte``, the unit), the axes: read from the image where they have an
address, else the ``data`` of a static axis as fixed points, and ``swapxy`` (column order). Switches, ``bloblist``
tables and flipped tables (``flipx``, ``flipy``) are left out; the A2L text lists what was left out in a comment
at the top.

This is for reading and editing images; it never undoes emission or safety functions on your behalf.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from nervus.a2l import A2lFile
from nervus.core.errors import NervusError
from nervus.xdf import _Builder, _formula_range, _quote, parse_with_skipped

TYPES = {"uint8": "UBYTE", "int8": "SBYTE", "uint16": "UWORD", "int16": "SWORD", "uint32": "ULONG",
         "int32": "SLONG", "float": "FLOAT32_IEEE"}  # fmt: skip


class RomRaiderError(NervusError):
    pass


@dataclass
class RomInfo:
    xmlid: str
    id_address: int | None
    id_string: str
    make: str = ""
    model: str = ""
    year: str = ""
    base: str = ""
    tables: int = 0

    def label(self) -> str:
        car = " ".join(p for p in (self.make, self.model, self.year) if p)
        return f"{self.xmlid} ({car})" if car else self.xmlid


def _hex(text: str | None) -> int | None:
    if text is None or not text.strip():
        return None
    try:
        return int(text.strip().lower().removeprefix("0x"), 16)
    except ValueError:
        return None


def _romid(rom: Any, tag: str) -> str:
    found = rom.find(f"romid/{tag}")
    return (found.text or "").strip() if found is not None else ""


def _parse(text: str) -> Any:
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError as exc:
        raise RomRaiderError(f"not a RomRaider definition ({exc})") from exc
    if root.tag != "roms":
        raise RomRaiderError(f"not a RomRaider definition (it starts with <{root.tag}>, not <roms>)")
    return root


def _info(rom: Any) -> RomInfo:
    return RomInfo(_romid(rom, "xmlid"), _hex(_romid(rom, "internalidaddress")), _romid(rom, "internalidstring"),
                   _romid(rom, "make"), _romid(rom, "model"), _romid(rom, "year"), rom.get("base", ""),
                   len(rom.findall("table")))  # fmt: skip


def rom_list(text: str) -> list[RomInfo]:
    """The ROMs a definition file describes that an image can be (those with an ID in the image; the bases they
    build on are left out)."""
    return [info for info in map(_info, _parse(text).findall("rom")) if info.id_string]


def find_rom(roms: list[RomInfo], image: Any) -> RomInfo | None:
    """The ROM whose ID string is in the *image* (a MemoryImage) at its address, or None."""
    for info in roms:
        if info.id_address is None or not info.id_string:
            continue
        want = info.id_string.encode("latin-1", errors="replace")
        try:
            if image.read(info.id_address, len(want)) == want:
                return info
        except NervusError:  # the ID's address is outside the image: another ROM
            continue
    return None


# ---------------------------------------------------------------------- tables, with what they inherit


@dataclass
class _Table:
    attrs: dict[str, str]
    scaling: dict[str, str] | None
    axes: dict[str, _Table]
    data: list[str]

    def merged(self, other: Any) -> _Table:
        """This table with what the element *other* (the same table in a ROM built on this one) gives."""
        attrs = {**self.attrs, **other.attrib}
        scaling = next((dict(s.attrib) for s in other.findall("scaling")), None) or self.scaling
        axes = dict(self.axes)
        for child in other.findall("table"):
            key = _axis_key(child.get("type", ""))
            if key:
                axes[key] = axes[key].merged(child) if key in axes else _table(child)
        data = [(d.text or "").strip() for d in other.findall("data")] or self.data
        return _Table(attrs, scaling, axes, data)


def _axis_key(kind: str) -> str:
    kind = kind.lower()
    return "x" if "x axis" in kind else "y" if "y axis" in kind else ""


def _table(el: Any) -> _Table:
    return _Table({}, None, {}, []).merged(el)


def _tables(rom: Any, roms: dict[str, Any], seen: frozenset[str] = frozenset()) -> dict[str, _Table]:
    xmlid = _romid(rom, "xmlid")
    base_id = rom.get("base", "")
    out: dict[str, _Table] = {}
    if base_id:
        if base_id in seen or base_id not in roms:
            raise RomRaiderError(f"{xmlid}: its base {base_id!r} is " +
                                 ("built on itself" if base_id in seen else "not in the file"))  # fmt: skip
        out = _tables(roms[base_id], roms, seen | {xmlid})
    for el in rom.findall("table"):
        name = el.get("name", "")
        out[name] = out[name].merged(el) if name in out else _table(el)
    return out


# ---------------------------------------------------------------------- A2L text


def _expression(text: str) -> str:
    text = (text or "").strip()
    if not text or text.lower() == "x":
        return ""
    return re.sub(r"\bx\b", "X1", text.replace("^", "**"), flags=re.IGNORECASE)


class _Rom(_Builder):
    def storage(self, t: _Table, parent: _Table | None, what: str) -> tuple[int, str, str] | None:
        """(address, data type, byte order) of a table, or None (skipped, with why)."""
        address = _hex(t.attrs.get("storageaddress"))
        if address is None:
            self.skipped.append(f"{what}: no address")
            return None
        kind = t.attrs.get("storagetype") or (parent.attrs.get("storagetype") if parent else None) or "uint8"
        dtype = TYPES.get(kind.lower())
        if dtype is None:
            self.skipped.append(f"{what}: {kind} storage")
            return None
        endian = t.attrs.get("endian") or (parent.attrs.get("endian") if parent else None) or "big"
        return address, dtype, "MSB_LAST" if endian.lower() == "little" else "MSB_FIRST"

    def scaled(self, t: _Table, dtype: str) -> tuple[str, float, float]:
        """(compu method, lower, upper) of a table's first scaling."""
        s = t.scaling or {}
        formula = _expression(s.get("expression", ""))
        inverse = _expression(s.get("to_byte", "")) if formula else ""
        cm = self.conversion(formula, s.get("units", ""), inverse)
        lo, hi = _formula_range(dtype, formula)
        return cm, lo, hi

    def axis(self, table: str, ax: _Table | None, parent: _Table, letter: str, count: int) -> str | None:  # type: ignore[override]
        """An AXIS_DESCR: from the image (AXIS_PTS) or a static axis's data (fixed points)."""
        if ax is not None and ax.attrs.get("storageaddress"):
            found = self.storage(ax, parent, f"{table}, {letter} axis")
            if found is None:
                return None
            address, dtype, order = found
            cm, lo, hi = self.scaled(ax, dtype)
            pts = self.name(f"{table}_{letter}_axis")
            title = ax.attrs.get("name") or f"{table}: {letter} axis"
            self.lines.append(f"/begin AXIS_PTS {pts} {_quote(title)} 0x{address:X} NO_INPUT_QUANTITY "
                              f"{self.layout(dtype, axis=True)} 0 {cm} {count} {lo:.9g} {hi:.9g} BYTE_ORDER {order} "
                              "/end AXIS_PTS")  # fmt: skip
            return (f"/begin AXIS_DESCR COM_AXIS NO_INPUT_QUANTITY {cm} {count} {lo:.9g} {hi:.9g} "
                    f"AXIS_PTS_REF {pts} /end AXIS_DESCR")  # fmt: skip
        values: list[float] = []
        for d in ax.data if ax is not None else []:
            try:
                values.append(float(d))
            except ValueError:  # a label such as "1st": the axis is numbered instead
                values = []
                break
        values = values[:count] or [float(i) for i in range(count)]
        values += [values[-1] + i + 1 for i in range(count - len(values))]
        unit = (ax.scaling or {}).get("units", "") if ax is not None else ""
        cm = self.conversion("", unit) if unit else "NO_COMPU_METHOD"
        return (f"/begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {count} {min(values):.9g} {max(values):.9g} "
                f"/begin FIX_AXIS_PAR_LIST {' '.join(f'{v:.9g}' for v in values)} /end FIX_AXIS_PAR_LIST "
                "/end AXIS_DESCR")  # fmt: skip

    def add(self, title: str, t: _Table) -> None:
        kind = t.attrs.get("type", "").upper()
        if kind not in ("1D", "2D", "3D"):
            self.skipped.append(f"{title}: switches are not read" if kind == "SWITCH"
                                else f"{title}: a {t.attrs.get('type') or 'missing'} type")  # fmt: skip
            return
        if t.attrs.get("flipx", "").lower() == "true" or t.attrs.get("flipy", "").lower() == "true":
            self.skipped.append(f"{title}: a flipped table")
            return
        found = self.storage(t, None, title)
        if found is None:
            return
        address, dtype, order = found
        cm, lo, hi = self.scaled(t, dtype)
        head = f"{self.name(title)} {_quote(title)}"
        tail = f"{self.layout(dtype)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order}"

        def size(letter: str) -> int:
            ax = t.axes.get(letter)
            for src in (t, ax):
                text = src.attrs.get(f"size{letter}", "") if src is not None else ""
                if text.strip().isdigit():
                    return max(1, int(text))
            return max(1, len(ax.data)) if ax is not None else 1

        if kind == "1D":
            self.lines.append(f"/begin CHARACTERISTIC {head} VALUE 0x{address:X} {tail} /end CHARACTERISTIC")
            return
        if kind == "2D":
            letter = "y" if "y" in t.axes or t.attrs.get("sizey") else "x"
            n = size(letter)
            descr = self.axis(title, t.axes.get(letter), t, letter, n)
            if descr is not None:
                self.lines.append(
                    f"/begin CHARACTERISTIC {head} CURVE 0x{address:X} {tail} {descr} /end CHARACTERISTIC"
                )
            return
        nx, ny = size("x"), size("y")
        dx = self.axis(title, t.axes.get("x"), t, "x", nx)
        dy = self.axis(title, t.axes.get("y"), t, "y", ny)
        if dx is None or dy is None:
            return
        # RomRaider keeps a map row by row (x changing fastest), A2L's ROW_DIR; swapxy is column by column
        column = t.attrs.get("swapxy", "").lower() == "true"
        tail = f"{self.layout(dtype, column=column)} 0 {cm} {lo:.9g} {hi:.9g} BYTE_ORDER {order}"
        self.lines.append(f"/begin CHARACTERISTIC {head} MAP 0x{address:X} {tail} {dx} {dy} /end CHARACTERISTIC")


def romraider_to_a2l(text: str, xmlid: str | None = None, image: Any = None) -> str:
    """The A2L description of one ROM of a RomRaider definition's text (see the module docs): the ROM *image*
    matches, or the one called *xmlid*, or the only one."""
    root = _parse(text)
    roms = {_romid(r, "xmlid"): r for r in root.findall("rom")}
    infos = [i for i in map(_info, root.findall("rom")) if i.id_string]
    chosen: RomInfo | None = None
    if xmlid:
        if xmlid not in roms:
            raise RomRaiderError(f"the definition has no ROM {xmlid!r}")
        chosen = _info(roms[xmlid])
    elif image is not None:
        chosen = find_rom(infos, image)
        if chosen is None:
            raise RomRaiderError("none of the definition's ROMs has its ID in this image (" +
                                 ", ".join(i.xmlid for i in infos[:8]) + ("…" if len(infos) > 8 else "") + ")")  # fmt: skip
    elif len(infos) == 1:
        chosen = infos[0]
    else:
        raise RomRaiderError(f"the definition describes {len(infos)} ROMs: give the image, or which ROM")
    tables = _tables(roms[chosen.xmlid], roms)
    b = _Rom(0, False)
    for name, t in tables.items():
        b.add(name or "table", t)
    if not any(line.startswith("/begin CHARACTERISTIC") for line in b.lines):
        raise RomRaiderError(f"{chosen.xmlid}: the definition describes nothing Nervus can read" +
                             (f" ({'; '.join(b.skipped[:5])})" if b.skipped else ""))  # fmt: skip
    return b.document(f"the RomRaider definition of ROM {chosen.label()!r}", chosen.xmlid, False)


def is_romraider(path: str | Path) -> bool:
    """Whether a file is a RomRaider definition (an XML file that starts with ``<roms>``)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(4096)
    except OSError:
        return False
    return re.search(r"<roms[\s>]", head) is not None


def load_romraider(path: str | Path, image: Any = None, xmlid: str | None = None) -> A2lFile:
    """One ROM of a RomRaider definition file as an :class:`~nervus.a2l.A2lFile` (see the module docs);
    ``skipped`` lists what was left out."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_with_skipped(romraider_to_a2l(text, xmlid, image))
