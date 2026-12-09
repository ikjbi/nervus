"""Dialogs of the Data Inspector: lines, zones, signal styles, computed signals, plot settings and renaming."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nervus.inspector_project import (
    FUNCTIONS,
    LINE_STYLES,
    MAX_SIZE,
    MIN_SIZE,
    Derived,
    Note,
    Plot,
    RefLine,
    Style,
    Zone,
    clashes,
    expression_names,
    replace_names,
)

if TYPE_CHECKING:
    from nervus.gui.models.simulation_model import Run
    from nervus.gui.views.data_inspector import DataInspector

STYLE_NAMES = {"solid": "Solid", "dash": "Dashed", "dot": "Dotted", "dashdot": "Dash-dot", "none": "None (markers)"}
COLORS = (
    ("", "Automatic"), ("#d62728", "Red"), ("#ff7f0e", "Orange"), ("#e6b800", "Yellow"), ("#2ca02c", "Green"),
    ("#17becf", "Teal"), ("#1f77b4", "Blue"), ("#9467bd", "Purple"), ("#e377c2", "Pink"), ("#7f7f7f", "Grey"),
    ("#000000", "Black"),
)  # fmt: skip


def _number(box_range: float = 1e12, decimals: int = 4, value: float = 0.0) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(-box_range, box_range)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setMinimumWidth(110)
    return box


class ColorBox(QComboBox):
    """A colour: automatic (the theme's), one of a few named ones, or any (Custom…)."""

    def __init__(self, color: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        for hexa, name in COLORS:
            self.addItem(name, hexa)
            if hexa:
                self.setItemData(self.count() - 1, QColor(hexa), Qt.ItemDataRole.DecorationRole)
        self.addItem("Custom…", "custom")
        self.set_color(color)
        self.activated.connect(self._chosen)

    @property
    def color(self) -> str:
        data = self.currentData()
        return "" if data in (None, "custom") else str(data)

    def set_color(self, color: str) -> None:
        k = self.findData(color)
        if k < 0:
            self.insertItem(self.count() - 1, color, color)
            self.setItemData(self.count() - 2, QColor(color), Qt.ItemDataRole.DecorationRole)
            k = self.count() - 2
        self.setCurrentIndex(k)

    def _chosen(self, k: int) -> None:
        if self.itemData(k) != "custom":
            return
        c = QColorDialog.getColor(QColor(self.color or "#1f77b4"), self, "Colour")
        self.set_color(c.name() if c.isValid() else "")


def _style_box(style: str, with_none: bool = False) -> QComboBox:
    box = QComboBox()
    for key in (*LINE_STYLES, *(("none",) if with_none else ())):
        box.addItem(STYLE_NAMES[key], key)
    box.setCurrentIndex(max(0, box.findData(style)))
    return box


def _scope_box(plot: int, every: bool) -> QComboBox:
    box = QComboBox()
    box.addItem(f"Plot {plot + 1} only", plot)
    box.addItem("Every plot", None)
    box.setCurrentIndex(1 if every else 0)
    return box


# --------------------------------------------------------------------------------------------- lines


class LineDialog(QDialog):
    """A reference line: horizontal (a value) or vertical (a time), its label, look, and which plots show it."""

    def __init__(self, inspector: DataInspector, line: RefLine, plot: int, every: bool, new: bool = True) -> None:
        super().__init__(inspector)
        self.inspector, self.line, self.plot, self.new = inspector, line, plot, new
        self.setWindowTitle("New line" if new else "Line")
        self.kind = QComboBox()
        self.kind.addItems(["Horizontal: a value", "Vertical: a time"])
        self.kind.setCurrentIndex(1 if line.vertical else 0)
        self.value = _number(value=line.value)
        self.label = QLineEdit(line.label)
        self.label.setPlaceholderText("e.g. limit, shift to 3rd (shown next to the line)")
        self.style_box = _style_box(line.style)
        self.color = ColorBox(line.color)
        self.width_box = _number(20, 1, line.width)
        self.width_box.setMinimum(0.5)
        self.scope = _scope_box(plot, every)
        form = QFormLayout(self)
        form.addRow("Line", self.kind)
        form.addRow("At", self.value)
        form.addRow("Text", self.label)
        form.addRow("Style", self.style_box)
        form.addRow("Colour", self.color)
        form.addRow("Width", self.width_box)
        form.addRow("Show in", self.scope)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self) -> None:
        ln = self.line
        ln.vertical = self.kind.currentIndex() == 1
        ln.value, ln.label = self.value.value(), self.label.text().strip()
        ln.style, ln.color, ln.width = str(self.style_box.currentData()), self.color.color, self.width_box.value()
        project = self.inspector.project
        if not self.new:
            project.remove_item(ln)
        project.add_line(ln, self.scope.currentData())
        self.inspector.changed()
        super().accept()


class ZoneDialog(QDialog):
    """A highlighted zone: a stretch of time or a band of values, in one plot or every plot."""

    def __init__(self, inspector: DataInspector, zone: Zone, plot: int, every: bool, new: bool = True) -> None:
        super().__init__(inspector)
        self.inspector, self.zone, self.plot, self.new = inspector, zone, plot, new
        self.setWindowTitle("New zone" if new else "Zone")
        self.kind = QComboBox()
        self.kind.addItems(["Time: from one time to another", "Values: a band from one value to another"])
        self.kind.setCurrentIndex(0 if zone.vertical else 1)
        self.start = _number(value=zone.start)
        self.end = _number(value=zone.end)
        span = QHBoxLayout()
        span.addWidget(self.start)
        span.addWidget(QLabel("to"))
        span.addWidget(self.end)
        self.label = QLineEdit(zone.label)
        self.label.setPlaceholderText("e.g. 3rd gear, normal range, warm-up")
        self.color = ColorBox(zone.color)
        self.opacity = _number(1, 2, zone.opacity)
        self.opacity.setRange(0.02, 1.0)
        self.opacity.setSingleStep(0.05)
        self.scope = _scope_box(plot, every)
        form = QFormLayout(self)
        form.addRow("Zone", self.kind)
        form.addRow("From", span)
        form.addRow("Text", self.label)
        form.addRow("Colour", self.color)
        form.addRow("Opacity", self.opacity)
        form.addRow("Show in", self.scope)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self) -> None:
        z = self.zone
        z.vertical = self.kind.currentIndex() == 0
        z.start, z.end = sorted((self.start.value(), self.end.value()))
        z.label, z.color, z.opacity = self.label.text().strip(), self.color.color, self.opacity.value()
        project = self.inspector.project
        if not self.new:
            project.remove_item(z)
        project.add_zone(z, self.scope.currentData())
        self.inspector.changed()
        super().accept()


