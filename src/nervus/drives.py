"""A library of drives: every log in a folder summed up (date, duration, distance, speeds, fuel), with the mean or
the highest value of any signal, to see trends across drives (the consumption per month, how hot the engine gets)
or to run one analysis over many logs::

    rows = scan("~/Documents/Nervus/recordings", extra=["Coolant temperature"])
    rows[0].distance_km, rows[0].consumption, rows[0].extra["Coolant temperature max"]
    write_csv(rows, "drives.csv")

Values are found by their standard names (:mod:`nervus.signal_names`), so logs from different apps compare.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

SUFFIXES = (".csv", ".mf4", ".mdf", ".nervres", ".gpx", ".vbo", ".xlsx", ".mat", ".parquet", ".tdms")
"""The files a scan reads (CAN logs need a DBC file, so they are left out)."""


@dataclass
class Drive:
    path: Path
    date: datetime
    duration: float
    """Seconds."""
    distance_km: float = math.nan
    average_speed: float = math.nan
    top_speed: float = math.nan
    fuel_l: float = math.nan
    consumption: float = math.nan
    """L/100 km (from the fuel rate and the distance)."""
    extra: dict[str, float] = field(default_factory=dict)
    """The mean and the highest value of each signal asked for: ``"<name> mean"``, ``"<name> max"``."""
    error: str = ""


def _standard(result: Any) -> dict[str, tuple[np.ndarray, str]]:
    """The run's values under their standard names (others under their own)."""
    from nervus.signal_names import standard_name

    out: dict[str, tuple[np.ndarray, str]] = {}
    for name in result.names():
        try:
            v = np.asarray(result[name], dtype=float)
        except (KeyError, ValueError):
            continue
        if v.ndim != 1:
            continue
        unit = result.unit(name)
        std = standard_name(name, unit) or name
        out.setdefault(std, (v, unit))
    return out


def _integral(t: np.ndarray, v: np.ndarray) -> float:
    ok = np.isfinite(v[:-1]) & np.isfinite(v[1:])
    return float(np.sum((np.diff(t) * (v[1:] + v[:-1]) / 2)[ok])) if len(t) > 1 else 0.0


def summarize(result: Any, path: Path, extra: Iterable[str] = ()) -> Drive:
    """The summary of one run (its file at *path*)."""
    t = np.asarray(result.t, dtype=float)
    stamp = datetime.fromtimestamp(path.stat().st_mtime)
    start = getattr(result, "start_of_day", None)
    if start is not None and len(t):  # the log's own clock: its day is the file's, its time the log's start
        stamp = stamp.replace(hour=int(start // 3600) % 24, minute=int(start % 3600 // 60), second=int(start % 60))
    duration = float(t[-1] - t[0]) if len(t) > 1 else 0.0
    d = Drive(path, stamp, duration)
    values = _standard(result)
    speed = values.get("Vehicle speed") or values.get("Speed (GPS)")
    if speed is not None and speed[1].lower() in ("km/h", "kmh"):
        v = speed[0]
        d.distance_km = _integral(t, v) / 3600
        if np.isfinite(v).any():
            d.top_speed = float(np.nanmax(v))
        if duration > 0:
            d.average_speed = d.distance_km / (duration / 3600)
    rate = values.get("Fuel rate") or values.get("fuel_rate_est")
    if rate is not None and rate[1].lower() in ("l/h", "l/hr"):
        d.fuel_l = _integral(t, rate[0]) / 3600
        if d.distance_km > 0.1:
            d.consumption = 100 * d.fuel_l / d.distance_km
    for name in extra:
        found = values.get(name)
        if found is not None and np.isfinite(found[0]).any():
            d.extra[f"{name} mean"] = float(np.nanmean(found[0]))
            d.extra[f"{name} max"] = float(np.nanmax(found[0]))
    return d


def read_any(path: Path) -> Any:
    """A run from a log, an MDF file, a result or a GPX file."""
    suffix = path.suffix.lower()
    if suffix == ".nervres":
        from nervus.sim import SimResult

        return SimResult.load(path)
    if suffix in (".mf4", ".mdf"):
        from nervus.mdf import read_mdf

        return read_mdf(path)
    from nervus.logs import read_log

    return read_log(path, gaps=True)


def scan(folder: str | Path, extra: Iterable[str] = (), progress: Callable[[int, int], None] | None = None,
         recursive: bool = False) -> list[Drive]:  # fmt: skip
    """Every readable log in *folder* (and below it, with *recursive*), summed up, the oldest first; files that
    cannot be read are listed with their error."""
    root = Path(folder).expanduser()
    pattern = "**/*" if recursive else "*"
    files = sorted(p for p in root.glob(pattern) if p.is_file() and p.suffix.lower() in SUFFIXES)
    wanted = list(extra)
    out: list[Drive] = []
    for k, p in enumerate(files):
        try:
            out.append(summarize(read_any(p), p, wanted))
        except Exception as exc:  # not a log Nervus reads: listed, not fatal
            out.append(Drive(p, datetime.fromtimestamp(p.stat().st_mtime), 0.0, error=str(exc) or type(exc).__name__))
        if progress is not None:
            progress(k + 1, len(files))
    return sorted(out, key=lambda d: d.date)


COLUMNS = ("date", "file", "duration [min]", "distance [km]", "average speed [km/h]", "top speed [km/h]",
           "fuel [L]", "consumption [L/100 km]")  # fmt: skip


def row(d: Drive, extra_columns: list[str]) -> list[str]:
    def f(x: float, digits: int = 1) -> str:
        return "" if not math.isfinite(x) else f"{x:.{digits}f}"

    return [d.date.strftime("%Y-%m-%d %H:%M"), d.path.name, f(d.duration / 60), f(d.distance_km, 2),
            f(d.average_speed), f(d.top_speed, 0), f(d.fuel_l, 2), f(d.consumption)] + [
        f(d.extra.get(c, math.nan), 2) for c in extra_columns]  # fmt: skip


def extra_columns(drives: Iterable[Drive]) -> list[str]:
    return sorted({k for d in drives for k in d.extra})


def write_csv(drives: list[Drive], path: str | Path) -> Path:
    p = Path(path)
    cols = extra_columns(drives)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([*COLUMNS, *cols, "error"])
        for d in drives:
            w.writerow([*row(d, cols), d.error])
    return p
