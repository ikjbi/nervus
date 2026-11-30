"""Experiments: a measurement and calibration session saved as a file (``.nervexp``, JSON), to open it again.

An :class:`Experiment` holds what the Calibration window was set up with: the target (the virtual ECU of a
subsystem, or XCP on UDP, TCP or CAN with its address), the A2L file, the seed and key file, the ticked
measurements, the open characteristic, the dashboard and the recording trigger. Paths are saved relative to the
experiment file, so a folder with the experiment and its A2L file can be moved or shared.

Opening an experiment never runs code: a seed and key file (Python) is only named in it; the Calibration window
asks before loading one.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nervus.dashboard import Dashboard
from nervus.triggers import Trigger

SUFFIX = ".nervexp"


@dataclass
class Experiment:
    target: str = "Virtual ECU of this model"
    subsystem: str = ""
    """For the virtual ECU: the subsystem that is the ECU ("" for the whole model)."""
    address: str = ""
    """For XCP: ``host:port``, or ``interface:channel:bitrate:request id:response id`` on CAN."""
    a2l: str = ""
    """The A2L file (absolute in memory; relative to the experiment in the file). Empty for the virtual ECU."""
    seed_key: str = ""
    measurements: list[str] = field(default_factory=list)
    characteristic: str = ""
    dashboard: Dashboard = field(default_factory=Dashboard)
    trigger: Trigger = field(default_factory=Trigger)
    rates: dict[str, int] = field(default_factory=dict)
    """Measurements sent only every n-th task cycle (the others: every cycle)."""

    def to_dict(self, folder: Path | None = None) -> dict[str, Any]:
        def rel(path: str) -> str:
            if not path or folder is None:
                return path
            try:
                return os.path.relpath(path, folder).replace(os.sep, "/")
            except ValueError:  # another drive (Windows)
                return path

        return {"format": "nervus-experiment", "schema_version": 1, "target": self.target,
                "subsystem": self.subsystem, "address": self.address, "a2l": rel(self.a2l),
                "seed_key": rel(self.seed_key), "measurements": list(self.measurements),
                "characteristic": self.characteristic, "dashboard": self.dashboard.to_dict(),
                "trigger": self.trigger.to_dict(), "rates": dict(self.rates)}  # fmt: skip

    @classmethod
    def from_dict(cls, data: dict[str, Any], folder: Path | None = None) -> Experiment:
        if data.get("format") != "nervus-experiment":
            raise ValueError("not a Nervus experiment")

        def absolute(path: str) -> str:
            if not path or folder is None or Path(path).is_absolute():
                return path
            return str((folder / path).resolve())

        dash = data.get("dashboard")
        return cls(
            str(data.get("target", "Virtual ECU of this model")),
            str(data.get("subsystem", "")),
            str(data.get("address", "")),
            absolute(str(data.get("a2l", ""))),
            absolute(str(data.get("seed_key", ""))),
            [str(m) for m in data.get("measurements", [])],
            str(data.get("characteristic", "")),
            Dashboard.from_dict(dash) if dash else Dashboard(),
            Trigger.from_dict(data.get("trigger", {})),
            {str(k): max(1, int(v)) for k, v in dict(data.get("rates", {})).items()},
        )

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        if p.suffix != SUFFIX:
            p = p.with_suffix(SUFFIX)
        text = json.dumps(self.to_dict(p.resolve().parent), indent=2, ensure_ascii=False)
        p.write_text(text + "\n", encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> Experiment:
        p = Path(path)
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")), p.resolve().parent)
        except (OSError, json.JSONDecodeError, TypeError, KeyError) as exc:
            raise ValueError(f"{path}: not a Nervus experiment ({exc})") from exc


def write_lab(path: str | Path, measurements: list[str], characteristics: list[str]) -> Path:
    """A label list (``.lab``, as INCA and CANape read it): the measurements under ``[RAM-Variablen]``, the
    characteristics under ``[Label]``."""
    p = Path(path)
    if p.suffix.lower() != ".lab":
        p = p.with_suffix(".lab")
    lines = ["[RAM-Variablen]", *measurements, "", "[Label]", *characteristics, ""]
    p.write_text("\n".join(lines), encoding="latin-1", errors="replace")
    return p


def read_lab(path: str | Path) -> tuple[list[str], list[str]]:
    """The measurements and characteristics of a label list (``.lab``). Lines without a section heading count as
    characteristics, as older tools wrote them; ``;`` starts a comment."""
    measurements: list[str] = []
    characteristics: list[str] = []
    target = characteristics
    for raw in Path(path).read_text(encoding="latin-1").splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            target = measurements if "ram" in line.lower() or "mess" in line.lower() else characteristics
            continue
        target.append(line.split()[0])
    return measurements, characteristics