# --------------------------------------------------------------------------------------------- signals


class StyleDialog(QDialog):
    """How a signal is drawn: colour, width, line style, markers at the samples."""

    def __init__(self, inspector: DataInspector, signal: str) -> None:
        super().__init__(inspector)
        self.inspector, self.signal = inspector, signal
        self.setWindowTitle(f"Style of {signal}")
        style = inspector.project.styles.get(signal, Style())
        self.color = ColorBox(style.color)
        self.width_box = _number(20, 1, style.width)
        self.width_box.setMinimum(0.5)
        self.line = _style_box(style.line, with_none=True)
        self.markers = QCheckBox("A dot at every sample (shows how often the value was logged)")
        self.markers.setChecked(style.markers)
        form = QFormLayout(self)
        form.addRow("Colour", self.color)
        form.addRow("Width", self.width_box)
        form.addRow("Line", self.line)
        form.addRow("", self.markers)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.RestoreDefaults)  # fmt: skip
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(self.restore)
        form.addRow(buttons)

    def restore(self) -> None:
        self.inspector.project.styles.pop(self.signal, None)
        self.inspector.changed()
        super().accept()

    def accept(self) -> None:
        style = Style(self.color.color, self.width_box.value(), str(self.line.currentData()), self.markers.isChecked())
        if style == Style():
            self.inspector.project.styles.pop(self.signal, None)
        else:
            self.inspector.project.styles[self.signal] = style
        self.inspector.changed()
        super().accept()


MEASURE_GEARS = "<measure the gear ratios>"
"""The formula that opens :class:`~nervus.gui.views.inspector_gears.GearRatiosDialog` instead."""


