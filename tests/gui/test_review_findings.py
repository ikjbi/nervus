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
    from nervus.gui.views.obd_dialog import ANSWERS

    assert dlg.claim_adapter(ANSWERS)
    assert not dlg.start() and "answers" in dlg.status.text()
    with pytest.raises(ValueError, match="answers"):
        dlg.read_custom(object())
    dlg._answers_copied("rpm 0C: 41 0C 0E 10")
    assert not dlg.adapter_user and dlg.record_button.isEnabled()
    dlg.close()


# ---------------------------------------------------------------- F-0040, F-0041, F-0045 to F-0047


def test_tiles_are_asked_for_once_and_old_ones_dropped(qapp) -> None:  # type: ignore[no-untyped-def]
    """F-0040: every pan or zoom started a thread fetching the same tiles again."""
    import threading

    from nervus.gui.views.inspector_map import _Tiles

    gate, asked = threading.Event(), []

    def fetch(z, x, y):  # type: ignore[no-untyped-def]
        asked.append((z, x, y))
        gate.wait(5)
        return b"\x89PNG\r\n\x1a\n"

    tiles = _Tiles()
    tiles.load("Streets", 5, [(1, 1), (1, 2)], fetch)
    for _ in range(500):  # the worker has taken the first tile and waits in its fetch
        if asked:
            break
        threading.Event().wait(0.01)
    assert asked == [(5, 1, 1)]
    tiles.load("Streets", 5, [(1, 1), (1, 2), (1, 3)], fetch)  # a pan: two of these are already on their way
    assert len(tiles.queued()) == 3
    tiles.load("Streets", 6, [(2, 2)], fetch)  # zoomed in: the rest of level 5 is not wanted any more
    assert [k[1] for k in tiles.queued()[1:]] == [6]
    gate.set()
    for _ in range(200):
        if not tiles.queued():
            break
        threading.Event().wait(0.01)
    assert asked == [(5, 1, 1), (6, 2, 2)]


