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


# ---------------------------------------------------------------- F-0033 to F-0039: ECU and car windows


def _ignition_calibration(window):  # type: ignore[no-untyped-def]
    from nervus import load

    window.diagram_model.set_diagram(load(EXAMPLES / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    cal.show_characteristic("ECU_P.advance_map")
    return cal


def test_paste_keeps_cells_in_place_and_edits_start_from_the_ecu(window) -> None:  # type: ignore[no-untyped-def]
    """F-0033: blank cells were dropped (values landed in the wrong cells); F-0036: the other cells were written
    back from the last read."""
    from PySide6.QtWidgets import QTableWidgetSelectionRange

    cal = _ignition_calibration(window)
    try:
        before = [list(r) for r in cal.shown_values]
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(5, 0, 5, 0), True)
        assert cal.paste("10\t\t12\n")  # a blank field: that cell stays
        assert cal.shown_values[5][:3] == [10.0, before[5][1], 12.0]
        # what copy gives for cells 0 and 2 of a row pastes back into cells 0 and 2
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(5, 0, 5, 0), True)
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(5, 2, 5, 2), True)
        assert cal.copy_selection() == "10\t\t12"
        # another tool changed a cell since the map was shown: an edit elsewhere does not undo that
        last_r, last_c = len(before) - 1, len(before[0]) - 1
        real = cal.read("ECU_P.advance_map")[last_r][last_c]
        cal.shown_values[last_r][last_c] = real + 5.0  # stale
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(0, 0, 0, 0), True)
        assert cal.edit_selection("add", 1.0)
        assert cal.read("ECU_P.advance_map")[last_r][last_c] == pytest.approx(real)
    finally:
        cal.disconnect_ecu()


def test_programming_the_flash_needs_allow_writes_and_survives_a_link_error(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0034: flashing skipped Allow writes, and a non-XCP error left the window stuck."""
    from nervus.xcp import DirectTransport, Memory, Region, XcpMaster, XcpServer

    flash = bytearray(64)
    memory = Memory([Region(0x8000, 64, lambda: bytes(flash), lambda off, d: None)])
    cal = window.show_calibration()
    cal.master = XcpMaster(DirectTransport(XcpServer(memory, flash_regions=[(0x8000, 64)])))
    cal.master.connect()
    from nervus.datasets import MemoryImage

    image = MemoryImage([(0x8000, b"x" * 8)]).save(Path(cal.history_folder).parent / "img.hex")
    cal.allow_writes.setChecked(False)
    assert cal.program_flash(str(image), confirm=False) is None and "Allow writes" in cal.status.text()
    cal.allow_writes.setChecked(True)

    def broken(*_a, **_k):  # type: ignore[no-untyped-def]
        raise TimeoutError("no answer")

    monkeypatch.setattr(cal.master, "program", broken)
    monkeypatch.setattr("nervus.gui.views.calibration.QMessageBox.warning", lambda *a: None)
    assert cal.program_flash(str(image), confirm=False) is None
    assert "Programming failed: no answer" in cal.status.text() and cal.timer.isActive()


def test_another_variant_forgets_undo(window) -> None:  # type: ignore[no-untyped-def]
    """F-0035: undo after choosing another variant wrote the old variant's values to the new addresses."""
    cal = _ignition_calibration(window)
    try:
        cal.undo_stack.append(("ECU_P.advance_map", [[0.0]], "a change"))
        cal._baseline["ECU_P.advance_map"] = [[0.0]]
        cal.undo_btn.setEnabled(True)
        cal.set_variant({})
        assert cal.undo_stack == [] and not cal.undo_btn.isEnabled() and "ECU_P.advance_map" in cal._baseline
    finally:
        cal.disconnect_ecu()


def test_nothing_else_talks_to_the_ecu_during_a_flash(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0037: requests and the keep-alive could go in between the flash's; F-0038: closing or Disconnect
    closed the link under it."""
    import threading

    from nervus.datasets import MemoryImage
    from nervus.gui.views.uds_dialog import SIMULATED

    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    assert w.connect_ecu()
    release, started = threading.Event(), threading.Event()
    sent: list[str] = []
    real_tp = w.client.tester_present
    monkeypatch.setattr(w.client, "tester_present", lambda: sent.append("tp") or real_tp())

    def slow_flash(*_a, **_k):  # type: ignore[no-untyped-def]
        started.set()
        release.wait(10)
        return "stopped by the test"

    monkeypatch.setattr("nervus.flashing.flash_safely", slow_flash)
    MemoryImage([(0x8000, b"\x01" * 16)]).save(tmp_path / "a.hex")
    w.image_path.setText(str(tmp_path / "a.hex"))
    assert w.flash(confirm=False)
    assert started.wait(5) and w.is_flashing and not w.connect_button.isEnabled()
    assert w.read_codes() == [] and "wait until the flash" in w.status.text()
    w._tester_present()  # the flash holds the link: no tester present in between
    assert sent == []
    w.disconnect_ecu()
    assert w.client is not None  # still connected
    from PySide6.QtGui import QCloseEvent

    event = QCloseEvent()
    w.closeEvent(event)
    assert not event.isAccepted()
    release.set()
    w._flashing[0].wait(5000)
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.sendPostedEvents(w)
    assert not w.is_flashing and w.connect_button.isEnabled()
    w._tester_present()
    assert sent == ["tp"]
    w.disconnect_ecu()
    assert w.client is None


def test_no_recording_while_the_answers_are_collected(window) -> None:  # type: ignore[no-untyped-def]
    """F-0039: a recording could start on the adapter the Copy answers thread was using."""
    from nervus.obd import Elm327
    from nervus.obd_sim import SimulatedEcu

    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))
    dlg._answering = True
    assert not dlg.start() and "answers" in dlg.status.text()
    with pytest.raises(ValueError, match="answers"):
        dlg.read_custom(object())
    dlg._answers_copied("rpm 0C: 41 0C 0E 10")
    assert not dlg._answering and dlg.record_button.isEnabled()
    dlg.close()
