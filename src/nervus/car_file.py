"""A car profile in one file (``.nervcar``): everything known about one car (or one make, one truck).

It holds (see *Where the values come from* in the OBD-II guide):

* the values to **ask** for: manufacturer PIDs (as in a ``.nervpid`` file), used by the OBD recorder;
* the messages found by **listening**: a DBC file's text, used by the CAN Monitor and for CAN logs;
* the car itself (:class:`nervus.car.CarProfile`: fuel, engine size, mass, tank, fuel price), which the OBD
  recorder's **Car…** sets and uses to estimate the fuel used and the power;

with what car it is (make, model, years, engine), notes, and where each value came from. A profile grows: the
PID finder (:mod:`nervus.pid_discovery`) and the CAN Monitor's Reverse tab add to it, and profiles of the same
make can be merged. It is JSON, readable and fine for version control; it never holds a VIN or a recording.

    profile = CarFile.load("kia_ceed_crdi_2016.nervcar")
    record(elm, ["rpm", "oil_temp"], 60, custom=profile.pids)
    profile.add_pids(new_pids, source="found by the PID finder, 2026-12-06")
    profile.save()
"""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nervus.car import CarProfile
from nervus.obd_custom import CustomPid

SUFFIX = ".nervcar"
FORMAT = "nervus-car"
SCHEMA_VERSION = 1


