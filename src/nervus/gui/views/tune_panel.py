"""The Tune panel: a slider for each parameter being tuned (a PID's P, I and D, a gain, a workspace variable).
Dragging shows the value; letting go sets it and runs the model again, and the Scopes draw the runs before it
faded, so what P, I or D does to the response is seen run by run."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nervus.core import Block
from nervus.core.expressions import parse_value
from nervus.core.params import ParamKind
from nervus.gui.controllers.editor_controller import EditorController
from nervus.gui.models.diagram_model import DiagramModel
from nervus.gui.models.simulation_model import SimulationModel, SimulationState

STEPS = 1000
"""Positions of a slider between its low and high end."""
PID_GAINS = ("P", "I", "D")
_SKIP = {"sample_time", "initial_integrator", "upper", "lower", "Kb", "N"}
"""Parameters not offered first when a block is tuned (limits, filters, start values)."""


@dataclass(frozen=True)
class Knob:
    """What one slider changes: a parameter of *block*, or the workspace variable *name* when *block* is None
    (a block parameter written as a variable, ``P = Kp``, tunes the variable, so the value stays in the
    workspace with the rest of the calibration)."""

    block: Block | None
    name: str
    used_by: str = field(default="", compare=False)
    """For a variable: the parameter it was chosen through (``pid · P``)."""

    @property
    def label(self) -> str:
        return self.name if self.block is None else f"{self.block.name} · {self.name}"


def _number(value: Any) -> float | None:
    """*value* as a finite float, or None when it is not one number."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and not isinstance(value, bool) else None


def knob_for(model: DiagramModel, block: Block, param: str) -> Knob:
    """The knob for *param* of *block*. Raises ValueError, saying why, when it is not one number."""
    spec = block.param_spec(param)
    if spec.kind not in (ParamKind.FLOAT, ParamKind.INT, ParamKind.ARRAY):
        raise ValueError(f"{block.name} · {param} is not a number")
    source = block.param_source(param)
    if isinstance(source, str):
        ws = model.root.workspace
        name = source.strip()
        if name in ws and _number(ws.variable(name).value) is not None:
            return Knob(None, name, f"{block.name} · {param}")
        raise ValueError(f"{block.name} · {param} is {source!r}: tune the variables in it instead")
    if _number(source) is None:
        raise ValueError(f"{block.name} · {param} is not one number")
    return Knob(block, param)


def tunable_params(block: Block) -> list[str]:
    """The parameters of *block* that are one number (or one workspace variable), as offered by Add."""
    return [p.name for p in block.PARAMS if p.kind in (ParamKind.FLOAT, ParamKind.INT, ParamKind.ARRAY)]


def first_params(model: DiagramModel, block: Block) -> list[str]:
    """What tuning a block starts with: a PID's P, I and D; else its tunable parameters other than limits and
    start values, at most four."""
    names = [p for p in tunable_params(block) if p not in _SKIP]
    if all(g in names for g in PID_GAINS):
        names = list(PID_GAINS)
    out = []
    for p in names:
        try:
            knob_for(model, block, p)
        except ValueError:
            continue
        out.append(p)
    return out[:4]


def nice_ceiling(x: float) -> float:
    """The smallest of 1, 2, 5 times a power of ten that is at least *x* (> 0)."""
    power = 10 ** math.floor(math.log10(x))
    return next(m * power for m in (1, 2, 5, 10) if m * power >= x * (1 - 1e-12))


def default_range(value: float, low: float | None = None, high: float | None = None) -> tuple[float, float]:
    """A slider's ends for *value*: from 0 to a round number about three times it (0 to 1 for 0), within the
    parameter's own limits."""
    top = nice_ceiling(3 * abs(value)) if value else 1.0
    lo, hi = (0.0, top) if value >= 0 else (-top, 0.0)
    if low is not None and math.isfinite(low):
        lo = max(lo, low)
    if high is not None and math.isfinite(high):
        hi = min(hi, high)
    return (lo, hi) if hi > lo else (lo, lo + 1.0)


