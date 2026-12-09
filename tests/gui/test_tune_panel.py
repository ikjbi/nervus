"""The Tune panel: sliders for a PID's gains that run the model again when let go of, and the Scopes' faded
earlier runs to compare with."""

from pathlib import Path

import pytest

from nervus.gui.models import SimulationState
from nervus.gui.views.tune_panel import Knob, default_range, first_params, knob_for, nice_ceiling, rounded

EXAMPLES = Path(__file__).parent.parent.parent / "examples"


def test_ranges_and_rounding() -> None:
    assert nice_ceiling(120) == 200
    assert nice_ceiling(0.03) == pytest.approx(0.05)
    assert nice_ceiling(5) == 5
    assert default_range(40) == (0.0, 200.0)
    assert default_range(0) == (0.0, 1.0)
    assert default_range(-2) == (-10.0, 0.0)
    assert default_range(0.5, low=0.1) == (0.1, 2.0)
    assert rounded(2.34871, 0, 10) == 2.35
    assert rounded(41.37, 0, 200) == 41.4


def test_a_pid_tunes_its_gains_and_variables(window) -> None:  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    pid = root.block("pid")
    assert first_params(window.diagram_model, pid) == ["P", "I", "D"]
    assert knob_for(window.diagram_model, pid, "P") == Knob(None, "Kp")  # P = Kp: the variable is tuned
    gain = root.block("1/m")
    with pytest.raises(ValueError, match="tune the variables in it"):
        knob_for(window.diagram_model, gain, "gain")
    menu = window.context_menu(pid)
    assert "Tune" in [a.text() for a in menu.actions()]


def test_letting_go_of_a_slider_runs_again(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    root.settings.t_final = 3.0
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        assert window.simulation.run()
    scope = window.scopes[id(root.block("scope"))]
    assert not scope.earlier.isChecked()
    window.tune_block(root.block("pid"))
    panel = window.tune_panel
    assert window.tune_dock.isVisible()
    assert [r.knob.label for r in panel.rows] == ["Kp", "Ki", "Kd"]
    assert scope.earlier.isChecked()  # tuning turns the faded earlier runs on
    kp = panel.rows[0]
    assert (kp.lo, kp.hi, kp.value) == (0.0, 200.0, 40.0)

    # Dragging shows the value but sets nothing; letting go sets it and runs.
    kp.slider.setSliderDown(True)
    kp.slider.setValue(100)
    assert kp.field.text() == "20"
    assert root.workspace.variable("Kp").value == 40.0
    assert window.sim_model.state is SimulationState.FINISHED
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        kp.slider.setSliderDown(False)  # emits sliderReleased
    assert root.workspace.variable("Kp").value == 20.0
    assert "Kp = 20" in panel.status.text()
    assert len(scope._earlier) == 1
    assert "faded: 1 earlier run" in scope.readout.text()

    # Undo (the change is one undo step) moves the slider back without running.
    window.editor.undo_stack.undo()
    assert root.workspace.variable("Kp").value == 40.0
    assert kp.field.text() == "40" and kp.slider.value() == 200
    assert not window.simulation.is_running

    # A value typed past the end widens the slider.
    kd = panel.rows[2]
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        kd.field.setText("60")
        kd.field.editingFinished.emit()
    assert root.workspace.variable("Kd").value == 60.0 and kd.hi == 60.0

    # Removing the row; a new model clears the panel.
    panel.remove(kd)
    assert [r.knob.name for r in panel.rows] == ["Kp", "Ki"]
    window.editor.undo_stack.setClean()
    window.files.new()
    assert panel.rows == []


def test_a_release_during_a_run_stops_it_and_runs_with_the_new_value(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    root.settings.t_final = 1e6
    root.settings.max_step = 1e-3
    window.tune_block(root.block("pid"))
    ki = window.tune_panel.rows[1]
    with qtbot.waitSignal(window.sim_model.stateChanged, timeout=10000):
        assert window.simulation.run()
    ki.set(12.0)
    assert window.tune_panel.pending  # waits for the stop
    qtbot.waitUntil(lambda: root.workspace.variable("Ki").value == 12.0, timeout=10000)
    qtbot.waitUntil(lambda: window.simulation.is_running, timeout=10000)  # running again with it
    window.simulation.stop()
    qtbot.waitUntil(lambda: not window.simulation.is_running, timeout=10000)
    scope = window.scopes[id(root.block("scope"))]
    assert scope._earlier == []  # runs cut short are not kept to compare with


def test_the_add_menu_offers_block_parameters_and_variables(window) -> None:  # type: ignore[no-untyped-def]
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    panel = window.tune_panel
    pid = window.diagram_model.root.block("pid")
    panel._selected = lambda: [pid]
    panel._fill_add_menu()
    titles = [a.text() for a in panel.add_menu.actions()]
    assert "pid" in titles and "Workspace variable" in titles
    sub = next(a.menu() for a in panel.add_menu.actions() if a.text() == "Workspace variable")
    names = [a.text() for a in sub.actions()]
    assert "Kp" in names and "m" in names
    next(a for a in sub.actions() if a.text() == "m").trigger()
    assert [r.knob for r in panel.rows] == [Knob(None, "m")]
