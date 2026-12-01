"""GPX files: routes from a phone, a sports watch or a GPS logger, read as a run (latitude, longitude, elevation,
speed); and a run's route written as GPX for a map service::

    channels = read_gpx("ride.gpx")      # {"Latitude": (t, lat, "°"), "Longitude": …, "Speed (GPS)": …}
    write_gpx("drive.gpx", t, lat, lon, start_of_day=None, name="drive")

Only the track points and their times are read (waypoints and routes without times are not a drive).
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np


def _time(text: str) -> float | None:
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def read_gpx(path: str | Path) -> tuple[dict[str, tuple[np.ndarray, np.ndarray, str]], float | None]:
    """The track of a GPX file as channels (times from the first point) and the clock time of its start (seconds
    after midnight, local time), if the points have times."""
    root = ET.parse(str(path)).getroot()
    ns = {"g": root.tag[1:].split("}")[0]} if root.tag.startswith("{") else {}
    q = "g:" if ns else ""
    times, lat, lon, ele = [], [], [], []
    for pt in root.iterfind(f".//{q}trkpt", ns):
        when = pt.find(f"{q}time", ns)
        stamp = _time(when.text) if when is not None and when.text else None
        if stamp is None:
            continue
        times.append(stamp)
        lat.append(float(pt.get("lat", "nan")))
        lon.append(float(pt.get("lon", "nan")))
        e = pt.find(f"{q}ele", ns)
        ele.append(float(e.text) if e is not None and e.text else math.nan)
    if len(times) < 2:
        raise ValueError(f"{Path(path).name}: no track points with times")
    t = np.asarray(times, dtype=float)
    order = np.argsort(t, kind="stable")
    t, la, lo, el = t[order], np.asarray(lat)[order], np.asarray(lon)[order], np.asarray(ele)[order]
    rad = np.radians
    a = (
        np.sin(np.diff(rad(la)) / 2) ** 2
        + np.cos(rad(la[:-1])) * np.cos(rad(la[1:])) * np.sin(np.diff(rad(lo)) / 2) ** 2
    )
    meters = 2 * 6371008.8 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    dt = np.diff(t)
    speed = np.concatenate(([0.0], np.where(dt > 0, meters / np.where(dt > 0, dt, 1) * 3.6, 0.0)))
    start = datetime.fromtimestamp(t[0]).astimezone()
    day = start.hour * 3600 + start.minute * 60 + start.second + start.microsecond / 1e6
    rel = t - t[0]
    out = {"Latitude": (rel, la, "°"), "Longitude": (rel, lo, "°"), "Speed (GPS)": (rel, speed, "km/h")}
    if np.isfinite(el).any():
        out["Elevation"] = (rel, el, "m")
    return out, day


def write_gpx(path: str | Path, t: np.ndarray, lat: np.ndarray, lon: np.ndarray, start_of_day: float | None = None,
              name: str = "Nervus", day: datetime | None = None) -> Path:  # fmt: skip
    """A track as GPX 1.1. With *start_of_day* (the clock time of t = 0) the points get times (on *day*, today
    if not given); points without a position are left out."""
    p = Path(path)
    if p.suffix.lower() != ".gpx":
        p = p.with_suffix(".gpx")
    base = None
    if start_of_day is not None:
        d = (day or datetime.now()).astimezone()
        base = d.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(seconds=start_of_day)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<gpx version="1.1" creator="Nervus" xmlns="http://www.topografix.com/GPX/1/1">',
             f"  <trk><name>{escape(name)}</name><trkseg>"]  # fmt: skip
    for ti, la, lo in zip(np.asarray(t, float), np.asarray(lat, float), np.asarray(lon, float), strict=False):
        if not (np.isfinite(la) and np.isfinite(lo)) or (abs(la) < 1e-6 and abs(lo) < 1e-6):
            continue
        when = ""
        if base is not None:
            stamp = (base + timedelta(seconds=float(ti))).astimezone(UTC)
            when = f"<time>{stamp.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3]}Z</time>"
        lines.append(f'    <trkpt lat="{la:.7f}" lon="{lo:.7f}">{when}</trkpt>')
    lines += ["  </trkseg></trk>", "</gpx>", ""]
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


def write_kml(path: str | Path, lat: np.ndarray, lon: np.ndarray, name: str = "Nervus",
              marks: list[tuple[float, float, str]] | None = None) -> Path:  # fmt: skip
    """The route as KML (Google Earth, Google My Maps): a line, and *marks* (latitude, longitude, text) as
    placemarks; points without a position are left out."""
    p = Path(path)
    if p.suffix.lower() != ".kml":
        p = p.with_suffix(".kml")
    coords = " ".join(f"{lo:.7f},{la:.7f}" for la, lo in zip(np.asarray(lat, float), np.asarray(lon, float),
                                                             strict=False)
                      if np.isfinite(la) and np.isfinite(lo) and not (abs(la) < 1e-6 and abs(lo) < 1e-6))  # fmt: skip
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
             f"  <name>{escape(name)}</name>",
             '  <Style id="route"><LineStyle><color>ffd06f1f</color><width>4</width></LineStyle></Style>',
             f"  <Placemark><name>{escape(name)}</name><styleUrl>#route</styleUrl>",
             f"    <LineString><tessellate>1</tessellate><coordinates>{coords}</coordinates></LineString>",
             "  </Placemark>"]  # fmt: skip
    for la, lo, text in marks or []:
        lines.append(f"  <Placemark><name>{escape(text)}</name><Point><coordinates>{lo:.7f},{la:.7f}"
                     "</coordinates></Point></Placemark>")  # fmt: skip
    lines += ["</Document></kml>", ""]
    p.write_text("\n".join(lines), encoding="utf-8")
    return p
