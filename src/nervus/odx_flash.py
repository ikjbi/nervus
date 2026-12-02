"""ODX-F flash containers (ISO 22901, ASAM MCD-2 D ``FLASH``): the software an ECU maker ships for flashing, as
an ``.odx-f`` file or inside a ``.pdx`` package (a zip with the data files), turned into a memory image the
Diagnostics window flashes like an Intel HEX or S-record file::

    container = load_flash_container("EngineECU_SW_2_1.pdx")
    for s in container.sessions:
        print(s.name, s.expected, [b.name for b in s.blocks], s.problems)
    image = container.sessions[0].image()          # a MemoryImage of the session's data blocks

What is read: the sessions (what is flashed together, with the identifiers the ECU is expected to have), their
data blocks with their segments (start and end addresses), the flash data inside the file (``INTERN-FLASHDATA``,
as hex bytes, Intel HEX or S-records) or in a data file of the package (``EXTERN-FLASHDATA``), each block's own
identifiers, and the checksums (CRC-32 is checked). A block that is compressed or encrypted (an
``ENCRYPT-COMPRESS-METHOD`` other than 00) can only be unpacked with the ECU maker's tools: it is listed with
that problem, and its session cannot be flashed. Signatures (``SECURITYS``) are reported; the ECU checks them,
Nervus sends the image as it is. Opening a container never runs code: it is XML and data, read as data.
"""

from __future__ import annotations

import binascii
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from nervus.core.errors import NervusError
from nervus.datasets import DataSetError, MemoryImage

MAX_ENTRY = 256 * 1024 * 1024
"""The largest file read from a package (a flash image is a few MB; more is a broken or hostile file)."""


class FlashContainerError(NervusError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: Any, name: str) -> Any:
    return next((c for c in el if _local(c.tag) == name), None)


def _children(el: Any, path: str) -> list[Any]:
    """The elements along *path* (``SESSIONS/SESSION``), ignoring namespaces."""
    found = [el]
    for name in path.split("/"):
        found = [c for e in found for c in e if _local(c.tag) == name]
    return found


def _text(el: Any, name: str, default: str = "") -> str:
    c = _child(el, name) if el is not None else None
    return (c.text or "").strip() if c is not None else default


