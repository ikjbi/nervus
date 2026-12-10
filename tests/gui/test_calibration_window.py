"""The Calibration window against the virtual ECU of the throttle example."""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QTableWidgetSelectionRange

from nervus.codegen.sil import find_compiler

pytestmark = pytest.mark.skipif(find_compiler() is None, reason="needs a C compiler")


def test_measure_calibrate_and_record(window, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    assert cal.a2l is not None and "ECU_P.Kp" in cal.a2l.characteristics
    cal.watch(["ECU_B.error", "ECU_B.throttle_pi"])
    assert cal.daq  # 8-byte doubles over UDP fit in a DAQ packet
    cal.record_btn.setChecked(True)
    qtbot.waitUntil(lambda: len(cal.data.get("ECU_B.error", ([], []))[0]) > 5, timeout=3000)
    cal.show_characteristic("ECU_P.Kp")
    assert cal.editor.item(0, 0).text() == "1.5"
    cal.write_value("ECU_P.Kp", 0, 0, 2.5)
    assert cal.editor.item(0, 0).text() == "2.5" and "ECU_P.Kp: 1.5 → 2.5" in cal.log[-1]
    cal.page.setCurrentIndex(1)  # the reference page: the original value
    assert cal.editor.item(0, 0).text() == "1.5"
    warnings = []
    monkeypatch.setattr("nervus.gui.views.calibration.QMessageBox.warning", lambda *a: warnings.append(a))
    cal.write_value("ECU_P.Kp", 0, 0, 3.0)
    assert warnings and "write protected" in str(warnings[-1])
    cal.page.setCurrentIndex(0)
    assert cal.editor.item(0, 0).text() == "2.5"
    cal.editor.item(0, 0).setText("1e13")  # outside the limits of the A2L file: refused
    assert "outside the allowed range" in str(warnings[-1])
    monkeypatch.setattr("nervus.gui.views.calibration.QFileDialog.getSaveFileName", lambda *a, **k: ("", ""))
    cal.record_btn.setChecked(False)
    assert "ECU_B.error" in cal.last_recording.names()
    assert window.sim_model.runs[-1].label.startswith("ECU recording")
    # a triggered recording stops by itself, and the dashboard shows the measurements
    cal.start_when.setText("{ECU_B.error} > -1e9")
    cal.stop_when.setText("t > 0")
    cal.after.setValue(0.3)
    cal.record_btn.setChecked(True)
    qtbot.waitUntil(lambda: not cal.record_btn.isChecked(), timeout=5000)
    assert "Recording stopped" in cal.status.text()
    assert cal.last_recording.t[0] == 0.0 and cal.last_recording.start_of_day is not None
    cal.dashboard.suggest()
    assert [i.signal for i in cal.dashboard.dashboard.instruments] == ["ECU_B.error", "ECU_B.throttle_pi"]
    qtbot.waitUntil(lambda: cal.dashboard.widgets[0].value is not None, timeout=3000)
    cal.start_when.setText("{nothing} > 1")
    cal.record_btn.setChecked(True)
    assert not cal.record_btn.isChecked() and "nothing" in cal.status.text()
    cal.disconnect_ecu()
    assert cal.vecu is None and cal.master is None


def test_board_dialog_creates_and_builds_a_host_project(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import shutil

    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    dlg = window.show_board_project()
    dlg.board.setCurrentIndex(dlg.board.findData("host"))
    dlg.folder.setText(str(tmp_path / "board"))
    assert dlg.make_project() is not None and (tmp_path / "board" / "main.c").exists()
    if shutil.which("make"):
        assert dlg.build(), dlg.output.toPlainText()
        assert "A2L file with the program's addresses" in dlg.output.toPlainText()
    dlg.close()


def test_save_and_load_a_data_set(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus import load
    from nervus.datasets import read_dcm

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        assert cal.save_set_btn.isEnabled()
        n = cal.save_data_set(str(tmp_path / "ecu.dcm"))
        saved = read_dcm(tmp_path / "ecu.dcm")
        assert n == len(saved) and saved["ECU_P.Kp"].values == 1.5
        text = (tmp_path / "ecu.dcm").read_text(encoding="latin-1").replace("WERT 1.5", "WERT 2.0", 1)
        (tmp_path / "tuned.dcm").write_text(text, encoding="latin-1")
        monkeypatch.setattr("nervus.gui.views.calibration.QMessageBox.question",
                            lambda *a: __import__("PySide6.QtWidgets").QtWidgets.QMessageBox.StandardButton.Yes)  # fmt: skip
        res = cal.load_data_set(str(tmp_path / "tuned.dcm"))
        assert res is not None and res.written == ["ECU_P.Kp"]
        assert cal.data_set()["ECU_P.Kp"].values == 2.0 and "ECU_P.Kp: from tuned.dcm" in cal.log[-1]
        infos = []
        monkeypatch.setattr("nervus.gui.views.calibration.QMessageBox.information", lambda *a: infos.append(a))
        assert cal.load_data_set(str(tmp_path / "tuned.dcm")) is None and infos  # nothing differs now
    finally:
        cal.disconnect_ecu()
    assert not cal.load_set_btn.isEnabled()


def test_a_map_in_3d_and_a_data_set(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QPointF

    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal.watched = ["ECU_B.tps_deg"]  # from another ECU: forgotten when connecting (it used to fail)
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    c = cal.a2l.characteristics["ECU_P.advance_map"]
    assert c.type == "MAP" and c.unit == "°" and set(cal.a2l.axis_pts) == {"ECU_P.rpm_axis", "ECU_P.load_axis"}
    cal.show_characteristic("ECU_P.advance_map")
    assert (cal.editor.rowCount(), cal.editor.columnCount()) == (6, 4) and cal.editor_views.isTabVisible(1)
    s = cal.surface
    assert s.z.shape == (6, 4) and s.grid_x[-1] == 6000 and s.names[:2] == ("ECU_B.rpm [rpm]", "ECU_B.load_pct [%]")
    cal.editor.setCurrentCell(3, 1)
    assert s.selected == (3, 1)
    s.resize(500, 360)
    s.grab()
    i, j = 1, 2  # a click on a point selects its cell in the table
    point = s._points[i * 4 + j]
    assert s.click(QPointF(float(point[0]), float(point[1]))) == (i, j)
    assert (cal.editor.currentRow(), cal.editor.currentColumn()) == (i, j)
    s.turn(30, 10)
    assert s.azimuth == -5 and s.elevation == 40
    cal.write_value("ECU_P.advance_map", 3, 1, 30.0)
    assert s.z[3, 1] == 30.0
    assert cal.save_data_set(str(tmp_path / "ign.dcm")) == 8
    text = (tmp_path / "ign.dcm").read_text(encoding="latin-1")  # DCM files are Latin-1
    assert "KENNFELD ECU_P.advance_map 6 4" in text and "STUETZSTELLENVERTEILUNG ECU_P.rpm_axis 6" in text
    cal.show_characteristic("ECU_P.knock_step")
    assert not cal.editor_views.isTabVisible(1)
    cal.disconnect_ecu()


def test_save_and_open_an_experiment_and_script_the_ecu(window, qtbot, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus import load
    from nervus.experiment import Experiment

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    cal.watch(["ECU_B.error"])
    cal.dashboard.suggest()
    cal.start_when.setText("{ECU_B.error} > 1")
    cal.show_characteristic("ECU_P.Kp")
    # scripting, as in the console: calibration().read(...)
    assert cal.read("ECU_P.Kp") == 1.5
    cal.write("ECU_P.Kp", 2.0)
    assert cal.read("ECU_P.Kp") == 2.0
    qtbot.waitUntil(lambda: cal.value("ECU_B.error") is not None, timeout=3000)
    assert cal.value("nothing") is None
    cal.watch(["ECU_B.error", "ECU_B.throttle_pi"])
    cal.values.cellWidget(1, 3).setCurrentIndex(3)  # every 10th cycle
    assert cal.rates == {"ECU_B.throttle_pi": 10} and "every 10th" in cal.status.text()
    qtbot.waitUntil(lambda: len(cal.data.get("ECU_B.error", ([], []))[0]) > 40, timeout=5000)
    fast, slow = (len(cal.data.get(n, ([], []))[0]) for n in ("ECU_B.error", "ECU_B.throttle_pi"))
    assert 0 < slow < fast / 4  # a tenth as many (a few cycles either way)
    path = cal.experiment().save(tmp_path / "bench")
    cal.disconnect_ecu()
    cal.watched = []
    cal.start_when.setText("")
    cal.dashboard.set_dashboard(type(cal.dashboard.dashboard)())
    exp = Experiment.load(path)
    exp.seed_key = str(tmp_path / "key.py")  # named, but not run unless the user agrees
    (tmp_path / "key.py").write_text("raise SystemExit('must not run')\n", encoding="utf-8")
    cal.apply_experiment(exp, load_seed_key_file=False)
    assert cal.seed_key is None and cal.start_when.text() == "{ECU_B.error} > 1"
    assert [i.signal for i in cal.dashboard.dashboard.instruments] == ["ECU_B.error"]
    assert cal.connect_ecu()
    assert cal.watched == ["ECU_B.error", "ECU_B.throttle_pi"] and cal.rates == {"ECU_B.throttle_pi": 10}
    assert cal.current is not None and cal.current.name == "ECU_P.Kp"
    assert window.console.namespace["calibration"]() is cal  # the console's shortcut to this window
    with pytest.raises(RuntimeError, match="not connected"):
        cal.disconnect_ecu()
        cal.read("ECU_P.Kp")


def test_writes_are_locked_and_large_steps_asked_about(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu() and cal.allow_writes.isChecked()  # the virtual ECU of a model: writable
    cal.allow_writes.setChecked(False)  # as for a real ECU
    with pytest.raises(PermissionError, match="Writes are off"):
        cal.write("ECU_P.Kp", 2.0)
    assert cal.read("ECU_P.Kp") == 1.5 and "refused" in cal.log[-1]
    cal.save_data_set(str(tmp_path / "now.dcm"))
    assert cal.load_data_set(str(tmp_path / "now.dcm"), confirm=False) is None
    cal.allow_writes.setChecked(True)
    kp = cal.a2l.characteristics["ECU_P.Kp"]
    kp.lower, kp.upper = 0.0, 10.0  # limits as a real A2L file has them
    cal.write("ECU_P.Kp", 3.0)  # a step of 15 % of the range: written
    with pytest.raises(PermissionError, match="step of 55%"):
        cal.write("ECU_P.Kp", 8.5)
    asked = []
    monkeypatch.setattr("nervus.gui.views.calibration.QMessageBox.question",
                        lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.No)  # fmt: skip
    assert not cal.write_value("ECU_P.Kp", 0, 0, 8.5) and asked and cal.read("ECU_P.Kp") == 3.0
    cal.write("ECU_P.Kp", 8.5, force=True)
    assert cal.read("ECU_P.Kp") == 8.5
    cal.disconnect_ecu()


def test_operating_point_and_editing_several_cells(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        name = "ECU_P.advance_map"
        cal.show_characteristic(name)
        # the A2L file names where the map is read: those are measured, and mark the operating point
        assert cal.operating_inputs == ["ECU_B.rpm", "ECU_B.load_pct"]
        assert {"ECU_B.rpm", "ECU_B.load_pct"} <= set(cal.watched)
        rpm_axis, load_axis = cal.shown_axes
        frac = cal.show_operating_point({"ECU_B.rpm": (rpm_axis[2] + rpm_axis[3]) / 2, "ECU_B.load_pct": load_axis[1]})
        assert frac == pytest.approx((2.5, 1.0))
        assert cal.surface.operating == pytest.approx((2.5, 1.0)) and "Operating point" in cal.op_label.text()
        cal.show_operating_point({"ECU_B.rpm": rpm_axis[0], "ECU_B.load_pct": load_axis[0]})
        assert len(cal.surface.trail) == 1  # the point before
        m = cal.values
        qtbot.waitUntil(lambda: cal.value("ECU_B.rpm") is not None, timeout=3000)  # measured live
        assert m.rowCount() >= 2
        # several cells at once: set, interpolate, smooth; undo; copy and paste
        before = [list(r) for r in cal.shown_values]
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(0, 0, 1, 1), True)
        assert cal.selected_cells() == [(0, 0), (0, 1), (1, 0), (1, 1)]
        assert cal.edit_selection("add", 1.0)
        assert [cal.shown_values[r][c] for r, c in cal.selected_cells()] == [
            before[r][c] + 1 for r, c in ((0, 0), (0, 1), (1, 0), (1, 1))
        ]
        font = cal.editor.item(0, 0).font()
        assert font.bold() and "was" in cal.editor.item(0, 0).toolTip()  # changed this session
        assert cal.undo()
        assert cal.shown_values == before and not cal.editor.item(0, 0).font().bold()
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(0, 0, 0, 3), True)  # the first row
        assert cal.edit_selection("interpolate")
        row = cal.shown_values[0]
        assert row[1] == pytest.approx(row[0] + (row[3] - row[0]) / 3) and row[2] == pytest.approx(
            row[0] + 2 * (row[3] - row[0]) / 3
        )
        assert cal.edit_selection("set", 1e13) is False  # outside the A2L limits: refused
        assert "outside the allowed range" in cal.status.text()
        text = cal.copy_selection()
        assert text.count("\t") == 3
        cal.editor.setCurrentCell(5, 0)
        cal.editor.clearSelection()
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(5, 0, 5, 0), True)
        assert cal.paste("10\t11\n")
        assert cal.shown_values[5][:2] == [10.0, 11.0]
        assert cal.undo() and cal.undo() and cal.shown_values == before
        assert not cal.undo_btn.isEnabled()
        cal.allow_writes.setChecked(False)
        assert not cal.edit_selection("smooth")  # writes are off
        cal.allow_writes.setChecked(True)
        cal.editor.setRangeSelected(QTableWidgetSelectionRange(1, 1, 2, 2), True)
        assert cal.edit_selection("smooth")
    finally:
        cal.disconnect_ecu()


def test_operating_map_from_a_log_into_a_calibration_map(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from nervus import load
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    dlg = insp.operating_map()
    assert (dlg.x_box.currentText(), dlg.y_box.currentText()) == ("Engine RPM", "Engine Load")
    dlg.stat.setCurrentIndex(dlg.stat.findData("share"))
    assert np.nansum(dlg.values) == pytest.approx(100.0)
    dlg.z_box.setCurrentText("Throttle Position(Manifold)")
    dlg.stat.setCurrentIndex(dlg.stat.findData("mean"))
    assert np.isfinite(dlg.values).any() and "\t" in dlg.copy()
    # into the ignition advance map of the virtual ECU, on its axes
    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        cal.show_characteristic("ECU_P.advance_map")
        before = np.asarray(cal.shown_values)
        assert not dlg.write_to_calibration()  # other breakpoints: refused
        assert dlg.axes_from_calibration() and dlg.values.shape == before.shape
        assert dlg.write_to_calibration(force=True)
        after = np.asarray(cal.shown_values)
        reached = np.isfinite(dlg.values)
        assert np.allclose(after[reached], dlg.values[reached]) and np.array_equal(after[~reached], before[~reached])
        assert cal.undo() and np.array_equal(np.asarray(cal.shown_values), before)
    finally:
        cal.disconnect_ecu()


def test_offline_calibration_of_a_memory_image(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The virtual ECU's memory as an image file, edited without an ECU, saved and read back."""
    from nervus import load
    from nervus.datasets import MemoryImage, from_image
    from nervus.gui.views.calibration import OFFLINE

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    a2l_path = cal.vecu.a2l_path
    c = cal.a2l.characteristics["ECU_P.advance_map"]
    image = MemoryImage([(c.address, cal.master.upload(c.address, c.size(cal.a2l)))])
    for ap in cal.a2l.axis_pts.values():
        image.write(ap.address, cal.master.upload(ap.address, ap.size(cal.a2l)), extend=True)
    image.save(tmp_path / "ecu.hex")
    cal.disconnect_ecu()
    cal.load_a2l(a2l_path)
    cal.target.setCurrentText(OFFLINE)
    cal.address.setText(str(tmp_path / "ecu.hex"))
    assert cal.connect_ecu() and "Offline" in cal.status.text() and cal.allow_writes.isChecked()
    cal.show_characteristic("ECU_P.advance_map")
    assert cal.write_value("ECU_P.advance_map", 2, 1, 33.0, force=True)
    out = cal.save_image(str(tmp_path / "tuned.s19"))
    tuned = from_image(MemoryImage.load(out), cal.a2l, ["ECU_P.advance_map"])
    assert tuned["ECU_P.advance_map"].values[2][1] == 33.0
    cal.disconnect_ecu()


def test_calibration_over_ccp(window) -> None:  # type: ignore[no-untyped-def]
    """The virtual ECU's memory behind a simulated CCP ECU on a virtual bus: read and write a map over CCP."""
    can = pytest.importorskip("can")
    from nervus import load
    from nervus.ccp import CcpSlave
    from nervus.datasets import MemoryImage
    from nervus.gui.views.calibration import CCP

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "ignition_knock.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    a2l_path = cal.vecu.a2l_path
    c = cal.a2l.characteristics["ECU_P.advance_map"]
    image = MemoryImage([(c.address, cal.master.upload(c.address, c.size(cal.a2l)))])
    for ap in cal.a2l.axis_pts.values():
        image.write(ap.address, cal.master.upload(ap.address, ap.size(cal.a2l)), extend=True)
    m = cal.a2l.measurements["ECU_B.rpm"]  # a double: 8 bytes
    image.write(m.address, cal.master.upload(m.address, m.size()), extend=True)
    cal.disconnect_ecu()
    ecu_bus = can.Bus(interface="virtual", channel="ccp_window")
    slave = CcpSlave(ecu_bus, image)
    try:
        cal.load_a2l(a2l_path)
        cal.target.setCurrentText(CCP)
        cal.address.setText("virtual:ccp_window:500000:0x7F0:0x7F1")
        assert cal.connect_ecu()
        cal.allow_writes.setChecked(True)
        cal.show_characteristic("ECU_P.advance_map")
        before = image.read(c.address, c.size(cal.a2l))
        assert cal.write_value("ECU_P.advance_map", 2, 1, 33.0, force=True)
        assert image.read(c.address, c.size(cal.a2l)) != before
        cal.watch([m.name])  # 8 bytes do not fit in a CCP packet (7): polled instead, and the status says why
        assert not cal.daq and "do not fit in a CCP packet" in cal.status.text()
        cal._acquire()
        assert len(cal.data[m.name][1]) == 1
        cal.disconnect_ecu()
    finally:
        slave.close()
        ecu_bus.shutdown()


def test_variants_and_virtual_measurements(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import struct

    from nervus.datasets import MemoryImage
    from nervus.examples import examples_dir
    from nervus.gui.views.calibration import OFFLINE

    (tmp_path / "ecu.a2l").write_text((examples_dir() / "data" / "variants.a2l").read_text())
    image = MemoryImage([(0x100, struct.pack("<HH", 3000, 200) + bytes(12) + b"\x01"),
                         (0x4000, b"\x00" * 0x300)])  # fmt: skip
    image.save(tmp_path / "ecu.hex")
    cal = window.show_calibration()
    assert cal.load_a2l(str(tmp_path / "ecu.a2l")) and cal.variant_btn.isVisibleTo(cal)
    cal.target.setCurrentText(OFFLINE)
    cal.address.setText(str(tmp_path / "ecu.hex"))
    assert cal.connect_ecu()
    assert cal.read_variant() == {"Gearbox": "Automatic"}  # gearbox_type = 1
    assert cal.set_variant({"Gearbox": "Automatic", "Market": "US"}) == ["idle"]
    assert cal.a2l.characteristics["idle"].address == 0x4200
    assert cal._read_measurement("power") == pytest.approx(3000 * 200 / 9549)
    cal.disconnect_ecu()


def test_remote_control(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json
    import threading
    import urllib.error
    import urllib.request

    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    server = cal.start_remote()
    answers: dict[str, object] = {}

    def call(key: str, method: str, path: str, body: object = None) -> None:  # from the test bench's thread
        req = urllib.request.Request(server.url + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {server.token}"})  # fmt: skip
        try:
            with urllib.request.urlopen(req, timeout=10) as answer:
                answers[key] = json.load(answer)
        except urllib.error.HTTPError as exc:
            answers[key] = (exc.code, json.load(exc))

    def ask(key: str, method: str, path: str, body: object = None) -> object:
        threading.Thread(target=call, args=(key, method, path, body), daemon=True).start()
        qtbot.waitUntil(lambda: key in answers, timeout=5000)  # the window answers on its own thread
        return answers[key]

    try:
        assert ask("status", "GET", "/api/status")["connected"]
        assert "ECU_P.Kp" in ask("names", "GET", "/api/characteristics")
        assert ask("kp", "GET", "/api/characteristics/ECU_P.Kp")["value"] == 1.5
        cal.allow_writes.setChecked(False)
        assert ask("off", "PUT", "/api/characteristics/ECU_P.Kp", {"value": 2.0})[0] == 403
        cal.allow_writes.setChecked(True)
        assert ask("write", "PUT", "/api/characteristics/ECU_P.Kp", {"value": 2.0})["value"] == 2.0
        assert ask("big", "PUT", "/api/characteristics/ECU_P.Kp", {"value": 1e13})[0] == 403  # outside the limits
        assert ask("watch", "PUT", "/api/measurements", {"names": ["ECU_B.error"]})["measured"] == ["ECU_B.error"]
        assert ask("rec", "POST", "/api/recording", {"on": True})["recording"]
        qtbot.waitUntil(lambda: len(cal.data.get("ECU_B.error", ([], []))[0]) > 5, timeout=3000)
        assert isinstance(ask("err", "GET", "/api/measurements/ECU_B.error")["value"], float)
        out = str(tmp_path / "bench.mf4")
        assert ask("stop", "POST", "/api/recording", {"on": False, "path": out})["saved"] == out
        assert Path(out).is_file()
    finally:
        cal.stop_remote()
        cal.disconnect_ecu()


def test_automatic_calibration(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus import load

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        dlg = cal.show_autocal()
        dlg.set_variable(0, "ECU_P.Kp", 0.5, 3.0, 4)
        dlg.response.setCurrentText("ECU_B.error")
        dlg.settle.setValue(0.1)
        dlg.average.setValue(0.2)
        assert dlg.run() and len(dlg.points) == 4 and dlg.results.rowCount() == 4
        assert cal.read("ECU_P.Kp") == 1.5  # put back as it was
        dlg.degree.setValue(2)
        assert dlg.model is not None and dlg.model.n == 4 and "R²" in dlg.model_label.text()
        best = dlg.find_best()
        assert 0.5 <= best["ECU_P.Kp"] <= 3.0 and dlg.write_button.isEnabled()
        assert dlg.write_best() and cal.read("ECU_P.Kp") == pytest.approx(best["ECU_P.Kp"], rel=1e-3)
        dlg.close()
    finally:
        cal.disconnect_ecu()


def test_programming_the_flash_over_xcp(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from nervus.datasets import MemoryImage
    from nervus.xcp import DirectTransport, Memory, Region, XcpMaster, XcpServer

    flash = bytearray(b"\0" * 64)
    memory = Memory([Region(0x8000, 64, lambda: bytes(flash),
                            lambda off, data: flash.__setitem__(slice(off, off + len(data)), data))])  # fmt: skip
    server = XcpServer(memory, flash_regions=[(0x8000, 64)])
    image = MemoryImage([(0x8000, b"NEW SOFTWARE v2"), (0x8030, b"\x01\x02\x03")]).save(tmp_path / "new.hex")
    cal = window.show_calibration()
    told: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    assert cal.program_flash(str(image), confirm=False) is None and "over XCP first" in told[0]
    cal.master = XcpMaster(DirectTransport(server))
    cal.master.connect()
    cal.allow_writes.setChecked(False)
    assert cal.program_flash(str(image), confirm=False) is None and "Allow writes" in cal.status.text()
    assert flash == bytearray(64)  # not touched
    cal.allow_writes.setChecked(True)
    crcs = cal.program_flash(str(image), confirm=False)
    assert crcs is not None and [a for a, _c in crcs] == [0x8000, 0x8030]
    assert flash[:15] == b"NEW SOFTWARE v2" and flash[0x30:0x33] == b"\x01\x02\x03"
    assert cal.master is None and server.restarts == 1 and "started again" in cal.status.text()
    assert "programmed new.hex" in cal.log[-1]


def test_the_calibration_history(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Every write is in the history (who, why, old and new, from where), kept in a file per A2L file; a saved
    data set carries it; going back to before a change writes the old values again."""
    from nervus import load
    from nervus.cal_history import ChangeHistory
    from nervus.datasets import read_dcm

    window.diagram_model.set_diagram(load(Path(__file__).parents[2] / "examples" / "throttle_ecu.nervus"))
    cal = window.show_calibration()
    cal.history_folder = tmp_path
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    assert cal.connect_ecu()
    try:
        cal.who.setText("anna")
        cal.why.setText("faster response on the bench")
        assert cal.write_value("ECU_P.Kp", 0, 0, 2.0)
        cal.why.setText("too much overshoot")
        assert cal.write_value("ECU_P.Kp", 0, 0, 1.8)
        first, second = cal.history.of("ECU_P.Kp")
        assert (first.old, first.new, first.who, first.why, first.source) == ([1.5], [2.0], "anna",
                                                                                "faster response on the bench", "editor")  # fmt: skip
        assert second.summary() == "ECU_P.Kp: 2 → 1.8"
        assert cal.history.path is not None and cal.history.path.parent == tmp_path
        assert len(ChangeHistory(cal.history.path)) == 2, "kept in the file at once"

        cal.save_data_set(str(tmp_path / "ecu.dcm"))
        text = (tmp_path / "ecu.dcm").read_text(encoding="latin-1")
        assert "Changes:" in text and "too much overshoot" in text
        assert read_dcm(tmp_path / "ecu.dcm")["ECU_P.Kp"].values == pytest.approx(1.8)  # still a data set

        dlg = cal.show_history()
        assert dlg.table.rowCount() == 2 and dlg.table.item(0, 3).text() == "too much overshoot"  # newest first
        dlg.filter.setText("faster")
        assert dlg.table.rowCount() == 1
        dlg.filter.clear()
        assert dlg.go_back(1, confirm=False) == ["ECU_P.Kp"]  # before the first change: 1.5 again
        assert cal.read("ECU_P.Kp") == pytest.approx(1.5)
        last = cal.history.changes[-1]
        assert last.new == pytest.approx([1.5]) and last.source.startswith("back to before")
        dlg.close()
    finally:
        cal.disconnect_ecu()
