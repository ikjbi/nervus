"""More log formats for :func:`nervus.logs.read_log`: MATLAB ``.mat``, Excel ``.xlsx``, Racelogic VBOX ``.vbo``,
RaceChrono CSV exports, Parquet and NI TDMS (the last two with their libraries: ``pip install pyarrow`` and
``pip install npTDMS``). Each reader gives the channels as name -> (time stamps, values, unit).
"""

from __future__ import annotations

import contextlib
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np

from nervus.core.errors import MissingDependencyError, NervusError

Channels = dict[str, tuple[np.ndarray, np.ndarray, str]]

SUFFIXES = (".mat", ".xlsx", ".vbo", ".parquet", ".tdms")
"""The files these readers take by their name (RaceChrono CSV files are recognised by their first line)."""

_TIME_NAMES = ("t", "time", "times", "timestamp", "time_s", "tout", "seconds")


def read_other(path: Path) -> tuple[Channels, float | None] | None:
    """The channels and the clock time of t = 0 of a file in one of these formats, or None if it is not one."""
    suffix = path.suffix.lower()
    if suffix == ".mat":
        return read_mat(path), None
    if suffix == ".xlsx":
        from nervus.logs import table_channels

        found = table_channels(xlsx_rows(path), path.name)
        return dict(found), getattr(found, "start_of_day", None)
    if suffix == ".vbo":
        return read_vbo(path)
    if suffix == ".parquet":
        return read_parquet(path), None
    if suffix == ".tdms":
        return read_tdms(path), None
    if suffix == ".csv" and is_racechrono(path):
        return read_racechrono(path)
    return None


# ------------------------------------------------------------------------------------------------- MATLAB


def read_mat(path: Path) -> Channels:
    """A MATLAB file: vectors next to a time vector (``t``, ``time``, ``tout``: as Nervus and many scripts save
    them), and Simulink's *structure with time* (``x.time``, ``x.signals.values``). Simulink ``timeseries``
    objects cannot be read outside MATLAB: save them as structures or arrays."""
    from scipy.io import loadmat

    try:
        data = loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except (ValueError, NotImplementedError, OSError) as exc:
        raise NervusError(f"{path.name}: {exc} (a MATLAB v7.3 file? save it with -v7)") from exc
    names = [k for k in data if not k.startswith("__")]
    out: Channels = {}

    def vector(v: Any) -> np.ndarray | None:
        a = np.asarray(v)
        if a.dtype.kind not in "fiub" or a.ndim not in (1, 2):
            return None
        if a.ndim == 2:
            if 1 not in a.shape:
                return None
            a = a.ravel()
        return a.astype(float) if a.size > 1 else None

    for name in names:  # structures with time
        v = data[name]
        if hasattr(v, "_fieldnames") and "time" in v._fieldnames:
            t = vector(v.time)
            sig = getattr(v, "signals", None)
            values = getattr(sig, "values", None) if sig is not None else getattr(v, "data", None)
            if t is None or values is None:
                continue
            arr = np.asarray(values, dtype=float)
            if arr.ndim == 1 and len(arr) == len(t):
                out[name] = (t, arr, "")
            elif arr.ndim == 2 and arr.shape[0] == len(t):
                for k in range(arr.shape[1]):
                    out[f"{name}[{k + 1}]" if arr.shape[1] > 1 else name] = (t, arr[:, k], "")
    time_name = next((n for n in names if n.lower() in _TIME_NAMES and vector(data[n]) is not None), None)
    if time_name is not None:
        t = vector(data[time_name])
        assert t is not None
        for name in names:
            if name == time_name:
                continue
            arr = np.asarray(data[name])
            if arr.dtype.kind not in "fiub":
                continue
            if arr.ndim == 1 and len(arr) == len(t):
                out[name] = (t, arr.astype(float), "")
            elif arr.ndim == 2 and arr.shape[0] == len(t):
                for k in range(arr.shape[1]):
                    out[f"{name}[{k + 1}]" if arr.shape[1] > 1 else name] = (t, arr[:, k].astype(float), "")
            elif arr.ndim == 2 and arr.shape[1] == len(t) and arr.shape[0] < arr.shape[1]:
                for k in range(arr.shape[0]):
                    out[f"{name}[{k + 1}]" if arr.shape[0] > 1 else name] = (t, arr[k].astype(float), "")
    if not out:
        raise NervusError(f"{path.name}: no signals with a time vector (name it t, time or tout)")
    return out