def _hex_int(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    try:
        return int(text.removeprefix("0x").removeprefix("0X"), 16)
    except ValueError:
        return None


def _idents(el: Any, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for ident in _children(el, path):
        values = [(v.text or "").strip() for v in _children(ident, "IDENT-VALUES/IDENT-VALUE")]
        values += [(v.text or "").strip() for v in _children(ident, "IDENT-VALUE")]
        out[_text(ident, "SHORT-NAME") or f"ident {len(out) + 1}"] = " or ".join(v for v in values if v)
    return out


@dataclass
class DataBlock:
    name: str
    kind: str
    """``CODE``, ``DATA``, ``BOOT`` … as the container says."""
    segments: list[tuple[int, int]]
    """(start, end) addresses, the end included."""
    own: dict[str, str] = field(default_factory=dict)
    data: MemoryImage | None = None
    problem: str = ""


@dataclass
class Session:
    name: str
    blocks: list[DataBlock]
    expected: dict[str, str] = field(default_factory=dict)
    """The identifiers the ECU must have before this session is flashed (its hardware, its bootloader)."""
    checks: list[str] = field(default_factory=list)
    """The checksums: ``CRC-32 0x8000-0xFFFF: matches`` (or ``DOES NOT MATCH``)."""
    signatures: list[str] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        """Why the session cannot be flashed by Nervus (empty: it can)."""
        out = [f"{b.name}: {b.problem}" for b in self.blocks if b.problem]
        out += [c for c in self.checks if "DOES NOT MATCH" in c]
        if not self.blocks:
            out.append("the session has no data blocks")
        return out

    def image(self) -> MemoryImage:
        """The session's data blocks as one memory image; raises if a block cannot be used (see *problems*)."""
        if self.problems:
            raise FlashContainerError(f"session {self.name}: {'; '.join(self.problems)}")
        image = MemoryImage([])
        for block in self.blocks:
            assert block.data is not None
            for address, data in block.data.segments:
                image.write(address, data, extend=True)
        return image


@dataclass
class FlashContainer:
    name: str
    sessions: list[Session]

    def session(self, name: str) -> Session:
        for s in self.sessions:
            if s.name == name:
                return s
        raise FlashContainerError(f"no session {name!r} ({', '.join(s.name for s in self.sessions)})")


def _flashdata(fd: Any, segments: list[tuple[int, int]], read_file: Any) -> tuple[MemoryImage | None, str]:
    """The data of a FLASHDATA element on its segments, or (None, why not)."""
    method = _text(fd, "ENCRYPT-COMPRESS-METHOD").strip()
    if method and set(method) - {"0"}:
        return None, f"compressed or encrypted (method {method}): only the ECU maker's tools unpack it"
    fmt_el = _child(fd, "DATAFORMAT")
    fmt = (fmt_el.get("SELECTION", "BINARY") if fmt_el is not None else "BINARY").upper()
    kind = next((v for k, v in fd.attrib.items() if _local(k) == "type"), "")
    if "EXTERN" in kind.upper() or _child(fd, "DATAFILE") is not None:
        name = _text(fd, "DATAFILE")
        if not name:
            return None, "an external data file without a name"
        raw = read_file(name)
        if raw is None:
            return None, f"its data file {name} is not in the container"
    else:
        text = _text(fd, "DATA")
        raw = text.encode("ascii", errors="replace") if fmt in ("INTEL-HEX", "MOTOROLA-S") else None
        if raw is None:
            try:
                raw = binascii.unhexlify("".join(text.split()))
            except (binascii.Error, ValueError):
                return None, "its DATA is not hex bytes"
    if fmt == "INTEL-HEX":
        try:
            return MemoryImage.from_hex(raw.decode("ascii", errors="replace")), ""
        except DataSetError as exc:
            return None, f"not Intel HEX ({exc})"
    if fmt == "MOTOROLA-S":
        try:
            return MemoryImage.from_srec(raw.decode("ascii", errors="replace")), ""
        except DataSetError as exc:
            return None, f"not S-records ({exc})"
    if fmt != "BINARY":
        return None, f"data format {fmt} (only the maker's tools read it)"
    if not segments:
        return MemoryImage([(0, raw)]), ""
    image, pos = MemoryImage([]), 0
    for start, end in segments:
        size = end - start + 1
        if pos + size > len(raw):
            return None, f"the data is {len(raw)} bytes, its segments need {pos + size}"
        image.write(start, raw[pos : pos + size], extend=True)
        pos += size
    return image, ""


def _crc(image: MemoryImage, start: int, end: int) -> int | None:
    try:
        return binascii.crc32(image.read(start, end - start + 1)) & 0xFFFFFFFF
    except DataSetError:
        return None


def parse_flash_container(roots: list[Any], read_file: Any, name: str = "") -> FlashContainer:
    """Flash containers from parsed ODX files (*roots*); *read_file(name)* gives a data file's bytes or None."""
    by_id: dict[str, Any] = {}
    flashes = []
    for root in roots:
        for el in root.iter():
            if el.get("ID"):
                by_id[el.get("ID")] = el
            if _local(el.tag) == "FLASH":
                flashes.append(el)
    if not flashes:
        raise FlashContainerError(f"{name or 'the file'}: no FLASH (ODX-F) in it")
    sessions: list[Session] = []
    for flash in flashes:
        for mem in _children(flash, "ECU-MEMS/ECU-MEM/MEM"):
            for se in _children(mem, "SESSIONS/SESSION"):
                blocks = []
                for ref in _children(se, "DATABLOCK-REFS/DATABLOCK-REF"):
                    db = by_id.get(ref.get("ID-REF", ""))
                    if db is None:
                        blocks.append(DataBlock(ref.get("ID-REF", "?"), "", [], problem="not in the container"))
                        continue
                    segments = []
                    for seg in _children(db, "SEGMENTS/SEGMENT"):
                        start = _hex_int(_text(seg, "SOURCE-START-ADDRESS"))
                        end = _hex_int(_text(seg, "SOURCE-END-ADDRESS"))
                        size = _text(seg, "UNCOMPRESSED-SIZE")
                        if start is not None and end is None and size.isdigit():
                            end = start + int(size) - 1
                        if start is not None and end is not None:
                            segments.append((start, end))
                    block = DataBlock(_text(db, "SHORT-NAME") or db.get("ID", "?"), db.get("TYPE", ""), segments,
                                      _idents(db, "OWN-IDENTS/OWN-IDENT"))  # fmt: skip
                    fd_ref = _child(db, "FLASHDATA-REF")
                    fd = by_id.get(fd_ref.get("ID-REF", "")) if fd_ref is not None else None
                    if fd is None:
                        block.problem = "no flash data"
                    else:
                        block.data, block.problem = _flashdata(fd, segments, read_file)
                    blocks.append(block)
                session = Session(_text(se, "SHORT-NAME") or se.get("ID", "?"), blocks,
                                  _idents(se, "EXPECTED-IDENTS/EXPECTED-IDENT"))  # fmt: skip
                usable = [b.data for b in blocks if b.data is not None]
                for cs in _children(se, "CHECKSUMS/CHECKSUM"):
                    alg = _text(cs, "CHECKSUM-ALG").upper().replace("-", "")
                    start = _hex_int(_text(cs, "SOURCE-START-ADDRESS"))
                    end = _hex_int(_text(cs, "SOURCE-END-ADDRESS"))
                    want = _hex_int(_text(cs, "CHECKSUM-RESULT"))
                    if alg != "CRC32" or start is None or end is None or want is None:
                        session.checks.append(f"{alg or 'a checksum'}: not checked by Nervus (the ECU checks it)")
                        continue
                    merged = MemoryImage([])
                    for img in usable:
                        for address, data in img.segments:
                            merged.write(address, data, extend=True)
                    got = _crc(merged, start, end)
                    verdict = (
                        "matches"
                        if got == want
                        else "DOES NOT MATCH"
                        if got is not None
                        else "not checked (no data there)"
                    )
                    session.checks.append(f"CRC-32 0x{start:X}-0x{end:X}: {verdict}")
                for sec in _children(se, "SECURITYS/SECURITY"):
                    method = _text(sec, "SECURITY-METHOD") or "a signature"
                    session.signatures.append(f"{method}: checked by the ECU, sent as it is")
                sessions.append(session)
    if not sessions:
        raise FlashContainerError(f"{name or 'the file'}: the FLASH has no sessions")
    return FlashContainer(name or _text(flashes[0], "SHORT-NAME"), sessions)


def load_flash_container(path: str | Path) -> FlashContainer:
    """An ``.odx-f`` file (its external data files next to it) or a ``.pdx`` package (see the module docs)."""
    p = Path(path)
    if p.suffix.lower() == ".pdx":
        try:
            with zipfile.ZipFile(p) as z:
                infos = {i.filename: i for i in z.infolist()}
                for info in infos.values():
                    if info.file_size > MAX_ENTRY:
                        raise FlashContainerError(f"{p.name}: {info.filename} is larger than {MAX_ENTRY >> 20} MB")
                odx = [n for n in infos if n.lower().endswith((".odx", ".odx-f", ".odx-d", ".odx-c"))]
                roots = [ElementTree.fromstring(z.read(n)) for n in odx]

                def read_file(name: str) -> bytes | None:
                    found = next((n for n in infos if n == name or n.rsplit("/", 1)[-1] == name), None)
                    return z.read(found) if found is not None else None

                return parse_flash_container(roots, read_file, p.stem)
        except (zipfile.BadZipFile, ElementTree.ParseError) as exc:
            raise FlashContainerError(f"{p.name}: not a PDX package ({exc})") from exc
    try:
        root = ElementTree.parse(p).getroot()
    except (ElementTree.ParseError, OSError) as exc:
        raise FlashContainerError(f"{p.name}: not ODX ({exc})") from exc
    folder = p.resolve().parent

    def read_beside(name: str) -> bytes | None:
        f = (folder / name).resolve()
        if folder not in f.parents or not f.is_file():  # only files next to the container, nothing elsewhere
            return None
        return f.read_bytes()

    return parse_flash_container([root], read_beside, p.stem)


def describe(session: Session) -> str:
    """A few lines about a session, for the Diagnostics window."""
    lines = [f"Session {session.name}: " + ", ".join(
        f"{b.name} ({', '.join(f'0x{s:X}-0x{e:X}' for s, e in b.segments) or 'no segments'})" for b in session.blocks)]  # fmt: skip
    if session.expected:
        lines.append("Expects in the ECU: " + ", ".join(f"{k} {v}" for k, v in session.expected.items()))
    own = {k: v for b in session.blocks for k, v in b.own.items()}
    if own:
        lines.append("Brings: " + ", ".join(f"{k} {v}" for k, v in own.items()))
    lines += session.checks + session.signatures
    lines += [f"Cannot be flashed: {p}" for p in session.problems]
    return "\n".join(lines)


def missing_idents(session: Session, ecu: dict[str, str]) -> list[str]:
    """The identifiers the session expects that are not among the ECU's answers (*ecu*: name -> value, as
    :func:`nervus.flashing.identification` gives): a sign the software is for another ECU."""
    have = {v.strip() for v in ecu.values()}
    return [f"{name} {want}" for name, want in session.expected.items()
            if want and not any(alt.strip() in have for alt in want.split(" or "))]  # fmt: skip
