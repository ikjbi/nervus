"""Data Inspector projects (``.nervplot``): how a set of logs and results is looked at.

A project keeps *what is shown and how*, never the data itself: the files it was loaded from (logs, results and
measurements, referred to by their path, so a log is never changed), new names for signals, the plots and which
signals each one shows, reference lines, titles and axis labels::

    from nervus.inspector_project import InspectorProject, replace_names

    project = InspectorProject.load("drive.nervplot")
    project.sources[0].path              # 'logs/2026-11-28 17-04-34.csv'
    project.renames["drive.csv"]         # {'Motor RPM': 'Engine speed', ...}
    replace_names(["Motor RPM", "Motor RPM x1000"], "Motor", "Engine")  # {'Motor RPM': 'Engine RPM', ...}

The file is JSON. Paths are stored relative to the project file when they are below its folder, so a folder
with the project and its logs can be moved or shared.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SUFFIX = ".nervplot"
VERSION = 1


@dataclass
class RefLine:
    """A horizontal line at a value (a limit, a target) or a vertical line at a time (an event)."""

    vertical: bool
    value: float
    label: str = ""


@dataclass
class Plot:
    """One plot: the signals it shows (by their shown names), its title, its y-axis label and range, its lines."""

    signals: list[str] = field(default_factory=list)
    title: str = ""
    ylabel: str = ""
    ymin: float | None = None
    ymax: float | None = None
    lines: list[RefLine] = field(default_factory=list)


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

    # ------------------------------------------------------------------ names

    def shown_name(self, run: str, name: str) -> str:
        return self.renames.get(run, {}).get(name, name)

    def original_name(self, run: str, shown: str) -> str:
        for original, new in self.renames.get(run, {}).items():
            if new == shown:
                return original
        return shown

    def rename(self, run: str, original: str, new: str) -> None:
        """Show *original* (a name in the run's file) as *new*; the plots follow."""
        old = self.shown_name(run, original)
        names = self.renames.setdefault(run, {})
        if new == original:
            names.pop(original, None)
        else:
            names[original] = new
        if not names:
            self.renames.pop(run, None)
        for plot in self.plots:
            plot.signals = [new if s == old else s for s in plot.signals]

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
            if signal in p.signals:
                p.signals.remove(signal)
                if prune and not p.signals and len(self.plots) > 1:
                    self.plots.remove(p)

    def one_plot(self) -> None:
        """Every shown signal in one plot (the first plot's title, labels and lines stay)."""
        first = self.plots[0] if self.plots else Plot()
        first.signals = self.shown_signals()
        first.lines = [line for p in self.plots for line in p.lines]
        self.plots = [first]

    def split(self) -> None:
        """One plot per shown signal (time lines go to every plot, value lines stay with their signals)."""
        times = [line for p in self.plots for line in p.lines if line.vertical]
        new = []
        for p in self.plots:
            values = [line for line in p.lines if not line.vertical]
            for k, s in enumerate(p.signals):
                new.append(Plot([s], lines=list(times) + (values if k == 0 else [])))
        self.plots = new or [Plot()]

    def group(self, key: dict[str, str]) -> None:
        """One plot per group of shown signals with the same *key* (their unit, say)."""
        groups: dict[str, list[str]] = {}
        for s in self.shown_signals():
            groups.setdefault(key.get(s, ""), []).append(s)
        times = [line for p in self.plots for line in p.lines if line.vertical]
        self.plots = [Plot(signals, ylabel=unit, lines=list(times)) for unit, signals in groups.items()] or [Plot()]

    # ------------------------------------------------------------------ files

    def to_dict(self, folder: Path | None = None) -> dict[str, Any]:
        data = asdict(self)
        data["version"] = VERSION
        for s in data["sources"]:
            s["path"] = _relative(s["path"], folder)
            if s["dbc"]:
                s["dbc"] = _relative(s["dbc"], folder)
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
        plots = [
            Plot(list(p.get("signals", [])), p.get("title", ""), p.get("ylabel", ""), p.get("ymin"), p.get("ymax"),
                 [RefLine(bool(r["vertical"]), float(r["value"]), r.get("label", "")) for r in p.get("lines", [])])
            for p in data.get("plots", [])
        ]  # fmt: skip
        return cls(sources, list(data.get("shown_runs", [])),
                   {r: dict(m) for r, m in data.get("renames", {}).items()}, plots or [Plot()],
                   data.get("xlabel", ""), bool(data.get("difference", False)))  # fmt: skip

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        if p.suffix != SUFFIX:
            p = p.with_suffix(SUFFIX)
        p.write_text(json.dumps(self.to_dict(p.parent.resolve()), indent=2, ensure_ascii=False), encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> InspectorProject:
        p = Path(path)
        return cls.from_dict(json.loads(p.read_text(encoding="utf-8")), p.parent.resolve())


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
