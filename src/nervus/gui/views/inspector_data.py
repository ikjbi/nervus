"""The Data Inspector: runs, their signals and values, and the signals' names."""

from __future__ import annotations

import contextlib
import itertools
from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QActionGroup, QColor
from PySide6.QtWidgets import (
    QInputDialog,
    QListWidgetItem,
    QMenu,
    QMessageBox,
)

from nervus.gui.models.simulation_model import Run
from nervus.gui.theme import current_theme
from nervus.gui.views.inspector_dialogs import (
    DerivedDialog,
    RenameDialog,
    StyleDialog,
)
from nervus.gui.views.inspector_runs import FACTS_ROLE, run_facts
from nervus.gui.views.inspector_widgets import (
    InspectorPart,
    sampling_text,
)
from nervus.inspector_project import (
    Plot,
    evaluate,
)
from nervus.units import METRIC, QUANTITIES, UK, US, convert


class _RunsMixin(InspectorPart):
    """Runs, their signals and values, and the signals' names."""

    # ------------------------------------------------------------------ runs

    def rebuild_runs(self) -> None:
        checked = set(self.checked_run_labels())
        self.runs.blockSignals(True)
        self.runs.clear()
        for k, run in enumerate(self.sim.runs):
            item = QListWidgetItem(run.label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            last = k == len(self.sim.runs) - 1
            item.setCheckState(
                Qt.CheckState.Checked if (run.label in checked or (not checked and last)) else Qt.CheckState.Unchecked
            )
            stats = run.result.stats
            tip = (run.path or "") + f"\n{len(run.result.t)} points" + (f", {stats.solver}" if stats else "")
            off = self.project.offsets.get(run.label, 0.0)
            if off:
                tip += f"\nshown {abs(off):g} s {'later' if off > 0 else 'earlier'} (right-click to change)"
                font = item.font()
                font.setItalic(True)
                item.setFont(font)
            item.setToolTip(tip)
            item.setData(FACTS_ROLE, run_facts(run.path, run.result.t, run.result.start_of_day))
            self.runs.addItem(item)
        self.runs.blockSignals(False)
        alive = {id(r.result) for r in self.sim.runs}
        self._derived_cache = {k: v for k, v in self._derived_cache.items() if k[0] in alive}
        self._runs_changed()

    def _run_menu(self, pos: QPoint) -> None:
        item = self.runs.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            label = item.text()
            menu.addAction("Shift in time…").triggered.connect(lambda: self._ask_shift(label))
            if self.project.offsets.get(label):
                menu.addAction("Take the shift away").triggered.connect(lambda: self.shift_run(label, 0.0))
        if item is not None:
            menu.addAction("Split into trips").triggered.connect(lambda: self.split_run(item.text()))
        menu.addAction("Align the ticked runs on…").triggered.connect(self._ask_align)
        if item is not None:
            menu.addSeparator()
            menu.addAction("Remove from the list").triggered.connect(lambda: self.remove_run(item.text()))
        menu.exec(self.runs.mapToGlobal(pos))

    def remove_run(self, label: str) -> None:
        """Take a run out of the Runs list (its file stays where it is)."""
        for run in self.sim.runs:
            if run.label == label:
                self.sim.remove_run(run)
                return

    def split_run(self, label: str, gap: float = 60.0, standstill: float = 300.0) -> list[str]:
        """Split a long log into its trips (at gaps of more than *gap* s and standstills longer than *standstill*
        s): each becomes a run of its own. Returns their labels."""
        from nervus.inspector_project import split_trips

        run = next((r for r in self.sim.runs if r.label == label), None)
        if run is None:
            return []
        speed_name = next((n for n in self.shown_names(run) if self.unit(run, n, raw=True) == "km/h"
                           and "gps" not in n.lower()), None)  # fmt: skip
        speed = self.values(run, speed_name, raw=True) if speed_name else None
        trips = split_trips(run.result.t, speed, gap, standstill)
        if len(trips) < 2:
            self.summary.setText(f"{label}: one trip (no gap of more than {gap:g} s, no standstill of more than "
                                 f"{standstill / 60:g} min).")  # fmt: skip
            return []
        labels = []
        for k, (a, b) in enumerate(trips, 1):
            part = run.result.part(a, b)
            labels.append(f"{label} trip {k}")
            self.sim.add_run(part, labels[-1])
        self.summary.setText(f"{label}: {len(trips)} trips, each a run of its own.")
        return labels

    def split_laps(self, label: str, lat_name: str, lon_name: str, lat0: float, lon0: float,
                   radius: float = 25.0) -> list[str]:  # fmt: skip
        """Split a run into laps where it passes a point (*lat0*, *lon0*: a start and finish line, within *radius*
        metres): each lap becomes a run of its own, and the lap times are listed (the best marked). The stretches
        before the first and after the last pass are left out. Returns the laps' labels."""
        from nervus.inspector_project import lap_passes

        run = self._run(label)
        lat, lon = (self.values(run, lat_name, raw=True), self.values(run, lon_name, raw=True)) if run else (None, None)
        if run is None or lat is None or lon is None:
            return []
        t = np.asarray(run.result.t, dtype=float)
        passes = lap_passes(t, lat, lon, lat0, lon0, radius)
        if len(passes) < 2:
            self.summary.setText(f"{label}: the route passes that point {len(passes)} time(s): no whole lap.")
            return []
        times = [float(t[b] - t[a]) for a, b in itertools.pairwise(passes)]
        best = int(np.argmin(times))
        labels = []
        for n, (a, b) in enumerate(itertools.pairwise(passes), 1):
            labels.append(f"{label} lap {n}")
            self.sim.add_run(run.result.part(a, b + 1), labels[-1])

        def clock(s: float) -> str:
            return f"{int(s // 60)}:{s % 60:04.1f}"

        shown = ", ".join(f"lap {n} {clock(x)}{' (best)' if n - 1 == best else ''}" for n, x in enumerate(times, 1))
        self.summary.setText(f"{label}: {len(times)} laps, each a run of its own: {shown}.")
        return labels

    def _ask_shift(self, label: str) -> None:
        value, ok = QInputDialog.getDouble(self, "Shift in time", f"Show {label} this many seconds later (negative: "
                                           "earlier):", self.project.offsets.get(label, 0.0), -1e7, 1e7, 3)  # fmt: skip
        if ok:
            self.shift_run(label, value)

    def _ask_align(self) -> None:
        text, ok = QInputDialog.getText(self, "Align the runs", "Line the ticked runs up where this first holds "
                                        "(as in the first ticked run):", text="{Speed} > 5")  # fmt: skip
        if ok and text.strip():
            try:
                shifts = self.align_runs(text.strip())
            except ValueError as exc:
                self.summary.setText(str(exc))
                return
            self.summary.setText("Shifted: " + ", ".join(f"{k} {v:+.3g} s" for k, v in shifts.items()))

    def checked_runs(self) -> list[Run]:
        labels = set(self.checked_run_labels())
        return [r for r in self.sim.runs if r.label in labels]

    def checked_run_labels(self) -> list[str]:
        return [
            self.runs.item(i).text()
            for i in range(self.runs.count())
            if self.runs.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _run(self, label: str) -> Run | None:
        return next((r for r in self.sim.runs if r.label == label), None)

    def _unique_label(self, label: str) -> str:
        taken = {r.label for r in self.sim.runs}
        out, k = label, 2
        while out in taken:
            out, k = f"{label} ({k})", k + 1
        return out

    # ------------------------------------------------------------------ signals and their values

    def file_names(self, run: Run) -> dict[str, str]:
        """{shown name: name in the run} for the signals in a run's file (renamed ones under their new names)."""
        key = (id(run), self._renames_version)
        names = self._names_cache.get(key)
        if names is None:
            names = {self.project.shown_name(run.label, n): n for n in run.result.names()}
            if len(self._names_cache) > 200:
                self._names_cache.clear()
            self._names_cache[key] = names
        return names

    def shown_names(self, run: Run) -> dict[str, str]:
        """{shown name: name in the run} for every signal of a run, computed signals included (as themselves)."""
        names = dict(self.file_names(run))
        for d in self.project.derived:
            if d.name not in names and self._derived(run, d) is not None:
                names[d.name] = d.name
        return names

    def file_signal_names(self) -> set[str]:
        return {n for r in self.sim.runs for n in self.file_names(r)}

    def all_signal_names(self) -> list[str]:
        """Every signal name of the ticked runs (for choosing one)."""
        return sorted({n for r in self.checked_runs() for n in self.shown_names(r)})

    def invalidate(self) -> None:
        """Forget computed signals (after an expression or a name changed); the map takes them again."""
        self._derived_cache.clear()
        self._renames_version += 1
        if getattr(self, "_map", None) is not None:
            self._map.reload()

    def _derived(self, run: Run, d: Any) -> np.ndarray | None:
        key = (id(run.result), d.name + "\0" + d.expression)
        if key not in self._derived_cache:
            self._derived_cache[key] = None  # also stops a signal that uses itself
            with contextlib.suppress(ValueError, TypeError, IndexError):  # not computable for this run
                self._derived_cache[key] = evaluate(d.expression, run.result.t,
                                                    lambda n: self._between_samples(run, n))  # fmt: skip
        return self._derived_cache[key]

    def _between_samples(self, run: Run, shown: str) -> np.ndarray | None:
        """A signal for a computed signal: in the file's unit, with a value at every time stamp of the run (see
        :func:`~nervus.inspector_project.between_samples`)."""
        from nervus.gui.views.inspector_widgets import GAP
        from nervus.inspector_project import between_samples

        y = self.values(run, shown, raw=True)
        return None if y is None else between_samples(np.asarray(run.result.t, dtype=float), y, GAP)

    def values(self, run: Run, shown: str, raw: bool = False) -> np.ndarray | None:
        """The values of a signal (by its shown name) in a run, or None. They are in the unit chosen under
        *Units* (mph instead of km/h, say); with *raw*, in the unit of the file (computed signals use those)."""
        names = self.file_names(run)
        y: np.ndarray | None
        if shown in names:
            y = np.asarray(run.result[names[shown]], dtype=float)
            y = y[:, 0] if y.ndim > 1 else y
        else:
            d = self.project.derived_named(shown)
            y = self._derived(run, d) if d is not None else None
        if y is None or raw:
            return y
        return convert(y, self.unit(run, shown, raw=True), self.preferred_units)[0]

    def unit(self, run: Run, shown: str, raw: bool = False) -> str:
        """The unit a signal is shown in (with *raw*: its unit in the file)."""
        names = self.file_names(run)
        if shown in names:
            unit = run.result.unit(names[shown])
        else:
            d = self.project.derived_named(shown)
            unit = d.unit if d is not None else ""
        return unit if raw or not unit else convert(np.zeros(0), unit, self.preferred_units)[1]

    def set_unit(self, which: str, unit: str) -> None:
        """Show a quantity (``"speed"``) in another unit (``"mph"``); remembered for the next time."""
        if unit not in QUANTITIES.get(which, {}):
            raise ValueError(f"no unit {unit!r} for {which}")
        self.preferred_units[which] = unit
        if self.qsettings is not None:
            self.qsettings.setValue(f"inspector/units/{which}", unit)
        for action in self._unit_actions.get(which, []):
            action.setChecked(action.data() == unit)
        self._runs_changed()
        self.refresh()
        if getattr(self, "_map", None) is not None:
            self._map.reload()

    def set_units(self, system: Mapping[str, str]) -> None:
        """Every quantity in one system's units (:data:`nervus.units.METRIC`, ``US`` or ``UK``)."""
        for which, unit in system.items():
            self.preferred_units[which] = unit
            if self.qsettings is not None:
                self.qsettings.setValue(f"inspector/units/{which}", unit)
            for action in self._unit_actions.get(which, []):
                action.setChecked(action.data() == unit)
        self._runs_changed()
        self.refresh()
        if getattr(self, "_map", None) is not None:
            self._map.reload()

    def _units_menu(self) -> QMenu:
        menu = QMenu(self)
        for title, system in (("Metric", METRIC), ("US", US), ("UK", UK)):
            menu.addAction(title).triggered.connect(lambda _c=False, s=system: self.set_units(s))
        menu.addSeparator()
        for which, units in QUANTITIES.items():
            sub = menu.addMenu(which.capitalize())
            group = QActionGroup(sub)
            for unit in units:
                action = sub.addAction(unit)
                action.setCheckable(True)
                action.setData(unit)
                action.setChecked(self.preferred_units.get(which) == unit)
                group.addAction(action)
                action.triggered.connect(lambda _c=False, w=which, u=unit: self.set_unit(w, u))
                self._unit_actions.setdefault(which, []).append(action)
        return menu

    def derived_runs(self, expression: str) -> tuple[list[str], list[str]]:
        """The ticked runs a computed signal can be computed for, and the errors of the others."""
        ok, errors = [], []
        for run in self.checked_runs():
            try:
                evaluate(expression, run.result.t, lambda n, r=run: self.values(r, n, raw=True))  # type: ignore[misc]
            except (ValueError, TypeError, IndexError) as exc:
                errors.append(f"{run.label}: {exc}")
            else:
                ok.append(run.label)
        return ok, errors

    def checked_signals(self) -> list[str]:
        return [
            self.signals.item(i).text()
            for i in range(self.signals.count())
            if self.signals.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _runs_changed(self) -> None:
        units: dict[str, str] = {}
        originals: dict[str, set[str]] = {}
        for run in self.checked_runs():
            for shown, name in self.shown_names(run).items():
                originals.setdefault(shown, set()).add(name)
                if shown not in units and self.unit(run, shown):
                    units[shown] = self.unit(run, shown)
        plotted = set(self.project.shown_signals())
        self.signals.blockSignals(True)
        self.signals.clear()
        for shown in sorted(originals):
            item = QListWidgetItem(shown)
            item.setData(Qt.ItemDataRole.UserRole, shown)
            tip = [units[shown]] if shown in units else []
            d = self.project.derived_named(shown)
            if d is not None:
                tip.append("= " + d.expression)
                item.setForeground(QColor(current_theme().accent))
            renamed = sorted(n for n in originals[shown] if n != shown)
            if renamed and d is None:
                tip.append("in the file: " + ", ".join(renamed))
            for run in self.checked_runs()[:1]:
                times = self.measured_times(run, shown) if shown in self.shown_names(run) else None
                if times is not None:
                    tip.append(sampling_text(times))
            item.setToolTip("\n".join(tip))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(Qt.CheckState.Checked if shown in plotted else Qt.CheckState.Unchecked)
            self.signals.addItem(item)
        self.signals.blockSignals(False)
        self._apply_filter()
        self.refresh()

    def _apply_filter(self) -> None:
        words = self.filter.text().lower().split()
        for i in range(self.signals.count()):
            item = self.signals.item(i)
            text = (item.text() + " " + item.toolTip()).lower()
            item.setHidden(not all(w in text for w in words))

    def visible_signals(self) -> list[str]:
        return [self.signals.item(i).text() for i in range(self.signals.count()) if not self.signals.item(i).isHidden()]

    def _signal_changed(self, item: QListWidgetItem) -> None:
        old = str(item.data(Qt.ItemDataRole.UserRole))
        if item.text() != old:  # edited: a new name (after Qt has finished with the item)
            new = item.text().strip()
            QTimer.singleShot(0, lambda: self._finish_rename(old, new))
            return
        checked = item.checkState() == Qt.CheckState.Checked
        if checked and self.project.plot_of(old) is None:
            self.project.add_signal(old, min(self.active, len(self.project.plots) - 1))
        elif not checked:
            self.project.remove_signal(old)
            self.active = min(self.active, len(self.project.plots) - 1)
        self.refresh()

    def _finish_rename(self, old: str, new: str) -> None:
        if not new or new == old or not self.rename_signal(old, new):
            self._runs_changed()

    def check_all(self, on: bool) -> None:
        """Plot (or hide) every signal the search shows."""
        for name in self.visible_signals():
            if on and self.project.plot_of(name) is None:
                self.project.add_signal(name, min(self.active, len(self.project.plots) - 1))
            elif not on:
                self.project.remove_signal(name)
        self.active = min(self.active, len(self.project.plots) - 1)
        self._runs_changed()

    def select(self, runs: list[str], signals: list[str]) -> None:
        """Tick the given runs and plot the given signals in one plot (used by the Test Manager and tests)."""
        self.runs.blockSignals(True)
        for i in range(self.runs.count()):
            item = self.runs.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.text() in runs else Qt.CheckState.Unchecked)
        self.runs.blockSignals(False)
        self.project.plots = [Plot(list(signals))]
        self.active = 0
        self._runs_changed()

    def plot_signals(self, plots: list[list[str]]) -> None:
        """Show these signals in these plots (one list per plot)."""
        self.project.plots = [Plot(list(s)) for s in plots] or [Plot()]
        self.active = 0
        self._runs_changed()

    def _signal_menu(self, pos: Any) -> None:
        item = self.signals.itemAt(pos)
        if item is None:
            return
        name = item.text()
        menu = QMenu(self)
        move = menu.addMenu("Plot in")
        for k in range(len(self.project.plots)):
            act = move.addAction(f"Plot {k + 1}" + (" (active)" if k == self.active else ""))
            act.triggered.connect(lambda _c=False, k=k: self.move_signal(name, k))
        move.addSeparator()
        move.addAction("New plot").triggered.connect(lambda: self.move_signal(name, len(self.project.plots)))
        if self.project.plot_of(name) is not None:
            menu.addAction("Hide").triggered.connect(lambda: self._set_checked(name, False))
        where = self.project.plot_of(name)
        if where is not None and len(self.project.plots[where].signals) > 1:
            on_right = name in self.project.plots[where].right
            act = menu.addAction("On the right axis")
            act.setCheckable(True)
            act.setChecked(on_right)
            act.triggered.connect(lambda on: self.set_right_axis(name, on))
        smooth = menu.addMenu("Smoothed copy")
        for seconds in (0.5, 1.0, 2.0, 5.0):
            smooth.addAction(f"Average over {seconds:g} s").triggered.connect(
                lambda _c=False, s=seconds: self.smoothed_copy(name, "average", s)
            )
        smooth.addAction("Average over…").triggered.connect(lambda: self._ask_smoothing(name))
        smooth.addSeparator()
        smooth.addAction("Median over 1 s (removes single spikes)").triggered.connect(
            lambda: self.smoothed_copy(name, "median", 1.0)
        )
        smooth.addAction("Low-pass filter, τ = 1 s (no delay at the start)").triggered.connect(
            lambda: self.smoothed_copy(name, "lowpass", 1.0)
        )
        menu.addAction("Style…").triggered.connect(lambda: self.style_dialog(name))
        menu.addAction("Rename…").triggered.connect(lambda: self.signals.editItem(item))
        d = self.project.derived_named(name)
        if d is not None:
            menu.addAction("Edit computed signal…").triggered.connect(lambda: self.derived_dialog(d))
            menu.addAction("Delete computed signal").triggered.connect(lambda: self.remove_derived(name))
        menu.addAction("Use as x axis of the active plot").triggered.connect(lambda: self.set_x_signal(name))
        menu.exec(self.signals.mapToGlobal(pos))

    SMOOTHING: ClassVar[dict[str, tuple[str, str]]] = {
        "average": ("smooth", "average"),
        "median": ("median", "median"),
        "lowpass": ("lowpass", "low-pass"),
    }
    """Smoothing -> (the function of a computed signal, the word in the new signal's name)."""

    def smoothed_copy(self, name: str, how: str = "average", seconds: float = 1.0) -> str | None:
        """A computed signal that is *name* smoothed (``average``: a moving average over *seconds*; ``median``: a
        moving median; ``lowpass``: a first-order filter with that time constant), plotted beside *name*. Returns
        its name, or None if it cannot be computed."""
        function, word = self.SMOOTHING[how]
        new = f"{name} ({word} {seconds:g} s)"
        if self.project.derived_named(new) is None and not self.add_derived(
                new, f"{function}({{{name}}}, {seconds:g})", plot=False):  # fmt: skip
            return None
        where = self.project.plot_of(name)
        if self.project.plot_of(new) is None:
            self.project.add_signal(new, where if where is not None else min(self.active, len(self.project.plots) - 1))
            self.names_changed()
        return new

    def _ask_smoothing(self, name: str) -> None:
        seconds, ok = QInputDialog.getDouble(self, "Smoothed copy", f"Average {name} over how many seconds?", 3.0,
                                             0.01, 3600.0, 2)  # fmt: skip
        if ok:
            self.smoothed_copy(name, "average", seconds)

    def move_signal(self, name: str, plot: int) -> None:
        had_signals = {id(p) for p in self.project.plots if p.signals}
        self.project.add_signal(name, plot)
        target = self.project.plots[plot]
        # the plot the signal left goes if it is empty now; a plot empty before, or with lines, zones or notes, stays
        self.project.plots = [p for p in self.project.plots if p.signals or p is target or id(p) not in had_signals
                              or p.lines or p.zones or p.notes]  # fmt: skip
        self.active = self.project.plots.index(target)
        self._runs_changed()

    def _set_checked(self, name: str, on: bool) -> None:
        items = self.signals.findItems(name, Qt.MatchFlag.MatchExactly)
        if items:
            items[0].setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def set_x_signal(self, name: str, index: int | None = None) -> None:
        """Draw plot *index* (the active one) against signal *name* ('' : against time)."""
        self.project.plots[self.active if index is None else index].x_signal = name
        self.changed()

    # ------------------------------------------------------------------ names

    def rename_signal(self, shown: str, new: str) -> bool:
        """Show a signal under a new name in every ticked run that has it (the files do not change)."""
        d = self.project.derived_named(shown)
        if d is not None:
            if new in self.file_signal_names() or self.project.derived_named(new) is not None:
                QMessageBox.warning(self, "Rename", f"There is already a signal named {new!r}.")
                return False
            d.name = new
            self.project._follow(shown, new)
            self.invalidate()
            self.names_changed()
            return True
        runs = [r for r in self.checked_runs() if shown in self.file_names(r)]
        for run in runs:
            if (new in self.shown_names(run) and new != shown) or self.project.derived_named(new) is not None:
                QMessageBox.warning(self, "Rename", f"{run.label} already has a signal named {new!r}.")
                return False
        for run in runs:
            self.project.rename(run.label, self.file_names(run)[shown], new)
        self.invalidate()
        self.names_changed()
        return True

    def standard_names(self) -> dict[str, dict[str, str]]:
        """Show the ticked runs' values under standard names (*Fordonshastighet*, *Speed (OBD)* → *Vehicle speed*;
        :mod:`nervus.signal_names`), where the run has no value of that name yet. Returns what was renamed."""
        from nervus.signal_names import standard_name

        changes: dict[str, dict[str, str]] = {}
        for run in self.checked_runs():
            taken = set(self.shown_names(run))
            for shown in sorted(self.file_names(run)):
                std = standard_name(shown, self.unit(run, shown, raw=True))
                if std is None or std == shown or std in taken:
                    continue
                changes.setdefault(run.label, {})[shown] = std
                taken.add(std)
        if changes:
            self.apply_renames(changes)
        n = sum(len(m) for m in changes.values())
        self.summary.setText(f"{n} values shown under their standard names." if n else
                             "No value needed another name (or the standard name was taken).")  # fmt: skip
        return changes

    def apply_renames(self, changes: dict[str, dict[str, str]]) -> None:
        """{run label: {shown name: new name}}."""
        for label, mapping in changes.items():
            run = self._run(label)
            if run is None:
                continue
            names = self.file_names(run)
            for shown, new in mapping.items():
                if shown in names:
                    self.project.rename(label, names[shown], new)
        self.invalidate()
        self.names_changed()

    def names_changed(self) -> None:
        self.invalidate()
        self._runs_changed()
        self.projectChanged.emit()

    _names_changed = names_changed  # the name used before

    def rename_dialog(self) -> RenameDialog:
        dlg = RenameDialog(self)
        dlg.show()
        return dlg

    def style_dialog(self, signal: str) -> StyleDialog:
        dlg = StyleDialog(self, signal)
        dlg.show()
        return dlg

    def derived_dialog(self, derived: Any = None) -> DerivedDialog:
        dlg = DerivedDialog(self, derived)
        dlg.show()
        return dlg

    def add_derived(self, name: str, expression: str, unit: str = "", plot: bool = True) -> bool:
        """Add a computed signal (and plot it in the active plot). False if it cannot be computed for any ticked
        run. Without a *unit*, it is worked out from the units of the signals it uses."""
        from nervus.inspector_project import Derived, expression_unit

        if not self.derived_runs(expression)[0]:
            return False
        if not unit:
            runs = self.checked_runs() or list(self.sim.runs)

            def unit_of(n: str) -> str:
                return next((str(self.unit(r, n)) for r in runs if n in self.shown_names(r)), "")

            unit = expression_unit(expression, unit_of)[0]
        self.project.derived.append(Derived(name, expression, unit))
        if plot and self.project.plot_of(name) is None:
            self.project.add_signal(name, min(self.active, len(self.project.plots) - 1))
        self.names_changed()
        return True

    def remove_derived(self, name: str) -> None:
        self.project.derived = [d for d in self.project.derived if d.name != name]
        self.project.remove_signal(name)
        self.names_changed()