class DerivedDialog(QDialog):
    """A computed signal: a name, an expression of other signals and a unit, with a check as you type."""

    def __init__(self, inspector: DataInspector, derived: Derived | None = None) -> None:
        super().__init__(inspector)
        self.inspector, self.derived = inspector, derived
        self.setWindowTitle("Computed signal")
        self.resize(620, 360)
        self.name = QLineEdit(derived.name if derived else "")
        self.name.setPlaceholderText("e.g. Gear ratio")
        self.expression = QLineEdit(derived.expression if derived else "")
        self.expression.setPlaceholderText("e.g. {Engine RPM} / {Vehicle speed}")
        self.unit = QLineEdit(derived.unit if derived else "")
        self.unit.setPlaceholderText("e.g. rpm/(km/h)")
        self.note = QLabel(" ")
        self.note.setWordWrap(True)
        help_text = QLabel(
            "Write signal names in braces, <code>{Engine RPM}</code> (or plainly, if a name has no spaces or "
            "signs). <code>+ - * / **</code>, comparisons (1 or 0), <code>t</code> (the time) and "
            + ", ".join(f"<code>{f}</code>" for f in FUNCTIONS)
            + ". Along the time: <code>smooth(x, 2)</code> "
            "(a 2 s moving average), <code>lowpass(x, 1)</code>, <code>ddt(x)</code> (per second), "
            "<code>integral(x)</code>; the gear: <code>gear({Engine RPM}, {Speed}, 6)</code> (6: the car's gears; or pick it "
            "under <i>Insert a formula…</i>). Examples: acceleration <code>ddt({Speed}) / 3.6</code> (m/s²), distance "
            "<code>integral({Speed}) / 3600</code> (km), <code>where({Speed} > 0, {Fuel rate} / {Speed} * 100, 0)"
            "</code> (L/100 km)."
        )
        help_text.setWordWrap(True)
        help_text.setObjectName("muted")
        self.names = QComboBox()  # type to search: every signal whose name contains the words
        self.names.setEditable(True)
        self.names.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.names.addItems(inspector.all_signal_names())
        self.names.setCurrentIndex(-1)
        search = self.names.lineEdit()
        completer = self.names.completer()
        assert search is not None and completer is not None  # an editable box has both
        search.setPlaceholderText("Insert a signal (type to search)…")
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.activated.connect(self._insert)
        self.names.activated.connect(lambda k: self._insert(self.names.itemText(k)))
        self.formulas = QComboBox()
        self.formulas.addItem("Insert a formula…")
        self._formulas = self.formula_list()
        self.formulas.addItems([label for label, *_rest in self._formulas])
        self.formulas.setToolTip("Ready-made signals from the ones in your log (its engine speed and vehicle speed)")
        self.formulas.activated.connect(self._use_formula)
        form = QFormLayout()
        form.addRow("Name", self.name)
        row = QHBoxLayout()
        row.addWidget(self.expression, 1)
        row.addWidget(self.names)
        form.addRow("Expression", row)
        form.addRow("", self.formulas)
        form.addRow("Unit", self.unit)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.note)
        layout.addWidget(help_text)
        layout.addStretch(1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.name.textChanged.connect(self.check)
        self.expression.textChanged.connect(self.check)
        self.check()

    def _insert(self, name: str) -> None:
        """Put a signal's name in the expression at the cursor (in braces when it has spaces or signs)."""
        if name in self.inspector.all_signal_names():
            self.expression.insert(name if name.isidentifier() else "{" + name + "}")
            self.expression.setFocus()
        self.names.setCurrentIndex(-1)
        self.names.clearEditText()

    def formula_list(self) -> list[tuple[str, str, str, str]]:
        """(label, name, expression, unit) of the ready-made formulas, with the log's own engine and vehicle
        speed (``{Engine RPM}`` and ``{Vehicle speed}`` where it has none)."""
        from nervus.inspector_project import drive_signals

        insp = self.inspector
        runs = insp.checked_runs()
        names = {n: r for r in runs for n in insp.shown_names(r)}
        rpm, speed = drive_signals(names, lambda n: insp.unit(names[n], n, raw=True))
        r = "{" + (rpm or "Engine RPM") + "}"
        v = "{" + (speed or "Vehicle speed") + "}"
        return [
            ("Gear, from the car's gear ratios (measured from all the runs)…", "Gear", MEASURE_GEARS, ""),
            ("Gear (a car with 6 gears; change the 6 for yours)", "Gear", f"gear({r}, {v}, 6)", ""),
            ("Gear ratio (engine speed per km/h)", "Gear ratio", f"{r} / {v}", ""),
            ("Distance driven (km)", "Distance", f"integral({v}) / 3600", "km"),
            ("Acceleration (m/s²)", "Acceleration", f"ddt({v}) / 3.6", "m/s²"),
            ("Hard braking (1 where faster than 8 km/h a second)", "Hard braking", f"ddt({v}) < -8", ""),
            ("Time standing still with the engine on (s)", "Idling", f"seconds({v} < 1 and {r} > 400)", "s"),
            ("Engine speed, smoothed over 2 s", "Engine speed (smoothed)", f"smooth({r}, 2)", ""),
        ]

    def _use_formula(self, k: int) -> None:
        if k > 0:
            _label, name, expression, unit = self._formulas[k - 1]
            if expression == MEASURE_GEARS:
                expression = self._measure_gears()
                if not expression:
                    self.formulas.setCurrentIndex(0)
                    return
            if not self.name.text().strip() or self.name.text().strip() in {f[1] for f in self._formulas}:
                self.name.setText(name)
            self.expression.setText(expression)
            self.unit.setText(unit)
            self.formulas.setCurrentIndex(0)
            self.expression.setFocus()

    def _measure_gears(self) -> str:
        """``gear()`` with the car's ratios measured in the Gear ratios dialog ("" if cancelled)."""
        from nervus.gui.views.inspector_gears import GearRatiosDialog, ratios_text

        dialog = GearRatiosDialog(self.inspector)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return ""
        gear = self._formulas[1][2]  # gear({rpm}, {speed}, 6)
        return gear[: gear.rindex(",")] + f", {ratios_text(dialog.ratios())})"

    def check(self) -> bool:
        """Whether the signal can be added; the note says why not, or in which runs it can be computed."""
        name, expr = self.name.text().strip(), self.expression.text().strip()
        problem = ""
        if not name:
            problem = "Give the signal a name."
        elif not expr:
            problem = "Write an expression."
        elif self.inspector.project.derived_named(name) not in (None, self.derived) or (
            name in self.inspector.file_signal_names()
        ):
            problem = f"There is already a signal named {name!r}."
        else:
            runs, errors = self.inspector.derived_runs(expr)
            if runs:
                self.note.setText(f"Computed for {', '.join(runs)}.")
            else:
                problem = (
                    errors[0]
                    if errors
                    else "No ticked run has the signals it uses: " + ", ".join(expression_names(expr))
                )
        if problem:
            self.note.setText(problem)
        elif expr:
            unit, warnings = self.worked_out_unit()
            self.unit.setPlaceholderText(
                f"{unit} (worked out; type another to change it)" if unit else "e.g. rpm/(km/h)"
            )
            if warnings:
                self.note.setText(self.note.text() + " Note: it " + "; it ".join(warnings) + ".")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not problem)
        return not problem

    def worked_out_unit(self) -> tuple[str, list[str]]:
        """The unit of the expression from the units of its signals, and warnings (see expression_unit)."""
        from nervus.inspector_project import expression_unit

        insp = self.inspector

        def unit_of(name: str) -> str:
            for run in insp.checked_runs() or list(insp.sim.runs):
                if name in insp.shown_names(run):
                    return str(insp.unit(run, name))
            return ""

        return expression_unit(self.expression.text().strip(), unit_of)

    def accept(self) -> None:
        if not self.check():
            return
        project = self.inspector.project
        name = self.name.text().strip()
        d = Derived(name, self.expression.text().strip(), self.unit.text().strip() or self.worked_out_unit()[0])
        if self.derived is not None:
            old = self.derived.name
            project.derived[project.derived.index(self.derived)] = d
            if old != name:
                project._follow(old, name)
        else:
            project.derived.append(d)
            if project.plot_of(name) is None:
                project.add_signal(name, min(self.inspector.active, len(project.plots) - 1))
        self.inspector.invalidate()
        self.inspector.names_changed()
        super().accept()


