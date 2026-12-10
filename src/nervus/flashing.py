"""Flashing with a way back: the software that was in the ECU is kept, and every flash is logged.

:func:`flash_safely` does what :meth:`nervus.uds.UdsClient.flash` does, with more around it:

1. it reads the ECU's software and hardware identification (part number, software number and version);
2. it backs up the memory that is about to be overwritten, if the bootloader allows reading it (*read memory by
   address*); the backup is kept as a HEX file in the history folder;
3. it flashes; if that fails, it flashes the backup back (or, without a backup, says which earlier image in the
   history worked last);
4. it reads the identification again and logs the flash (``flash-log.csv``: time, ECU, image and its CRC, the
   software before and after, the result).

::

    history = FlashHistory("~/Documents/Nervus/flash")
    result = flash_safely(client, MemoryImage.load("new.hex"), history, seed_key=key)
    result.ok, result.message, result.backup        # True, "...", Path(".../ecu-...-before.hex")
"""

from __future__ import annotations

import csv
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nervus.uds import PROGRAMMING, UdsError

IDENTIFICATION = {0xF187: "part number", 0xF188: "software number", 0xF189: "software version",
                  0xF18C: "serial number", 0xF191: "hardware number", 0xF195: "supplier software version"}  # fmt: skip


def identification(client: Any) -> dict[str, str]:
    """The ECU's identification data it answers (part number, software number and version, …)."""
    out: dict[str, str] = {}
    for did, name in IDENTIFICATION.items():
        try:
            raw = client.read_did(did)
        except Exception:  # not every ECU has every identifier
            continue
        text = raw.decode("ascii", errors="replace").strip("\x00 ").strip()
        out[name] = text if text.isprintable() and text else raw.hex().upper()
    return out


def image_crc(image: Any) -> str:
    """A CRC-32 over the image's segments (address and data), to tell images apart in the log."""
    crc = 0
    for address, data in image.segments:
        crc = zlib.crc32(address.to_bytes(4, "big") + bytes(data), crc)
    return f"{crc:08X}"


@dataclass
class FlashResult:
    ok: bool
    message: str
    before: dict[str, str] = field(default_factory=dict)
    after: dict[str, str] = field(default_factory=dict)
    backup: Path | None = None
    """The memory as it was before the flash, if the ECU let it be read."""
    restored: bool = False
    """The flash failed and the backup was flashed back."""


class FlashHistory:
    """A folder with the backups and images of earlier flashes and their log (``flash-log.csv``)."""

    COLUMNS = ("time", "ecu", "image", "crc", "software before", "software after", "result")

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder).expanduser()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log_path = self.folder / "flash-log.csv"

    def keep(self, image: Any, name: str) -> Path:
        """Keep a copy of an image (as Intel HEX) in the history."""
        path = self.folder / f"{name}.hex"
        image.save(path)
        return path

    def log(self, ecu: str, image: str, crc: str, before: str, after: str, result: str) -> None:
        new = not self.log_path.exists()
        with self.log_path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(self.COLUMNS)
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), ecu, image, crc, before, after, result])

    def entries(self) -> list[dict[str, str]]:
        if not self.log_path.exists():
            return []
        with self.log_path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def last_good(self, ecu: str) -> Path | None:
        """The image of the last flash of this ECU that worked (kept in the history), if any. None for an ECU that
        did not say who it is (:data:`UNKNOWN_ECU`): any unidentified ECU could have been flashed under that name."""
        if ecu == UNKNOWN_ECU:
            return None
        for e in reversed(self.entries()):
            if e["ecu"] == ecu and e["result"] == "ok":
                path = self.folder / e["image"]
                if path.exists():
                    return path
        return None


UNKNOWN_ECU = "ecu"
"""The history's name for an ECU that gives neither a serial nor a part number (often one left in its bootloader)."""


def ecu_name(ident: dict[str, str]) -> str:
    raw = ident.get("serial number") or ident.get("part number") or UNKNOWN_ECU
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in raw)[:40]


def _software(ident: dict[str, str]) -> str:
    return " ".join(ident.get(k, "") for k in ("software number", "software version")).strip() or "?"


