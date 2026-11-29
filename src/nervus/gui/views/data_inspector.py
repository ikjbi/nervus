"""Data Inspector: plot and compare signals from simulation runs, measurements and vehicle logs (like Simulink's
SDI), in one plot or several, with reference lines, labels, a cursor and new names for signals. How it is shown
is saved as a project (:mod:`nervus.inspector_project`); the logs themselves are never changed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.models.simulation_model import Run, SimulationModel
from nervus.gui.theme import Theme, ThemeManager, current_theme
from nervus.inspector_project import SUFFIX, InspectorProject, Plot, RefLine, Source, clashes, replace_names
from nervus.sim import SimResult
from nervus.testing import compare_results

LOG_FILTER = "Vehicle logs (*.csv *.txt *.asc *.blf *.trc *.log);;All files (*)"
LOAD_FILTER = (
    "Results and logs (*.nervres *.mf4 *.mdf *.csv *.txt *.asc *.blf *.trc *.log);;Nervus results (*.nervres);;"
    "MDF4 measurements (*.mf4 *.mdf);;" + LOG_FILTER
)
PROJECT_FILTER = f"Data Inspector projects (*{SUFFIX})"
DASHES = (Qt.PenStyle.SolidLine, Qt.PenStyle.DashLine, Qt.PenStyle.DotLine, Qt.PenStyle.DashDotLine)


class DataInspector(QWidget):
    """Runs on the left (tick to show), their signals under them (tick to plot, search, rename), the plots on the
    right. A ticked signal goes to the *active* plot (click a plot to make it active). With *Difference* on, every
    run is plotted relative to the first ticked run. A series keeps its colour when others are hidden."""

    projectChanged = Signal()

    def __init__(self, sim: SimulationModel, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.sim = sim
        self.project = InspectorProject()
        self.active = 0
        self.cursor_t: float | None = None
        self.project_path: str | None = None
        self.plot_items: list[pg.PlotItem] = []
        self._cursors: list[pg.InfiniteLine] = []
        self._click_pos: dict[int, QPointF] = {}
        self.setWindowTitle("Data Inspector")
        self.resize(1200, 720)

        # ---- left: runs and signals
        self.runs = QListWidget()
        self.signals = QListWidget()
        self.signals.setSortingEnabled(True)
        self.signals.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed
                                     | QAbstractItemView.EditTrigger.DoubleClicked)  # fmt: skip
        self.signals.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.signals.customContextMenuRequested.connect(self._signal_menu)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Search signals…")
        self.filter.setClearButtonEnabled(True)
        self.diff = QCheckBox("Difference to first run")
        self.summary = QLabel(" ")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        load = QPushButton("Load…")
        save = QPushButton("Save run…")
        export = QPushButton("Export…")
        clear = QPushButton("Clear")
        all_on = QPushButton("All")
        all_off = QPushButton("None")
        rename = QPushButton("Rename…")
        for b, tip in (
            (load, "Load a saved result, an MDF4 measurement or a vehicle log (CSV, CAN log)"),
            (save, "Save the last ticked run as .nervres"),
            (export, "Export the last ticked run as CSV, MAT or MDF4"),
            (all_on, "Plot every signal in the list (only those the search finds), in the active plot"),
            (all_off, "Hide every signal in the list (only those the search finds)"),
            (rename, "Search and replace in the signal names. Only the project changes, never the files. "
                     "Double-click a signal (or F2) to rename one."),
        ):  # fmt: skip
            b.setToolTip(tip)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("<b>Runs</b>"))
        lv.addWidget(self.runs, 1)
        row = QHBoxLayout()
        for b in (load, save, export, clear):
            row.addWidget(b)
        lv.addLayout(row)
        lv.addWidget(QLabel("<b>Signals</b>"))
        lv.addWidget(self.filter)
        lv.addWidget(self.signals, 3)
        row = QHBoxLayout()
        for b in (all_on, all_off, rename):
            row.addWidget(b)
        lv.addLayout(row)
        lv.addWidget(self.diff)

        # ---- right: tools and plots
        tools = QHBoxLayout()
        self.tool_buttons: dict[str, QToolButton] = {}
        for key, text, tip in (
            ("add", "+ Plot", "Add an empty plot below and make it active: signals you tick go there"),
            ("remove", "− Plot", "Remove the active plot (its signals are hidden)"),
            ("one", "One plot", "Every plotted signal in one plot"),
            ("split", "Split", "One plot per signal"),
            ("unit", "By unit", "One plot per unit (rpm, km/h, °C, …)"),
            ("hline", "— Line", "A horizontal line in the active plot (a limit or a target); drag it to move it"),
            ("vline", "| Line", "A vertical line at a time in every plot (an event); drag it to move it"),
            ("settings", "Labels…", "Title, axis labels, y range and lines of the active plot"),
            ("cursor", "Cursor", "A time cursor: the value of every plotted signal at that time"),
            ("image", "Image…", "Save the plots as a picture (PNG or SVG)"),
            ("open", "Open project…", f"Open a Data Inspector project ({SUFFIX}): its logs, names and plots"),
            ("saveproj", "Save project…", "Save the logs, names, plots, lines and labels (not the data) as a project"),
        ):
            tool = QToolButton()
            tool.setText(text)
            tool.setToolTip(tip)
            tool.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            self.tool_buttons[key] = tool
            tools.addWidget(tool)
            if key in ("unit", "settings", "image"):
                tools.addSpacing(10)
        tools.addStretch(1)
        self.tool_buttons["cursor"].setCheckable(True)

        pg.setConfigOptions(antialias=True)
        self.area = pg.GraphicsLayoutWidget()
        self.area.scene().sigMouseClicked.connect(self._scene_clicked)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addLayout(tools)
        rv.addWidget(self.area, 1)
        rv.addWidget(self.summary)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 900])
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)

        self.runs.itemChanged.connect(lambda _i: self._runs_changed())
        self.signals.itemChanged.connect(self._signal_changed)
        self.filter.textChanged.connect(self._apply_filter)
        self.diff.toggled.connect(self._diff_toggled)
        load.clicked.connect(self._load)
        save.clicked.connect(self._save)
        export.clicked.connect(self._export)
        clear.clicked.connect(sim.clear_runs)
        all_on.clicked.connect(lambda: self.check_all(True))
        all_off.clicked.connect(lambda: self.check_all(False))
        rename.clicked.connect(self.rename_dialog)
        tb = self.tool_buttons
        tb["add"].clicked.connect(self.add_plot)
        tb["remove"].clicked.connect(self.remove_plot)
        tb["one"].clicked.connect(lambda: self._relayout(self.project.one_plot))
        tb["split"].clicked.connect(lambda: self._relayout(self.project.split))
        tb["unit"].clicked.connect(lambda: self._relayout(lambda: self.project.group(self._units())))
        tb["hline"].clicked.connect(lambda: self.add_line(vertical=False))
        tb["vline"].clicked.connect(lambda: self.add_line(vertical=True))
        tb["settings"].clicked.connect(lambda: self.plot_settings())
        tb["cursor"].toggled.connect(self.set_cursor)
        tb["image"].clicked.connect(self._save_image)
        tb["open"].clicked.connect(self._open_project)
        tb["saveproj"].clicked.connect(self._save_project)
        find = QAction(self)
        find.setShortcut(QKeySequence.StandardKey.Find)
        find.triggered.connect(lambda: self.filter.setFocus())
        self.addAction(find)
        sim.runsChanged.connect(self.rebuild_runs)
        ThemeManager.instance().themeChanged.connect(self._apply_theme)
        self._apply_theme(current_theme())
        self.rebuild_runs()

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
            item.setToolTip((run.path or "") + f"\n{len(run.result.t)} points" + (f", {stats.solver}" if stats else ""))
            self.runs.addItem(item)
        self.runs.blockSignals(False)
        self._runs_changed()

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

    # ------------------------------------------------------------------ signals

    def shown_names(self, run: Run) -> dict[str, str]:
        """{shown name: name in the run} for every signal of a run."""
        return {self.project.shown_name(run.label, n): n for n in run.result.names()}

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
                if run.result.unit(name):
                    units.setdefault(shown, run.result.unit(name))
        plotted = set(self.project.shown_signals())
        self.signals.blockSignals(True)
        self.signals.clear()
        for shown in sorted(originals):
            item = QListWidgetItem(shown)
            item.setData(Qt.ItemDataRole.UserRole, shown)
            tip = [units[shown]] if shown in units else []
            renamed = sorted(n for n in originals[shown] if n != shown)
            if renamed:
                tip.append("in the file: " + ", ".join(renamed))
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
        if item.text() != old:  # edited: a new name
            new = item.text().strip()
            if not new or not self.rename_signal(old, new):
                self.signals.blockSignals(True)
                item.setText(old)
                self.signals.blockSignals(False)
            return
        checked = item.checkState() == Qt.CheckState.Checked
        if checked and self.project.plot_of(old) is None:
            self.project.add_signal(old, min(self.active, len(self.project.plots) - 1))
        elif not checked:
            self.project.remove_signal(old)
            self.active = min(self.active, len(self.project.plots) - 1)
        self.refresh()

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
        menu.addAction("Rename…").triggered.connect(lambda: self.signals.editItem(item))
        menu.exec(self.signals.mapToGlobal(pos))

    def move_signal(self, name: str, plot: int) -> None:
        self.project.add_signal(name, plot)
        self.project.plots = [p for p in self.project.plots if p.signals or p is self.project.plots[plot]]
        self.active = min(plot, len(self.project.plots) - 1)
        self._runs_changed()

    def _set_checked(self, name: str, on: bool) -> None:
        items = self.signals.findItems(name, Qt.MatchFlag.MatchExactly)
        if items:
            items[0].setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    # ------------------------------------------------------------------ names

    def rename_signal(self, shown: str, new: str) -> bool:
        """Show a signal under a new name in every ticked run that has it (the files do not change)."""
        runs = [r for r in self.checked_runs() if shown in self.shown_names(r)]
        for run in runs:
            if new in self.shown_names(run) and new != shown:
                QMessageBox.warning(self, "Rename", f"{run.label} already has a signal named {new!r}.")
                return False
        for run in runs:
            self.project.rename(run.label, self.shown_names(run)[shown], new)
        self._names_changed()
        return True

    def apply_renames(self, changes: dict[str, dict[str, str]]) -> None:
        """{run label: {shown name: new name}}."""
        for label, mapping in changes.items():
            run = self._run(label)
            if run is None:
                continue
            names = self.shown_names(run)
            for shown, new in mapping.items():
                if shown in names:
                    self.project.rename(label, names[shown], new)
        self._names_changed()

    def _names_changed(self) -> None:
        self._runs_changed()
        self.projectChanged.emit()

    def rename_dialog(self) -> RenameDialog:
        dlg = RenameDialog(self)
        dlg.show()
        return dlg

    # ------------------------------------------------------------------ plots

    def add_plot(self) -> None:
        self.project.plots.append(Plot())
        self.active = len(self.project.plots) - 1
        self.refresh()

    def remove_plot(self, index: int | None = None) -> None:
        k = self.active if index is None else index
        if not 0 <= k < len(self.project.plots):
            return
        del self.project.plots[k]
        if not self.project.plots:
            self.project.plots = [Plot()]
        self.active = min(k, len(self.project.plots) - 1)
        self._runs_changed()

    def _relayout(self, change: Any) -> None:
        change()
        self.active = 0
        self.refresh()

    def _units(self) -> dict[str, str]:
        units: dict[str, str] = {}
        for run in self.checked_runs():
            for shown, name in self.shown_names(run).items():
                if run.result.unit(name):
                    units.setdefault(shown, run.result.unit(name))
        return units

    def set_active(self, index: int) -> None:
        if 0 <= index < len(self.project.plots) and index != self.active:
            self.active = index
            self._mark_active()

    def _scene_clicked(self, event: Any) -> None:
        for k, item in enumerate(self.plot_items):
            if item.sceneBoundingRect().contains(event.scenePos()):
                self.set_active(k)
                self._click_pos[k] = item.vb.mapSceneToView(event.scenePos())
                return

    def _mark_active(self) -> None:
        t = current_theme()
        many = len(self.plot_items) > 1
        for k, item in enumerate(self.plot_items):
            item.vb.setBorder(pg.mkPen(t.accent, width=2) if many and k == self.active else None)

    @property
    def plot(self) -> pg.PlotItem:
        """The active plot."""
        return self.plot_items[min(self.active, len(self.plot_items) - 1)]

    # ------------------------------------------------------------------ lines and labels

    def add_line(self, vertical: bool, value: float | None = None, label: str = "") -> RefLine:
        """A reference line: vertical (a time, in every plot) or horizontal (a value, in the active plot). Without
        a value it goes where the plot was last clicked, or in the middle."""
        if value is None:
            pos = self._click_pos.get(self.active)
            if pos is not None:
                value = pos.x() if vertical else pos.y()
            else:
                (x0, x1), (y0, y1) = self.plot.vb.viewRange()
                value = (x0 + x1) / 2 if vertical else (y0 + y1) / 2
            value = float(f"{value:.3g}")
        line = RefLine(vertical, float(value), label)
        targets = self.project.plots if vertical else [self.project.plots[self.active]]
        for p in targets:
            p.lines.append(line if p is targets[0] else RefLine(vertical, line.value, label))
        self.refresh()
        self.projectChanged.emit()
        return line

    def plot_settings(self, index: int | None = None) -> PlotSettingsDialog:
        dlg = PlotSettingsDialog(self, self.active if index is None else index)
        dlg.show()
        return dlg

    def set_cursor(self, on: bool) -> None:
        if on and self.cursor_t is None:
            (x0, x1), _ = self.plot.vb.viewRange() if self.plot_items else ((0, 1), (0, 1))
            self.cursor_t = (x0 + x1) / 2
        elif not on:
            self.cursor_t = None
        if self.tool_buttons["cursor"].isChecked() != on:
            self.tool_buttons["cursor"].setChecked(on)
        self.refresh()

    def _move_cursor(self, line: pg.InfiniteLine) -> None:
        self.cursor_t = float(line.value())
        for other in self._cursors:
            if other is not line:
                other.blockSignals(True)
                other.setValue(self.cursor_t)
                other.blockSignals(False)
        self.summary.setText(self._cursor_text())

    def cursor_values(self) -> dict[str, float]:
        """The value of every plotted series at the cursor."""
        out: dict[str, float] = {}
        if self.cursor_t is None:
            return out
        for _p, run, shown, t, y in self._series():
            if len(t):
                out[self._series_name(run, shown)] = float(np.interp(self.cursor_t, t, y))
        return out

    def _series_name(self, run: Run, shown: str) -> str:
        """A signal's name, with its run's when several runs are shown."""
        return f"{run.label}: {shown}" if len(self.checked_runs()) > 1 else shown

    def _cursor_text(self) -> str:
        vals = self.cursor_values()
        units = {self._series_name(r, s): r.result.unit(self.shown_names(r).get(s, s))
                 for _p, r, s, _t, _y in self._series()}  # fmt: skip
        parts = [f"{k} = {v:.4g}{(' ' + units[k]) if units.get(k) else ''}" for k, v in vals.items()]
        return f"t = {self.cursor_t:.3f} s — " + ", ".join(parts) if self.cursor_t is not None else ""

    # ------------------------------------------------------------------ drawing

    def _apply_theme(self, t: Theme) -> None:
        self.area.setBackground(t.plot_surface)
        self.refresh()

    def _series(self) -> list[tuple[int, Run, str, np.ndarray, np.ndarray]]:
        """(plot, run, shown name, time, values) for everything plotted (differences already taken)."""
        runs = self.checked_runs()
        diff = self.project.difference and len(runs) >= 2
        ref = runs[0] if diff else None
        out = []
        for k, plot in enumerate(self.project.plots):
            for shown in plot.signals:
                for run in runs:
                    names = self.shown_names(run)
                    if shown not in names:
                        continue
                    res = run.result
                    y = np.asarray(res[names[shown]], dtype=float)
                    y = y[:, 0] if y.ndim > 1 else y
                    if ref is not None:
                        ref_names = self.shown_names(ref)
                        if run is ref or shown not in ref_names:
                            continue
                        yr = np.asarray(ref.result[ref_names[shown]], dtype=float)
                        yr = yr[:, 0] if yr.ndim > 1 else yr
                        y = y - np.interp(res.t, ref.result.t, yr)
                    out.append((k, run, shown, np.asarray(res.t, dtype=float), y))
        return out

    def refresh(self) -> None:
        t = current_theme()
        first = self.plot_items[0] if self.plot_items else None
        keep_x = first.vb.viewRange()[0] if first is not None and not first.vb.autoRangeEnabled()[0] else None
        self.area.clear()
        self.plot_items, self._cursors = [], []
        project = self.project
        if not project.plots:
            project.plots = [Plot()]
        self.active = min(self.active, len(project.plots) - 1)
        series = self._series()
        keys: list[tuple[str, str]] = []  # (run, signal): the colour follows it, in the order first plotted
        for _k, run, shown, _t, _y in series:
            if (run.label, shown) not in keys:
                keys.append((run.label, shown))
        diff = project.difference and len(self.checked_runs()) >= 2
        n = len(project.plots)
        for k, plot in enumerate(project.plots):
            item = self.area.addPlot(row=k, col=0)
            item.showGrid(x=True, y=True, alpha=0.4)
            item.setDownsampling(auto=True, mode="peak")
            for axis in ("left", "bottom"):
                ax = item.getAxis(axis)
                ax.setPen(pg.mkPen(t.plot_grid))
                ax.setTextPen(pg.mkPen(t.text_secondary))
            legend = item.addLegend(offset=(10, 10))
            legend.setLabelTextColor(t.text_secondary)
            mine = [s for s in series if s[0] == k]
            units = set()
            for _k, run, shown, ts, y in mine:
                idx = keys.index((run.label, shown))
                unit = run.result.unit(self.shown_names(run).get(shown, shown))
                units.add(unit)
                pen = pg.mkPen(t.series[idx % len(t.series)], width=2, style=DASHES[(idx // len(t.series)) % 4])
                label = self._series_name(run, shown)
                label += (f" [{unit}]" if unit else "") + (" − first" if diff else "")
                item.plot(ts, y, pen=pen, name=label)
            legend.setVisible(bool(mine) and (len(mine) > 1 or n > 1))
            ylabel = plot.ylabel or (units.pop() if len(units) == 1 else "")
            item.setLabel("left", ylabel)
            if plot.title:
                item.setTitle(plot.title, color=t.text, size="11pt")
            if plot.ymin is not None and plot.ymax is not None and plot.ymax > plot.ymin:
                item.setYRange(plot.ymin, plot.ymax, padding=0)
            for line in plot.lines:
                self._draw_line(item, line, t, label=k == 0 or not line.vertical)  # a time's label once, on top
            if k < n - 1:
                item.getAxis("bottom").setStyle(showValues=False)
            else:
                item.setLabel("bottom", project.xlabel or "time", units=None if project.xlabel else "s")
            if k > 0:
                item.setXLink(self.plot_items[0])
            if self.cursor_t is not None:
                cur = pg.InfiniteLine(self.cursor_t, angle=90, movable=True,
                                      pen=pg.mkPen(t.text_secondary, width=1, style=Qt.PenStyle.DashLine),
                                      hoverPen=pg.mkPen(t.accent, width=2))  # fmt: skip
                cur.sigPositionChanged.connect(self._move_cursor)
                item.addItem(cur, ignoreBounds=True)
                self._cursors.append(cur)
            self.plot_items.append(item)
        if keep_x is not None and self.plot_items:
            self.plot_items[0].setXRange(*keep_x, padding=0)
        self._mark_active()
        self.diff.blockSignals(True)
        self.diff.setChecked(project.difference)
        self.diff.blockSignals(False)
        self.summary.setText(self._cursor_text() if self.cursor_t is not None else self._summary())

    def _draw_line(self, item: pg.PlotItem, line: RefLine, t: Theme, label: bool = True) -> None:
        text = (line.label + ": " if line.label else "") + ("{value:.4g}" if not line.vertical else "{value:.4g} s")
        inf = pg.InfiniteLine(line.value, angle=90 if line.vertical else 0, movable=True,
                              pen=pg.mkPen(t.warning, width=1.5, style=Qt.PenStyle.DashLine),
                              hoverPen=pg.mkPen(t.accent, width=2), label=text if label else None,
                              labelOpts={"position": 0.92 if line.vertical else 0.06, "color": t.text_secondary,
                                         "movable": True})  # fmt: skip

        def moved(l_: pg.InfiniteLine = inf, ref: RefLine = line) -> None:
            old, ref.value = ref.value, float(l_.value())
            if ref.vertical:  # a time is in every plot: they move together
                for p in self.project.plots:
                    for other in p.lines:
                        if other.vertical and other.label == ref.label and other.value == old:
                            other.value = ref.value
                QTimer.singleShot(0, self.refresh)
            self.projectChanged.emit()

        inf.sigPositionChangeFinished.connect(lambda _l: moved())
        item.addItem(inf, ignoreBounds=True)

    def _summary(self) -> str:
        runs, signals = self.checked_runs(), self.project.shown_signals()
        if len(runs) >= 2 and signals:
            a, b = runs[1], runs[0]
            na, nb = self.shown_names(a), self.shown_names(b)
            both = [s for s in signals if s in na and s in nb]
            if both:
                try:
                    diffs = {}
                    for s in both:
                        diffs[s] = compare_results(_named(a.result, na[s], s), _named(b.result, nb[s], s), [s])[s]
                except (KeyError, ValueError):
                    diffs = {}
                parts = [f"{k}: max |Δ| = {v:.3g}" for k, v in diffs.items()]
                return f"{a.label} vs {b.label} — " + ", ".join(parts)
        if not runs:
            return "Tick one or more runs. Every simulation and test result appears here; Load… opens logs."
        return ("Tick signals to plot them in the active plot (click a plot to make it active). Right-click a "
                "signal to move it to another plot; double-click it to rename it.")  # fmt: skip

    def _diff_toggled(self, on: bool) -> None:
        self.project.difference = on
        self.refresh()

    # ------------------------------------------------------------------ files

    def _selected_run(self) -> Run | None:
        runs = self.checked_runs()
        return runs[-1] if runs else None

    def _load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load result or log", "", LOAD_FILTER)
        if path:
            self.load_file(path)

    def open_log(self) -> None:
        """Ask for a vehicle log (a scanner app's CSV or a CAN log) and add it."""
        path, _ = QFileDialog.getOpenFileName(self, "Open vehicle log", "", LOG_FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path: str, dbc: str | None = None, label: str | None = None) -> bool:
        """Add a saved result (.nervres), a measurement file (MDF4, e.g. from INCA, CANape or a logger) or a
        vehicle log (CSV from an OBD-II scanner app, or a CAN log: for a CAN log Nervus asks for a DBC file, and
        without one decodes its OBD-II answers)."""
        from nervus import logs

        try:
            lower = path.lower()
            if lower.endswith((".mf4", ".mdf")):
                from nervus.mdf import read_mdf

                result = read_mdf(path)
            elif lower.endswith(".nervres"):
                result = SimResult.load(path)
            else:
                if dbc is None and logs.is_can_log(path):
                    dbc, _ = QFileDialog.getOpenFileName(
                        self, "DBC file to decode the CAN log (Cancel: OBD-II answers only)", "", "DBC (*.dbc)"
                    )
                result = logs.read_log(path, dbc=dbc or None)
        except Exception as exc:  # unreadable or foreign files: show why
            QMessageBox.warning(self, "Load result", f"Could not read {path}:\n{exc}")
            return False
        run = self.sim.add_run(result, label or Path(path).name)
        run.path, run.dbc = str(Path(path).resolve()), dbc or None
        return True

    def _save(self) -> None:
        run = self._selected_run()
        if run is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save result", run.label.replace(":", ""), "Nervus results (*.nervres)"
        )
        if path:
            run.result.save(path)

    def _export(self) -> None:
        run = self._selected_run()
        if run is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export result", run.label.replace(":", ""), "CSV (*.csv);;MATLAB (*.mat);;MDF4 (*.mf4)"
        )
        if path.endswith(".mat"):
            run.result.to_mat(path)
        elif path.endswith(".mf4"):
            from nervus.mdf import write_mdf

            write_mdf(run.result, path)
        elif path:
            run.result.to_csv(path if path.endswith(".csv") else path + ".csv")

    def save_image(self, path: str) -> str:
        """The plots as a picture: SVG (for documents) or PNG."""
        if path.lower().endswith(".svg"):
            from PySide6.QtGui import QPainter
            from PySide6.QtSvg import QSvgGenerator

            svg = QSvgGenerator()
            svg.setFileName(path)
            svg.setSize(self.area.size())
            svg.setViewBox(self.area.rect())
            svg.setTitle("Nervus Data Inspector")
            painter = QPainter(svg)
            self.area.render(painter)
            painter.end()
        else:
            if not path.lower().endswith((".png", ".jpg", ".jpeg")):
                path += ".png"
            self.area.grab().save(path)
        return path

    def _save_image(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the plots as a picture", "plots.png", "PNG (*.png);;SVG (*.svg)"
        )
        if path:
            self.save_image(path)

    # ------------------------------------------------------------------ projects

    def save_project(self, path: str) -> Path:
        """Save the logs (by their paths), names, plots, lines and labels. Runs that are not files (simulations)
        are saved as .nervres files in a folder next to the project."""
        target = Path(path)
        if target.suffix != SUFFIX:
            target = target.with_suffix(SUFFIX)
        sources = []
        for run in self.sim.runs:
            if run.path is None:
                folder = target.with_name(target.stem + "_runs")
                folder.mkdir(exist_ok=True)
                safe = "".join(c if c.isalnum() or c in "-_ ." else "_" for c in run.label)
                run.path = str(run.result.save(folder / f"{safe}.nervres"))
            sources.append(Source(run.label, run.path, run.dbc))
        self.project.sources = sources
        self.project.shown_runs = self.checked_run_labels()
        saved = self.project.save(target)
        self.project_path = str(saved)
        self.setWindowTitle(f"Data Inspector — {saved.name}")
        return saved

    def open_project(self, path: str) -> list[str]:
        """Load a project's files and show them as it says. Returns the files that could not be read."""
        project = InspectorProject.load(path)
        missing = []
        have = {r.label for r in self.sim.runs}
        for s in project.sources:
            if s.label in have:
                continue
            if not Path(s.path).exists() or not self.load_file(s.path, s.dbc, s.label):
                missing.append(s.path)
        self.project = project
        self.active = 0
        self.project_path = str(path)
        self.setWindowTitle(f"Data Inspector — {Path(path).name}")
        self.runs.blockSignals(True)
        for i in range(self.runs.count()):
            item = self.runs.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.text() in project.shown_runs else Qt.CheckState.Unchecked)
        self.runs.blockSignals(False)
        self._runs_changed()
        return missing

    def _save_project(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Data Inspector project", self.project_path or
                                              f"analysis{SUFFIX}", PROJECT_FILTER)  # fmt: skip
        if path:
            self.save_project(path)

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open Data Inspector project", "", PROJECT_FILTER)
        if path:
            missing = self.open_project(path)
            if missing:
                QMessageBox.warning(self, "Open project", "These files could not be read:\n" + "\n".join(missing))


