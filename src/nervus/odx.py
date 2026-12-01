"""ODX (ISO 22901, ASAM MCD-2 D): the diagnostic description of an ECU, from its ``.odx`` / ``.odx-d`` file or a
``.pdx`` package (a zip of ODX files), so the Diagnostics window shows data and trouble codes by name::

    odx = load_odx("EngineECU.pdx")
    odx.dids[0xF40C].name                     # 'Engine speed'
    odx.dids[0xF40C].decode(b"\\x1f\\x40")      # [('Engine speed', 2000.0, 'rpm')]
    odx.dtcs[0x010100].text                   # 'Mass air flow circuit'

Only what a tester needs is read: the trouble codes (``DTC``: trouble code, display code, text) and the
read-data services (0x22: the identifier, the service's name, and each value of the answer with its byte position,
length, data type, conversion (identical, linear, rational, text table) and unit). References between files of a
package (``ID-REF``) are followed. Opening an ODX file never runs code: it is XML, read as data.
"""

from __future__ import annotations

import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from nervus.core.errors import NervusError

_READ_DID = 0x22


class OdxError(NervusError):
    pass


@dataclass
class OdxValue:
    name: str
    byte: int
    """The byte position in the data after the identifier (0 is the first data byte)."""
    bits: int = 8
    bit: int = 0
    base: str = "A_UINT32"
    factor: float = 1.0
    offset: float = 0.0
    denominator: float = 1.0
    texts: dict[int, str] = field(default_factory=dict)
    unit: str = ""
    big_endian: bool = True

    def decode(self, data: bytes) -> float | str | None:
        if self.base in ("A_ASCIISTRING", "A_UTF8STRING", "A_BYTEFIELD", "A_UNICODE2STRING"):
            n = max(1, self.bits // 8) if self.bits else len(data) - self.byte
            chunk = data[self.byte : self.byte + n]
            if self.base == "A_BYTEFIELD":
                return chunk.hex(" ").upper()
            return chunk.decode("utf-16-be" if self.base == "A_UNICODE2STRING" else "latin-1", "replace").strip("\0 ")
        n = (self.bit + self.bits + 7) // 8
        chunk = data[self.byte : self.byte + n]
        if len(chunk) < n:
            return None
        if self.base == "A_FLOAT32" and self.bits == 32:
            raw: float = struct.unpack(">f" if self.big_endian else "<f", chunk)[0]
        elif self.base == "A_FLOAT64" and self.bits == 64:
            raw = struct.unpack(">d" if self.big_endian else "<d", chunk)[0]
        else:
            whole = int.from_bytes(chunk, "big" if self.big_endian else "little")
            value = (whole >> self.bit) & ((1 << self.bits) - 1)
            if self.base == "A_INT32" and value >> (self.bits - 1):
                value -= 1 << self.bits
            if self.texts:
                return self.texts.get(value, str(value))
            raw = value
        return (raw * self.factor + self.offset) / (self.denominator or 1.0)


@dataclass
class OdxDid:
    did: int
    name: str
    values: list[OdxValue] = field(default_factory=list)

    def decode(self, data: bytes) -> list[tuple[str, float | str | None, str]]:
        """Each value of an answer's data (the bytes after the identifier): (name, value or text, unit)."""
        return [(v.name, v.decode(data), v.unit) for v in self.values]

    def text(self, data: bytes) -> str:
        parts = []
        for name, value, unit in self.decode(data):
            if value is None:
                continue
            shown = f"{value:.6g}" if isinstance(value, float) else str(value)
            parts.append((f"{name} = " if len(self.values) > 1 else "") + shown + (f" {unit}" if unit else ""))
        return ", ".join(parts)


@dataclass
class OdxDtc:
    code: int
    display: str
    text: str


@dataclass
class OdxDatabase:
    name: str = ""
    dids: dict[int, OdxDid] = field(default_factory=dict)
    dtcs: dict[int, OdxDtc] = field(default_factory=dict)
    """By the 3-byte UDS code (the trouble code with its failure type byte)."""
    routines: dict[int, str] = field(default_factory=dict)
    """Routine identifier (service 0x31) -> its name."""

    def dtc_text(self, raw: int) -> str:
        found = self.dtcs.get(raw) or self.dtcs.get(raw & 0xFFFF00)
        return found.text if found is not None else ""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: Any, name: str) -> Any:
    return next((c for c in el if _local(c.tag) == name), None)


def _text(el: Any, name: str, default: str = "") -> str:
    c = _child(el, name)
    return (c.text or "").strip() if c is not None and c.text else default


def _all(root: Any, name: str) -> list[Any]:
    return [e for e in root.iter() if _local(e.tag) == name]


def _int(text: str) -> int | None:
    text = text.strip()
    try:
        return int(text, 16) if text.lower().startswith("0x") else int(float(text))
    except ValueError:
        return None


def _roots(path: Path) -> list[Any]:
    if path.suffix.lower() == ".pdx":
        try:
            with zipfile.ZipFile(path) as z:
                names = [n for n in z.namelist() if n.lower().endswith((".odx", ".odx-d", ".odx-c", ".odx-v",
                                                                         ".odx-f", ".odx-cs", ".odx-e"))]  # fmt: skip
                return [ElementTree.fromstring(z.read(n)) for n in names]
        except (zipfile.BadZipFile, ElementTree.ParseError) as exc:
            raise OdxError(f"{path.name}: not a PDX package ({exc})") from exc
    try:
        return [ElementTree.parse(path).getroot()]
    except ElementTree.ParseError as exc:
        raise OdxError(f"{path.name}: not ODX ({exc})") from exc