@dataclass
class CarFile:
    name: str
    """What the profile is for: *Kia Ceed 1.6 CRDi (2016)*."""
    make: str = ""
    model: str = ""
    years: str = ""
    engine: str = ""
    notes: str = ""
    pids: list[CustomPid] = field(default_factory=list)
    """The values to ask for (manufacturer PIDs)."""
    dbc: str = ""
    """The CAN messages found by listening, as the text of a DBC file ("" if none yet)."""
    car: CarProfile = field(default_factory=CarProfile)
    """Fuel, engine size, mass, tank, fuel price (the OBD recorder's **Car…**)."""
    sources: dict[str, str] = field(default_factory=dict)
    """Where each value came from, by PID or signal name: *found by the PID finder …*, *from …*."""
    path: Path | None = None

    # ------------------------------------------------------------------ the two halves

    def add_pids(self, pids: list[CustomPid], source: str = "") -> int:
        """Add (or replace, by name) manufacturer PIDs; returns how many."""
        names = {p.name for p in pids}
        self.pids = [p for p in self.pids if p.name not in names] + list(pids)
        for p in pids:
            if source:
                self.sources[p.name] = source
        return len(pids)

    def set_dbc(self, text: str, source: str = "") -> None:
        """The DBC file's text (from the CAN Monitor's Reverse tab or a file)."""
        self.dbc = text
        if source:
            for name in re.findall(r"^\s*SG_\s+(\w+)", text, flags=re.MULTILINE):
                self.sources.setdefault(name, source)

    def add_dbc(self, text: str, source: str = "") -> int:
        """Add the messages and signals of a DBC text (the Reverse tab's) to the profile's: new messages whole,
        new signals of known messages into them. Returns how many signals were added."""
        if not self.dbc.strip():
            self.set_dbc(text, source)
            return len(self.signals())
        have = set(self.signals())
        lines = self.dbc.splitlines()
        ends: dict[str, int] = {}  # message identifier -> the index of its last line (BO_ or SG_)
        last, current = -1, None
        for i, line in enumerate(lines):
            if m := re.match(r"BO_\s+(\d+)\s", line):
                current = m.group(1)
            elif not (current is not None and re.match(r"\s*SG_\s", line)):
                if line.strip() and not line.startswith(" "):
                    current = None  # another section (CM_, VAL_ …) ends the message
                continue
            ends[current], last = i, i
        if last < 0:  # no messages yet: new ones go before the comments, attributes and value tables
            after = [i for i, ln in enumerate(lines) if re.match(r"(CM_|BA_DEF_|BA_|VAL_|SIG_VALTYPE_)\s", ln)]
            last = (after[0] if after else len(lines)) - 1
        into: dict[int, list[str]] = {}
        new_messages: list[str] = []
        added_names: set[str] = set()
        for ident, (head, sg_lines) in _messages(text).items():
            new = []
            for ln in sg_lines:
                m = re.match(r"\s*SG_\s+(\w+)", ln)
                if m and m.group(1) not in have:
                    have.add(m.group(1))
                    added_names.add(m.group(1))
                    new.append(ln)
                    if source:
                        self.sources.setdefault(m.group(1), source)
            if ident in ends:
                into.setdefault(ends[ident], []).extend(new)
            elif new:
                new_messages += ["", head, *new]
        if not added_names:
            return 0
        # the new signals' comments and value tables come along (the rest of the profile's DBC stays as it is)
        extra = [ln for ln in text.splitlines()
                 if (m := re.match(r"(?:CM_\s+SG_|VAL_)\s+\d+\s+(\w+)", ln)) and m.group(1) in added_names]  # fmt: skip
        out: list[str] = []
        for i, line in enumerate(lines):
            out.append(line)
            out += into.get(i, [])
            if i == last:
                out += new_messages
        if last < 0:
            out = [*new_messages[1:], "", *out]
        self.dbc = "\n".join(out).rstrip() + "\n" + ("\n" + "\n".join(extra) + "\n" if extra else "")
        added = len(added_names)
        return added

    def dbc_file(self) -> Path | None:
        """The DBC text as a file to open with DBC tools (in a temporary folder); None if there is none."""
        if not self.dbc.strip():
            return None
        folder = Path(tempfile.mkdtemp(prefix="nervus-car-"))
        out = folder / (_slug(self.name) + ".dbc")
        out.write_text(self.dbc, encoding="utf-8")
        return out

    def signals(self) -> list[str]:
        """The CAN signals in the DBC text."""
        return re.findall(r"^\s*SG_\s+(\w+)", self.dbc, flags=re.MULTILINE)

    def merge(self, other: CarFile) -> None:
        """Add another profile's PIDs (by name, theirs win), and its DBC if this one has none."""
        for p in other.pids:
            self.add_pids([p], other.sources.get(p.name, f"from {other.name}"))
        if other.dbc.strip() and not self.dbc.strip():
            self.dbc = other.dbc
        self.sources = {**other.sources, **self.sources}

    def summary(self) -> str:
        return f"{self.name}: {len(self.pids)} manufacturer PIDs, {len(self.signals())} CAN signals"

    # ------------------------------------------------------------------ files

    def to_dict(self) -> dict[str, Any]:
        return {"format": FORMAT, "schema_version": SCHEMA_VERSION, "name": self.name, "make": self.make,
                "model": self.model, "years": self.years, "engine": self.engine, "notes": self.notes,
                "pids": [p.to_dict() for p in self.pids], "dbc": self.dbc, "car": self.car.to_dict(),
                "sources": dict(self.sources)}  # fmt: skip

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CarFile:
        if data.get("format") != FORMAT:
            raise ValueError("not a Nervus car profile")
        if int(data.get("schema_version", 1)) > SCHEMA_VERSION:
            raise ValueError("this car profile is from a newer Nervus: please upgrade")
        return cls(str(data.get("name", "")), str(data.get("make", "")), str(data.get("model", "")),
                   str(data.get("years", "")), str(data.get("engine", "")), str(data.get("notes", "")),
                   [CustomPid.from_dict(p) for p in data.get("pids", [])], str(data.get("dbc", "")),
                   CarProfile.from_dict(dict(data.get("car", {}))) if data.get("car") else CarProfile(),
                   {str(k): str(v) for k, v in dict(data.get("sources", {})).items()})  # fmt: skip

    def save(self, path: str | Path | None = None) -> Path:
        p = Path(path) if path is not None else self.path
        if p is None:
            raise ValueError("where to save the profile?")
        if p.suffix != SUFFIX:
            p = p.with_suffix(SUFFIX)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.path = p
        return p

    @classmethod
    def load(cls, path: str | Path) -> CarFile:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read the car profile {path}: {exc}") from exc
        profile = cls.from_dict(data)
        profile.path = Path(path)
        return profile


def _messages(text: str) -> dict[str, tuple[str, list[str]]]:
    """The BO_ blocks of a DBC text by identifier: (the BO_ line, its SG_ lines)."""
    out: dict[str, tuple[str, list[str]]] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        m = re.match(r"BO_\s+(\d+)\s", line)
        if m:
            current = []
            out[m.group(1)] = (line, current)
        elif current is not None and re.match(r"\s*SG_\s", line):
            current.append(line)
        elif line.strip() and not line.startswith(" "):
            current = None  # another section (CM_, VAL_ …) ends the message
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "car"


__all__ = ["FORMAT", "SUFFIX", "CarFile"]
