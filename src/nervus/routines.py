"""A library of routines (UDS service 0x31: start, stop, ask the result) per ECU: the workshop procedures an ECU
offers (bleed the brakes, learn the throttle, reset adaptations), with their identifiers and start data, kept in
a JSON file so they are at hand the next time::

    lib = [Routine("Throttle learn", 0x0203, "", "ignition on, engine off")]
    save_routines(lib, "engine.json")
    load_routines("engine.json")[0].rid          # 0x0203
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from nervus.core.errors import NervusError


@dataclass
class Routine:
    name: str
    rid: int
    data: str = ""
    """The start data, as hex bytes (``01 00``)."""
    note: str = ""
    """When and how to run it (the conditions the ECU wants: engine off, the car standing)."""

    def data_bytes(self) -> bytes:
        try:
            return bytes.fromhex(self.data)
        except ValueError as exc:
            raise NervusError(f"{self.name}: the data {self.data!r} is not hex bytes") from exc


def save_routines(routines: list[Routine], path: str | Path) -> Path:
    p = Path(path)
    if p.suffix.lower() != ".json":
        p = p.with_suffix(".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"routines": [asdict(r) for r in routines]}, indent=1), encoding="utf-8")
    return p


def load_routines(path: str | Path) -> list[Routine]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NervusError(f"{Path(path).name}: not a routine library ({exc})") from exc
    out = []
    for r in data.get("routines", []):
        try:
            out.append(Routine(str(r["name"]), int(r["rid"]), str(r.get("data", "")), str(r.get("note", ""))))
        except (KeyError, TypeError, ValueError):
            continue
    return out