def load_odx(path: str | Path) -> OdxDatabase:
    """The data identifiers and trouble codes of an ODX file or PDX package (see the module docs)."""
    p = Path(path)
    roots = _roots(p)
    if not roots:
        raise OdxError(f"{p.name}: no ODX files in it")
    by_id: dict[str, Any] = {}
    for root in roots:
        for el in root.iter():
            ident = el.get("ID")
            if ident:
                by_id[ident] = el

    def ref(el: Any, name: str) -> Any:
        r = _child(el, name)
        return by_id.get(r.get("ID-REF", "")) if r is not None else None

    db = OdxDatabase(name=next((_text(e, "SHORT-NAME") for r in roots for e in _all(r, "BASE-VARIANT")), "")
                     or next((_text(e, "SHORT-NAME") for r in roots for e in _all(r, "ECU-VARIANT")), ""))  # fmt: skip
    for root in roots:
        for dtc in _all(root, "DTC"):
            code = _int(_text(dtc, "TROUBLE-CODE"))
            if code is None:
                continue
            db.dtcs[code] = OdxDtc(
                code, _text(dtc, "DISPLAY-TROUBLE-CODE"), _text(dtc, "TEXT") or _text(dtc, "SHORT-NAME")
            )
    units: dict[str, str] = {}
    for root in roots:
        for unit in _all(root, "UNIT"):
            if unit.get("ID"):
                units[unit.get("ID")] = _text(unit, "DISPLAY-NAME") or _text(unit, "SHORT-NAME")

    def value_of(param: Any) -> OdxValue | None:
        dop = ref(param, "DOP-REF")
        if dop is None:
            return None
        byte = _int(_text(param, "BYTE-POSITION", "0")) or 0
        coded = _child(dop, "DIAG-CODED-TYPE")
        v = OdxValue(_text(param, "LONG-NAME") or _text(param, "SHORT-NAME") or _text(dop, "SHORT-NAME"), byte - 3,
                     bit=_int(_text(param, "BIT-POSITION", "0")) or 0)  # fmt: skip
        if coded is not None:
            v.base = coded.get("BASE-DATA-TYPE", "A_UINT32")
            v.bits = _int(_text(coded, "BIT-LENGTH", "0")) or (0 if "STRING" in v.base or "BYTEFIELD" in v.base else 8)
            v.big_endian = coded.get("IS-HIGHLOW-BYTE-ORDER", "true") != "false"
            if not v.bits and "MAX-LENGTH" in {_local(c.tag) for c in coded}:
                v.bits = 8 * (_int(_text(coded, "MAX-LENGTH")) or 0)
        unit_ref = _child(dop, "UNIT-REF")
        if unit_ref is not None:
            v.unit = units.get(unit_ref.get("ID-REF", ""), "")
        compu = _child(dop, "COMPU-METHOD")
        if compu is not None:
            category = _text(compu, "CATEGORY")
            scales = _all(compu, "COMPU-SCALE")
            if category == "TEXTTABLE":
                for sc in scales:
                    low = _int(_text(sc, "LOWER-LIMIT"))
                    const = _child(sc, "COMPU-CONST")
                    if low is not None and const is not None:
                        v.texts[low] = _text(const, "VT")
            elif category in ("LINEAR", "SCALE-LINEAR") and scales:
                coeffs = _child(scales[0], "COMPU-RATIONAL-COEFFS")
                if coeffs is not None:
                    num_el = _child(coeffs, "COMPU-NUMERATOR")
                    num = [float(c.text or 0) for c in _all(num_el, "V")] if num_el is not None else []
                    den_el = _child(coeffs, "COMPU-DENOMINATOR")
                    den = [float(c.text or 1) for c in _all(den_el, "V")] if den_el is not None else [1.0]
                    if len(num) >= 2:
                        v.offset, v.factor = num[0], num[1]
                    elif num:
                        v.offset = num[0]
                    v.denominator = den[0] if den else 1.0
        return v

    for root in roots:
        for service in _all(root, "DIAG-SERVICE"):
            request = ref(service, "REQUEST-REF")
            if request is None:
                continue
            consts = []
            for param in _all(request, "PARAM"):
                coded = _text(param, "CODED-VALUE")
                if coded:
                    consts.append((_int(_text(param, "BYTE-POSITION", "0")) or 0, _int(coded)))
            consts.sort()
            if len(consts) >= 3 and consts[0][1] == 0x31 and consts[1][1] == 0x01 and consts[2][1] is not None:
                db.routines[consts[2][1]] = _text(service, "LONG-NAME") or _text(service, "SHORT-NAME")
                continue
            if len(consts) < 2 or consts[0][1] != _READ_DID:
                continue
            did = consts[1][1]
            if did is None:
                continue
            entry = OdxDid(did, _text(service, "LONG-NAME") or _text(service, "SHORT-NAME"))
            refs = _child(service, "POS-RESPONSE-REFS")
            responses = [by_id.get(r.get("ID-REF", "")) for r in refs] if refs is not None else []
            for response in [r for r in responses if r is not None][:1]:
                for param in _all(response, "PARAM"):
                    value = value_of(param)
                    if value is not None and value.byte >= 0:
                        entry.values.append(value)
            db.dids[did] = entry
    return db