# ------------------------------------------------------------------------------------------------- Excel

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _cell_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref)
    k = 0
    for ch in letters.group(0) if letters else "A":
        k = k * 26 + ord(ch) - 64
    return k - 1


def xlsx_rows(path: Path) -> list[list[str]]:
    """The cells of the first sheet of an Excel workbook, as text (read from the file's XML: no Excel needed)."""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise NervusError(f"{path.name}: not an .xlsx workbook (an old .xls? save it as .xlsx or CSV)") from exc
    with z:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
        sheets = sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sheets:
            raise NervusError(f"{path.name}: the workbook has no sheet")
        first = min(sheets, key=lambda n: int(re.findall(r"\d+", n)[-1]))
        root = ElementTree.fromstring(z.read(first))
    rows: list[list[str]] = []
    for row in root.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", _NS):
            kind = c.get("t", "n")
            v = c.find("m:v", _NS)
            if kind == "s" and v is not None and v.text is not None:
                text = shared[int(v.text)]
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{{{_NS['m']}}}t"))
            else:
                text = v.text if v is not None and v.text is not None else ""
            cells[_cell_index(c.get("r", "A1"))] = text
        if cells:
            rows.append([cells.get(k, "") for k in range(max(cells) + 1)])
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


# ------------------------------------------------------------------------------------------------- VBOX