# --------------------------------------------------------------------------------------------- renaming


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
        standard = QPushButton("Standard names")
        standard.setToolTip("Fordonshastighet, Speed (OBD), Geschwindigkeit … → Vehicle speed; Motor RPM → Engine "
                            "speed: the same names for logs from any app or language")  # fmt: skip
        standard.setAutoDefault(False)
        standard.clicked.connect(self._standard)
        buttons.addButton(standard, QDialogButtonBox.ButtonRole.ActionRole)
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

    def _standard(self) -> None:
        self.inspector.standard_names()
        self.update_preview()

    def update_preview(self) -> None:
        self.changes = {}
        rows = []
        problems = []
        try:
            for run in self._runs():
                names = list(self.inspector.file_names(run))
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
        self.inspector.names_changed()
        self.update_preview()


# --------------------------------------------------------------------------------------------- plot settings


class PlotSettingsDialog(QDialog):
    """One plot: title, axis labels, y range, normalised, logarithmic, x-y, legend; and its lines, zones and notes
    (with the lines and zones of every plot)."""

    def __init__(self, inspector: DataInspector, index: int) -> None:
        super().__init__(inspector)
        self.inspector, self.index = inspector, index
        self.plot: Plot = inspector.project.plots[index]
        plot = self.plot
        self.setWindowTitle(f"Plot {index + 1}")
        self.title = QLineEdit(plot.title)
        self.ylabel = QLineEdit(plot.ylabel)
        self.ylabel.setPlaceholderText("the unit of its signals")
        self.xlabel = QLineEdit(inspector.project.xlabel)
        self.xlabel.setPlaceholderText("time (s); the same for every plot")
        self.auto = QCheckBox("Automatic")
        self.auto.setChecked(plot.ymin is None or plot.ymax is None)
        (_x, (y0, y1)) = (
            inspector.plot_items[index].vb.viewRange() if index < len(inspector.plot_items) else ((0, 1), (0, 1))
        )
        self.ymin = _number(value=plot.ymin if plot.ymin is not None else y0)
        self.ymax = _number(value=plot.ymax if plot.ymax is not None else y1)
        yrange = QHBoxLayout()
        yrange.addWidget(self.auto)
        yrange.addWidget(QLabel("from"))
        yrange.addWidget(self.ymin)
        yrange.addWidget(QLabel("to"))
        yrange.addWidget(self.ymax)
        self.auto.toggled.connect(self._auto_range)
        self._auto_range(self.auto.isChecked())
        self.normalized = QCheckBox("Normalised: every signal from 0 (its minimum) to 1 (its maximum)")
        self.normalized.setChecked(plot.normalized)
        self.log_y = QCheckBox("Logarithmic y axis")
        self.log_y.setChecked(plot.log_y)
        self.axes = QComboBox()
        for key, text in (("shared", "One shared (and the right axis)"), ("unit", "One per unit, side by side"),
                          ("signal", "One per signal, side by side, in its colour")):  # fmt: skip
            self.axes.addItem(text, key)
        self.axes.setCurrentIndex(max(0, self.axes.findData(plot.axes)))
        self.axes.setToolTip("As in INCA's MDA: each signal (or unit) its own y axis on the left, each with its "
                             "own range; drag an axis to move it, ⌘/Ctrl + wheel over it to stretch it")  # fmt: skip
        self.plot_size = QDoubleSpinBox()
        self.plot_size.setRange(MIN_SIZE, MAX_SIZE)
        self.plot_size.setSingleStep(0.25)
        self.plot_size.setDecimals(2)
        self.plot_size.setValue(plot.size)
        self.plot_size.setSuffix(" × the others")
        self.plot_size.setToolTip("The plot's height compared to the other plots (right-click a plot ▸ Taller, Lower)")
        self.histogram = QCheckBox("Histogram: how long each signal was at each value, in")
        self.histogram.setChecked(bool(plot.histogram))
        self.bins = QSpinBox()
        self.bins.setRange(2, 500)
        self.bins.setValue(plot.histogram or 30)
        self.bins.setSuffix(" bins")
        self.x_signal = QComboBox()
        self.x_signal.addItem("Time", "")
        for n in inspector.all_signal_names():
            self.x_signal.addItem(n, n)
        self.x_signal.setCurrentIndex(max(0, self.x_signal.findData(plot.x_signal)))
        self.x_signal.setToolTip("Draw the signals against another signal instead of time: engine speed against "
                                 "vehicle speed shows the gears, longitude against latitude the route")  # fmt: skip

        # lines and zones of this plot and of every plot, notes of this plot
        project = inspector.project
        self._lines = [(x, False) for x in plot.lines] + [(x, True) for x in project.lines]
        self._zones = [(x, False) for x in plot.zones] + [(x, True) for x in project.zones]
        self.lines = QTableWidget(0, 7)
        self.lines.setHorizontalHeaderLabels(["Line", "At", "Text", "Style", "Colour", "Width", "In"])
        self.zones = QTableWidget(0, 7)
        self.zones.setHorizontalHeaderLabels(["Zone", "From", "To", "Text", "Colour", "Opacity", "In"])
        self.notes = QTableWidget(0, 3)
        self.notes.setHorizontalHeaderLabels(["Time", "Value", "Text"])
        for table, stretch in ((self.lines, 2), (self.zones, 3), (self.notes, 2)):
            table.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
            table.verticalHeader().setVisible(False)
        for line, every in self._lines:
            self._add_line_row(line, every)
        for zone, every in self._zones:
            self._add_zone_row(zone, every)
        for note in plot.notes:
            self._add_note_row(note)
        tabs = QTabWidget()
        for table, name, add in (
            (self.lines, "Lines", lambda: self._add_line_row(RefLine(False, 0.0), False)),
            (self.zones, "Zones", lambda: self._add_zone_row(Zone(True, 0.0, 1.0), False)),
            (self.notes, "Notes", lambda: self._add_note_row(Note(0.0, 0.0, "note"))),
        ):
            page = QWidget()
            pv = QVBoxLayout(page)
            pv.addWidget(table, 1)
            row = QHBoxLayout()
            plus, minus = QPushButton("Add"), QPushButton("Remove")
            plus.clicked.connect(add)
            minus.clicked.connect(lambda _c=False, t=table: t.removeRow(t.currentRow()))
            row.addWidget(plus)
            row.addWidget(minus)
            row.addStretch(1)
            pv.addLayout(row)
            tabs.addTab(page, name)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow("Title", self.title)
        form.addRow("Y axis label", self.ylabel)
        form.addRow("Y range", yrange)
        form.addRow("", self.normalized)
        form.addRow("", self.log_y)
        form.addRow("Y axes", self.axes)
        form.addRow("Height", self.plot_size)
        hist = QHBoxLayout()
        hist.addWidget(self.histogram)
        hist.addWidget(self.bins)
        hist.addStretch(1)
        form.addRow("", hist)
        form.addRow("X axis", self.x_signal)
        form.addRow("Time axis label", self.xlabel)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("<b>Lines, zones and notes</b> (drag lines and zones in the plot to move them)"))
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)
        self.resize(760, 560)

    def _auto_range(self, on: bool) -> None:
        self.ymin.setEnabled(not on)
        self.ymax.setEnabled(not on)

    def _scope(self, table: QTableWidget, r: int, c: int, every: bool) -> None:
        box = QComboBox()
        box.addItems(["This plot", "Every plot"])
        box.setCurrentIndex(1 if every else 0)
        table.setCellWidget(r, c, box)

    def _add_line_row(self, line: RefLine, every: bool) -> None:
        t = self.lines
        r = t.rowCount()
        t.insertRow(r)
        kind = QComboBox()
        kind.addItems(["Horizontal (value)", "Vertical (time)"])
        kind.setCurrentIndex(1 if line.vertical else 0)
        t.setCellWidget(r, 0, kind)
        t.setItem(r, 1, QTableWidgetItem(f"{line.value:g}"))
        t.setItem(r, 2, QTableWidgetItem(line.label))
        t.setCellWidget(r, 3, _style_box(line.style))
        t.setCellWidget(r, 4, ColorBox(line.color))
        t.setItem(r, 5, QTableWidgetItem(f"{line.width:g}"))
        self._scope(t, r, 6, every)

    def _add_zone_row(self, zone: Zone, every: bool) -> None:
        t = self.zones
        r = t.rowCount()
        t.insertRow(r)
        kind = QComboBox()
        kind.addItems(["Time", "Values"])
        kind.setCurrentIndex(0 if zone.vertical else 1)
        t.setCellWidget(r, 0, kind)
        t.setItem(r, 1, QTableWidgetItem(f"{zone.start:g}"))
        t.setItem(r, 2, QTableWidgetItem(f"{zone.end:g}"))
        t.setItem(r, 3, QTableWidgetItem(zone.label))
        t.setCellWidget(r, 4, ColorBox(zone.color))
        t.setItem(r, 5, QTableWidgetItem(f"{zone.opacity:g}"))
        self._scope(t, r, 6, every)

    def _add_note_row(self, note: Note) -> None:
        t = self.notes
        r = t.rowCount()
        t.insertRow(r)
        for c, text in enumerate((f"{note.x:g}", f"{note.y:g}", note.text)):
            t.setItem(r, c, QTableWidgetItem(text))

    @staticmethod
    def _float(table: QTableWidget, r: int, c: int, default: float) -> float:
        item = table.item(r, c)
        try:
            return float((item.text() if item is not None else "").replace(",", "."))
        except ValueError:
            return default

    @staticmethod
    def _text(table: QTableWidget, r: int, c: int) -> str:
        item = table.item(r, c)
        return item.text().strip() if item is not None else ""

    @staticmethod
    def _index(table: QTableWidget, r: int, c: int) -> int:
        w = table.cellWidget(r, c)
        return w.currentIndex() if isinstance(w, QComboBox) else 0

    def accept(self) -> None:
        project = self.inspector.project
        plot = self.plot
        if plot not in project.plots:  # the plots were rearranged meanwhile: nothing to change
            super().accept()
            return
        plot.title, plot.ylabel = self.title.text().strip(), self.ylabel.text().strip()
        project.xlabel = self.xlabel.text().strip()
        if self.auto.isChecked() or self.ymax.value() <= self.ymin.value():
            plot.ymin = plot.ymax = None
        else:
            plot.ymin, plot.ymax = self.ymin.value(), self.ymax.value()
        plot.normalized, plot.log_y = self.normalized.isChecked(), self.log_y.isChecked()
        plot.axes, plot.size = str(self.axes.currentData() or "shared"), self.plot_size.value()
        plot.histogram = self.bins.value() if self.histogram.isChecked() else 0
        plot.x_signal = str(self.x_signal.currentData() or "")
        own: list[RefLine] = []
        shared: list[RefLine] = []
        t = self.lines
        for r in range(t.rowCount()):
            style, color = t.cellWidget(r, 3), t.cellWidget(r, 4)
            line = RefLine(self._index(t, r, 0) == 1, self._float(t, r, 1, 0.0), self._text(t, r, 2),
                           str(style.currentData()) if isinstance(style, QComboBox) else "dash",
                           color.color if isinstance(color, ColorBox) else "",
                           max(0.5, self._float(t, r, 5, 1.5)))  # fmt: skip
            (shared if self._index(t, r, 6) == 1 else own).append(line)
        zones_own: list[Zone] = []
        zones_shared: list[Zone] = []
        t = self.zones
        for r in range(t.rowCount()):
            color = t.cellWidget(r, 4)
            a, b = sorted((self._float(t, r, 1, 0.0), self._float(t, r, 2, 1.0)))
            zone = Zone(self._index(t, r, 0) == 0, a, b, self._text(t, r, 3),
                        color.color if isinstance(color, ColorBox) else "",
                        min(1.0, max(0.02, self._float(t, r, 5, 0.15))))  # fmt: skip
            (zones_shared if self._index(t, r, 6) == 1 else zones_own).append(zone)
        t = self.notes
        plot.notes = [Note(self._float(t, r, 0, 0.0), self._float(t, r, 1, 0.0), self._text(t, r, 2))
                      for r in range(t.rowCount()) if self._text(t, r, 2)]  # fmt: skip
        plot.lines, plot.zones = own, zones_own
        # the lines and zones of every plot that this dialog showed are replaced; others (added meanwhile) stay
        shown_lines = {id(x) for x, every in self._lines if every}
        shown_zones = {id(x) for x, every in self._zones if every}
        project.lines = [x for x in project.lines if id(x) not in shown_lines] + shared
        project.zones = [x for x in project.zones if id(x) not in shown_zones] + zones_shared
        self.inspector.changed()
        super().accept()


