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

    def encode(self, value: float | str) -> bytes:
        """The coded bytes of a physical value (a number, or a text of a text table): the inverse of
        :meth:`decode`, for the parameters of a request."""
        if self.base in ("A_ASCIISTRING", "A_UTF8STRING", "A_UNICODE2STRING", "A_BYTEFIELD"):
            n = max(1, self.bits // 8) if self.bits else len(str(value))
            if self.base == "A_BYTEFIELD":
                raw_bytes = bytes.fromhex(str(value))
            else:
                raw_bytes = str(value).encode("utf-16-be" if self.base == "A_UNICODE2STRING" else "latin-1", "replace")
            return raw_bytes[:n].ljust(n, b"\0")
        if self.texts:
            found = next((k for k, text in self.texts.items() if text == str(value)), None)
            if found is None:
                try:
                    found = int(float(value))
                except ValueError as exc:
                    raise OdxError(f"{self.name}: one of {', '.join(self.texts.values())}, not {value!r}") from exc
            raw: int | float = found
        else:
            physical = float(value)
            raw = (physical * (self.denominator or 1.0) - self.offset) / (self.factor or 1.0)
        n = (self.bit + self.bits + 7) // 8
        if self.base == "A_FLOAT32" and self.bits == 32:
            return struct.pack(">f" if self.big_endian else "<f", float(raw))
        if self.base == "A_FLOAT64" and self.bits == 64:
            return struct.pack(">d" if self.big_endian else "<d", float(raw))
        whole = round(raw)
        lo, hi = (
            (-(1 << (self.bits - 1)), (1 << (self.bits - 1)) - 1)
            if self.base == "A_INT32"
            else (0, (1 << self.bits) - 1)
        )
        if not lo <= whole <= hi:
            raise OdxError(f"{self.name}: {value} is outside what {self.bits} bits hold")
        whole &= (1 << self.bits) - 1
        return (whole << self.bit).to_bytes(n, "big" if self.big_endian else "little")

    def choices(self) -> list[str]:
        """The texts a value may take (empty: a number)."""
        return list(self.texts.values())


@dataclass
class OdxParam:
    """A parameter of a request: a constant (the service, its identifier) or a value to give."""

    name: str
    byte: int
    """The byte position in the whole message (0 is the service identifier)."""
    constant: int | None = None
    size: int = 1
    """A constant's length in bytes."""
    value: OdxValue | None = None


@dataclass
class OdxService:
    """A diagnostic service of the description: its request's parameters and its answer's values."""

    name: str
    title: str
    request: list[OdxParam] = field(default_factory=list)
    response: list[OdxValue] = field(default_factory=list)
    """The answer's values, their byte positions counted from the start of the answer."""

    @property
    def sid(self) -> int | None:
        first = next((p for p in self.request if p.byte == 0 and p.constant is not None), None)
        return first.constant if first is not None else None

    def parameters(self) -> list[OdxValue]:
        """The values to give before sending."""
        return [p.value for p in self.request if p.value is not None]

    def request_bytes(self, values: dict[str, float | str] | None = None) -> bytes:
        """The request, with *values* (by the parameters' names) in their places."""
        values = dict(values or {})
        out = bytearray()
        for p in sorted(self.request, key=lambda p: p.byte):
            chunk = p.constant.to_bytes(p.size, "big") if p.constant is not None else None
            if p.value is not None:
                if p.value.name not in values:
                    raise OdxError(f"{self.title}: give a value for {p.value.name}")
                chunk = p.value.encode(values.pop(p.value.name))
            if chunk is None:
                continue
            if len(out) < p.byte:
                out.extend(b"\0" * (p.byte - len(out)))
            out[p.byte : p.byte + len(chunk)] = chunk
        if values:
            raise OdxError(f"{self.title} has no parameter {', '.join(values)}")
        return bytes(out)

    def decode(self, answer: bytes) -> list[tuple[str, float | str | None, str]]:
        """The answer's values: (name, value or text, unit)."""
        return [(v.name, v.decode(answer), v.unit) for v in self.response]

    @property
    def changes_the_ecu(self) -> bool:
        """Whether the service writes, starts something or resets (it is asked before it is sent)."""
        return self.sid not in (0x22, 0x19, 0x3E, 0x23, 0x24, 0x2C, None)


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
    services: dict[str, OdxService] = field(default_factory=dict)
    """Every service of the description, by its short name: to send with its parameters."""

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

    def service_of(service: Any, request: Any) -> OdxService:
        params = sorted(_all(request, "PARAM"), key=lambda q: _int(_text(q, "BYTE-POSITION", "0")) or 0)
        out = OdxService(_text(service, "SHORT-NAME"), _text(service, "LONG-NAME") or _text(service, "SHORT-NAME"))
        for k, param in enumerate(params):
            byte = _int(_text(param, "BYTE-POSITION", "0")) or 0
            name = _text(param, "LONG-NAME") or _text(param, "SHORT-NAME")
            coded = _text(param, "CODED-VALUE")
            if coded:
                const = _int(coded) or 0
                following = _int(_text(params[k + 1], "BYTE-POSITION", "0")) if k + 1 < len(params) else None
                size = (
                    (following - byte)
                    if following is not None and following > byte
                    else max(1, (const.bit_length() + 7) // 8)
                )
                out.request.append(OdxParam(name, byte, constant=const, size=size))
                continue
            value = value_of(param)
            if value is not None:
                value.byte += 3  # value_of counts from after a data identifier; here from the service byte
                out.request.append(OdxParam(name, byte, value=value))
        refs = _child(service, "POS-RESPONSE-REFS")
        responses = [by_id.get(r.get("ID-REF", "")) for r in refs] if refs is not None else []
        for response in [r for r in responses if r is not None][:1]:
            for param in _all(response, "PARAM"):
                value = value_of(param)
                if value is not None:
                    value.byte += 3
                    out.response.append(value)
        return out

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
            db.services[_text(service, "SHORT-NAME") or service.get("ID", "")] = service_of(service, request)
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
