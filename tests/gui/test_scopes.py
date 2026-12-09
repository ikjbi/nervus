"""Scope windows to compare and measure runs: values under the mouse, two cursors, a pinned run, a target band,
the step response numbers, and All Scopes in one window on one time axis."""

from pathlib import Path

import pytest

from nervus.gui.models import SimulationState
from nervus.gui.views.scope_window import COLUMNS, GRID, ROWS

EXAMPLES = Path(__file__).parent.parent.parent / "examples"


def _run(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        assert window.simulation.run()


@pytest.fixture
def pid(window, qtbot):  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    window.diagram_model.root.settings.t_final = 5.0
    _run(window, qtbot)
    return window.scopes[id(window.diagram_model.root.block("scope"))]


def test_hover_shows_the_values(pid) -> None:  # type: ignore[no-untyped-def]
    scope = pid.scope
    scope.hover_at(2.0)
    assert scope._vline.isVisible() and scope._box.isVisible()
    text = scope._box.textItem.toPlainText()
    assert "t = 2 s" in text and "reference: 1" in text and "position:" in text
    assert len(scope._dots.data) == 3
    scope.hovered.emit(None)
    assert not scope._box.isVisible()


def test_cursors_measure_between_two_times(pid) -> None:  # type: ignore[no-untyped-def]
    pid.controls.cursors.setChecked(True)
    scope = pid.scope
    assert all(line.scene() is not None for line in scope.cursor_lines)
    scope.cursor_lines[0].setValue(0.25)
    scope.cursor_lines[1].setValue(1.25)
    assert scope.cursor_pos == (0.25, 1.25)
    text = pid.readout.text()
    assert "Δt</b> 1 s (1 Hz)" in text and "reference: 0 → 1 (Δ 1)" in text


def test_step_response_band_and_choices(pid) -> None:  # type: ignore[no-untyped-def]
    pid.controls.steps.setChecked(True)
    assert pid.step_panel.isVisible()
    assert pid.response.currentText() == "Automatic (position)"
    assert pid.setpoint.currentText() == "Automatic (reference)"
    row = [pid.step_table.item(0, c).text() for c in range(pid.step_table.columnCount())]
    assert row[0].endswith("(latest)") and row[2].endswith("%") and row[3].endswith("s")
    info = pid.scope.info(pid.scope.current)
    assert info is not None and info.target == 1.0 and info.start == pytest.approx(0.5, abs=0.02)
    pid.controls.band.setChecked(True)
    assert pid.scope._band.scene() is not None
    assert pid.scope._band.getRegion() == pytest.approx((0.98, 1.02))
    pid.controls.band_pct.setCurrentIndex(1)  # ±5 %
    assert pid.scope._band.getRegion() == pytest.approx((0.95, 1.05))
    pid.response.setCurrentIndex(pid.response.findData("pid"))
    pid.response.activated.emit(pid.response.currentIndex())
    assert pid.scope.signals(pid.scope.current)[0] == "pid"


def test_a_pinned_run_stays_and_runs_carry_what_was_tuned(window, qtbot, pid) -> None:  # type: ignore[no-untyped-def]
    assert pid.controls.pin.text() == "Pin run"
    pid.controls.pin.click()
    pinned = window.sim_model.reference
    assert pinned is not None and pid.controls.pin.text() == "Unpin"
    assert "dashed: the pinned run" in pid.readout.text()
    window.tune_block(window.diagram_model.root.block("pid"))
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        window.tune_panel.rows[0].set(100.0)
    assert window.sim_model.runs[-1].note == "Kp = 100"
    assert window.sim_model.reference is pinned
    pid.controls.steps.setChecked(True)
    labels = [pid.step_table.item(r, 0).text() for r in range(pid.step_table.rowCount())]
    notes = [pid.step_table.item(r, 1).text() for r in range(pid.step_table.rowCount())]
    assert labels[0].endswith("(latest)") and labels[-1].endswith("(pinned)") and notes[0] == "Kp = 100"
    _run(window, qtbot)  # a run of its own changes nothing it says
    assert window.sim_model.runs[-1].note == ""
    pid.controls.pin.click()
    assert window.sim_model.reference is None


def test_all_scopes_in_one_window(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "lambda_control.nervus")
    scopes = [p for p, b in window.diagram_model.root.walk() if b.type_id == "sinks.scope"]
    window.diagram_model.root.settings.t_final = min(window.diagram_model.root.settings.t_final, 20.0)
    _run(window, qtbot)
    win = window.show_all_scopes()
    assert win is not None and [p.path for p in win.plots] == scopes and len(scopes) == 3
    assert all(p.current is not None for p in win.plots)
    win.plots[0].hovered.emit(3.0)  # one hover line through them all
    assert all(p._box.isVisible() and p._vline.value() == 3.0 for p in win.plots)
    win.plots[0].plot.setXRange(1, 2, padding=0)  # one time axis
    assert win.plots[1].plot.getPlotItem().vb.viewRange()[0] == pytest.approx([1, 2])
    win.controls.cursors.setChecked(True)
    win.plots[1].cursor_lines[0].setValue(0.5)
    assert win.plots[0].cursor_pos[0] == 0.5 and win.plots[2].cursor_pos[0] == 0.5
    for how in (COLUMNS, GRID, ROWS):
        win.arrangement.setCurrentText(how)
    win.controls.steps.setChecked(True)
    assert win.step_table.rowCount() == len(scopes)
    window.files.new()
    assert window.all_scopes is None


def test_all_scopes_needs_a_scope(window) -> None:  # type: ignore[no-untyped-def]
    assert window.show_all_scopes() is None
    assert "no Scope" in window.status_label.text()


def test_fit_after_zooming(pid, qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    vb = pid.plot.getPlotItem().vb

    def zoom() -> None:
        pid.plot.setXRange(1, 1.5, padding=0)
        pid.plot.setYRange(0, 0.1, padding=0)
        assert vb.viewRange()[0] == pytest.approx([1, 1.5])

    def fitted() -> bool:
        (x0, x1), _y = vb.viewRange()
        return x0 <= 0.01 and x1 >= 4.99

    assert pid.autoscale.text() == "Fit"
    zoom()
    pid.autoscale.click()
    assert fitted()
    zoom()
    pid.scope.fitRequested.emit()  # a double-click on the plot
    assert fitted()
    zoom()
    pid.activateWindow()
    qtbot.keyClick(pid, Qt.Key.Key_F)
    assert fitted()