def rounded(value: float, lo: float, hi: float) -> float:
    """*value* rounded to the slider's resolution, so a gain reads 2.35 and not 2.3487."""
    step = (hi - lo) / STEPS
    if step <= 0:
        return value
    decimals = max(0, -math.floor(math.log10(step)))
    return round(value, decimals)


def _text(v: float) -> str:
    return f"{v:.6g}"


class TuneRow:
    """The widgets of one knob in the panel's grid: name, low end, slider, high end, value, remove."""

    def __init__(self, panel: TunePanel, knob: Knob, value: float, limits: tuple[float | None, float | None]) -> None:
        self.panel, self.knob = panel, knob
        self.lo, self.hi = default_range(value, *limits)
        self.lo, self.hi = min(self.lo, value), max(self.hi, value)
        self.value = value
        self.moved = False
        """The slider was moved by a click on its track or a key: run when the keys rest."""
        self.name = QLabel(knob.label)
        if knob.block is None:
            self.name.setToolTip(
                f"The workspace variable {knob.name}" + (f", used by {knob.used_by}" if knob.used_by else "")
            )
        self.low = QLineEdit(_text(self.lo))
        self.high = QLineEdit(_text(self.hi))
        for end in (self.low, self.high):
            end.setFixedWidth(56)
            end.setToolTip("The slider's end: type another value to widen or narrow it")
            end.editingFinished.connect(self._ends_edited)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, STEPS)
        self.slider.setMinimumWidth(120)
        self.slider.setToolTip("Drag, and let go to run the model with the new value")
        self.slider.valueChanged.connect(self._slider_moved)
        self.slider.sliderReleased.connect(self._released)
        self.field = QLineEdit(_text(value))
        self.field.setFixedWidth(72)
        self.field.setToolTip("The value: type one and press Enter to run with it")
        self.field.editingFinished.connect(self._typed)
        self.remove = QToolButton()
        self.remove.setText("×")
        self.remove.setToolTip("Stop tuning this")
        self.remove.clicked.connect(lambda: panel.remove(self))
        self._place()

    def widgets(self) -> list[QWidget]:
        return [self.name, self.low, self.slider, self.high, self.field, self.remove]

    def _place(self) -> None:
        """Put the slider where the value is, without applying it."""
        span = self.hi - self.lo
        pos = round((self.value - self.lo) / span * STEPS) if span > 0 else 0
        self.slider.blockSignals(True)
        self.slider.setValue(max(0, min(STEPS, pos)))
        self.slider.blockSignals(False)

    def slider_value(self) -> float:
        return rounded(self.lo + (self.hi - self.lo) * self.slider.value() / STEPS, self.lo, self.hi)

    def _slider_moved(self, _pos: int) -> None:
        self.field.setText(_text(self.slider_value()))
        if not self.slider.isSliderDown():  # a click on the track, the arrow keys: a short pause, then run
            self.moved = True
            self.panel.keys.start()

    def _released(self) -> None:
        self.moved = False
        self.set(self.slider_value())

    def _typed(self) -> None:
        try:
            v = _number(parse_value(self.field.text()))
        except Exception:  # anything that is not a number
            v = None
        if v is None:
            self.field.setText(_text(self.value))
            return
        self.lo, self.hi = min(self.lo, v), max(self.hi, v)
        self.low.setText(_text(self.lo))
        self.high.setText(_text(self.hi))
        self.set(v)

    def _ends_edited(self) -> None:
        lo, hi = _number(self.low.text()), _number(self.high.text())
        if lo is not None and hi is not None and hi > lo:
            self.lo, self.hi = lo, hi
        self.low.setText(_text(self.lo))
        self.high.setText(_text(self.hi))
        self._place()

    def set(self, value: float) -> None:
        if value != self.value:
            self.value = value
            self.field.setText(_text(value))
            self._place()
            self.panel.request(self.knob, value)

    def show_value(self, value: float) -> None:
        """The model's value changed elsewhere (Properties, undo): follow it without running."""
        self.value = value
        self.field.setText(_text(value))
        self.lo, self.hi = min(self.lo, value), max(self.hi, value)
        self.low.setText(_text(self.lo))
        self.high.setText(_text(self.hi))
        self._place()


