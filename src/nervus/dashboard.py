"""Dashboards: live displays of measured values, as round gauges, bars, numbers, lamps and state texts.

A :class:`Dashboard` is a grid of :class:`Instrument` s, each showing one signal with its range, warning and alarm
limits, saved as a ``.nervdash`` file (JSON). It holds no values: the OBD recorder and the Calibration window
give their latest values to the dashboard widget (``nervus.gui.views.dashboard``)::

    dash = Dashboard("Drive", [suggest("rpm", "rpm"), suggest("speed", "km/h"), suggest("coolant", "°C")])
    dash.save("drive.nervdash")
    dash.instruments[0].level(6000)    # "warning"
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SUFFIX = ".nervdash"
KINDS = ("gauge", "bar", "number", "lamp", "state")
"""A round dial, a bar, a large number, a lamp (on when the value is not 0) and a text per value (a state)."""
KIND_NAMES = {"gauge": "Gauge", "bar": "Bar", "number": "Number", "lamp": "Lamp", "state": "State"}
NORMAL, WARNING, ALARM = "normal", "warning", "alarm"


@dataclass
class Instrument:
    """One signal on a dashboard."""

    signal: str
    kind: str = "gauge"
    title: str = ""
    """Shown above the value; empty: the signal's name."""
    unit: str = ""
    lo: float = 0.0
    hi: float = 100.0
    warn: float | None = None
    """From this value on the instrument shows a warning (amber); below *lo*'s side if smaller than *alarm*."""
    alarm: float | None = None
    """From this value on it shows an alarm (red)."""
    decimals: int = 0
    states: dict[int, str] = field(default_factory=dict)
    """For a state display: the text of each value (``{0: "off", 1: "idle", 2: "running"}``)."""

    @property
    def label(self) -> str:
        return self.title or self.signal

    def level(self, value: float | None) -> str:
        """``normal``, ``warning`` or ``alarm``. Limits above the warning count upward (a hot engine); when the
        alarm is lower than the warning, they count downward (low oil pressure, a low battery)."""
        if value is None or not math.isfinite(value):
            return NORMAL
        warn, alarm = self.warn, self.alarm
        downward = warn is not None and alarm is not None and alarm < warn
        if alarm is not None and (value <= alarm if downward else value >= alarm):
            return ALARM
        if warn is not None and (value <= warn if downward else value >= warn):
            return WARNING
        return NORMAL

    def fraction(self, value: float | None) -> float:
        """Where *value* is between *lo* (0) and *hi* (1), limited to that."""
        if value is None or not math.isfinite(value) or self.hi == self.lo:
            return 0.0
        return min(1.0, max(0.0, (value - self.lo) / (self.hi - self.lo)))

    def text(self, value: float | None) -> str:
        """The value as shown: a number with *decimals* (a state: its text), ``–`` without a value."""
        if value is None or not math.isfinite(value):
            return "–"
        if self.kind == "state":
            return self.states.get(round(value), f"{value:g}")
        if self.kind == "lamp":
            return "on" if value != 0 else "off"
        return f"{value:.{max(0, self.decimals)}f}"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["states"] = {str(k): v for k, v in self.states.items()}
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Instrument:
        kind = str(data.get("kind", "gauge"))
        return cls(
            str(data["signal"]),
            kind if kind in KINDS else "gauge",
            str(data.get("title", "")),
            str(data.get("unit", "")),
            float(data.get("lo", 0.0)),
            float(data.get("hi", 100.0)),
            None if data.get("warn") is None else float(data["warn"]),
            None if data.get("alarm") is None else float(data["alarm"]),
            int(data.get("decimals", 0)),
            {int(k): str(v) for k, v in dict(data.get("states", {})).items()},
        )


@dataclass
class Dashboard:
    title: str = "Dashboard"
    instruments: list[Instrument] = field(default_factory=list)
    columns: int = 3

    def signals(self) -> list[str]:
        return list(dict.fromkeys(i.signal for i in self.instruments))

    def to_dict(self) -> dict[str, Any]:
        return {"format": "nervus-dashboard", "schema_version": 1, "title": self.title, "columns": self.columns,
                "instruments": [i.to_dict() for i in self.instruments]}  # fmt: skip

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Dashboard:
        if data.get("format") != "nervus-dashboard":
            raise ValueError("not a Nervus dashboard")
        return cls(str(data.get("title", "Dashboard")), [Instrument.from_dict(i) for i in data.get("instruments", [])],
                   max(1, int(data.get("columns", 3))))  # fmt: skip

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        if p.suffix != SUFFIX:
            p = p.with_suffix(SUFFIX)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> Dashboard:
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}: not a Nervus dashboard ({exc})") from exc


_TYPICAL: tuple[tuple[tuple[str, ...], str, float, float, float | None, float | None, int], ...] = (
    # (words in the name or unit, kind, lo, hi, warn, alarm, decimals)
    (("rpm",), "gauge", 0, 7000, 5500, 6500, 0),
    (("km/h", "speed", "mph"), "gauge", 0, 200, None, None, 0),
    (("coolant", "oil_temp", "oil temp"), "bar", -40, 130, 105, 115, 0),
    (("temp", "°c"), "bar", -40, 130, None, None, 0),
    (("trim", "stft", "ltft"), "bar", -25, 25, None, None, 1),
    (("timing", "advance"), "number", -64, 64, None, None, 0),
    (("run_time", "run time"), "number", 0, 3600, None, None, 0),
    (("o2", "oxygen"), "number", 0, 1.275, None, None, 2),
    (("voltage", "battery"), "number", 10, 16, 11.8, 11.0, 1),
    (("%", "load", "throttle", "pedal"), "bar", 0, 100, None, None, 0),
    (("kpa", "pressure"), "bar", 0, 255, None, None, 0),
    (("l/h", "fuel rate", "fuel_rate", "g/s", "maf"), "number", 0, 50, None, None, 1),
)


def suggest(name: str, unit: str = "", lo: float | None = None, hi: float | None = None) -> Instrument:
    """A fitting instrument for a signal: a gauge for engine and vehicle speed, a bar for percentages and
    temperatures, a number otherwise; *lo* and *hi* (an A2L measurement's limits) win over the typical range."""
    key = f"{name} {unit}".lower()
    for words, kind, tlo, thi, warn, alarm, decimals in _TYPICAL:
        if any(w in key for w in words):
            inst = Instrument(name, kind, "", unit, float(tlo), float(thi), warn, alarm, decimals)
            break
    else:
        inst = Instrument(name, "number", "", unit, 0.0, 100.0, None, None, 2)
    if lo is not None and hi is not None and hi > lo:
        inst.lo, inst.hi = float(lo), float(hi)
        if inst.warn is not None and not lo <= inst.warn <= hi:
            inst.warn = inst.alarm = None
    return inst


def suggest_dashboard(signals: Iterable[tuple[str, str]], title: str = "Dashboard") -> Dashboard:
    """A dashboard with a suggested instrument for each (name, unit)."""
    return Dashboard(title, [suggest(n, u) for n, u in signals])
