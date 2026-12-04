"""The Data Inspector: lines, zones and notes; the cursors and the statistics."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import (
    QApplication,
    QInputDialog,
    QMessageBox,
    QTableWidgetItem,
)

from nervus.gui.models.simulation_model import Run
from nervus.gui.theme import current_theme
from nervus.gui.views.inspector_dialogs import (
    LineDialog,
    PlotSettingsDialog,
    ZoneDialog,
)
from nervus.gui.views.inspector_widgets import (
    STAT_KEYS,
    STAT_TITLES,
    InspectorPart,
    clock,
    elapsed,
    value_at,
)
from nervus.inspector_project import (
    SUFFIX,
    Note,
    RefLine,
    Zone,
)


class _MarksMixin(InspectorPart):
    """Lines, zones and notes; the cursors and the statistics."""

    # ------------------------------------------------------------------ lines, zones, notes

    def add_line(self, vertical: bool, value: float | None = None, label: str = "", plot: int | None = -1,
                 style: str = "dash", color: str = "", width: float = 1.5) -> RefLine:  # fmt: skip
        """A reference line at a value (horizontal) or a time (vertical). *plot*: its plot, ``None`` for every
        plot, -1 (the default) for every plot if vertical, the active plot if horizontal. Without a value it goes
        where the plot was last clicked, or in the middle."""
        if value is None:
            value = self._here(vertical)
        target = (None if vertical else self.active) if plot == -1 else plot
        line = self.project.add_line(RefLine(vertical, float(value), label, style, color, width), target)
        self.changed()
        return line

    def add_zone(self, vertical: bool, start: float, end: float, label: str = "", plot: int | None = None,
                 color: str = "", opacity: float = 0.15) -> Zone:  # fmt: skip
        """A highlighted zone: of time (*vertical*) or of values; in one plot, or every plot (``None``)."""
        zone = self.project.add_zone(Zone(vertical, float(start), float(end), label, color, opacity), plot)
        self.changed()
        return zone

    def add_note(self, x: float, y: float, text: str, plot: int | None = None) -> Note:
        note = Note(float(x), float(y), text)
        self.project.plots[self.active if plot is None else plot].notes.append(note)
        self.changed()
        return note

    def _here(self, vertical: bool, plot: int | None = None) -> float:
        k = self.active if plot is None else plot
        pos = self._click_pos.get(k)
        if pos is not None:
            value = pos.x() if vertical else pos.y()
        elif self.plot_items:
            (x0, x1), (y0, y1) = self.plot_items[min(k, len(self.plot_items) - 1)].vb.viewRange()
            value = (x0 + x1) / 2 if vertical else (y0 + y1) / 2
        else:
            value = 0.0
        return float(f"{value:.4g}")

    def line_dialog(self, vertical: bool, value: float | None = None, plot: int | None = None,
                    line: RefLine | None = None) -> LineDialog:  # fmt: skip
        k = self.active if plot is None else plot
        if line is not None:
            dlg = LineDialog(self, line, k, any(x is line for x in self.project.lines), new=False)
        else:
            v = self._here(vertical, k) if value is None else float(f"{value:.4g}")
            dlg = LineDialog(self, RefLine(vertical, v), k, every=vertical)
        dlg.show()
        return dlg

    def zone_dialog(self, vertical: bool = True, plot: int | None = None, zone: Zone | None = None) -> ZoneDialog:
        """A new zone: between the cursors if both are shown, else the middle third of the view."""
        k = self.active if plot is None else plot
        if zone is not None:
            dlg = ZoneDialog(self, zone, k, any(x is zone for x in self.project.zones), new=False)
        else:
            if vertical and self.cursor_t is not None and self.cursor_b is not None:
                a, b = sorted((self.cursor_t, self.cursor_b))
            elif self.plot_items:
                r = self.plot_items[min(k, len(self.plot_items) - 1)].vb.viewRange()[0 if vertical else 1]
                a, b = r[0] + (r[1] - r[0]) / 3, r[0] + 2 * (r[1] - r[0]) / 3
            else:
                a, b = 0.0, 1.0
            dlg = ZoneDialog(self, Zone(vertical, float(f"{a:.4g}"), float(f"{b:.4g}")), k, every=vertical)
        dlg.show()
        return dlg

    def add_note_dialog(self, plot: int, pos: QPointF | None) -> None:
        if pos is None:
            (x0, x1), (y0, y1) = self.plot_items[plot].vb.viewRange() if self.plot_items else ((0, 1), (0, 1))
            pos = QPointF((x0 + x1) / 2, (y0 + y1) / 2)
        text, ok = QInputDialog.getText(self, "Note", "Text of the note:")
        if ok and text.strip():
            self.add_note(pos.x(), pos.y(), text.strip(), plot)

    def plot_settings(self, index: int | None = None) -> PlotSettingsDialog:
        dlg = PlotSettingsDialog(self, self.active if index is None else index)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ cursors and statistics

    def set_cursor(self, on: bool) -> None:
        if on and self.cursor_t is None:
            self.cursor_t = self._view_point(0.5)
        elif not on:
            self.cursor_t = None
            if self.cursor_b is not None:
                self.set_cursor_b(False)
                return
        if self.tools["cursor"].isChecked() != on:
            self.tools["cursor"].setChecked(on)
        self.refresh()

    def set_cursor_b(self, on: bool) -> None:
        """A second cursor (B): the difference to A, and statistics between them."""
        if on:
            if self.cursor_t is None:
                self.cursor_t = self._view_point(0.35)
            if self.cursor_b is None:
                self.cursor_b = self._view_point(0.65)
        else:
            self.cursor_b = None
        for key, state in (("cursor", self.cursor_t is not None), ("cursor2", on)):
            b = self.tools[key]
            if b.isChecked() != state:
                b.blockSignals(True)
                b.setChecked(state)
                b.blockSignals(False)
        self.refresh()

    def _view_point(self, fraction: float) -> float:
        plots = self._time_plots()
        (x0, x1), _ = plots[0].vb.viewRange() if plots else ((0, 1), (0, 1))
        return x0 + (x1 - x0) * fraction

    def _move_cursor(self, line: pg.InfiniteLine) -> None:
        value = float(line.value())
        if getattr(line, "cursor", "A") == "A":
            self.cursor_t = value
        else:
            self.cursor_b = value
        for other in self._cursors:
            if other is not line and getattr(other, "cursor", "A") == getattr(line, "cursor", "A"):
                other.blockSignals(True)
                other.setValue(value)
                other.blockSignals(False)
        self._update_markers()
        if getattr(self, "_map", None) is not None:
            self._map.update_cursor()
        self._update_dashboard()
        self._update_table()
        self.summary.setText(self._cursor_text())
        self._stats_timer.start()

    def cursor_values(self, at: float | None = None) -> dict[str, float]:
        """The value of every plotted series at the cursor (or at time *at*)."""
        out: dict[str, float] = {}
        t0 = self.cursor_t if at is None else at
        if t0 is None:
            return out
        for _p, run, shown, _x, _y in self._series():
            t, y = self.run_t(run), self.values(run, shown)
            if y is not None and len(t):
                out[self._series_name(run, shown)] = value_at(t, y, t0)
        return out

    def overlay_values(self, at: float, most: int = 8) -> list[tuple[str, str, str]]:
        """The plotted signals' values at time *at*, to draw on the video: (name, value and unit, colour), the
        first *most* of them; ``–`` where a value was not logged."""
        out: list[tuple[str, str, str]] = []
        colors = getattr(self, "series_colors", {})
        fallback = current_theme().text_secondary
        for plot in self.project.plots:
            if not plot.over_time:
                continue
            for shown in plot.signals:
                for run in self.checked_runs():
                    y = self.values(run, shown)
                    if y is None or len(out) >= most:
                        continue
                    v = value_at(self.run_t(run), y, at)
                    unit = self.unit(run, shown)
                    text = "–" if not math.isfinite(v) else f"{v:.4g}" if abs(v) < 1e4 else f"{v:.0f}"
                    out.append((self._series_name(run, shown), text + (f" {unit}" if unit and text != "–" else ""),
                                colors.get(shown, fallback)))  # fmt: skip
        return out

    def _series_name(self, run: Run, shown: str) -> str:
        """A signal's name, with its run's when several runs are shown."""
        return f"{run.label}: {shown}" if len(self.checked_runs()) > 1 else shown

    def _cursor_text(self) -> str:
        if self.cursor_t is None:
            return ""
        vals = self.cursor_values()
        units = {self._series_name(r, s): self.unit(r, s) for _p, r, s, _x, _y in self._series()}
        parts = [f"{k} = {v:.4g}{(' ' + units[k]) if units.get(k) else ''}" for k, v in vals.items() if np.isfinite(v)]
        missing = [k for k, v in vals.items() if not np.isfinite(v)]
        if len(missing) == 1:
            parts.append(f"{missing[0]}: not logged here")
        elif missing:
            parts.append(f"{len(missing)} signals not logged here")
        start = self.start_of_day()
        when = f" ({clock(start + self.cursor_t, True)})" if start is not None else ""
        text = f"t = {self.time_text(self.cursor_t)}{when} — " + ", ".join(parts)
        if self.cursor_b is not None:
            text = f"A: t = {self.time_text(self.cursor_t)}, B: t = {self.time_text(self.cursor_b)}, Δt = " \
                   f"{self.time_text(self.cursor_b - self.cursor_t)} — " + ", ".join(parts)  # fmt: skip
        return text

    def time_text(self, t: float) -> str:
        """A time as the axis shows it: ``7:00.0`` in a long run, ``4.250 s`` in a short one."""
        axis = self.plot_items[0].getAxis("bottom") if self.plot_items else None
        if axis is not None and getattr(axis, "mode", "seconds") == "elapsed":
            return elapsed(t, 1)
        return f"{t:.3f} s"

    def copy_stats(self) -> str:
        """The statistics as tab-separated text on the clipboard (pastes into a spreadsheet)."""

        header = ["Signal", "Unit", *(h.replace("−", "-") for h in STAT_TITLES)]
        lines = ["\t".join(header)]
        for row in self.statistics():
            lines.append(
                "\t".join([row["signal"], row["unit"]] + ["" if row[k] is None else f"{row[k]:.6g}" for k in STAT_KEYS])
            )
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        return text

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:
        """Logs, results and measurements dropped on the window are loaded; a project is opened."""
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if not path:
                continue
            if path.lower().endswith(SUFFIX):
                try:
                    missing = self.open_project(path)
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "Open project", str(exc))
                    continue
                if missing:
                    QMessageBox.warning(self, "Open project", "These files could not be read:\n" + "\n".join(missing))
            else:
                self.load_file(path)
        event.acceptProposedAction()

    def show_stats(self, on: bool) -> None:
        self.stats.setVisible(on)
        if self.tools["stats"].isChecked() != on:
            self.tools["stats"].setChecked(on)
        self._update_stats()

    def statistics(self) -> list[dict[str, Any]]:
        """For every plotted series: unit, values at the cursors and min/max/mean/std between the cursors (both
        shown) or in the visible time."""
        if self.selection is not None:
            lo, hi = self.selection
        elif self.cursor_t is not None and self.cursor_b is not None:
            lo, hi = sorted((self.cursor_t, self.cursor_b))
        elif self._time_plots():
            lo, hi = self._time_plots()[0].vb.viewRange()[0]
        else:
            lo, hi = -np.inf, np.inf
        rows = []
        seen = set()
        for _p, run, shown, _x, _y in self._series():
            name = self._series_name(run, shown)
            if name in seen:
                continue
            seen.add(name)
            t, y = self.run_t(run), self.values(run, shown)
            if y is None:
                continue
            m = (t >= lo) & (t <= hi) & np.isfinite(y)
            part = y[m]
            row: dict[str, Any] = {"signal": name, "unit": self.unit(run, shown), "range": (lo, hi)}
            for key, at in (("A", self.cursor_t), ("B", self.cursor_b)):
                row[key] = float(np.interp(at, t, y)) if at is not None and len(t) else None
            row["delta"] = row["B"] - row["A"] if row["A"] is not None and row["B"] is not None else None
            if part.size:
                p5, median, p95 = (float(v) for v in np.percentile(part, [5, 50, 95]))
                row.update(min=float(part.min()), max=float(part.max()), mean=float(part.mean()),
                           std=float(part.std()), median=median, p5=p5, p95=p95)  # fmt: skip
            else:
                row.update(min=None, max=None, mean=None, std=None, median=None, p5=None, p95=None)
            rows.append(row)
        return rows

    def _update_stats(self) -> None:
        if not self.stats.isVisible():
            return
        rows = self.statistics()
        self.stats.setRowCount(len(rows))
        for r, row in enumerate(rows):
            cells = [row["signal"], row["unit"]] + ["" if row[k] is None else f"{row[k]:.5g}" for k in STAT_KEYS]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c >= 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.stats.setItem(r, c, item)
        if rows:
            lo, hi = rows[0]["range"]
            where = ("in the selection" if self.selection is not None else
                     "between the cursors" if self.cursor_b is not None else "in the visible time")  # fmt: skip
            self.stats.setToolTip(f"Min, max, mean and std {where}: {lo:.3f} s to {hi:.3f} s")
