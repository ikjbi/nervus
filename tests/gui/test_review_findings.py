"""Fixes of the review findings F-0024 to F-0031 (.code-review/REVIEW_LOG.md): runs refused while the Test Manager
runs, threads released, copy and paste of subsystems, paste into linked subsystems, masked parameters after a
workspace edit, refused Tune values, live Scope updates, and C compiles off the GUI thread."""

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QThread

from nervus.gui.models import SimulationState

EXAMPLES = Path(__file__).parent.parent.parent / "examples"


def _run(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        assert window.simulation.run()


def test_no_run_while_the_test_manager_runs(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0024: Run, F5 and the Tune panel compiled the blocks the Test Manager's worker was simulating."""
    import threading

    import nervus.gui.controllers.test_controller as tc

    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    release = threading.Event()
    real = tc.run_test

    def held(*args, **kwargs):  # type: ignore[no-untyped-def]
        release.wait(20)  # a test case that is still running
        return real(*args, **kwargs)

    monkeypatch.setattr(tc, "run_test", held)
    with qtbot.waitSignal(window.tests.started, timeout=5000):
        assert window.tests.run(list(window.diagram_model.root.tests))
    assert not window.act_run.isEnabled() and not window.tune_panel.isEnabled()
    assert not window.simulation.run()
    assert "Test Manager" in window.sim_model.error
    window.run_simulation()
    assert "Test Manager" in window.status_label.text()
    assert window.sim_model.state is not SimulationState.RUNNING
    with qtbot.waitSignal(window.tests.finished, timeout=30000):
        release.set()
    assert window.act_run.isEnabled() and window.tune_panel.isEnabled()


def test_finished_threads_are_released(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0027: one QThread was kept per run for the life of the window."""
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    window.diagram_model.root.settings.t_final = 1.0
    for _ in range(3):
        _run(window, qtbot)
        window.simulation.wait()
    qtbot.waitUntil(lambda: window.simulation._thread is None, timeout=5000)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert window.simulation.findChildren(QThread) == []


def test_copy_and_paste_a_subsystem_keeps_its_contents(window) -> None:  # type: ignore[no-untyped-def]
    """F-0028: a pasted subsystem was empty (only its parameters were copied)."""
    window.files.open(EXAMPLES / "lambda_control.nervus")
    ed, root = window.editor, window.diagram_model.root
    ecu = root.block("ECU")
    pasted = ed.paste_from_text(ed.copy_to_text([ecu]))
    assert [b.name for b in pasted] == ["ECU1"]
    copy = pasted[0]
    assert len(copy.system.blocks) == len(ecu.system.blocks) == 16
    assert len(copy.system.connections) == len(ecu.system.connections)
    assert copy.system is not ecu.system and copy.param_source("sample_time") == ecu.param_source("sample_time")
    ed.undo_stack.undo()
    assert "ECU1" not in root


def test_paste_respects_linked_subsystems_and_bad_data(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """F-0029: paste went around the editor's checks."""
    ed = window.editor
    errors: list[str] = []
    ed.errorOccurred.connect(errors.append)
    c = ed.add_block("sources.constant", QPointF(0, 0), value=1.0)
    g = ed.add_block("math.gain", QPointF(150, 0), gain=3.0)
    ed.connect_ports(c, 0, g, 0)
    text = ed.copy_to_text([c, g])
    sub = ed.create_subsystem([g])
    assert ed.save_to_library(sub, tmp_path / "parts.nervlib")
    window.diagram_model.enter(sub)
    assert ed.paste_from_text(text) == []
    assert "linked copy" in errors[-1]
    window.diagram_model.up()
    pasted = ed.paste_from_text(text)
    assert len(pasted) == 2 and len(window.diagram_model.diagram.connections) == 2  # the wire came along
    bad = '{"blocks": [{"name": "x", "type": "math.gain", "params": {"no_such_parameter": 1}}]}'
    count = len(window.diagram_model.diagram.blocks)
    assert ed.paste_from_text(bad) == []
    assert errors[-1].startswith("Cannot paste") and len(window.diagram_model.diagram.blocks) == count


def test_a_workspace_edit_keeps_masked_values(window) -> None:  # type: ignore[no-untyped-def]
    """F-0030: blocks inside a masked subsystem were re-resolved with the model's variables."""
    ed = window.editor
    assert ed.add_variable("K", 1.0) is not None
    g = ed.add_block("math.gain", QPointF(0, 0), gain="K")
    sub = ed.create_subsystem([g])
    assert ed.set_mask(sub, [{"name": "K", "value": 5.0}], "", "")
    inner = sub.system.block(g.name)
    assert inner.params["gain"] == 5.0
    assert ed.update_variable("K", value=2.0)  # the model's K, not the mask's
    assert inner.params["gain"] == 5.0


def test_a_refused_tune_value_goes_back(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0026: a value the editor refused stayed on the slider."""
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    window.tune_block(root.block("pid"))
    panel = window.tune_panel
    kp = panel.rows[0]
    window.editor.set_editing_enabled(False)  # as while the Test Manager runs
    kp.set(90.0)
    assert root.workspace.variable("Kp").value == 40.0
    assert kp.value == 40.0 and kp.field.text() == "40"
    assert panel.status.text().startswith("Not changed: Kp")
    window.editor.set_editing_enabled(True)


def test_live_updates_reuse_the_curves(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0025: every live update redrew everything."""
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    root.settings.t_final = 3.0
    _run(window, qtbot)
    scope = window.scopes[id(root.block("scope"))].scope
    curves = list(scope._curves)
    assert len(curves) == 3
    res = window.sim_model.result
    part = res.part(0, len(res.t) // 2)
    window.sim_model.set_state(SimulationState.RUNNING)
    window.sim_model.set_live_result(part)
    assert scope._curves == curves  # the same items, new data
    assert len(curves[0].xData) == len(part.t)
    window.sim_model.set_state(SimulationState.FINISHED)


def test_in_background_returns_and_raises(qapp) -> None:  # type: ignore[no-untyped-def]
    """F-0031: compiling C froze the window; the work now runs on a thread behind a modal wait."""
    from nervus.gui.controllers.codegen_controller import in_background

    assert in_background("Working…", lambda: np.arange(3).sum()) == 3

    def fail() -> None:
        raise ValueError("compiler said no")

    with pytest.raises(ValueError, match="compiler said no"):
        in_background("Working…", fail)


def test_stop_ends_the_running_test_case(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Stop in the Test Manager was only seen between test cases: a long case ran to its end."""
    import time

    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    case = root.tests[0]
    case.stop_time = 1e6  # far longer than anyone waits
    root.settings.max_step = 1e-3
    with qtbot.waitSignal(window.tests.started, timeout=5000):
        assert window.tests.run([case])
    qtbot.wait(300)
    start = time.perf_counter()
    with qtbot.waitSignal(window.tests.finished, timeout=10000):
        window.tests.stop()
    assert time.perf_counter() - start < 5.0
    result = window.tests.results[case.name]
    assert not result.passed and "stopped at t =" in result.error
