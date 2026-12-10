"""Data Inspector projects (``.nervplot``): how a set of logs and results is looked at.

A project keeps *what is shown and how*, never the data itself: the files it was loaded from (logs, results and
measurements, referred to by their path, so a log is never changed), new names for signals, computed signals,
the plots and which signals each one shows, reference lines, highlighted zones, notes, titles and axis labels::

    from nervus.inspector_project import InspectorProject, replace_names

    project = InspectorProject.load("drive.nervplot")
    project.sources[0].path              # 'logs/2026-11-28 17-04-34.csv'
    project.renames["drive.csv"]         # {'Motor RPM': 'Engine speed', ...}
    project.lines                        # lines in every plot (an event at a time, say)
    project.plots[0].zones               # zones in one plot (a band of values, a stretch of time)
    replace_names(["Motor RPM", "Motor RPM x1000"], "Motor", "Engine")  # {'Motor RPM': 'Engine RPM', ...}

Lines and zones belong either to one plot (``Plot.lines``, ``Plot.zones``) or to every plot
(``InspectorProject.lines``, ``InspectorProject.zones``), so a time marker is stored once however the signals are
arranged.

The file is JSON. Paths are stored relative to the project file when they are below its folder, so a folder
with the project and its logs can be moved or shared.

Computed signals are written with the names of other signals: ``{Engine RPM} / {Speed}``, or ``rpm / speed``
for names that are Python identifiers, with functions such as ``smooth(x, 2)``, ``ddt(x)`` (the derivative) and
``integral(x)`` (see :func:`evaluate`). Nothing is executed: the expression is evaluated from its syntax tree.
"""

from __future__ import annotations

import ast
import functools
import itertools
import json
import math
import os
import re
import warnings
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

import numpy as np

SUFFIX = ".nervplot"
VERSION = 2
LINE_STYLES = ("solid", "dash", "dot", "dashdot")


@dataclass
class RefLine:
    """A horizontal line at a value (a limit, a target) or a vertical line at a time (an event)."""

    vertical: bool
    value: float
    label: str = ""
    style: str = "dash"
    """One of :data:`LINE_STYLES`."""
    color: str = ""
    """``#rrggbb``; empty: the theme's colour for lines."""
    width: float = 1.5


@dataclass
class Zone:
    """A highlighted range: of time (*vertical*: a band across the plot from *start* to *end* seconds, e.g. a
    gear, a test phase) or of values (a horizontal band: the normal range of a temperature, say)."""

    vertical: bool
    start: float
    end: float
    label: str = ""
    color: str = ""
    """``#rrggbb``; empty: the theme's accent colour."""
    opacity: float = 0.15


@dataclass
class Note:
    """A text in a plot, at a time and a value (``braked hard here``)."""

    x: float
    y: float
    text: str


@dataclass
class Bookmark:
    """A saved view to come back to: a time range and, if kept, the signals of each plot."""

    name: str
    start: float
    end: float
    plots: list[list[str]] | None = None
    """The signals of each plot when it was saved (None: the plots are left as they are)."""
    note: str = ""


@dataclass
class Style:
    """How a signal is drawn (every run of it). Empty colour: the next colour of the theme."""

    color: str = ""
    width: float = 2.0
    line: str = "solid"
    """One of :data:`LINE_STYLES`, or ``none`` (markers only)."""
    markers: bool = False
    """A dot at every sample (how often a value was logged)."""


@dataclass
class Derived:
    """A computed signal: an expression of other signals (see :func:`evaluate`)."""

    name: str
    expression: str
    unit: str = ""


AXES = ("shared", "unit", "signal")
"""How a plot's y axes are shared (see :attr:`Plot.axes`)."""
MIN_SIZE, MAX_SIZE = 0.25, 6.0
"""The smallest and largest height of a plot compared to the others."""


@dataclass
class Plot:
    """One plot: the signals it shows (by their shown names), its title, its y-axis label and range, and the
    lines, zones and notes of this plot only. With *x_signal*, the signals are drawn against that signal instead
    of time (engine speed against vehicle speed shows the gears)."""

    signals: list[str] = field(default_factory=list)
    title: str = ""
    ylabel: str = ""
    ymin: float | None = None
    ymax: float | None = None
    lines: list[RefLine] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    x_signal: str = ""
    normalized: bool = False
    """Every signal scaled to 0..1 (its minimum to its maximum), to compare shapes of different units."""
    log_y: bool = False
    histogram: int = 0
    """A histogram with this many bins instead of a curve: how long each signal was at each value (0: off)."""
    spectrum: bool = False
    """The amplitude of each frequency instead of the curve (an FFT): vibration, oscillation, noise."""
    xy_mode: str = "line"
    """How an x-y plot draws: ``line`` (in time order), ``points``, or ``binned`` (the mean of each signal in
    *xy_bins* equal ranges of the x signal: fuel consumption against speed, say)."""
    color_by: str = ""
    """In an x-y plot of points: the signal whose value colours each point (a colour bar shows the scale)."""
    xy_bins: int = 20
    right: list[str] = field(default_factory=list)
    """Signals drawn against a second y axis on the right (another unit in the same plot: speed and engine
    speed, say)."""
    axes: str = "shared"
    """The y axes of a plot over time: ``shared`` (one, and the right one), ``unit`` (an axis for each unit) or
    ``signal`` (an axis for each signal, in its colour), side by side on the left as in INCA's MDA."""
    size: float = 1.0
    """The plot's height compared to the others (2: twice as tall)."""

    @property
    def over_time(self) -> bool:
        """Drawn against time (not against another signal, not a histogram)."""
        return not self.x_signal and not self.histogram and not self.spectrum


@dataclass
class Source:
    """A file a run was loaded from (a log, a result or a measurement) and the run's label."""

    label: str
    path: str
    dbc: str | None = None