def _named(result: SimResult, name: str, shown: str) -> SimResult:
    """A result with one signal under its shown name (to compare renamed signals of two runs)."""
    y = np.asarray(result[name], dtype=float)
    return SimResult(t=result.t, signals={f"{shown}:0": y.reshape(len(result.t), -1)})


# ---------------------------------------------------------------------------------------------- dialogs


class RenameDialog(QDialog):
    """Search and replace in signal names, with a preview. Only the project changes: the files keep their names."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.setWindowTitle("Rename signals")
        self.resize(640, 480)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("text to find, e.g. Motor")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("replace with, e.g. Engine (empty: remove it)")
        self.regex = QCheckBox("Regular expression (\\1 in the replacement for a group)")
        self.case = QCheckBox("Match case")
        self.scope = QComboBox()
        self.scope.addItems(["Ticked runs", "All runs"])
        self.preview = QTableWidget(0, 3)
        self.preview.setHorizontalHeaderLabels(["Run", "Now", "New name"])
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.preview.verticalHeader().setVisible(False)
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.note = QLabel(" ")
        self.note.setWordWrap(True)
        reset = QPushButton("Original names")
        reset.setToolTip("Show the names of the files again (in the runs in scope)")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Close)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        buttons.addButton(reset, QDialogButtonBox.ButtonRole.ResetRole)
        reset.setAutoDefault(False)
        buttons.button(QDialogButtonBox.StandardButton.Close).setAutoDefault(False)
        self.apply_button.setDefault(True)
        form = QFormLayout()
        form.addRow("Find", self.find_edit)
        form.addRow("Replace with", self.replace_edit)
        form.addRow("", self.regex)
        form.addRow("", self.case)
        form.addRow("In", self.scope)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.note)
        layout.addWidget(QLabel("<small>The log files are not changed: the new names are part of the project "
                                "(Save project…).</small>"))  # fmt: skip
        layout.addWidget(buttons)
        for w in (self.find_edit, self.replace_edit):
            w.textChanged.connect(self.update_preview)
        for c in (self.regex, self.case):
            c.toggled.connect(self.update_preview)
        self.scope.currentIndexChanged.connect(self.update_preview)
        self.apply_button.clicked.connect(self.apply)
        reset.clicked.connect(self.reset)
        buttons.rejected.connect(self.close)
        self.changes: dict[str, dict[str, str]] = {}
        self.update_preview()

    def _runs(self) -> list[Run]:
        return self.inspector.checked_runs() if self.scope.currentIndex() == 0 else list(self.inspector.sim.runs)

    def update_preview(self) -> None:
        import re

        self.changes = {}
        rows = []
        problems = []
        try:
            for run in self._runs():
                names = list(self.inspector.shown_names(run))
                change = replace_names(names, self.find_edit.text(), self.replace_edit.text(), self.regex.isChecked(),
                                       self.case.isChecked())  # fmt: skip
                if change:
                    self.changes[run.label] = change
                    rows += [(run.label, a, b) for a, b in change.items()]
                    same = clashes(names, change)
                    if same:
                        problems.append(f"{run.label}: two signals would be called {same[0]!r}")
                    if any(not b.strip() for b in change.values()):
                        problems.append(f"{run.label}: a name would be empty")
        except re.error as exc:
            problems.append(f"Not a valid regular expression: {exc}")
            self.changes = {}
        self.preview.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                self.preview.setItem(r, c, QTableWidgetItem(text))
        n = len(rows)
        self.note.setText("; ".join(problems) if problems else
                          f"{n} name{'s' if n != 1 else ''} will change." if self.find_edit.text() else
                          "Type the text to find.")  # fmt: skip
        self.apply_button.setEnabled(bool(rows) and not problems)

    def apply(self) -> None:
        if self.changes:
            self.inspector.apply_renames(self.changes)
        self.update_preview()

    def reset(self) -> None:
        for run in self._runs():
            self.inspector.project.reset_names(run.label)
        self.inspector._names_changed()
        self.update_preview()


class PlotSettingsDialog(QDialog):
    """The title, axis labels, y range and reference lines of one plot."""

    def __init__(self, inspector: DataInspector, index: int) -> None:
        super().__init__(inspector)
        self.inspector, self.index = inspector, index
        plot = inspector.project.plots[index]
        self.setWindowTitle(f"Plot {index + 1}")
        self.title = QLineEdit(plot.title)
        self.ylabel = QLineEdit(plot.ylabel)
        self.ylabel.setPlaceholderText("the unit of its signals")
        self.xlabel = QLineEdit(inspector.project.xlabel)
        self.xlabel.setPlaceholderText("time (s); the same for every plot")
        self.auto = QCheckBox("Automatic")
        self.auto.setChecked(plot.ymin is None or plot.ymax is None)
        self.ymin, self.ymax = QDoubleSpinBox(), QDoubleSpinBox()
        (_x, (y0, y1)) = (
            inspector.plot_items[index].vb.viewRange() if index < len(inspector.plot_items) else ((0, 1), (0, 1))
        )
        for box, v in ((self.ymin, plot.ymin if plot.ymin is not None else y0),
                       (self.ymax, plot.ymax if plot.ymax is not None else y1)):  # fmt: skip
            box.setRange(-1e12, 1e12)
            box.setDecimals(3)
            box.setValue(float(v))
        yrange = QHBoxLayout()
        yrange.addWidget(self.auto)
        yrange.addWidget(QLabel("from"))
        yrange.addWidget(self.ymin)
        yrange.addWidget(QLabel("to"))
        yrange.addWidget(self.ymax)
        self.auto.toggled.connect(self._auto_range)
        self._auto_range(self.auto.isChecked())
        self.lines = QTableWidget(0, 3)
        self.lines.setHorizontalHeaderLabels(["Line", "At", "Label"])
        self.lines.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.lines.verticalHeader().setVisible(False)
        for line in plot.lines:
            self._add_row(line)
        add_h, add_v, remove = QPushButton("+ Horizontal"), QPushButton("+ Vertical"), QPushButton("Remove")
        add_h.clicked.connect(lambda: self._add_row(RefLine(False, 0.0)))
        add_v.clicked.connect(lambda: self._add_row(RefLine(True, 0.0)))
        remove.clicked.connect(lambda: self.lines.removeRow(self.lines.currentRow()))
        lrow = QHBoxLayout()
        for b in (add_h, add_v, remove):
            lrow.addWidget(b)
        lrow.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow("Title", self.title)
        form.addRow("Y axis label", self.ylabel)
        form.addRow("Y range", yrange)
        form.addRow("Time axis label", self.xlabel)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("<b>Lines</b> (drag them in the plot to move them)"))
        layout.addWidget(self.lines, 1)
        layout.addLayout(lrow)
        layout.addWidget(buttons)
        self.resize(520, 440)

    def _auto_range(self, on: bool) -> None:
        self.ymin.setEnabled(not on)
        self.ymax.setEnabled(not on)

    def _add_row(self, line: RefLine) -> None:
        r = self.lines.rowCount()
        self.lines.insertRow(r)
        kind = QComboBox()
        kind.addItems(["Horizontal (value)", "Vertical (time)"])
        kind.setCurrentIndex(1 if line.vertical else 0)
        self.lines.setCellWidget(r, 0, kind)
        self.lines.setItem(r, 1, QTableWidgetItem(f"{line.value:g}"))
        self.lines.setItem(r, 2, QTableWidgetItem(line.label))

    def accept(self) -> None:
        plot = self.inspector.project.plots[self.index]
        plot.title, plot.ylabel = self.title.text().strip(), self.ylabel.text().strip()
        self.inspector.project.xlabel = self.xlabel.text().strip()
        if self.auto.isChecked() or self.ymax.value() <= self.ymin.value():
            plot.ymin = plot.ymax = None
        else:
            plot.ymin, plot.ymax = self.ymin.value(), self.ymax.value()
        lines = []
        for r in range(self.lines.rowCount()):
            kind = self.lines.cellWidget(r, 0)
            at, name = self.lines.item(r, 1), self.lines.item(r, 2)
            try:
                value = float((at.text() if at is not None else "0").replace(",", "."))
            except ValueError:
                continue
            label = name.text() if name is not None else ""
            lines.append(RefLine(isinstance(kind, QComboBox) and kind.currentIndex() == 1, value, label))
        plot.lines = lines
        self.inspector.refresh()
        self.inspector.projectChanged.emit()
        super().accept()