def test_only_real_tiles_are_cached(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """F-0041: a login page answered instead of a tile was cached for good."""
    import io

    import nervus.gui.views.inspector_map as m

    monkeypatch.setattr(m, "_cache_dir", lambda: tmp_path)
    answers = [b"<html>log in to the Wi-Fi</html>", m.PNG_SIGNATURE + b"tile"]
    monkeypatch.setattr(m.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(answers.pop(0)))
    assert m.fetch_tile(3, 1, 2) is None and not (tmp_path / "3" / "1" / "2.png").exists()
    assert m.fetch_tile(3, 1, 2) == m.PNG_SIGNATURE + b"tile"
    assert (tmp_path / "3" / "1" / "2.png").read_bytes() == m.PNG_SIGNATURE + b"tile"
    (tmp_path / "3" / "1" / "2.png").write_bytes(b"<html>")  # left by an older version
    answers.append(m.PNG_SIGNATURE + b"again")
    assert m.fetch_tile(3, 1, 2) == m.PNG_SIGNATURE + b"again"


def test_a_parameter_change_reroutes_only_that_blocks_wires(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0045: every wire was routed again for each changed block."""
    from nervus.gui.views.items import WireItem

    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    routed: list[object] = []
    real = WireItem.update_path
    monkeypatch.setattr(WireItem, "update_path", lambda self: routed.append(self.connection) or real(self))
    pid = root.block("pid")
    assert window.editor.set_params(pid, {"N": 50.0})
    mine = [c for c in root.connections if pid in (c.src, c.dst)]
    assert routed and all(c in mine for c in routed) and len(mine) < len(root.connections)


def test_branch_counts_follow_the_wires(window) -> None:  # type: ignore[no-untyped-def]
    """F-0046: painting a wire counted every wire of the diagram; the count is kept now."""
    ed, scene = window.editor, window.scene
    c = ed.add_block("sources.constant", QPointF(0, 0))
    g1 = ed.add_block("math.gain", QPointF(200, 0))
    g2 = ed.add_block("math.gain", QPointF(200, 120))
    ed.connect_ports(c, 0, g1, 0)
    conn = window.diagram_model.diagram.connections[0]
    assert scene.fanout(conn) == 1
    ed.connect_ports(c, 0, g2, 0)
    assert scene.fanout(conn) == 2
    ed.undo_stack.undo()
    assert scene.fanout(conn) == 1
    ed.undo_stack.redo()
    window.diagram_model.set_diagram(window.diagram_model.root)  # rebuilt from the model
    assert scene.fanout(window.diagram_model.diagram.connections[0]) == 2


def test_arrowheads_point_into_the_block(qapp) -> None:  # type: ignore[no-untyped-def]
    """F-0047: arrowheads always pointed right."""
    from nervus.gui.views.items import arrow_head

    end = QPointF(100, 100)
    for direction, behind in (((1, 0), (93, 100)), ((-1, 0), (107, 100)), ((0, 1), (100, 93)), ((0, -1), (100, 107))):
        tip, a, b = (arrow_head(end, direction)[k] for k in range(3))
        assert tip == end
        assert ((a.x() + b.x()) / 2, (a.y() + b.y()) / 2) == behind  # the base is behind the tip


# ---------------------------------------------------------------- F-0048, F-0049


def test_quitting_waits_for_a_flash_and_closes_the_tools(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0049: quitting cut off a running flash and left the tool windows' links open."""
    import threading

    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QCloseEvent

    from nervus.datasets import MemoryImage
    from nervus.gui.views.uds_dialog import SIMULATED

    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    assert w.connect_ecu()
    release, started = threading.Event(), threading.Event()

    def slow_flash(*_a, **_k):  # type: ignore[no-untyped-def]
        started.set()
        release.wait(10)
        return "stopped by the test"

    monkeypatch.setattr("nervus.flashing.flash_safely", slow_flash)
    MemoryImage([(0x8000, b"\x01" * 16)]).save(tmp_path / "a.hex")
    w.image_path.setText(str(tmp_path / "a.hex"))
    assert w.flash(confirm=False) and started.wait(5)
    window.editor.undo_stack.setClean()
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and "busy" in window.status_label.text()
    assert w.client is not None  # the flash goes on
    release.set()
    w._flashing[0].wait(5000)
    QCoreApplication.sendPostedEvents(w)
    cal = window.show_calibration()
    from nervus import load

    window.diagram_model.set_diagram(load(EXAMPLES / "ignition_knock.nervus"))
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    assert window.close_tools()
    assert w.client is None and cal.master is None  # each closed its link


def test_listen_only_applies_to_a_connected_interface(window) -> None:  # type: ignore[no-untyped-def]
    """F-0048: ticking Listen only after connecting left the interface acknowledging frames."""
    can = pytest.importorskip("can")

    mon = window.show_can_monitor()
    mon.interface.setCurrentText("virtual")
    mon.listen_only.setChecked(False)
    assert mon.connect_bus(can.Bus(interface="virtual", channel="review"))

    class Seen:
        state = can.BusState.ACTIVE

    real, mon.bus = mon.bus, Seen()
    try:
        mon.listen_only.setChecked(True)
        assert mon.bus.state == can.BusState.PASSIVE and not mon.send_btn.isEnabled()
        mon.listen_only.setChecked(False)
        assert mon.bus.state == can.BusState.ACTIVE and mon.send_btn.isEnabled()
    finally:
        mon.bus = real
        mon.disconnect_bus()


# ---------------------------------------------------------------- F-0050 to F-0052


def test_a_wide_sweep_puts_the_values_back(window) -> None:  # type: ignore[no-untyped-def]
    """F-0051: the sweep's restore went through the large-step check and was refused after a wide sweep."""
    from nervus import load

    window.diagram_model.set_diagram(load(EXAMPLES / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        kp = cal.a2l.characteristics["ECU_P.Kp"]
        kp.lower, kp.upper = 0.0, 10.0  # limits as a real A2L file has them: 9.0 back to 1.5 is 75 % of them
        before = cal.read("ECU_P.Kp")
        dlg = cal.show_autocal()
        dlg.set_variable(0, "ECU_P.Kp", 0.5, 9.0, 8)  # small steps between the points, a long way back
        dlg.response.setCurrentText("ECU_B.error")
        dlg.settle.setValue(0.05)
        dlg.average.setValue(0.1)
        assert dlg.run() and len(dlg.points) == 8
        assert cal.read("ECU_P.Kp") == pytest.approx(before)
        dlg.close()
    finally:
        cal.disconnect_ecu()


def test_one_user_of_the_obd_adapter_at_a_time(window) -> None:  # type: ignore[no-untyped-def]
    """F-0052: the PID finder, diagnosis, Copy answers and recording could talk to the adapter at once."""
    from nervus.gui.views.obd_diagnosis import DiagnosisPanel
    from nervus.gui.views.pid_finder import FINDER
    from nervus.obd import Elm327
    from nervus.obd_sim import SimulatedEcu

    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))
    finder = dlg.find_pids()
    assert finder._claim() and dlg.adapter_user == FINDER  # a scan running
    assert not dlg.start() and "PID finder" in dlg.status.text()
    assert dlg.copy_answers() is None and "PID finder" in dlg.status.text()
    with pytest.raises(ValueError, match="PID finder"):
        dlg.read_custom(object())
    diagnosis = DiagnosisPanel(dlg)
    assert diagnosis.read() is None and "PID finder" in diagnosis.text.toPlainText()
    assert not diagnosis.clear(confirm=False)
    finder._finished()  # the scan is done: the adapter is free again
    assert dlg.adapter_user == "" and dlg.record_button.isEnabled()
    assert diagnosis.read() is not None and dlg.adapter_user == ""
    finder.close()
    dlg.close()


def test_showing_a_block_inside_a_subsystem_scrolls_to_it(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0050: the block was selected, but the view did not move to it."""
    ed = window.editor
    g = ed.add_block("math.gain", QPointF(0, 0))
    sub = ed.create_subsystem([g])
    centred: list[object] = []
    monkeypatch.setattr(window.view, "centerOn", lambda item: centred.append(item))
    window._highlight((f"{sub.name}/{g.name}",))
    assert window.diagram_model.diagram is sub.system
    assert [i.block for i in centred] == [g]


def test_drives_with_the_same_stem_get_a_report_each(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """F-0053: trip.csv and trip.mf4 wrote their reports to the same trip.pdf."""
    import shutil

    from nervus.examples import examples_dir
    from nervus.logs import read_log
    from nervus.mdf import write_mdf

    pytest.importorskip("asammdf")
    shutil.copy(examples_dir() / "data" / "obd_scanner_log.csv", tmp_path / "trip.csv")
    write_mdf(read_log(tmp_path / "trip.csv"), str(tmp_path / "trip.mf4"))  # the same drive, converted
    lib = window.show_drive_library()
    lib.folder.setText(str(tmp_path))
    assert len(lib.scan()) == 2
    lib.report = lambda path, pdf: Path(pdf).write_text(path) or True
    reports = lib.write_reports(str(tmp_path / "reports"))
    assert len(set(reports)) == 2 and {Path(p).name for p in reports} & {"trip.pdf"}
    assert {Path(p).read_text() for p in reports} == {str(tmp_path / "trip.csv"), str(tmp_path / "trip.mf4")}
    lib.close()


# ---------------------------------------------------------------- F-0054 to F-0057


def test_worker_signals_reach_the_widgets_in_the_gui_thread(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0057: lambdas connected to a worker's signals ran in the worker's thread and touched the widgets from
    there (the intermittent hang of the test suite, in the OBD window's status line)."""
    import threading

    from nervus.gui.views.pid_finder import PidFinder
    from nervus.obd import Elm327
    from nervus.obd_sim import SimulatedEcu

    threads: list[str] = []
    real_finished = PidFinder._finished

    def finished(self):  # type: ignore[no-untyped-def]
        threads.append(threading.current_thread().name)  # called by the done slot, in its thread
        return real_finished(self)

    monkeypatch.setattr(PidFinder, "_finished", finished)
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))
    finder = dlg.find_pids()
    real_text = finder.status.setText
    finder.status.setText = lambda text: threads.append(threading.current_thread().name) or real_text(text)
    finder.ranges.setEditText("0100-0104")
    finder.start_scan()
    qtbot.waitUntil(lambda: finder._thread is None, timeout=20000)
    assert threads and set(threads) == {threading.main_thread().name}
    assert dlg.adapter_user == "" and finder.scan_btn.isEnabled()
    finder.close()
    dlg.close()
    from nervus.gui.views import obd_dialog

    source = Path(obd_dialog.__file__).read_text()
    assert "worker.status.connect(self._on_link_status)" in source


def test_a_refused_change_in_the_properties_goes_back(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0054: a refused change from a checkbox, list or number box stayed shown."""
    ed = window.editor
    integ = ed.add_block("continuous.integrator", QPointF(0, 0))
    window.scene.select_blocks([integ.name])
    panel = window.properties
    assert panel.block is integ
    rebuilt: list[int] = []
    real = panel._build
    monkeypatch.setattr(panel, "_build", lambda: rebuilt.append(1) or real())
    ed.set_editing_enabled(False)  # as while a simulation runs
    panel._apply("saturation_port", True)  # what a ticked checkbox does
    assert integ.params["saturation_port"] is False
    assert rebuilt  # every field shows the block's value again
    assert "cannot be edited" in panel.error.text()  # and the reason stays
    ed.set_editing_enabled(True)
    rebuilt.clear()
    panel._apply("saturation_port", True)
    assert integ.params["saturation_port"] is True


def test_renaming_a_variable_renames_its_uses(window) -> None:  # type: ignore[no-untyped-def]
    """F-0055: renaming a variable left the blocks with the old name (the model no longer compiled)."""
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root, ed = window.diagram_model.root, window.editor
    pid = root.block("pid")
    assert ed.add_variable("Kp2", "Kp * 2") is not None  # a variable written with it
    assert ed.update_variable("Kp", name="Kp_main")
    assert pid.param_source("P") == "Kp_main" and root.workspace.variable("Kp2").value == "Kp_main * 2"
    assert "Kp" not in root.workspace and pid.params["P"] == 40.0
    from nervus.sim import compile_diagram

    compile_diagram(root)  # still compiles
    ed.undo_stack.undo()  # one step back: the rename and its uses
    assert pid.param_source("P") == "Kp" and root.workspace.variable("Kp2").value == "Kp * 2"


def test_the_test_manager_can_stop(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0056: there was no way to stop a test run (and Run stays disabled while tests run)."""
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    root = window.diagram_model.root
    root.tests[0].stop_time = 1e6
    root.settings.max_step = 1e-3
    panel = window.test_panel
    assert not panel.stop_button.isEnabled()
    with qtbot.waitSignal(window.tests.started, timeout=5000):
        panel.run_all()
    assert panel.stop_button.isEnabled() and not window.act_run.isEnabled()
    qtbot.wait(300)  # the case is running
    with qtbot.waitSignal(window.tests.finished, timeout=10000):
        panel.stop_button.click()
    assert not panel.stop_button.isEnabled() and window.act_run.isEnabled()
    assert "stopped at t =" in window.tests.results[root.tests[0].name].error


# ---------------------------------------------------------------- F-0058 to F-0067


def test_a_sweep_and_a_run_do_not_use_the_model_together(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0058: a sweep and Run, the Tune panel or the Test Manager simulated the same blocks at once."""
    import threading

    import nervus.gui.views.sweep_dialog as sd

    release = threading.Event()

    def held(*_a, **_k):  # type: ignore[no-untyped-def]
        release.wait(20)
        raise RuntimeError("held")

    monkeypatch.setattr(sd, "run_points", held)
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    dlg = window.show_sweep()
    dlg.add_parameter("Kp", "1, 2")
    assert dlg.start()
    try:
        assert "parameter sweep" in window.model_busy("run")
        assert not window.act_run.isEnabled() and not window.tune_panel.isEnabled()
        assert not window.simulation.run()  # Run and the Tune panel
        assert not window.tests.run(window.diagram_model.root.tests)  # the Test Manager
        window.test_panel.run_all()
        assert not window.tests.is_running
    finally:
        release.set()
    qtbot.waitUntil(lambda: not dlg.is_running, timeout=10000)
    assert window.model_busy("run") == "" and window.act_run.isEnabled() and window.tune_panel.isEnabled()
    # and the other way round: no sweep while the Test Manager runs
    monkeypatch.setattr(window.tests, "busy_reason", lambda: "")
    monkeypatch.setattr(type(window.tests), "is_running", property(lambda _self: True))
    assert not dlg.start() and "Test Manager" in dlg.status.text()
    dlg.close()


def test_a_failed_sweep_gives_editing_back(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0060: an unexpected error ended the sweep's thread without 'finished': editing stayed off."""
    import nervus.gui.views.sweep_dialog as sd

    monkeypatch.setattr(sd, "run_points", lambda *_a, **_k: (_ for _ in ()).throw(MemoryError("out of memory")))
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    dlg = window.show_sweep()
    dlg.add_parameter("Kp", "1, 2")
    assert dlg.start()
    qtbot.waitUntil(lambda: not dlg.is_running, timeout=10000)
    assert window.editor.editing_enabled and dlg.run_button.text() == "Run"
    assert "out of memory" in dlg.status.text()
    dlg.close()


def test_a_sweep_draws_each_run_once(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0059: every run redrew all earlier runs (the window slowed down with the square of the runs)."""
    import nervus.gui.views.sweep_dialog as sd

    monkeypatch.setattr(sd, "MAX_DRAWN", 12)
    window.files.open(EXAMPLES / "mass_spring_damper_pid.nervus")
    window.diagram_model.root.settings.stop_time = 0.5
    dlg = window.show_sweep()
    dlg.mode.setCurrentText(sd.MONTE_CARLO)
    dlg.add_parameter("Kp", "uniform(30, 50)")
    dlg.runs.setValue(20)
    redraws: list[int] = []
    real = dlg._plot_traces
    monkeypatch.setattr(dlg, "_plot_traces", lambda: redraws.append(1) or real())
    assert dlg.start()
    qtbot.waitUntil(lambda: dlg.table is not None, timeout=60000)
    errors = [row.get("error") for row in dlg.table.rows if row.get("error")]
    assert len(dlg.traces) == 20 and len(redraws) <= 2, errors
    assert len(dlg.signal_plot.getPlotItem().listDataItems()) == 12  # the first MAX_DRAWN runs
    assert "first 12 runs" in dlg.status.text()
    dlg.close()


def test_a_double_click_adds_one_point(window) -> None:  # type: ignore[no-untyped-def]
    """F-0061: the double-click handler was connected again on every rebuild: one double-click, many points."""
    from nervus.gui.views.signal_editor import SignalEditor

    ed = window.editor
    block = ed.add_block("sources.signal_builder", QPointF(0, 0))
    dlg = SignalEditor(block, ed)
    dlg.add_signal("u2")
    dlg.rebuild()
    dlg.rebuild()
    before = len(dlg.signal(0).times)

    class DoubleClick:
        def double(self) -> bool:
            return True

        def scenePos(self):  # type: ignore[no-untyped-def]  # noqa: N802
            return dlg.points[0].getViewBox().sceneBoundingRect().center()

        def accept(self) -> None:
            pass

    dlg.plots.scene().sigMouseClicked.emit(DoubleClick())
    assert len(dlg.signal(0).times) == before + 1
    dlg.close()


def test_text_written_under_the_chart_note_is_read(window) -> None:  # type: ignore[no-untyped-def]
    """F-0062: a chart typed under the 'not valid yet' note in the Text tab was dropped."""
    window.files.open(EXAMPLES / "gear_shift.nervus")
    block = next(x for _p, x in window.diagram_model.root.walk() if x.name == "shift_logic")
    good = str(block.params["definition"])
    ed = window.open_chart_editor(block)
    ed.scene.clearSelection()
    ed.transition_items[0].setSelected(True)
    ed._set_transition_field("guard", "nonsense > 1")  # not valid: the Text tab shows only the note
    ed.tabs.setCurrentIndex(1)
    assert ed.text.toPlainText().startswith("# The chart is not valid yet")
    ed.text.setPlainText(ed.text.toPlainText() + good)  # the user writes the chart under the note
    assert ed.apply()
    assert parse_spec(str(block.params["definition"])) == parse_spec(good)
    ed.close()


def parse_spec(text: str):  # type: ignore[no-untyped-def]
    from nervus.blocks.chart import parse_chart

    spec = parse_chart(text)
    return sorted(s.name for s in spec.states), len(spec.transitions)


def test_the_dbc_editor_keeps_its_tables_right(qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0063 and F-0064: a stale signal table after removing a message; edits lost when leaving an invalid one."""
    from nervus.can import CanMessage, CanSignal
    from nervus.gui.views.dbc_editor import DbcEditor

    a = CanMessage("A", 0x100, 8, (CanSignal("a_sig", 0, 8, True, False, 1.0, 0.0),))
    b = CanMessage("B", 0x200, 8, (CanSignal("b_sig", 0, 8, True, False, 1.0, 0.0),))
    d = DbcEditor([a, b])
    qtbot.addWidget(d)
    d.msg_table.setCurrentCell(0, 0)
    d.remove_message()
    assert d._current == 0 and d.sig_table.item(0, 0).text() == "b_sig"

    d = DbcEditor([a, b])
    qtbot.addWidget(d)
    d.sig_table.item(0, 0).setText("renamed")
    d.msg_table.item(0, 2).setText("x")  # not a number
    d.msg_table.setCurrentCell(1, 0)
    assert d.msg_table.currentRow() == 0 and d.sig_table.item(0, 0).text() == "renamed"  # stays, to be fixed
    assert "must be numbers" in d.message.text()
    d.msg_table.item(0, 2).setText("8")
    d.msg_table.setCurrentCell(1, 0)
    assert d.messages[0].signals[0].name == "renamed" and d.sig_table.item(0, 0).text() == "b_sig"


def test_opening_a_can_log_is_bounded_and_says_what_failed(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0065: an unreadable log failed silently; a long one was read whole on the GUI thread."""
    import can
    from PySide6.QtWidgets import QFileDialog

    import nervus.gui.views.can_reverse_panel as rp

    log = tmp_path / "drive.asc"
    with can.ASCWriter(str(log)) as w:
        for k in range(10):
            w.on_message_received(can.Message(timestamp=k * 0.01, arbitration_id=0x100, data=[k] * 8,
                                              is_extended_id=False))  # fmt: skip
    monitor = window.show_can_monitor()
    panel = monitor.reverse
    monkeypatch.setattr(rp, "MAX_FRAMES", 4)
    assert panel.load(str(log)) == 4 and "first 4 frames" in panel.info.text()
    bad = tmp_path / "broken.blf"
    bad.write_bytes(b"not a log")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a, **_k: (str(bad), ""))
    panel._open()
    assert "Could not read broken.blf" in panel.info.text()
    monitor.close()


def test_tuned_gains_only_go_to_what_they_were_tuned_for(window) -> None:  # type: ignore[no-untyped-def]
    """F-0066: Apply wrote the last tuning to whichever controller and form were chosen now."""
    window.files.open(EXAMPLES / "throttle_pi.nervus")
    ws = window.diagram_model.root.workspace
    before = (ws["Kp"], ws["Ki"])
    dlg = window.show_analysis()
    assert dlg.tune() is not None and dlg.pid_apply.isEnabled()
    dlg.pid_form.setCurrentText("PID")  # tuned as PI
    assert not dlg.pid_apply.isEnabled() and not dlg.apply_gains()
    assert (ws["Kp"], ws["Ki"]) == before
    dlg.pid_form.setCurrentText("PI")
    assert dlg.pid_apply.isEnabled() and dlg.apply_gains()
    dlg.close()


def test_saving_generated_code_says_when_it_cannot(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0067: a folder that cannot be written failed silently."""
    from PySide6.QtWidgets import QFileDialog

    ed = window.editor
    u = ed.add_block("ports.inport", QPointF(0, 0))
    z = ed.add_block("discrete.zero_order_hold", QPointF(150, 0), sample_time=0.01)
    y = ed.add_block("ports.outport", QPointF(300, 0))
    ed.connect_ports(u, 0, z, 0)
    ed.connect_ports(z, 0, y, 0)
    dlg = window.generate_code()
    assert dlg is not None

    def refuse(*_a, **_k):  # type: ignore[no-untyped-def]
        raise PermissionError("read-only folder")

    monkeypatch.setattr(dlg.controller, "save", refuse)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_a, **_k: str(tmp_path))
    dlg._save()
    assert "Could not save" in dlg.sil_label.text() and "read-only" in dlg.sil_label.text()
    assert not dlg.report_button.isEnabled()
    dlg.close()


# ---------------------------------------------------------------- F-0068 to F-0078


def test_the_live_map_hears_of_failed_tiles_in_the_gui_thread(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """F-0068: a lambda on the tile thread's signal touched the status label from that thread (as in F-0057);
    F-0069: tiles left behind while following the car were kept for the whole drive."""
    import threading

    from PySide6.QtWidgets import QGraphicsPixmapItem

    dlg = window.show_obd()
    m = dlg.live_map
    m.background.setChecked(False)
    threads: list[str] = []
    real = m.status.setText
    m.status.setText = lambda text: threads.append(threading.current_thread().name) or real(text)
    worker = threading.Thread(target=m.loader.failed.emit, name="map-tiles")
    worker.start()
    worker.join()
    qtbot.waitUntil(lambda: bool(threads), timeout=5000)
    assert threads == [threading.main_thread().name] and "could not be loaded" in m.status.text()
    # tiles far from the view are dropped
    m.add(59.33, 18.06)
    m.redraw()
    m.fetch = lambda *_a: None
    m.background.blockSignals(True)
    m.background.setChecked(True)
    m.background.blockSignals(False)
    m.load_tiles()
    for k in range(200):  # tiles the car passed long ago, at this zoom
        item = QGraphicsPixmapItem()
        m.plot.addItem(item, ignoreBounds=True)
        m._tiles[(m._zoom, 10**6 + k, 10**6)] = item
    m.load_tiles()
    assert not any(key[1] >= 10**6 for key in m._tiles)
    m.background.setChecked(False)
    dlg.close()


def test_the_operating_map_writes_only_a_mean(window) -> None:  # type: ignore[no-untyped-def]
    """F-0070: 'Write into the Calibration map' wrote the time spent or the sample count when shown."""
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    dlg = insp.operating_map()
    dlg.stat.setCurrentIndex(dlg.stat.findData("time"))
    assert not dlg.to_cal.isEnabled() and not dlg.write_to_calibration()
    assert "Only the mean" in dlg.message.text()
    dlg.stat.setCurrentIndex(dlg.stat.findData("mean"))
    assert dlg.to_cal.isEnabled()
    dlg.xb.setText("3000, 1000")  # not going up: the old table must not be written
    dlg.compute()
    assert dlg.values.size == 0 and not dlg.to_cal.isEnabled() and not dlg.write_to_calibration()
    dlg.close()


def test_board_build_and_flash_run_in_the_background(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0071: building and flashing froze the window, and a missing flasher was not caught."""
    import subprocess

    import nervus.gui.views.board_dialog as bd

    calls: list[str] = []

    def background(text, work):  # type: ignore[no-untyped-def]
        calls.append(text)
        return work()

    monkeypatch.setattr(bd, "in_background", background)
    monkeypatch.setattr(bd, "create_project", lambda *_a, **_k: tmp_path)
    monkeypatch.setattr(bd, "build", lambda *_a: subprocess.CompletedProcess([], 0, "built", ""))
    monkeypatch.setattr(bd, "fill_a2l_addresses", lambda _out: tmp_path / "x.a2l")

    def no_flasher(*_a):  # type: ignore[no-untyped-def]
        raise FileNotFoundError("st-flash not found")

    monkeypatch.setattr(bd, "flash", no_flasher)
    dlg = bd.BoardDialog(window.diagram_model.root, window)
    dlg.flash()
    assert len(calls) == 2  # the build and the flashing
    assert "Could not flash: st-flash not found" in dlg.output.toPlainText()
    dlg.close()


def test_dropping_a_signal_keeps_empty_plots_that_were_empty(window) -> None:  # type: ignore[no-untyped-def]
    """F-0072: dropping a signal deleted every empty plot, also new ones and ones holding notes."""
    from nervus.examples import examples_dir
    from nervus.inspector_project import Note, Plot

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"], ["Engine RPM"]])
    insp.project.plots.append(Plot())  # just added, to fill next
    insp.project.plots.append(Plot(notes=[Note(10.0, 1.0, "look here")]))
    insp.drop_signals(["Engine RPM"], 0)  # moved: its old plot is now empty and goes
    plots = insp.project.plots
    assert len(plots) == 3 and plots[0].signals == ["Speed (OBD)", "Engine RPM"]
    assert plots[1].signals == [] and plots[2].notes[0].text == "look here"


def test_the_dashboard_follows_a_shifted_run(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """F-0073: the dashboard looked values up in the run's own time, not the shown (shifted) time."""
    import numpy as np

    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"]])
    dash = insp.dashboard_panel()
    run = insp.checked_runs()[0]
    insp.shift_run(run.label, 5.0)
    shown: list[dict[str, float]] = []
    monkeypatch.setattr(dash, "set_values", lambda values: shown.append(dict(values)))
    insp.move_cursor_to(60.0)
    insp._update_dashboard()
    raw = np.asarray(run.result.t, dtype=float)
    expected = float(np.interp(55.0, raw[np.isfinite(insp.values(run, "Speed (OBD)"))],
                               insp.values(run, "Speed (OBD)")[np.isfinite(insp.values(run, "Speed (OBD)"))]))  # fmt: skip
    assert shown and shown[-1]["Speed (OBD)"] == pytest.approx(expected, abs=1.0)


def test_theme_images_are_in_a_folder_of_the_user(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """F-0074: the theme's images went to a fixed folder in the shared temp folder, and were written through a
    link put there."""
    import tempfile

    from nervus.gui.theme import LIGHT, _assets

    paths = _assets(LIGHT)
    folder = Path(paths["down"]).parent
    assert not folder.is_relative_to(Path(tempfile.gettempdir()) / "nervus-theme-light")
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    link = folder / "down.svg"
    link.unlink()
    link.symlink_to(victim)
    _assets(LIGHT)
    assert victim.read_text() == "keep me" and not link.is_symlink() and "<svg" in link.read_text()


def test_a_video_is_not_exported_onto_itself(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """F-0075: exporting onto the source file destroyed the original video."""
    from nervus.gui.views.video_export import export_video

    video = tmp_path / "drive.mp4"
    video.write_bytes(b"not really a video")
    with pytest.raises(OSError, match="onto itself"):
        export_video(video, tmp_path / "." / "drive.mp4", 0.0, 1.0, 0.0, None)
    assert video.read_bytes() == b"not really a video"


def test_example_fixes() -> None:
    """F-0076: the throttle's feed-forward has the spring preload; F-0077: the traction text has this tyre's peak;
    F-0078: the injector model's fuel integrator is named for grams."""
    import importlib.util

    def example(name: str):  # type: ignore[no-untyped-def]
        spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    ecu = example("electronic_throttle").build().block("ECU").system
    assert "spring_preload" in str(ecu.block("preload_ff").param_source("bias"))
    assert "18 %" in (example("traction_control").__doc__ or "")
    names = {b.name for b in example("injector_driver").build().blocks}
    assert "injected_g" in names and "fuel_mg" not in names