@dataclass
class InspectorProject:
    sources: list[Source] = field(default_factory=list)
    shown_runs: list[str] = field(default_factory=list)
    renames: dict[str, dict[str, str]] = field(default_factory=dict)
    """Run label -> {name in the file: name shown}."""
    plots: list[Plot] = field(default_factory=lambda: [Plot()])
    xlabel: str = ""
    difference: bool = False
    lines: list[RefLine] = field(default_factory=list)
    """Lines in every plot."""
    zones: list[Zone] = field(default_factory=list)
    """Zones in every plot."""
    styles: dict[str, Style] = field(default_factory=dict)
    """Shown signal name -> how it is drawn."""
    derived: list[Derived] = field(default_factory=list)
    xrange: tuple[float, float] | None = None
    """The time range shown (None: everything)."""
    offsets: dict[str, float] = field(default_factory=dict)
    """Run label -> seconds it is shown later (to line runs up; see the Data Inspector's *Shift in time*)."""
    video: dict[str, Any] = field(default_factory=dict)
    """The video shown with the plots: ``path``, and ``offset``, the log time of the video's start (seconds)."""
    bookmarks: list[Bookmark] = field(default_factory=list)

    # ------------------------------------------------------------------ names

    def shown_name(self, run: str, name: str) -> str:
        return self.renames.get(run, {}).get(name, name)

    def original_name(self, run: str, shown: str) -> str:
        for original, new in self.renames.get(run, {}).items():
            if new == shown:
                return original
        return shown

    def rename(self, run: str, original: str, new: str) -> None:
        """Show *original* (a name in the run's file) as *new*; the plots and its style follow."""
        old = self.shown_name(run, original)
        names = self.renames.setdefault(run, {})
        if new == original:
            names.pop(original, None)
        else:
            names[original] = new
        if not names:
            self.renames.pop(run, None)
        self._follow(old, new)

    def _follow(self, old: str, new: str) -> None:
        for plot in self.plots:
            plot.signals = [new if s == old else s for s in plot.signals]
            plot.right = [new if s == old else s for s in plot.right]
            if plot.x_signal == old:
                plot.x_signal = new
        if old in self.styles and new not in self.styles:
            self.styles[new] = self.styles.pop(old)

    def reset_names(self, run: str | None = None) -> None:
        """Show the names of the files again (of one run, or of all)."""
        runs = [run] if run is not None else list(self.renames)
        for r in runs:
            for original in list(self.renames.get(r, {})):
                self.rename(r, original, original)

    # ------------------------------------------------------------------ plots

    def plot_of(self, signal: str) -> int | None:
        return next((k for k, p in enumerate(self.plots) if signal in p.signals), None)

    def shown_signals(self) -> list[str]:
        return [s for p in self.plots for s in p.signals]

    def add_signal(self, signal: str, plot: int) -> None:
        """Show *signal* in plot *plot* (moved there if another plot showed it); ``len(plots)``: a new plot."""
        self.remove_signal(signal, prune=False)
        while plot >= len(self.plots):
            self.plots.append(Plot())
        self.plots[plot].signals.append(signal)

    def remove_signal(self, signal: str, prune: bool = True) -> None:
        """Hide *signal*; a plot left empty by it is removed (one plot always stays)."""
        for p in list(self.plots):
            if signal in p.right:
                p.right.remove(signal)
            if signal in p.signals:
                p.signals.remove(signal)
                if prune and not p.signals and len(self.plots) > 1:
                    self.plots.remove(p)

    def move_plot(self, index: int, to: int) -> int:
        """Move a plot up or down in the list; returns where it is now."""
        if not 0 <= index < len(self.plots):
            return index
        to = max(0, min(to, len(self.plots) - 1))
        self.plots.insert(to, self.plots.pop(index))
        return to

    def one_plot(self) -> None:
        """Every shown signal in one plot (the first plot's title and labels stay, every plot's lines, zones and
        notes go with it)."""
        first = self.plots[0] if self.plots else Plot()
        first.signals = self.shown_signals()
        first.right = [s for p in self.plots for s in p.right if s in first.signals]
        first.lines = _unique([x for p in self.plots for x in p.lines])
        first.zones = _unique([x for p in self.plots for x in p.zones])
        first.notes = _unique([x for p in self.plots for x in p.notes])
        self.plots = [first]

    def split(self) -> None:
        """One plot per shown signal. A plot's own lines, zones and notes go to the plot of its first signal;
        those of every plot stay in every plot."""
        new = []
        for p in self.plots:
            for k, s in enumerate(p.signals):
                if k == 0:
                    new.append(Plot([s], p.title, p.ylabel, p.ymin, p.ymax, list(p.lines), list(p.zones),
                                    list(p.notes), p.x_signal, p.normalized, p.log_y))  # fmt: skip
                else:
                    new.append(Plot([s], x_signal=p.x_signal, log_y=p.log_y))
        self.plots = new or [Plot()]

    def group(self, key: dict[str, str]) -> None:
        """One plot per group of shown signals with the same *key* (their unit, say). A plot's lines, zones and
        notes go to the plot of its first signal; a group that is exactly an old plot keeps its title and
        range."""
        groups: dict[str, list[str]] = {}
        for s in self.shown_signals():
            groups.setdefault(key.get(s, ""), []).append(s)
        new = {unit: Plot(signals, ylabel=unit) for unit, signals in groups.items()}
        for p in self.plots:
            if not p.signals:
                continue
            target = new[key.get(p.signals[0], "")]
            target.lines = _unique(target.lines + p.lines)
            target.zones = _unique(target.zones + p.zones)
            target.notes = _unique(target.notes + p.notes)
            if set(target.signals) == set(p.signals):
                target.title, target.ymin, target.ymax, target.log_y = p.title, p.ymin, p.ymax, p.log_y
                target.ylabel = p.ylabel or target.ylabel
        self.plots = list(new.values()) or [Plot()]

    # ------------------------------------------------------------------ lines and zones

    def add_line(self, line: RefLine, plot: int | None = None) -> RefLine:
        """A line in plot *plot*, or in every plot (``None``)."""
        (self.lines if plot is None else self.plots[plot].lines).append(line)
        return line

    def add_zone(self, zone: Zone, plot: int | None = None) -> Zone:
        """A zone in plot *plot*, or in every plot (``None``)."""
        if zone.end < zone.start:
            zone.start, zone.end = zone.end, zone.start
        (self.zones if plot is None else self.plots[plot].zones).append(zone)
        return zone

    def remove_item(self, item: RefLine | Zone | Note) -> bool:
        """Remove a line, zone or note wherever it is."""
        for owner in (self, *self.plots):
            for attr in ("lines", "zones", "notes"):
                items = getattr(owner, attr, None)
                if items is not None and any(x is item for x in items):
                    setattr(owner, attr, [x for x in items if x is not item])
                    return True
        return False

    # ------------------------------------------------------------------ computed signals

    def derived_named(self, name: str) -> Derived | None:
        return next((d for d in self.derived if d.name == name), None)

    # ------------------------------------------------------------------ files

    def to_dict(self, folder: Path | None = None) -> dict[str, Any]:
        data = asdict(self)
        data["version"] = VERSION
        for s in data["sources"]:
            s["path"] = _relative(s["path"], folder)
            if s["dbc"]:
                s["dbc"] = _relative(s["dbc"], folder)
        if data["video"].get("path"):
            data["video"]["path"] = _relative(data["video"]["path"], folder)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any], folder: Path | None = None) -> InspectorProject:
        def absolute(p: str | None) -> str | None:
            if p is None or folder is None or os.path.isabs(p):
                return p
            return str((folder / p).resolve())

        sources = [
            Source(s["label"], absolute(s["path"]) or "", absolute(s.get("dbc"))) for s in data.get("sources", [])
        ]
        plots = []
        for p in data.get("plots", []):
            plot = _make(Plot, p)
            plot.signals = list(p.get("signals", []))
            plot.right = [x for x in p.get("right", []) if x in plot.signals]
            plot.axes = plot.axes if plot.axes in AXES else "shared"
            plot.size = min(MAX_SIZE, max(MIN_SIZE, float(plot.size)))
            plot.lines = [_make(RefLine, x) for x in p.get("lines", [])]
            plot.zones = [_make(Zone, x) for x in p.get("zones", [])]
            plot.notes = [_make(Note, x) for x in p.get("notes", [])]
            plots.append(plot)
        project = cls(sources, list(data.get("shown_runs", [])),
                      {r: dict(m) for r, m in data.get("renames", {}).items()}, plots or [Plot()],
                      data.get("xlabel", ""), bool(data.get("difference", False)),
                      [_make(RefLine, x) for x in data.get("lines", [])],
                      [_make(Zone, x) for x in data.get("zones", [])],
                      {n: _make(Style, s) for n, s in data.get("styles", {}).items()},
                      [_make(Derived, d) for d in data.get("derived", [])])  # fmt: skip
        xr = data.get("xrange")
        project.xrange = (float(xr[0]), float(xr[1])) if xr and len(xr) == 2 else None
        project.offsets = {str(k): float(v) for k, v in dict(data.get("offsets", {})).items()}
        for b in data.get("bookmarks", []):
            mark = _make(Bookmark, b)
            mark.start, mark.end = float(mark.start), float(mark.end)
            mark.plots = [list(map(str, p)) for p in b["plots"]] if b.get("plots") else None
            project.bookmarks.append(mark)
        video = dict(data.get("video") or {})
        if video.get("path"):
            project.video = {"path": absolute(str(video["path"])), "offset": float(video.get("offset", 0.0))}
        if int(data.get("version", 1)) < 2:
            project._lift_shared_lines()
        return project

    def _lift_shared_lines(self) -> None:
        """Version 1 kept a copy of a time line in every plot: keep it once, in every plot."""
        if len(self.plots) < 2:
            return
        keys = [{_key(x) for x in p.lines if x.vertical} for p in self.plots]
        shared = set.intersection(*keys)
        for p in self.plots:
            for x in p.lines:
                if _key(x) in shared and not any(_key(y) == _key(x) for y in self.lines):
                    self.lines.append(x)
            p.lines = [x for x in p.lines if _key(x) not in shared]

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        if p.suffix != SUFFIX:
            p = p.with_suffix(SUFFIX)
        p.write_text(json.dumps(self.to_dict(p.parent.resolve()), indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> InspectorProject:
        p = Path(path)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return cls.from_dict(data, p.parent.resolve())
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"{p.name} is not a Data Inspector project: {exc}") from exc


def _make(cls: Any, data: Mapping[str, Any]) -> Any:
    """A dataclass from a dict, ignoring unknown keys (files of newer versions) and keeping defaults."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


def _key(x: Any) -> tuple[Any, ...]:
    return tuple(asdict(x).values())


def _unique(items: list[Any]) -> list[Any]:
    out, seen = [], set()
    for x in items:
        if _key(x) not in seen:
            seen.add(_key(x))
            out.append(x)
    return out


def _relative(path: str, folder: Path | None) -> str:
    if folder is None:
        return path
    try:
        return Path(path).resolve().relative_to(folder).as_posix()
    except ValueError:  # not below the project's folder
        return str(Path(path).resolve())


def replace_names(names: Iterable[str], find: str, replace: str, regex: bool = False,
                  match_case: bool = False) -> dict[str, str]:  # fmt: skip
    """Search and replace in signal names: {name: new name} for the names that change. With *regex*, *find* is a
    regular expression and *replace* may use ``\\1`` for its groups. Raises ``re.error`` for a bad expression."""
    if not find:
        return {}
    flags = 0 if match_case else re.IGNORECASE
    pattern = re.compile(find if regex else re.escape(find), flags)
    out = {}
    for name in names:
        new = pattern.sub(replace if regex else replace.replace("\\", "\\\\"), name)
        if new != name:
            out[name] = new
    return out


def clashes(names: Iterable[str], changes: dict[str, str]) -> list[str]:
    """Shown names that two signals of one run would share after *changes*."""
    seen: dict[str, int] = {}
    for n in names:
        new = changes.get(n, n)
        seen[new] = seen.get(new, 0) + 1
    return sorted(n for n, k in seen.items() if k > 1)


# --------------------------------------------------------------------------------------------- expressions

_BRACED = re.compile(r"\{([^{}]+)\}")


def expression_names(expression: str) -> list[str]:
    """The signal names an expression uses (``{Engine RPM} / speed`` -> ['Engine RPM', 'speed'])."""
    names = [m.strip() for m in _BRACED.findall(expression)]
    try:
        tree = ast.parse(_BRACED.sub("0", expression), mode="eval")
    except SyntaxError:
        return names
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id not in called and n.id not in _CONSTANTS and n.id != "t":
            names.append(n.id)
    return list(dict.fromkeys(names))


def _smooth(t: np.ndarray, x: np.ndarray, seconds: float = 1.0) -> np.ndarray:
    """A centred moving average over *seconds* (on the time stamps, so uneven sampling is fine)."""
    x = np.asarray(x, dtype=float)
    if seconds <= 0 or len(x) < 2:
        return x
    ok = np.isfinite(x)
    c = np.concatenate(([0.0], np.cumsum(np.where(ok, x, 0.0))))
    n = np.concatenate(([0], np.cumsum(ok)))
    lo = np.searchsorted(t, t - seconds / 2, side="left")
    hi = np.searchsorted(t, t + seconds / 2, side="right")
    count = n[hi] - n[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(count > 0, (c[hi] - c[lo]) / count, np.nan)


def _median(t: np.ndarray, x: np.ndarray, seconds: float = 1.0) -> np.ndarray:
    """A centred moving median over *seconds*: removes single spikes (a misread value) and keeps steps sharp."""
    x = np.asarray(x, dtype=float)
    if seconds <= 0 or len(x) < 3:
        return x
    lo = np.searchsorted(t, t - seconds / 2, side="left")
    hi = np.searchsorted(t, t + seconds / 2, side="right")
    width = int(np.max(hi - lo))
    padded = np.concatenate((x, [np.nan]))  # index len(x): the filler for windows shorter than the widest
    out = np.empty_like(x)
    rows = max(1, 4_000_000 // max(width, 1))  # windows at a time: a few million values in memory at most
    offsets = np.arange(width)
    for start in range(0, len(x), rows):
        idx = lo[start : start + rows, None] + offsets
        idx = np.where(idx < hi[start : start + rows, None], idx, len(x))
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # an all-NaN window: NaN, as wanted
            out[start : start + rows] = np.nanmedian(padded[idx], axis=1)
    return out


def _count(t: np.ndarray, x: np.ndarray) -> np.ndarray:
    """How many times *x* became true (non-zero) up to each moment: gear changes, knock events, stops."""
    on = np.nan_to_num(np.asarray(x, dtype=float)) != 0
    rises = np.concatenate(([on[0]], on[1:] & ~on[:-1])) if len(on) else on
    return np.cumsum(rises).astype(float)


def _seconds(t: np.ndarray, condition: np.ndarray) -> np.ndarray:
    """How many seconds *condition* has held up to each moment (time above a limit, in a gear, idling)."""
    on = np.nan_to_num(np.asarray(condition, dtype=float)) != 0
    if len(t) < 2:
        return np.zeros(len(t))
    return np.concatenate(([0.0], np.cumsum(np.diff(t) * on[:-1])))


def _sample(t: np.ndarray, x: np.ndarray, period: float = 1.0) -> np.ndarray:
    """*x* resampled every *period* seconds and held in between (as a slower logger would have seen it)."""
    x = np.asarray(x, dtype=float)
    if period <= 0 or not len(t):
        return x
    grid = np.floor((t - t[0]) / period) * period + t[0]
    k = np.clip(np.searchsorted(t, grid, side="right") - 1, 0, len(t) - 1)
    return x[k]


def _delay(t: np.ndarray, x: np.ndarray, seconds: float = 0.0) -> np.ndarray:
    """*x* as it was *seconds* earlier (NaN before the run had that much time); a negative delay looks ahead."""
    x = np.asarray(x, dtype=float)
    if not len(t):
        return x
    return np.interp(t - seconds, t, x, left=np.nan, right=np.nan)


def _percentile(t: np.ndarray, x: np.ndarray, percent: float = 50.0) -> np.ndarray:
    """The value *x* was below for *percent* % of the samples, over the whole run (a constant)."""
    x = np.asarray(x, dtype=float)
    ok = x[np.isfinite(x)]
    return np.full(len(t), float(np.percentile(ok, percent)) if ok.size else np.nan)


def _interp(x: Any, xs: Any, ys: Any) -> np.ndarray:
    """A look-up table: *x* through the breakpoints *xs* and their values *ys* (lists), straight lines in between
    and the end values beyond."""
    xs, ys = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    if xs.ndim != 1 or xs.shape != ys.shape or len(xs) < 2:
        raise ValueError("interp(x, [breakpoints], [values]): two lists of the same length, at least two each")
    order = np.argsort(xs)
    return np.interp(np.asarray(x, dtype=float), xs[order], ys[order])


_TABLES: dict[tuple[str, float], tuple[np.ndarray, np.ndarray]] = {}


def read_table(path: str) -> tuple[np.ndarray, np.ndarray]:
    """The first two numeric columns of a CSV file (a header line is skipped; ``,`` ``;`` or tab between values,
    a decimal comma with ``;``)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ValueError(f"lookup(): no file {path!r}")
    key = (str(p.resolve()), p.stat().st_mtime)
    if key in _TABLES:
        return _TABLES[key]
    xs, ys = [], []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [c.replace(",", ".") for c in line.split(";")] if ";" in line else re.split(r"[,\t]", line)
        try:
            a, b = float(parts[0]), float(parts[1])
        except (ValueError, IndexError):
            continue  # a header or a note
        xs.append(a)
        ys.append(b)
    if len(xs) < 2:
        raise ValueError(f"lookup(): {p.name} needs two columns of numbers, at least two rows")
    _TABLES[key] = (np.array(xs), np.array(ys))
    return _TABLES[key]


def _lookup(x: Any, path: str) -> np.ndarray:
    """*x* through the table in a CSV file (breakpoints in the first column, values in the second)."""
    xs, ys = read_table(path)
    return _interp(x, xs, ys)


def _lowpass(t: np.ndarray, x: np.ndarray, tau: float = 1.0) -> np.ndarray:
    """A first-order low-pass filter with time constant *tau* seconds."""
    x = np.asarray(x, dtype=float)
    y = np.empty_like(x)
    if not len(x):
        return y
    y[0] = x[0]
    for k in range(1, len(x)):
        a = 1.0 - math.exp(-(t[k] - t[k - 1]) / tau) if tau > 0 else 1.0
        y[k] = y[k - 1] + a * (x[k] - y[k - 1]) if np.isfinite(x[k]) and np.isfinite(y[k - 1]) else x[k]
    return y


def _ddt(t: np.ndarray, x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    if len(x) < 2:
        return np.zeros_like(x)
    return np.gradient(x, t)


def _integral(t: np.ndarray, x: np.ndarray) -> np.ndarray:
    x = np.nan_to_num(np.asarray(x, dtype=float))
    return np.concatenate(([0.0], np.cumsum(np.diff(t) * (x[1:] + x[:-1]) / 2)))


_CONSTANTS = {"pi": math.pi, "e": math.e, "nan": math.nan, "inf": math.inf}


def between_samples(t: np.ndarray, y: np.ndarray, gap: float = 30.0) -> np.ndarray:
    """A signal at every time stamp of *t*, drawn straight between its own samples: a log samples each signal at its
    own times (NaN in between), so two signals seldom have a value at the same moment. NaN before its first sample,
    after its last, and inside a gap of more than *gap* seconds (nothing is made up there)."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    ok = np.isfinite(y)
    if ok.all() or ok.sum() < 2 or y.shape != t.shape:
        return y
    ts, ys = t[ok], y[ok]
    out = np.interp(t, ts, ys, left=np.nan, right=np.nan)
    k = np.clip(np.searchsorted(ts, t, side="right"), 1, len(ts) - 1)
    out[(ts[k] - ts[k - 1] > gap) & ~ok] = np.nan
    return out


def drive_signals(names: Iterable[str], unit: Callable[[str], str]) -> tuple[str | None, str | None]:
    """The engine speed and the vehicle speed among a log's signals (None: not found), by their units: ``rpm``
    (not a scaled ``x1000`` copy) and ``km/h`` (the car's own speed before the GPS's, and not an average)."""
    names = list(names)
    rpm = next((n for n in names if unit(n).lower() == "rpm" and "x1000" not in n.lower()), None)
    kmh = [n for n in names if unit(n) == "km/h"]
    averages = ("medel", "average", "genomsnitt", "mittel", "avg")
    speed = next((n for n in kmh if "gps" not in n.lower() and not any(w in n.lower() for w in averages)),
                 next((n for n in kmh if not any(w in n.lower() for w in averages)), None))  # fmt: skip
    return rpm, speed


def typical_gear_speeds(gears: int) -> np.ndarray:
    """The speed (km/h) each of *gears* forward gears is usually driven at: from 10 km/h in 1st to 90 km/h in
    the top gear, the same step from gear to gear (a driver changes up at much the same engine speed)."""
    if gears <= 1:
        return np.array([50.0])
    return 10.0 * 9.0 ** (np.arange(gears) / (gears - 1))


def _gear_numbers(speeds: np.ndarray, typical: np.ndarray) -> np.ndarray:
    """Gear numbers (from 1, rising) for ratios found in order from the lowest gear, whose median speeds are
    *speeds*: the numbering whose usual speeds (*typical*, one per gear) are closest to them."""
    m, n = len(speeds), len(typical)
    cost = np.abs(np.log(np.maximum(speeds, 1.0))[:, None] - np.log(np.maximum(typical, 1.0))[None, :])
    best = np.full((m, n), np.inf)
    best[0] = cost[0]
    for k in range(1, m):
        best[k, k:] = cost[k, k:] + np.minimum.accumulate(best[k - 1])[k - 1 : n - 1]
    numbers = np.zeros(m, dtype=int)
    numbers[-1] = int(np.argmin(best[-1]))
    for k in range(m - 2, -1, -1):  # back along the cheapest path: each gear below the next one
        numbers[k] = int(np.argmin(best[k, : numbers[k + 1]]))
    return numbers + 1


def _drive_ratios(rpm: np.ndarray, speed: np.ndarray) -> np.ndarray:
    """Engine speed per vehicle speed (rpm per km/h) where the car moves with the engine running, else NaN."""
    rpm, speed = np.asarray(rpm, dtype=float), np.asarray(speed, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where((speed > 5) & (rpm > 600), rpm / speed, np.nan)


def _ratio_levels(ratios: np.ndarray, count: int) -> np.ndarray:
    """The log of the ratios driven at most (the peaks of their distribution, at least 8 % apart), the highest
    first, at most *count* of them."""
    logr = np.log(ratios)
    lo, hi = float(np.percentile(logr, 0.5)), float(np.percentile(logr, 99.5))
    if hi - lo < 1e-6:
        return np.array([lo])
    counts, edges = np.histogram(logr, bins=120, range=(lo, hi))
    smooth = np.convolve(counts, np.array([1, 2, 3, 2, 1]) / 9, mode="same")
    centres = (edges[:-1] + edges[1:]) / 2
    padded = np.concatenate(([-1.0], smooth, [-1.0]))  # a peak may be in the first or the last bin
    highest = float(np.max(smooth))
    peaks = [k for k in range(len(smooth)) if padded[k + 1] >= padded[k] and padded[k + 1] > padded[k + 2]
             and smooth[k] >= 0.04 * highest]  # fmt: skip
    # keep peaks at least 8 % apart in ratio (gears are further apart than that), the higher first
    kept: list[int] = []
    for k in sorted(peaks, key=lambda k: -smooth[k]):
        if all(abs(centres[k] - centres[j]) > 0.08 for j in kept):
            kept.append(k)
    return np.sort(centres[kept[:count]])[::-1]


@dataclass
class FoundGear:
    """A gear found in drives by :func:`find_gear_ratios`."""

    ratio: float
    """Engine speed per vehicle speed in this gear (rpm per km/h)."""
    gear: int
    """The gear number it most likely is (1: first gear)."""
    share: float
    """The part of the driving time spent in it (0 to 1)."""
    speed: float
    """The median speed it was driven at (km/h)."""


def find_gear_ratios(
    drives: Iterable[tuple[np.ndarray, np.ndarray]], gears: int = 6, speeds: Sequence[float] | None = None
) -> list[FoundGear]:
    """The gears of a car, from drives of it: (engine speed, vehicle speed in km/h) of each. All drives are taken
    together, so a gear one drive hardly used is still found. The gears are numbered as :func:`estimate_gears`
    does; give the result to ``gear()`` as the car's ratios (``gear({rpm}, {speed}, [125, 69, 41, ...])``) and
    every drive is numbered the same."""
    pairs = [(_drive_ratios(r, v), np.asarray(v, dtype=float)) for r, v in drives]
    ratio = np.concatenate([r for r, _v in pairs]) if pairs else np.zeros(0)
    speed = np.concatenate([v for _r, v in pairs]) if pairs else np.zeros(0)
    ok = np.isfinite(ratio)
    if ok.sum() < 10:
        return []
    logr, driven = np.log(ratio[ok]), speed[ok]
    levels = _ratio_levels(ratio[ok], gears)
    nearest = np.argmin(np.abs(logr[:, None] - levels[None, :]), axis=1)
    close = np.abs(logr - levels[nearest]) < 0.06
    medians = np.array([np.median(driven[(nearest == k) & close]) if np.any((nearest == k) & close)
                        else np.median(driven[nearest == k]) for k in range(len(levels))])  # fmt: skip
    numbers = np.arange(1, len(levels) + 1)
    if len(levels) < gears:
        numbers = _gear_numbers(medians, typical_gear_speeds(gears) if speeds is None else np.asarray(speeds, float))
    total = float(ok.sum())
    return [FoundGear(round(float(np.exp(levels[k])), 1), int(numbers[k]), float(np.sum((nearest == k) & close)) / total,
                      float(medians[k])) for k in range(len(levels))]  # fmt: skip


def estimate_gears(
    rpm: np.ndarray,
    speed: np.ndarray,
    gears: int | Sequence[float] | None = None,
    speeds: Sequence[float] | None = None,
) -> np.ndarray:
    """The gear at every sample, from engine speed and vehicle speed alone: in a gear their ratio is constant,
    so the gears are the ratios the car drives at most (the peaks of the ratio's distribution, weighted by how
    often each occurs). 1 is the highest ratio (the lowest gear); NaN where no gear is engaged clearly (standing
    still, the clutch slipping, changing gear).

    *gears* is the car's ratio in each gear (rpm per km/h, 1st gear first; 0 for one not known), as
    :func:`find_gear_ratios` finds them: each sample is in the gear whose ratio it is within 6 % of, and every
    drive is numbered the same. Or *gears* is how many forward gears the car has (None: number the gears found
    from 1, up to 8): when the drive used fewer, the ones it used are numbered by the speed each is driven at,
    against *speeds* (the speed in km/h you usually drive each gear at, one per gear; None:
    :func:`typical_gear_speeds`): a drive that never held 1st gear above walking pace then still shows 6th gear
    as 6. That numbering is a guess from one drive; the car's ratios make it certain."""
    known = gears is not None and not isinstance(gears, (int, float, np.integer, np.floating))
    if known:
        given = np.asarray(gears, dtype=float).ravel()
        if not given.size or np.any(given < 0) or not np.any(given > 0):
            raise ValueError("give the car's ratio in each gear (rpm per km/h, 1st gear first; 0 for one not known)")
        if speeds is not None:
            raise ValueError("the speeds only number gears found in the drive: leave them out with the ratios")
    count = 8 if gears is None else len(given) if known else int(gears)  # type: ignore[arg-type]
    if count < 1:
        raise ValueError("the number of gears must be 1 or more")
    if speeds is not None and len(speeds) != count:
        raise ValueError(f"give one speed per gear: {count} speeds for {count} gears")
    ratio = _drive_ratios(rpm, speed)
    speed = np.asarray(speed, dtype=float)
    ok = np.isfinite(ratio)
    out = np.full(len(ratio), np.nan)
    if known:
        numbers = np.flatnonzero(given > 0) + 1
        levels = np.log(given[given > 0])
    else:
        if ok.sum() < 10:
            return out
        levels = _ratio_levels(ratio[ok], count)
        numbers = np.arange(1, len(levels) + 1)
    if not ok.any() or not len(levels):
        return out
    logr = np.log(ratio[ok])
    nearest = np.argmin(np.abs(logr[:, None] - levels[None, :]), axis=1)
    close = np.abs(logr - levels[nearest]) < 0.06  # within 6 %: in that gear (else changing gear or slipping)
    if not known and gears is not None and len(levels) < count:  # gears missing: which ones, from the speeds
        driven = speed[ok]
        medians = np.array([np.median(driven[nearest == k]) for k in range(len(levels))])
        typical = typical_gear_speeds(count) if speeds is None else np.asarray(speeds, dtype=float)
        numbers = _gear_numbers(medians, typical)
    out[np.flatnonzero(ok)] = np.where(close, numbers[nearest].astype(float), np.nan)
    return out


def hold_gear(t: np.ndarray, gear: np.ndarray, speed: np.ndarray, seconds: float = 5.0) -> np.ndarray:
    """*gear* (from :func:`estimate_gears`) held at its last value for up to *seconds* where it is unclear while the
    car moves (a gear change, the clutch, engine speed and vehicle speed logged at slightly different moments), so
    a plot of it is one line. Standing still (5 km/h or less) and longer unclear stretches stay empty."""
    t, g = np.asarray(t, dtype=float), np.asarray(gear, dtype=float).copy()
    ok = np.isfinite(g)
    if not ok.any() or len(t) != len(g):
        return g
    last = np.maximum.accumulate(np.where(ok, np.arange(len(g)), -1))
    moving = np.nan_to_num(np.asarray(speed, dtype=float), nan=0.0) > 5
    fill = ~ok & (last >= 0) & moving
    k = np.flatnonzero(fill)
    k = k[t[k] - t[last[k]] <= seconds]
    g[k] = g[last[k]]
    return g


def _gear(t: np.ndarray, rpm: np.ndarray, speed: np.ndarray, gears: int | Sequence[float] | None = None,
          speeds: Sequence[float] | None = None) -> np.ndarray:  # fmt: skip
    return hold_gear(t, estimate_gears(rpm, speed, gears, speeds), speed)


_UNARY: dict[str, Callable[..., Any]] = {
    "abs": np.abs, "sqrt": np.sqrt, "exp": np.exp, "log": np.log, "log10": np.log10, "sin": np.sin,
    "cos": np.cos, "tan": np.tan, "round": np.round, "floor": np.floor, "ceil": np.ceil, "sign": np.sign,
    "min": np.minimum, "max": np.maximum, "clip": np.clip, "where": np.where,
    "interp": _interp, "lookup": _lookup,
    "fuel_from_maf": lambda maf, afr=14.7, density=745.0: np.asarray(maf, float) / afr / density * 3600,
    "maf_from_map": lambda map_kpa, rpm, intake_c, displacement, ve=0.85: _maf_from_map(map_kpa, rpm, intake_c,
                                                                                       displacement, ve),
}  # fmt: skip


def _maf_from_map(*args: Any) -> np.ndarray:
    from nervus.car import maf_from_map

    return maf_from_map(*args)


_TIMED: dict[str, Callable[..., Any]] = {"smooth": _smooth, "lowpass": _lowpass, "ddt": _ddt,
                                         "derivative": _ddt, "integral": _integral, "median": _median,
                                         "count": _count, "seconds": _seconds, "sample": _sample,
                                         "delay": _delay, "percentile": _percentile, "gear": _gear,
                                         "wheel_power": lambda t, v, mass=1400.0: wheel_power(t, v, mass)}  # fmt: skip
FUNCTIONS = tuple(sorted({*_UNARY, *_TIMED}))
"""The functions an expression may call."""
USAGE = {
    "gear": "gear({engine speed}, {vehicle speed}, number of gears or the car's ratios), e.g. "
    "gear({Engine RPM}, {Vehicle speed}, 6) or gear({Engine RPM}, {Vehicle speed}, [0, 69, 41, 29, 24, 20.5])",
    "smooth": "smooth({signal}, seconds), e.g. smooth({Engine RPM}, 2)",
    "median": "median({signal}, seconds), e.g. median({Engine RPM}, 1)",
    "lowpass": "lowpass({signal}, seconds), e.g. lowpass({Engine RPM}, 1)",
    "ddt": "ddt({signal}), e.g. ddt({Vehicle speed}) / 3.6",
    "derivative": "derivative({signal})",
    "integral": "integral({signal}), e.g. integral({Vehicle speed}) / 3600",
    "seconds": "seconds(condition), e.g. seconds({Vehicle speed} > 50)",
    "count": "count(condition), e.g. count({Engine RPM} > 4000)",
    "sample": "sample({signal}, seconds)",
    "delay": "delay({signal}, seconds)",
    "percentile": "percentile({signal}, percent), e.g. percentile({Engine RPM}, 95)",
    "where": "where(condition, value if true, value if not), e.g. where({Vehicle speed} > 5, {Fuel rate}, nan)",
    "clip": "clip({signal}, lowest, highest)",
    "min": "min(a, b)",
    "max": "max(a, b)",
    "interp": "interp({signal}, [breakpoints], [values])",
    "fuel_from_maf": "fuel_from_maf({MAF})",
    "maf_from_map": "maf_from_map({MAP}, {Engine RPM}, {Intake temperature}, litres)",
    "wheel_power": "wheel_power({Vehicle speed}, mass in kg)",
}
"""How to call each function that needs more than one signal: in the message when it is called wrongly."""


def evaluate(expression: str, t: np.ndarray, signal: Callable[[str], np.ndarray | None]) -> np.ndarray:
    """The values of a computed signal at the time stamps *t*. ``signal(name)`` gives the values of another
    signal (on *t*), or None if there is none. Arithmetic (``+ - * / ** %``), comparisons (1 or 0), ``t`` (the
    time), ``pi``, ``e``, ``nan`` (no value) and the functions in :data:`FUNCTIONS` are allowed; ``smooth(x, seconds)``,
    ``lowpass(x, tau)``, ``ddt(x)``, ``integral(x)``, ``seconds(cond)``, ``sample(x, period)``, ``delay(x, s)`` and
    ``percentile(x, p)`` work along the time; ``interp(x, [xs], [ys])`` and ``lookup(x, "table.csv")`` are look-up
    tables. Raises ``ValueError``."""
    braced: dict[str, str] = {}

    def brace(m: re.Match[str]) -> str:
        key = f"_s{len(braced)}"
        braced[key] = m.group(1).strip()
        return key

    try:
        tree = ast.parse(_BRACED.sub(brace, expression.strip()), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"not an expression: {exc.msg}") from exc
    t = np.asarray(t, dtype=float)

    def value(name: str) -> np.ndarray:
        found = signal(name)
        if found is None:
            raise ValueError(f"no signal named {name!r}")
        return np.asarray(found, dtype=float)

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.List):  # breakpoints: [0, 10, 20]
            items = [np.asarray(ev(e), dtype=float) for e in node.elts]
            if any(v.ndim for v in items):  # a signal in the list: a ValueError the dialogs show, not a TypeError
                raise ValueError("a list (breakpoints, table values) holds numbers, not signals")
            return np.array([float(v) for v in items])
        if isinstance(node, ast.Name):
            if node.id in braced:
                return value(braced[node.id])
            if node.id == "t":
                return t
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            return value(node.id)
        if isinstance(node, ast.BoolOp):  # and / or, value by value: 1 or 0
            parts = [np.asarray(ev(v), dtype=float) for v in node.values]
            truth = [np.nan_to_num(v, nan=0.0) != 0 for v in parts]
            joined = functools.reduce(np.logical_and if isinstance(node.op, ast.And) else np.logical_or, truth)
            return np.asarray(joined, dtype=float)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return np.asarray(np.nan_to_num(np.asarray(ev(node.operand), dtype=float), nan=0.0) == 0, dtype=float)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = ev(node.operand)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            return _BIN[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP:
            return np.asarray(_CMP[type(node.ops[0])](ev(node.left), ev(node.comparators[0])), dtype=float)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            name = node.func.id
            if name not in _TIMED and name not in _UNARY:
                raise ValueError(f"unknown function {name!r}; use {', '.join(FUNCTIONS)}")
            if name == "lookup":  # lookup(x, "table.csv"): the one place a text is allowed (a file name)
                if len(node.args) != 2 or not (isinstance(node.args[1], ast.Constant)
                                               and isinstance(node.args[1].value, str)):  # fmt: skip
                    raise ValueError('lookup(x, "table.csv"): a signal and the name of a CSV file in quotes')
                return _lookup(ev(node.args[0]), node.args[1].value)
            args = [ev(a) for a in node.args]
            try:
                return _TIMED[name](t, *args) if name in _TIMED else _UNARY[name](*args)
            except TypeError as exc:
                if name in USAGE:
                    raise ValueError(f"write it as {USAGE[name]}") from exc
                raise ValueError(f"{name}(): {exc}") from exc
        raise ValueError(f"not allowed in a computed signal: {ast.unparse(node)}")

    with np.errstate(all="ignore"):
        out = ev(tree)
    out = np.asarray(out, dtype=float)
    return np.full(len(t), float(out)) if out.ndim == 0 else out


_SAME_UNIT = {"abs", "round", "floor", "ceil", "smooth", "median", "lowpass", "min", "max", "clip", "sample", "delay",
              "percentile", "where"}  # fmt: skip
_NO_UNIT = {"sign", "exp", "log", "log10", "sin", "cos", "tan", "count", "gear"}
_FIXED_UNIT = {"seconds": "s", "fuel_from_maf": "L/h", "maf_from_map": "g/s", "wheel_power": "kW"}


def _unit_text(units: dict[str, int]) -> str:
    top = [u if e == 1 else f"{u}^{e}" for u, e in units.items() if e > 0]
    bottom = [u if e == -1 else f"{u}^{-e}" for u, e in units.items() if e < 0]
    text = "·".join(top) or ("1" if bottom else "")
    for b in bottom:
        text += f"/({b})" if "/" in b else f"/{b}"
    return text


def expression_unit(expression: str, unit_of: Callable[[str], str]) -> tuple[str, list[str]]:
    """The unit of a computed signal, from the units of the signals it uses (*unit_of(name)*), and warnings
    (values of different units added or compared). Each signal's unit is taken as one symbol: ``km/h`` times
    ``s`` is ``km/h·s``, ``ddt`` divides by ``s``, ``integral`` multiplies by it, comparisons give no unit."""
    braced: dict[str, str] = {}

    def brace(m: re.Match[str]) -> str:
        key = f"_s{len(braced)}"
        braced[key] = m.group(1).strip()
        return key

    try:
        tree = ast.parse(_BRACED.sub(brace, expression.strip()), mode="eval")
    except SyntaxError:
        return "", []
    warnings: list[str] = []

    def mul(a: dict[str, int] | None, b: dict[str, int] | None, sign: int = 1) -> dict[str, int] | None:
        if a is None or b is None:
            return None
        out = dict(a)
        for u, e in b.items():
            out[u] = out.get(u, 0) + sign * e
        return {u: e for u, e in out.items() if e}

    def same(a: dict[str, int] | None, b: dict[str, int] | None, what: str) -> dict[str, int] | None:
        if a is None or b is None:
            return a if b is None else b
        if a and b and a != b:
            warnings.append(f"{what} {_unit_text(a)} and {_unit_text(b)}")
            return None
        return a or b

    def unit(node: ast.AST) -> dict[str, int] | None:
        if isinstance(node, ast.Expression):
            return unit(node.body)
        if isinstance(node, (ast.Constant, ast.List)):
            return {}
        if isinstance(node, ast.Name):
            if node.id == "t":
                return {"s": 1}
            if node.id in _CONSTANTS:
                return {}
            name = braced.get(node.id, node.id)
            u = unit_of(name)
            return {u: 1} if u else {}
        if isinstance(node, ast.UnaryOp):
            return {} if isinstance(node.op, ast.Not) else unit(node.operand)
        if isinstance(node, (ast.BoolOp, ast.Compare)):
            if isinstance(node, ast.Compare) and len(node.comparators) == 1:
                same(unit(node.left), unit(node.comparators[0]), "compares")
            return {}
        if isinstance(node, ast.BinOp):
            a, b = unit(node.left), unit(node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                return same(a, b, "adds" if isinstance(node.op, ast.Add) else "subtracts")
            if isinstance(node.op, ast.Mult):
                return mul(a, b)
            if isinstance(node.op, ast.Div):
                return mul(a, b, -1)
            if isinstance(node.op, ast.Pow) and isinstance(node.right, ast.Constant) and a is not None:
                power = node.right.value
                if isinstance(power, int):
                    return {u: e * power for u, e in a.items()}
            return None if a else {}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name, args = node.func.id, node.args
            if name in _FIXED_UNIT:
                return {_FIXED_UNIT[name]: 1}
            if name in _NO_UNIT:
                return {}
            if name in ("ddt", "derivative") and args:
                return mul(unit(args[0]), {"s": 1}, -1)
            if name == "integral" and args:
                return mul(unit(args[0]), {"s": 1})
            if name == "sqrt" and args:
                a = unit(args[0])
                if a is not None and all(e % 2 == 0 for e in a.values()):
                    return {u: e // 2 for u, e in a.items()}
                return None
            if name in _SAME_UNIT and args:
                first = args[1] if name == "where" and len(args) > 1 else args[0]
                return unit(first)
            return None
        return None

    found = unit(tree)
    return (_unit_text(found) if found is not None else ""), warnings


_BIN: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.true_divide, ast.Pow: np.power,
    ast.Mod: np.mod,
}  # fmt: skip
_CMP: dict[type[ast.cmpop], Callable[[Any, Any], Any]] = {
    ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal, ast.Eq: np.equal,
    ast.NotEq: np.not_equal,
}  # fmt: skip


def stretches(t: np.ndarray, condition: np.ndarray, min_duration: float = 0.0) -> list[tuple[float, float]]:
    """The stretches of time in which *condition* (an array of 1/0, True/False; NaN counts as false) holds, as
    (start, end) pairs, leaving out those shorter than *min_duration* seconds: ``{Speed} > 50`` gives the times
    the car was faster than 50 km/h."""
    t = np.asarray(t, dtype=float)
    on = np.nan_to_num(np.asarray(condition, dtype=float)) != 0
    if not len(t) or not on.any():
        return []
    edges = np.diff(np.concatenate(([0], on.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1) - 1
    return [(float(t[a]), float(t[b])) for a, b in zip(starts, ends, strict=True) if t[b] - t[a] >= min_duration]


def time_histogram(t: np.ndarray, y: np.ndarray, bins: int = 30, lo: float | None = None,
                   hi: float | None = None) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """How many seconds a signal spent in each of *bins* equal ranges of its values: (bin edges, seconds). Each
    sample counts for the time until the next one (the last for the usual interval), so a value logged
    unevenly still gets the right time; samples that are NaN (not logged) count for nothing."""
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(t) < 2:
        return np.array([0.0, 1.0]), np.zeros(1)
    dt = np.diff(t)
    weight = np.concatenate((dt, [float(np.median(dt))]))
    ok = np.isfinite(y) & np.isfinite(weight)
    if not ok.any():
        return np.array([0.0, 1.0]), np.zeros(1)
    lo = float(np.min(y[ok])) if lo is None else lo
    hi = float(np.max(y[ok])) if hi is None else hi
    if hi <= lo:
        lo, hi = lo - 0.5, hi + 0.5
    seconds, edges = np.histogram(y[ok], bins=max(1, int(bins)), range=(lo, hi), weights=weight[ok])
    return edges, seconds


def binned_mean(x: np.ndarray, y: np.ndarray, bins: int = 20) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The mean of *y* in *bins* equal ranges of *x*: (centres, means, samples per range). Ranges without
    samples give NaN; samples where x or y is NaN are left out."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    if not ok.any():
        return np.zeros(0), np.zeros(0), np.zeros(0, dtype=int)
    lo, hi = float(x[ok].min()), float(x[ok].max())
    if hi <= lo:
        hi = lo + 1.0
    edges = np.linspace(lo, hi, max(1, int(bins)) + 1)
    k = np.clip(np.searchsorted(edges, x[ok], side="right") - 1, 0, len(edges) - 2)
    count = np.bincount(k, minlength=len(edges) - 1)
    total = np.bincount(k, weights=y[ok], minlength=len(edges) - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return (edges[:-1] + edges[1:]) / 2, mean, count


OPERATING_STATS = ("mean", "time", "share", "count", "min", "max")
"""What :func:`operating_map` puts in each cell: the time-weighted mean of a value, the seconds spent there, the
share of the time (%), the number of samples, or the lowest or highest value."""


def nice_breakpoints(values: np.ndarray, n: int = 8) -> list[float]:
    """About *n* round breakpoints over the range of *values* (800, 1600, 2400, … for engine speed)."""
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if not v.size:
        return [0.0, 1.0]
    lo, hi = float(np.min(v)), float(np.max(v))
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / max(1, n - 1)
    mag = 10 ** np.floor(np.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = np.floor(lo / step) * step
    out = list(np.arange(start, hi + step / 2, step))
    return [float(round(x, 10)) for x in out]


def operating_map(t: np.ndarray, x: np.ndarray, y: np.ndarray, z: np.ndarray | None, xb: list[float],
                  yb: list[float], stat: str = "mean") -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """A table over the operating points of a log, like a calibration map: rows at the breakpoints *xb* of *x*
    (engine speed, say), columns at *yb* of *y* (load). Each sample belongs to the cell of its nearest
    breakpoints and counts for the time until the next sample. Returns (values, seconds per cell); a cell no
    sample reached is NaN. *stat* is one of :data:`OPERATING_STATS` (``mean``, ``min`` and ``max`` need *z*)."""
    if stat not in OPERATING_STATS:
        raise ValueError(f"unknown statistic {stat!r}; one of {', '.join(OPERATING_STATS)}")
    t = np.asarray(t, dtype=float)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    zz = np.asarray(z, dtype=float) if z is not None else np.zeros_like(x)
    if stat in ("mean", "min", "max") and z is None:
        raise ValueError(f"the {stat} needs a value to take it of")
    nx, ny = len(xb), len(yb)
    seconds = np.zeros((nx, ny))
    if len(t) < 2 or not nx or not ny:
        return np.full((nx, ny), np.nan), seconds
    dt = np.diff(t)
    w = np.concatenate((dt, [float(np.median(dt))]))
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(zz) & np.isfinite(w)

    def nearest(v: np.ndarray, b: list[float]) -> np.ndarray:
        bb = np.asarray(b, dtype=float)
        mids = (bb[1:] + bb[:-1]) / 2
        return np.searchsorted(mids, v)

    i, j = nearest(x[ok], xb), nearest(y[ok], yb)
    ww, zv = w[ok], zz[ok]
    np.add.at(seconds, (i, j), ww)
    counts = np.zeros((nx, ny))
    np.add.at(counts, (i, j), 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        if stat == "mean":
            total = np.zeros((nx, ny))
            np.add.at(total, (i, j), ww * zv)
            out = total / seconds
        elif stat == "time":
            out = seconds.copy()
        elif stat == "share":
            out = 100 * seconds / max(float(seconds.sum()), 1e-12)
        elif stat == "count":
            out = counts.copy()
        else:
            out = np.full((nx, ny), np.inf if stat == "min" else -np.inf)
            (np.minimum if stat == "min" else np.maximum).at(out, (i, j), zv)
    return np.where(counts > 0, out, np.nan), seconds


def amplitude_spectrum(t: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The amplitude of each frequency in a signal (an FFT with a Hann window, the mean removed): (frequencies in
    Hz, amplitudes in the signal's unit). Uneven samples are put on even ones first; gaps are left out."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    ok = np.isfinite(t) & np.isfinite(y)
    t, y = t[ok], y[ok]
    if len(t) < 8:
        return np.zeros(0), np.zeros(0)
    dt = float(np.median(np.diff(t)))
    if dt <= 0:
        return np.zeros(0), np.zeros(0)
    even = np.arange(t[0], t[-1], dt)
    v = np.interp(even, t, y)
    v = v - v.mean()
    window = np.hanning(len(v))
    amp = 2 * np.abs(np.fft.rfft(v * window)) / max(float(window.sum()), 1e-12)
    return np.fft.rfftfreq(len(v), dt), amp


def order_map(t: np.ndarray, y: np.ndarray, rpm: np.ndarray, max_order: float = 12.0, order_step: float = 0.5,
              window: float = 0.5, rpm_step: float = 100.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:  # fmt: skip
    """Order analysis of a run-up: how strongly a signal (a vibration, a sound) shakes at each engine order, at each
    engine speed. The signal is cut into pieces of *window* seconds (half overlapping); in each, the amplitude at
    order k is the spectrum's peak at k × the piece's mean engine speed / 60 Hz. The pieces are averaged in engine
    speed bands of *rpm_step*. Returns (the bands' engine speeds, the orders, amplitudes[band, order]; NaN where
    no piece fell)."""
    t, y, rpm = (np.asarray(a, dtype=float) for a in (t, y, rpm))
    ok = np.isfinite(t) & np.isfinite(y) & np.isfinite(rpm)
    t, y, rpm = t[ok], y[ok], rpm[ok]
    orders = np.arange(order_step, max_order + order_step / 2, order_step)
    if len(t) < 16:
        return np.zeros(0), orders, np.zeros((0, len(orders)))
    dt = float(np.median(np.diff(t)))
    even = np.arange(t[0], t[-1], dt)
    v, n_rpm = np.interp(even, t, y), np.interp(even, t, rpm)
    n = max(16, round(window / dt))
    if n > len(v):
        n = len(v)
    hann = np.hanning(n)
    pad = 4 * n  # zero padding: the peak's height is read without the scalloping of a coarse grid
    freqs = np.fft.rfftfreq(pad, dt)
    half_bin = 1.0 / (n * dt)  # the window's own resolution: search the peak within it
    pieces: list[tuple[float, np.ndarray]] = []
    for start in range(0, len(v) - n + 1, max(1, n // 2)):
        seg = v[start : start + n]
        spec = 2 * np.abs(np.fft.rfft((seg - seg.mean()) * hann, pad)) / hann.sum()
        speed = float(np.mean(n_rpm[start : start + n]))
        amps = np.full(len(orders), np.nan)
        for i, k in enumerate(orders):
            f = k * speed / 60.0
            if f + half_bin >= freqs[-1] or speed <= 0:
                continue  # above half the sample rate: not in the signal
            near = (freqs >= f - half_bin) & (freqs <= f + half_bin)
            amps[i] = float(spec[near].max()) if near.any() else np.nan
        pieces.append((speed, amps))
    if not pieces:
        return np.zeros(0), orders, np.zeros((0, len(orders)))
    speeds = np.array([p[0] for p in pieces])
    lo = np.floor(speeds.min() / rpm_step) * rpm_step
    edges = np.arange(lo, speeds.max() + rpm_step, rpm_step)
    if len(edges) < 2:
        edges = np.array([lo, lo + rpm_step])
    centres = (edges[:-1] + edges[1:]) / 2
    table = np.full((len(centres), len(orders)), np.nan)
    band = np.clip(np.digitize(speeds, edges) - 1, 0, len(centres) - 1)
    all_amps = np.array([p[1] for p in pieces])
    for b in range(len(centres)):
        rows = all_amps[band == b]
        if len(rows):
            with warnings.catch_warnings():  # an order above half the sample rate: NaN in every piece, NaN here
                warnings.simplefilter("ignore", RuntimeWarning)
                table[b] = np.nanmean(rows, axis=0)
    keep = np.isfinite(table).any(axis=1)
    return centres[keep], orders, table[keep]


@dataclass
class Performance:
    """A timed run from a drive: what, from when to when, and the result."""

    what: str
    start: float
    end: float
    value: float
    unit: str


def performance(t: np.ndarray, speed_kmh: np.ndarray, mass: float | None = None) -> list[Performance]:
    """The best acceleration and braking runs in a drive (from its vehicle speed in km/h): 0–100 km/h, 80–120 km/h,
    the quarter mile (402 m) from a standstill with its speed at the end, 100–0 km/h braking (time and distance),
    and the strongest acceleration and braking (g). A run counts from the last moment below its start speed."""
    t, v = np.asarray(t, dtype=float), np.asarray(speed_kmh, dtype=float)
    ok = np.isfinite(t) & np.isfinite(v)
    t, v = t[ok], v[ok]
    out: list[Performance] = []
    if len(t) < 3:
        return out

    def best_up(lo: float, hi: float, name: str) -> None:
        best: Performance | None = None
        k = 0
        while k < len(v):
            if v[k] <= lo + 0.5:
                start = k
                while k + 1 < len(v) and v[k + 1] >= v[k] - 0.5 and v[k + 1] < hi:  # still accelerating
                    k += 1
                    if v[k] <= lo + 0.5:
                        start = k
                if k + 1 < len(v) and v[k + 1] >= hi:
                    t0 = float(np.interp(lo, v[start : k + 2], t[start : k + 2])) if v[start] < lo else float(t[start])
                    t1 = float(np.interp(hi, [v[k], v[k + 1]], [t[k], t[k + 1]]))
                    if best is None or t1 - t0 < best.value:
                        best = Performance(name, t0, t1, t1 - t0, "s")
            k += 1
        if best is not None:
            out.append(best)

    best_up(0, 100, "0–100 km/h")
    best_up(80, 120, "80–120 km/h")
    # the quarter mile from a standstill
    dist = np.concatenate(([0.0], np.cumsum(np.diff(t) * (v[1:] + v[:-1]) / 2 / 3.6)))
    best_q: Performance | None = None
    for k in map(int, np.flatnonzero((v[:-1] < 1.0) & (v[1:] >= 1.0))):
        target = dist[k] + 402.336
        j = int(np.searchsorted(dist, target))
        if j < len(dist) and np.all(v[k + 1 : j + 1] > 0.5):
            t1 = float(np.interp(target, dist[j - 1 : j + 1], t[j - 1 : j + 1]))
            if best_q is None or t1 - t[k] < best_q.value:
                best_q = Performance(f"¼ mile (at {v[j]:.0f} km/h)", float(t[k]), t1, t1 - float(t[k]), "s")
    if best_q is not None:
        out.append(best_q)
    # braking from 100 km/h to a stop
    best_b: Performance | None = None
    for k in map(int, np.flatnonzero((v[:-1] >= 100) & (v[1:] < 100))):
        j = k + 1
        while j < len(v) and v[j] > 1.0 and v[j] <= v[j - 1] + 0.5:
            j += 1
        if j < len(v) and v[j] <= 1.0:
            meters = float(dist[j] - dist[k])
            if best_b is None or meters < best_b.value:
                best_b = Performance(f"100–0 km/h braking ({t[j] - t[k]:.1f} s)", float(t[k]), float(t[j]), meters, "m")
    if best_b is not None:
        out.append(best_b)
    acc = np.gradient(v / 3.6, t) / 9.81
    if len(acc):
        k = int(np.argmax(acc))
        out.append(Performance("Strongest acceleration", float(t[k]), float(t[k]), float(acc[k]), "g"))
        k = int(np.argmin(acc))
        out.append(Performance("Strongest braking", float(t[k]), float(t[k]), float(-acc[k]), "g"))
    if mass:
        power = wheel_power(t, v, mass)
        if np.isfinite(power).any():
            k = int(np.nanargmax(power))
            out.append(Performance(f"Highest power at the wheels (estimate, {mass:.0f} kg; at {v[k]:.0f} km/h)",
                                   float(t[k]), float(t[k]), float(power[k]), "kW"))  # fmt: skip
    return out


AIR_DENSITY = 1.2
"""kg/m³ (air at about 20 °C)."""


def wheel_power(t: np.ndarray, speed_kmh: np.ndarray, mass: float = 1400.0, cda: float = 0.65,
                rolling: float = 0.012, smooth: float = 1.0) -> np.ndarray:  # fmt: skip
    """The power at the wheels, in kW, estimated from the speed alone: what accelerates the car's *mass* (kg,
    with the driver) and overcomes the rolling resistance (coefficient *rolling*) and the air (drag area *cda*,
    Cd × frontal area in m²). The acceleration comes from the speed smoothed over *smooth* seconds; on a level road
    and without wind, it is within some 10 %: compare runs of the same car rather than with the brochure."""
    t = np.asarray(t, dtype=float)
    v = _smooth(t, np.asarray(speed_kmh, dtype=float), smooth) / 3.6
    if len(v) < 2:
        return np.full(len(v), np.nan)
    a = np.gradient(v, t)
    force = mass * a + mass * 9.81 * rolling * (v > 0.1) + 0.5 * AIR_DENSITY * cda * v**2
    return force * v / 1000.0


def lap_passes(t: np.ndarray, lat: np.ndarray, lon: np.ndarray, lat0: float, lon0: float, radius: float = 25.0,
               min_lap: float = 20.0) -> list[int]:  # fmt: skip
    """The samples where the car passes a point (a start and finish line): in each visit within *radius* metres of
    (*lat0*, *lon0*), the sample nearest to it. Visits closer in time than *min_lap* seconds to the last pass count
    as the same pass (waiting at the line, GPS noise)."""
    t = np.asarray(t, dtype=float)
    la, lo = np.radians(np.asarray(lat, dtype=float)), np.radians(np.asarray(lon, dtype=float))
    a = np.sin((la - np.radians(lat0)) / 2) ** 2 + np.cos(la) * np.cos(np.radians(lat0)) * np.sin(
        (lo - np.radians(lon0)) / 2) ** 2  # fmt: skip
    dist = 2 * 6371008.8 * np.arcsin(np.sqrt(np.clip(np.nan_to_num(a, nan=1.0), 0, 1)))
    near = dist <= radius
    passes: list[int] = []
    k = 0
    while k < len(near):
        if not near[k]:
            k += 1
            continue
        j = k
        while j + 1 < len(near) and near[j + 1]:
            j += 1
        best = k + int(np.argmin(dist[k : j + 1]))
        if passes and t[best] - t[passes[-1]] < min_lap:
            if dist[best] < dist[passes[-1]]:
                passes[-1] = best
        else:
            passes.append(best)
        k = j + 1
    return passes


def split_trips(t: np.ndarray, speed: np.ndarray | None = None, gap: float = 60.0,
                standstill: float = 300.0) -> list[tuple[int, int]]:  # fmt: skip
    """Where a long log splits into trips: at gaps of more than *gap* seconds (the ignition was off), and in the
    middle of standstills (speed below 1) longer than *standstill* seconds. Returns (first, last + 1) sample
    indices of each trip with at least two samples."""
    t = np.asarray(t, dtype=float)
    if len(t) < 2:
        return [(0, len(t))] if len(t) else []
    cuts = set((np.flatnonzero(np.diff(t) > gap) + 1).tolist())
    if speed is not None:
        still = np.nan_to_num(np.asarray(speed, dtype=float), nan=0.0) < 1.0
        k = 0
        while k < len(still):
            if still[k]:
                j = k
                while j + 1 < len(still) and still[j + 1]:
                    j += 1
                if t[j] - t[k] > standstill and k > 0 and j < len(still) - 1:
                    cuts.add((k + j) // 2)
                k = j + 1
            else:
                k += 1
    edges = [0, *sorted(cuts), len(t)]
    return [(a, b) for a, b in itertools.pairwise(edges) if b - a >= 2]