class TunePanel(QWidget):
    """See the module docs. *run* starts a simulation and *stop* stops one (the main window's)."""

    def __init__(
        self,
        model: DiagramModel,
        editor: EditorController,
        sim: SimulationModel,
        run: Callable[[], Any],
        stop: Callable[[], Any],
        selected: Callable[[], list[Block]] = list,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Tune")
        self.model, self.editor, self.sim = model, editor, sim
        self._run, self._stop, self._selected = run, stop, selected
        self.rows: list[TuneRow] = []
        self.pending: dict[Knob, float] = {}
        """Values let go of while a run was still going: set, and run, when it has stopped."""
        self.keys = QTimer(self)
        self.keys.setSingleShot(True)
        self.keys.setInterval(400)
        self.keys.timeout.connect(self._keys_done)

        self.add_button = QPushButton("+ Add")
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self._fill_add_menu)
        self.add_button.setMenu(self.add_menu)
        self.earlier = QCheckBox("Earlier runs in the Scopes")
        self.earlier.setToolTip("Draw the runs before the latest one faded, to see what the change did")
        self.earlier.setChecked(sim.show_earlier)
        self.earlier.toggled.connect(sim.set_show_earlier)
        sim.showEarlierChanged.connect(self._follow_earlier)
        self.status = QLabel(" ")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.hint = QLabel(
            "Right-click a block and choose <b>Tune</b> (a PID Controller gives P, I and D), or press "
            "<b>+ Add</b>. Drag a slider and let go: the model runs again with the new value."
        )
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        self.grid = QGridLayout()
        self.grid.setColumnStretch(2, 1)
        top = QHBoxLayout()
        top.addWidget(self.add_button)
        top.addWidget(self.earlier)
        top.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.hint)
        layout.addLayout(self.grid)
        layout.addWidget(self.status)
        layout.addStretch(1)

        sim.stateChanged.connect(self._state_changed)
        model.paramsChanged.connect(lambda _b: self._follow_model())
        model.workspaceChanged.connect(self._follow_model)
        model.blockRemoved.connect(self._block_removed)
        model.diagramReset.connect(self.clear)

    # ------------------------------------------------------------------ knobs

    def value_of(self, knob: Knob) -> float | None:
        if knob.block is None:
            ws = self.model.root.workspace
            return _number(ws.variable(knob.name).value) if knob.name in ws else None
        source = knob.block.param_source(knob.name)
        return None if isinstance(source, str) else _number(source)

    def _limits(self, knob: Knob) -> tuple[float | None, float | None]:
        if knob.block is None:
            var = self.model.root.workspace.variable(knob.name)
            return var.min, var.max
        spec = knob.block.param_spec(knob.name)
        return spec.min, spec.max

    def add(self, knob: Knob) -> TuneRow | None:
        """Tune *knob* (nothing new when it is already here); it turns the Scopes' earlier runs on."""
        for row in self.rows:
            if row.knob == knob:
                return row
        value = self.value_of(knob)
        if value is None:
            return None
        row = TuneRow(self, knob, value, self._limits(knob))
        r = len(self.rows)
        for col, w in enumerate(row.widgets()):
            self.grid.addWidget(w, r, col)
        self.rows.append(row)
        self.hint.hide()
        self.sim.set_show_earlier(True)
        return row

    def add_block(self, block: Block, params: list[str] | None = None) -> list[TuneRow]:
        """Tune *params* of *block* (default :func:`first_params`); a parameter that is not one number is
        skipped and said why."""
        out, problems = [], []
        for p in params if params is not None else first_params(self.model, block):
            try:
                row = self.add(knob_for(self.model, block, p))
            except ValueError as exc:
                problems.append(str(exc))
                continue
            if row is not None:
                out.append(row)
        if problems:
            self.status.setText("; ".join(problems) + ".")
        elif params is None and not out:
            self.status.setText(f"{block.name} has no parameter that is one number.")
        return out

    def remove(self, row: TuneRow) -> None:
        self.rows.remove(row)
        self.pending.pop(row.knob, None)
        for w in row.widgets():
            self.grid.removeWidget(w)
            w.deleteLater()
        for r, other in enumerate(self.rows):  # close the gap
            for col, w in enumerate(other.widgets()):
                self.grid.addWidget(w, r, col)
        self.hint.setVisible(not self.rows)

    def clear(self) -> None:
        for row in list(self.rows):
            self.remove(row)
        self.status.setText(" ")

    def _block_removed(self, block: Block) -> None:
        for row in [r for r in self.rows if r.knob.block is block]:
            self.remove(row)

    def _follow_model(self) -> None:
        for row in list(self.rows):
            value = self.value_of(row.knob)
            if value is None:  # the variable was deleted, or the parameter is an expression now
                self.remove(row)
            elif value != row.value and row.knob not in self.pending:
                row.show_value(value)

    def _follow_earlier(self, show: bool) -> None:
        self.earlier.blockSignals(True)
        self.earlier.setChecked(show)
        self.earlier.blockSignals(False)

    def _fill_add_menu(self) -> None:
        menu = self.add_menu
        menu.clear()
        for block in self._selected():
            sub = menu.addMenu(block.name)
            for p in tunable_params(block):
                act = sub.addAction(p, partial(self.add_block, block, [p]))
                try:
                    knob_for(self.model, block, p)
                except ValueError as exc:
                    act.setEnabled(False)
                    act.setToolTip(str(exc))
        if not self._selected():
            menu.addAction("Select a block for its parameters").setEnabled(False)
        menu.addSeparator()
        ws = self.model.root.workspace
        names = [v.name for v in ws.variables if _number(v.value) is not None]
        sub = menu.addMenu("Workspace variable")
        for name in names:
            sub.addAction(name, partial(self.add, Knob(None, name)))
        sub.setEnabled(bool(names))

    # ------------------------------------------------------------------ running

    def _keys_done(self) -> None:
        for row in self.rows:
            if row.moved and not row.slider.isSliderDown():
                row.moved = False
                row.set(row.slider_value())

    def request(self, knob: Knob, value: float) -> None:
        """A new value was let go of: set it and run (after stopping a run that is still going)."""
        self.pending[knob] = value
        if self.sim.is_running:
            self.status.setText("Stopping the run, then running with the new value…")
            self._stop()
            return
        self._flush()

    def _state_changed(self, state: SimulationState) -> None:
        if state is not SimulationState.RUNNING and self.pending:
            QTimer.singleShot(0, self._flush)

    def _flush(self) -> None:
        if self.sim.is_running or not self.pending:
            return
        changes, self.pending = self.pending, {}
        done, refused = [], []
        errors: list[str] = []

        def collect(message: str) -> None:
            errors.append(message)

        self.editor.errorOccurred.connect(collect)
        try:
            for knob, value in changes.items():
                if knob.block is not None and knob.block.param_spec(knob.name).kind is ParamKind.INT:
                    value = float(round(value))  # a whole-number parameter
                if knob.block is None:
                    ok = self.editor.update_variable(knob.name, value=value)
                else:
                    ok = self.editor.set_params(knob.block, {knob.name: value})
                if ok:
                    done.append(f"{knob.label} = {_text(value)}")
                else:  # the slider goes back to what the model has, and says why
                    refused.append(knob.label)
                    row = next((r for r in self.rows if r.knob == knob), None)
                    model_value = self.value_of(knob)
                    if row is not None and model_value is not None:
                        row.show_value(model_value)
        finally:
            self.editor.errorOccurred.disconnect(collect)
        if refused:
            self.status.setText(f"Not changed: {', '.join(refused)}" + (f" ({errors[-1]})" if errors else "") + ".")
        if done:
            self.status.setText(("Ran with " + ", ".join(done) + ".") + (f" {self.status.text()}" if refused else ""))
            self.sim.note = ", ".join(done)
            self._run()
