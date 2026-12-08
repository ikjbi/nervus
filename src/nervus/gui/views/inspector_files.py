"""The Data Inspector: loading and saving files, and projects."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMessageBox,
)

from nervus.gui.models.simulation_model import Run
from nervus.gui.views.inspector_widgets import (
    BIG_FILE,
    LOAD_FILTER,
    LOG_FILTER,
    PROJECT_FILTER,
    InspectorPart,
    _same_file,
)
from nervus.inspector_project import (
    SUFFIX,
    InspectorProject,
    Source,
)
from nervus.sim import SimResult


class _FilesMixin(InspectorPart):
    """Loading and saving files, and projects."""

    # ------------------------------------------------------------------ files

    def _selected_run(self) -> Run | None:
        runs = self.checked_runs()
        return runs[-1] if runs else None

    def _load(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Load results or logs", "", LOAD_FILTER)
        self.load_files(paths)

    def open_log(self) -> None:
        """Ask for vehicle logs (a scanner app's CSV or a CAN log; several can be chosen) and add them."""
        paths, _ = QFileDialog.getOpenFileNames(self, "Open vehicle logs", "", LOG_FILTER)
        self.load_files(paths)

    def load_files(self, paths: list[str]) -> int:
        """Add several files (see :meth:`load_file`) and return how many could be read. Each becomes a run; if no
        run was ticked, only the first is, so tick the ones to look at in *Runs*. CAN logs ask for their DBC file
        once, for all of them. The Runs list keeps :data:`MAX_RUNS`: more files than that are not opened (a message
        says so)."""
        from nervus import logs
        from nervus.gui.models.simulation_model import MAX_RUNS

        if len(paths) > MAX_RUNS:
            QMessageBox.information(
                self,
                "Load",
                f"The Runs list holds {MAX_RUNS} runs: the first {MAX_RUNS} of the {len(paths)} files "
                "are opened. Open the others when you are done with some of these (right-click a run ▸ Remove from the "
                "list, or Clear).",
            )
            paths = paths[:MAX_RUNS]
        can_dbc: str | None = None  # the answer for the first CAN log ("" for none), used for the others
        loaded = 0
        progress = None
        if len(paths) > 1:
            from PySide6.QtWidgets import QProgressDialog

            progress = QProgressDialog("", "Stop", 0, len(paths), self)
            progress.setWindowTitle("Data Inspector")
            progress.setMinimumDuration(500)
        for k, path in enumerate(paths):
            if progress is not None:
                progress.setValue(k)
                progress.setLabelText(f"Opening {Path(path).name} ({k + 1} of {len(paths)})…")
                QApplication.processEvents()
                if progress.wasCanceled():
                    break
            is_can = logs.is_can_log(path)
            if self.load_file(path, dbc=can_dbc if is_can else None):
                loaded += 1
                if is_can and can_dbc is None:
                    can_dbc = self.sim.runs[-1].dbc or ""
        if progress is not None:
            progress.close()
        return loaded

    def load_file(self, path: str, dbc: str | None = None, label: str | None = None) -> bool:
        """Add a saved result (.nervres), a measurement file (MDF4, e.g. from INCA, CANape or a logger) or a
        vehicle log (CSV from an OBD-II scanner app, or a CAN log: for a CAN log Nervus asks for a DBC file, and
        without one decodes its OBD-II answers). Two files of the same name get labels ``drive.csv`` and
        ``drive.csv (2)``."""
        from nervus import logs

        busy = None
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        if size >= BIG_FILE:  # a busy bar while a large file is opened
            from PySide6.QtWidgets import QProgressDialog

            busy = QProgressDialog(f"Opening {Path(path).name} ({size / 1e6:.0f} MB)…", "", 0, 0, self)
            busy.setCancelButton(None)
            busy.setWindowTitle("Data Inspector")
            busy.setMinimumDuration(0)
            busy.show()
            QApplication.processEvents()
        try:
            lower = path.lower()
            if lower.endswith((".mf4", ".mdf", ".dat")):
                from nervus.mdf import read_mdf

                result = read_mdf(path)
            elif lower.endswith(".nervres"):
                result = SimResult.load(path)
            else:
                if dbc is None and logs.is_can_log(path):
                    dbc, _ = QFileDialog.getOpenFileName(
                        self, "DBC file to decode the CAN log (Cancel: OBD-II answers only)", "", "DBC (*.dbc)"
                    )
                elif dbc is None and lower.endswith(".csv"):
                    from nervus.lin import is_frame_log

                    if is_frame_log(path):  # a log of bus frames (time, id, data): LIN, with its LDF file
                        dbc, _ = QFileDialog.getOpenFileName(self, "LDF file to decode the LIN log", "", "LDF (*.ldf)")
                        if not dbc:
                            if busy is not None:
                                busy.close()
                            return False
                result = logs.read_log(path, dbc=dbc or None, gaps=True)  # not logged: not drawn
        except Exception as exc:  # unreadable or foreign files: show why
            if busy is not None:
                busy.close()
            QMessageBox.warning(self, "Load result", f"Could not read {path}:\n{exc}")
            return False
        if busy is not None:
            busy.close()
        run = self.sim.add_run(result, self._unique_label(label or Path(path).name))
        run.path, run.dbc = str(Path(path).resolve()), dbc or None
        from nervus.gui.views.inspector_runs import FACTS_ROLE, run_facts

        for k in range(self.runs.count()):  # the list was built before the run had its path: its date and size
            if self.runs.item(k).text() == run.label:
                self.runs.item(k).setData(FACTS_ROLE, run_facts(run.path, result.t, result.start_of_day))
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

    def export_view(self, path: str, selection: bool = False) -> str:
        """The plotted signals in the visible time range (or the selection) as CSV (every run on the time base of
        the first)."""
        import csv

        runs = self.checked_runs()
        plotted = list(dict.fromkeys(self.project.shown_signals()))
        if not runs:
            raise ValueError("no run is ticked")
        base = self.run_t(runs[0])
        plots = self._time_plots()
        lo, hi = plots[0].vb.viewRange()[0] if plots else (-np.inf, np.inf)
        if selection:
            if self.selection is None:
                raise ValueError("nothing is selected: drag across a plot with Select on")
            lo, hi = self.selection
        m = (base >= lo) & (base <= hi)
        columns: list[tuple[str, np.ndarray]] = [("time [s]", base[m])]
        for run in runs:
            for shown in plotted:
                y = self.values(run, shown)
                if y is None:
                    continue
                unit = self.unit(run, shown)
                name = self._series_name(run, shown) + (f" [{unit}]" if unit else "")
                columns.append((name, np.interp(base[m], self.run_t(run), y)))
        if not path.lower().endswith(".csv"):
            path += ".csv"
        from nervus.gui.views.preferences import csv_format

        sep, mark = csv_format(self.qsettings)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, delimiter=sep)
            w.writerow([c[0] for c in columns])
            for k in range(int(m.sum())):
                w.writerow([f"{c[1][k]:.6g}".replace(".", mark) for c in columns])
        return path

    def _export_view(self, selection: bool = False) -> None:
        title = "Export the selected data" if selection else "Export the visible data"
        path, _ = QFileDialog.getSaveFileName(self, title, "selection.csv" if selection else "view.csv", "CSV (*.csv)")
        if path:
            try:
                self.export_view(path, selection)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Export view", str(exc))

    def save_image(self, path: str, plot: int | None = None) -> str:
        """The plots (or only plot *plot*) as a picture: PNG, SVG or PDF (for documents: they stay sharp)."""
        from PySide6.QtGui import QPainter

        if plot is not None and 0 <= plot < len(self.plot_items):
            box = self.area.mapFromScene(self.plot_items[plot].sceneBoundingRect()).boundingRect()
            source = box.intersected(self.area.viewport().rect())
        else:
            source = self.area.viewport().rect()
        size = source.size()
        lower = path.lower()
        if lower.endswith(".svg"):
            from PySide6.QtSvg import QSvgGenerator

            svg = QSvgGenerator()
            svg.setFileName(path)
            svg.setSize(size)
            svg.setViewBox(QRect(0, 0, size.width(), size.height()))
            svg.setTitle("Nervus Data Inspector")
            painter = QPainter(svg)
            self.area.render(painter, QRectF(0, 0, size.width(), size.height()), source)
            painter.end()
        elif lower.endswith(".pdf"):
            from PySide6.QtCore import QMarginsF, QSizeF
            from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter

            pdf = QPdfWriter(path)
            pdf.setResolution(96)
            pdf.setPageSize(QPageSize(QSizeF(size.width(), size.height()), QPageSize.Unit.Point))
            pdf.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
            painter = QPainter(pdf)
            target = QRectF(0, 0, pdf.width(), pdf.height())
            self.area.render(painter, target, source)
            painter.end()
        else:
            if not lower.endswith((".png", ".jpg", ".jpeg")):
                path += ".png"
            self.area.viewport().grab(source).save(path)
        return path

    def _save_image(self, plot: int | None = None) -> None:
        name = "plot.png" if plot is not None else "plots.png"
        path, _ = QFileDialog.getSaveFileName(self, "Save as a picture", name, "PNG (*.png);;SVG (*.svg);;PDF (*.pdf)")
        if path:
            self.save_image(path, plot)

    def save_report(self, path: str, title: str = "Drive report") -> str:
        """A PDF report of the plots and statistics, with the trip and its map when the Map window shows one."""
        from nervus.gui.views.inspector_report import write_report

        m = getattr(self, "_map", None)
        return write_report(self, path, title, m if m is not None and self.side_open("map") else None)

    def _save_report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save a report", "report.pdf", "PDF (*.pdf)")
        if path:
            self.summary.setText(f"Saved {self.save_report(path)}" + (
                "" if self.side_open("map")
                else " (open the Map first to have the trip and the map in it)"))  # fmt: skip

    # ------------------------------------------------------------------ projects

    def save_project(self, path: str) -> Path:
        """Save the logs (by their paths), names, plots, lines, zones and labels. Runs that are not files
        (simulations) are saved as .nervres files in a folder next to the project."""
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
        """Load a project's files and show them as it says. Returns the files that could not be read. A run that
        is already open is used if it was loaded from the same file; a different run with the project's label is
        renamed out of the way."""
        project = InspectorProject.load(path)
        missing = []
        for s in project.sources:
            same = next((r for r in self.sim.runs if r.path and s.path and _same_file(r.path, s.path)), None)
            if same is not None:
                same.label = s.label if self._run(s.label) in (None, same) else same.label
                if same.label == s.label:
                    continue
            other = self._run(s.label)
            if other is not None:
                other.label = self._unique_label(s.label)
            if not Path(s.path).exists() or not self.load_file(s.path, s.dbc, s.label):
                missing.append(s.path)
        self.project = project
        self.invalidate()
        self.active = 0
        self.project_path = str(path)
        self.setWindowTitle(f"Data Inspector — {Path(path).name}")
        self.rebuild_runs()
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
        if not path:
            return
        try:
            missing = self.open_project(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return
        if missing:
            QMessageBox.warning(self, "Open project", "These files could not be read:\n" + "\n".join(missing))