# --------------------------------------------------------------------------------------------- finding


class FindDialog(QDialog):
    """Where a condition holds (``{Vehicle speed} > 50``, ``{Coolant} < 70``): the stretches of time, listed, to
    zoom to one or to highlight them all as zones."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.setWindowTitle("Find")
        self.resize(560, 460)
        self.condition = QLineEdit()
        self.condition.setPlaceholderText("e.g. {Vehicle speed} > 50")
        self.min_duration = _number(1e6, 2, 0.0)
        self.min_duration.setMinimum(0.0)
        self.min_duration.setSuffix(" s")
        self.run = QComboBox()
        for r in inspector.checked_runs():
            self.run.addItem(r.label)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["From (s)", "To (s)", "Duration (s)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.zoom_to(r))
        self.note = QLabel(" ")
        self.note.setWordWrap(True)
        self.label = QLineEdit()
        self.label.setPlaceholderText("text of the zones (default: the condition)")
        zoom = QPushButton("Zoom to")
        zoom.clicked.connect(lambda: self.zoom_to(self.table.currentRow()))
        self.highlight_button = QPushButton("Highlight all as zones")
        self.highlight_button.clicked.connect(self.highlight)
        form = QFormLayout()
        form.addRow("Where", self.condition)
        form.addRow("At least", self.min_duration)
        form.addRow("In run", self.run)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.note)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(zoom)
        row.addWidget(self.label, 1)
        row.addWidget(self.highlight_button)
        layout.addLayout(row)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.close)
        layout.addWidget(close)
        self.found: list[tuple[float, float]] = []
        self.condition.textChanged.connect(self.search)
        self.min_duration.valueChanged.connect(self.search)
        self.run.currentIndexChanged.connect(self.search)
        self.search()

    def search(self) -> None:
        from nervus.inspector_project import evaluate, stretches

        self.found = []
        text = self.condition.text().strip()
        run = next((r for r in self.inspector.checked_runs() if r.label == self.run.currentText()), None)
        if not text or run is None:
            self.note.setText("Write a condition with signal names in braces, e.g. {Vehicle speed} > 50. Combine "
                              "conditions with * (and) or + (or): ({Speed} > 50) * ({Engine RPM} < 2000).")  # fmt: skip
        else:
            try:
                cond = evaluate(text, run.result.t, lambda n: self.inspector.values(run, n))
            except ValueError as exc:
                self.note.setText(str(exc))
            else:
                self.found = stretches(run.result.t, cond, self.min_duration.value())
                total = sum(b - a for a, b in self.found)
                self.note.setText(f"{len(self.found)} stretch{'es' if len(self.found) != 1 else ''}, {total:.1f} s "
                                  "in all. Double-click one to zoom to it.")  # fmt: skip
        self.table.setRowCount(len(self.found))
        for r, (a, b) in enumerate(self.found):
            for c, v in enumerate((a, b, b - a)):
                item = QTableWidgetItem(f"{v:.2f}")
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r, c, item)
        self.highlight_button.setEnabled(bool(self.found))

    def zoom_to(self, row: int) -> None:
        if 0 <= row < len(self.found):
            a, b = self.found[row]
            margin = max((b - a) * 0.25, 1.0)
            self.inspector.show_time(a - margin, b + margin)

    def highlight(self) -> None:
        """Every stretch as a zone of time in every plot (one step to undo)."""
        label = self.label.text().strip() or self.condition.text().strip()
        for a, b in self.found:
            self.inspector.project.add_zone(Zone(True, a, b, label))
        self.inspector.changed()


# --------------------------------------------------------------------------------------------- x-y plots


XY_MODES = (("line", "A line, in time order"), ("points", "Points (coloured by a signal, if you choose one)"),
            ("binned", "The mean in ranges of the x signal (fuel consumption at each speed)"))  # fmt: skip


class XyDialog(QDialog):
    """Draw a plot's signals against another signal: as a line, as points coloured by a third signal, or as the
    mean of each signal in ranges of the x signal."""

    def __init__(self, inspector: DataInspector, index: int) -> None:
        super().__init__(inspector)
        self.inspector, self.plot = inspector, inspector.project.plots[index]
        self.setWindowTitle(f"Plot {index + 1}: against another signal")
        names = inspector.all_signal_names()
        self.x_signal = QComboBox()
        self.x_signal.addItem("Time (an ordinary plot)", "")
        for n in names:
            self.x_signal.addItem(n, n)
        self.x_signal.setCurrentIndex(max(0, self.x_signal.findData(self.plot.x_signal)))
        self.mode = QComboBox()
        for key, text in XY_MODES:
            self.mode.addItem(text, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.plot.xy_mode)))
        self.color_by = QComboBox()
        self.color_by.addItem("One colour per signal", "")
        for n in names:
            self.color_by.addItem(n, n)
        self.color_by.setCurrentIndex(max(0, self.color_by.findData(self.plot.color_by)))
        self.bins = QSpinBox()
        self.bins.setRange(2, 500)
        self.bins.setValue(self.plot.xy_bins)
        self.bins.setSuffix(" ranges")
        shown = ", ".join(self.plot.signals) or "none yet: tick signals first"
        form = QFormLayout(self)
        form.addRow("Signals (y)", QLabel(shown))
        form.addRow("Against (x)", self.x_signal)
        form.addRow("Draw as", self.mode)
        form.addRow("Colour the points by", self.color_by)
        form.addRow("Mean in", self.bins)
        hint = QLabel(
            "Fuel consumption against speed: put the consumption in the plot, choose the speed as x and "
            "<i>the mean in ranges</i>; colour points by the engine speed or the gear ratio to see why."
        )
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        form.addRow(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.mode.currentIndexChanged.connect(self._enable)
        self._enable()

    def _enable(self) -> None:
        mode = self.mode.currentData()
        self.color_by.setEnabled(mode == "points")
        self.bins.setEnabled(mode == "binned")

    def accept(self) -> None:
        if self.plot in self.inspector.project.plots:
            self.plot.x_signal = str(self.x_signal.currentData() or "")
            self.plot.xy_mode = str(self.mode.currentData())
            self.plot.color_by = str(self.color_by.currentData() or "")
            self.plot.xy_bins = self.bins.value()
            if self.plot.x_signal:
                self.plot.histogram = 0
            self.inspector.changed()
        super().accept()


class PerformanceDialog(QDialog):
    """The best acceleration and braking runs of each ticked run (from its vehicle speed in km/h)."""

    def __init__(self, inspector: DataInspector) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.setWindowTitle("Performance")
        self.resize(640, 360)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Run", "What", "Result", "From", "To"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.zoom_to(r))
        self.note = QLabel("Double-click a row to see it. The times count from the last moment below the start "
                           "speed; a log read a few times a second gives them to a few tenths of a second.")  # fmt: skip
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.note)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.close)
        layout.addWidget(close)
        self.rows: list[tuple[Any, Any]] = []
        self.compute()

    def mass(self) -> float:
        """The car's mass (kg, from the OBD recorder's *Car…* profile), for the power estimate."""
        import json

        settings = getattr(self.inspector, "qsettings", None)
        try:
            stored = json.loads(str(settings.value("obd/car", "{}") or "{}")) if settings is not None else {}
            return float(stored.get("mass", 1400.0))
        except (ValueError, TypeError, AttributeError):
            return 1400.0

    def _speed(self, run: Any) -> str | None:
        insp = self.inspector
        names = list(insp.shown_names(run))
        return next((n for n in names if insp.unit(run, n, raw=True) == "km/h" and not any(
            w in n.lower() for w in ("gps", "average", "genomsnitt", "medel"))), None)  # fmt: skip

    def compute(self) -> list[tuple[Any, Any]]:
        from nervus.inspector_project import performance

        insp = self.inspector
        self.rows = []
        for run in insp.checked_runs():
            name = self._speed(run)
            v = insp.values(run, name, raw=True) if name else None
            if v is None:
                continue
            for p in performance(insp.run_t(run), v, self.mass()):
                self.rows.append((run, p))
        self.table.setRowCount(len(self.rows))
        for r, (run, p) in enumerate(self.rows):
            value = f"{p.value:.2f} {p.unit}" if p.unit == "g" else (
                f"{p.value:.0f} kW ({p.value * 1.341:.0f} hp)" if p.unit == "kW" else f"{p.value:.1f} {p.unit}")  # fmt: skip
            for c, text in enumerate((run.label, p.what, value, insp.time_text(p.start), insp.time_text(p.end))):
                self.table.setItem(r, c, QTableWidgetItem(text))
        if not self.rows:
            self.note.setText("No vehicle speed in km/h in the ticked runs, or no acceleration from standstill.")
        return self.rows

    def zoom_to(self, row: int) -> None:
        if 0 <= row < len(self.rows):
            p = self.rows[row][1]
            margin = max(2.0, (p.end - p.start) * 0.3)
            self.inspector.show_time(p.start - margin, p.end + margin)
            self.inspector.move_cursor_to(p.start)