def read_vbo(path: Path) -> tuple[Channels, float | None]:
    """A Racelogic VBOX file: the columns of its ``[data]`` section; latitude and longitude (in minutes, the
    longitude positive to the west) become degrees, and the time (``hhmmss.ss``, UTC) seconds."""
    text = path.read_text(encoding="latin-1")
    section = ""
    names: list[str] = []
    units: list[str] = []
    data: list[list[str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            section = m.group(1).lower()
            continue
        if section == "column names":
            names = line.split()
        elif section == "channel units":
            units.append(line)
        elif section == "data":
            data.append(line.split())
    if not names or not data:
        raise NervusError(f"{path.name}: no [column names] and [data] (not a VBOX file?)")
    rows = [r for r in data if len(r) == len(names)]
    cols = {n.lower(): k for k, n in enumerate(names)}
    if "time" not in cols:
        raise NervusError(f"{path.name}: no time column")

    def column(k: int) -> np.ndarray:
        out = np.full(len(rows), np.nan)
        for i, r in enumerate(rows):
            with contextlib.suppress(ValueError):
                out[i] = float(r[k])
        return out

    raw = column(cols["time"])
    clock = np.floor(raw / 10000) * 3600 + np.floor(raw % 10000 / 100) * 60 + raw % 100
    clock = np.where(np.diff(clock, prepend=clock[0]) < -43200, clock + 86400, clock)  # past midnight
    clock = np.maximum.accumulate(np.where(np.isfinite(clock), clock, -np.inf))
    start = float(clock[0])
    t = clock - start
    out: Channels = {}
    nice = {"sats": ("Satellites", ""), "lat": ("Latitude", "°"), "long": ("Longitude", "°"),
            "velocity": ("Speed (GPS)", "km/h"), "heading": ("Heading", "°"), "height": ("Altitude", "m"),
            "vert-vel": ("Vertical speed", "km/h")}  # fmt: skip
    for name, k in cols.items():
        if name == "time":
            continue
        values = column(k)
        title, unit = nice.get(name, (names[k], ""))
        if name == "lat":
            values = values / 60
        elif name == "long":
            values = -values / 60  # VBOX: positive is west
        ok = np.isfinite(values)
        if ok.any():
            out[title] = (t[ok], values[ok], unit)
    return out, start


# ------------------------------------------------------------------------------------------------- RaceChrono


def is_racechrono(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as fh:
            return "racechrono" in fh.readline().lower()
    except OSError:
        return False


def read_racechrono(path: Path) -> tuple[Channels, float | None]:
    """A RaceChrono CSV export (format 3): a header row, a row of units and a row of sources, then the samples.
    Speeds in m/s become km/h; the time is the elapsed time, the clock time from the Unix time stamp."""
    import csv

    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    rows = list(csv.reader(lines))
    head = next((k for k, r in enumerate(rows) if r and r[0].strip().lower() in ("timestamp", "time (s)", "time")),
                None)  # fmt: skip
    if head is None:
        raise NervusError(f"{path.name}: no header row (a RaceChrono CSV export, format 3?)")
    names = [c.strip() for c in rows[head]]
    units = rows[head + 1] if head + 1 < len(rows) else []
    body = []
    for r in rows[head + 1 :]:
        try:
            float(r[0])
        except (ValueError, IndexError):
            continue  # the units and the sources
        body.append(r)
    if not body:
        raise NervusError(f"{path.name}: no samples")

    def column(k: int) -> np.ndarray:
        out = np.full(len(body), np.nan)
        for i, r in enumerate(body):
            with contextlib.suppress(ValueError, IndexError):
                out[i] = float(r[k])
        return out

    lower = [n.lower() for n in names]
    stamp = column(0)
    t = column(lower.index("elapsed_time")) if "elapsed_time" in lower else stamp - stamp[0]
    start = None
    if np.isfinite(stamp[0]) and stamp[0] > 1e9:
        d = datetime.fromtimestamp(float(stamp[0]))
        start = d.hour * 3600 + d.minute * 60 + d.second + d.microsecond / 1e6 - float(t[0])
    skip = {"timestamp", "fragment_id", "lap_number", "elapsed_time"}
    nice = {"latitude": "Latitude", "longitude": "Longitude", "speed": "Speed (GPS)", "altitude": "Altitude",
            "engine_rpm": "Engine RPM", "distance_traveled": "Distance"}  # fmt: skip
    out: Channels = {}
    for k, name in enumerate(names):
        if lower[k] in skip or not name:
            continue
        values = column(k)
        unit = units[k].strip() if k < len(units) else ""
        if unit == "m/s":
            values, unit = values * 3.6, "km/h"
        ok = np.isfinite(values) & np.isfinite(t)
        if ok.any():
            title = nice.get(lower[k], name)
            if title in out:
                title = f"{title} ({k + 1})"
            out[title] = (t[ok], values[ok], unit)
    return out, start


# ------------------------------------------------------------------------------------------------- columnar


def read_parquet(path: Path) -> Channels:
    """A Parquet table (pyarrow): one column per value, the time in a column called time, t or timestamp."""
    try:
        import pandas as pd

        frame = pd.read_parquet(path)
    except ImportError as exc:
        raise MissingDependencyError("Parquet files need pyarrow: pip install pyarrow") from exc
    return _frame_channels(frame, path.name)


def _frame_channels(frame: Any, name: str) -> Channels:
    cols = [str(c) for c in frame.columns]
    tcol = next((c for c in cols if c.lower() in _TIME_NAMES), None)
    if tcol is not None:
        t = frame[tcol].to_numpy()
    elif frame.index.dtype.kind in "fiM":
        t = frame.index.to_numpy()
    else:
        raise NervusError(f"{name}: no time column (time, t or timestamp)")
    if np.asarray(t).dtype.kind == "M":
        t = (t - t[0]).astype("timedelta64[ns]").astype(float) / 1e9
    t = np.asarray(t, dtype=float)
    out: Channels = {}
    for c in cols:
        if c == tcol:
            continue
        values = frame[c].to_numpy()
        if values.dtype.kind not in "fiub":
            continue
        out[c] = (t, values.astype(float), "")
    return out


def read_tdms(path: Path) -> Channels:
    """An NI TDMS file (npTDMS): every numeric channel with its time track (``wf_increment``), named
    ``group/channel``."""
    try:
        from nptdms import TdmsFile  # type: ignore[import-not-found]
    except ImportError as exc:
        raise MissingDependencyError("TDMS files need npTDMS: pip install npTDMS") from exc
    out: Channels = {}
    with TdmsFile.open(str(path)) as tdms:
        for group in tdms.groups():
            for channel in group.channels():
                data = np.asarray(channel[:])
                if data.dtype.kind not in "fiub" or data.size < 2:
                    continue
                try:
                    t = np.asarray(channel.time_track(), dtype=float)
                except (KeyError, ValueError):
                    t = np.arange(data.size, dtype=float)
                unit = str(channel.properties.get("unit_string", ""))
                out[f"{group.name}/{channel.name}"] = (t, data.astype(float), unit)
    return out