def flash_safely(client: Any, image: Any, history: FlashHistory | None = None,
                 seed_key: Callable[[bytes], bytes] | None = None, level: int = 0x11,
                 progress: Callable[[int, int], None] | None = None, restore: bool = True,
                 name: str = "image") -> FlashResult:  # fmt: skip
    """Flash *image* with a backup, a log and a way back (see the module docs)."""
    from nervus.datasets import MemoryImage

    before = identification(client)
    ecu = ecu_name(before)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    crc = image_crc(image)
    backup: MemoryImage | None = None
    backup_path: Path | None = None
    try:  # back up what is about to be overwritten, if the bootloader lets it be read
        client.session(PROGRAMMING)
        if seed_key is not None:
            client.unlock(seed_key, level)
        backup = MemoryImage([(a, client.read_memory(a, len(d))) for a, d in image.segments])
    except Exception:  # not allowed: the history's last good image is the way back
        backup = None
    if backup is not None and history is not None:
        backup_path = history.keep(backup, f"{ecu}-{stamp}-before")
    kept = history.keep(image, f"{ecu}-{stamp}-{name}") if history is not None else None
    try:
        client.flash(image, seed_key, level, progress)
    except Exception as exc:  # a refusal, or the link went away
        message = f"flashing failed: {exc}"
        restored = False
        if restore and backup is not None:
            try:
                client.flash(backup, seed_key, level)
                restored = True
                message += "; the software from before was flashed back"
            except Exception as again:  # the way back failed too
                message += f"; flashing the software from before back failed too: {again}"
        elif history is not None:
            good = history.last_good(ecu)
            if good:
                message += f"; no backup could be read: the last image that worked is {good}"
            elif ecu == UNKNOWN_ECU:
                message += ("; no backup could be read, and the ECU gave no serial or part number, so no earlier "
                            "image can be matched to it")  # fmt: skip
            else:
                message += "; no backup could be read, and no earlier image is in the history"
        if history is not None and kept is not None:
            history.log(ecu, kept.name, crc, _software(before), "", "restored" if restored else "failed")
        return FlashResult(False, message, before, {}, backup_path, restored)
    after = identification(client)
    if history is not None and kept is not None:
        history.log(ecu, kept.name, crc, _software(before), _software(after), "ok")
    return FlashResult(True, f"flashed ({crc}): software {_software(before)} → {_software(after)}", before, after,
                       backup_path)  # fmt: skip


__all__ = ["FlashHistory", "FlashResult", "UdsError", "flash_safely", "identification", "image_crc"]


@dataclass
class EcuReport:
    """One ECU that answered a scan."""

    request_id: int
    response_id: int
    name: str
    vin: str
    identification: dict[str, str]
    codes: list[Any]
    note: str = ""


def scan_ecus(bus: Any, pairs: list[tuple[int, int]] | None = None, timeout: float = 0.2) -> list[EcuReport]:
    """Every ECU on a CAN bus that answers UDS: by default the eight OBD addresses (7E0-7E7, answering on
    7E8-7EF); more as (request, response) *pairs*. For each: its identification, VIN and trouble codes."""
    from nervus.obd import ECU_NAMES
    from nervus.uds import CanTransport, UdsClient, UdsError

    pairs = pairs if pairs is not None else [(0x7E0 + k, 0x7E8 + k) for k in range(8)]
    found: list[EcuReport] = []
    for tx, rx in pairs:
        client = UdsClient(CanTransport(bus, tx, rx), timeout=timeout, pending_timeout=2.0)
        try:
            client.tester_present()
        except UdsError as exc:
            if "no answer" in str(exc):
                continue  # nobody there
        ident = identification(client)
        try:
            vin = client.vin()
        except Exception:  # not every ECU knows the VIN
            vin = ""
        note = ""
        try:
            codes = client.dtcs(0xFF)
        except Exception as exc:  # an ECU that answers but does not give codes in this session
            codes, note = [], f"codes: {exc}"
        found.append(EcuReport(tx, rx, ECU_NAMES.get(rx, f"ECU at {rx:03X}"), vin, ident, codes, note))
    return found


def scan_report_html(ecus: list[EcuReport], title: str = "The car's ECUs") -> str:
    """The ECUs of a scan as HTML, for a PDF: identification and codes of each."""
    import html
    from datetime import datetime

    parts = [f"<h1>{html.escape(title)}</h1><p style='color:#666'>{datetime.now():%Y-%m-%d %H:%M} · "
             f"{len(ecus)} ECUs answered · Nervus</p>"]  # fmt: skip
    vins = {e.vin for e in ecus if e.vin}
    if vins:
        parts.append(f"<p>VIN: <b>{html.escape(', '.join(sorted(vins)))}</b></p>")
    for e in ecus:
        rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{html.escape(v)}</td></tr>" for k, v in e.identification.items()
        )
        parts.append(f"<h2>{html.escape(e.name)} ({e.request_id:03X} → {e.response_id:03X})</h2>"
                     f"<table cellpadding='3'>{rows or '<tr><td>no identification data</td></tr>'}</table>")  # fmt: skip
        if e.codes:
            parts.append("<p>" + "<br>".join(html.escape(str(c)) for c in e.codes) + "</p>")
        else:
            parts.append(f"<p>{html.escape(e.note or 'No trouble codes.')}</p>")
    return "".join(parts)
