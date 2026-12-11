"""Tools → Record from OBD-II, against a simulated ECU."""

import numpy as np
import pytest
from PySide6.QtCore import Qt

from nervus.obd import Elm327, ObdError
from nervus.obd_sim import CONFIRMED, SimulatedEcu


def test_record_from_simulated_car(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0, "coolant_temp": 85.0}, {"P0171": CONFIRMED})
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    assert set(dlg.chosen_pids()) == {"rpm", "speed", "coolant_temp"}  # engine_load is not supported: unticked
    dlg.duration.setValue(0.3)
    dlg.interval.setValue(0.02)
    assert dlg.start()
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    rec = dlg.recording
    assert len(rec.t) > 3 and np.all(rec["rpm"] == 2000.0)
    assert len(dlg._curves) == 3
    dlg.to_inspector()
    assert window.sim_model.runs[-1].label == "OBD recording"
    dlg.close()


def test_stop_and_bad_port(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    dlg = window.show_obd()
    dlg.port.setCurrentText("/dev/does-not-exist")
    assert not dlg.connect_car()
    assert "does-not-exist" in dlg.status.text() or "pyserial" in dlg.status.text()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))
    dlg.interval.setValue(0.02)
    assert dlg.start()  # until Stop
    qtbot.wait(150)
    dlg.toggle()
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    assert len(dlg.recording.t) >= 1
    dlg.close()


def test_wifi_and_bluetooth_le_sources(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.obd_dialog import BLE, WIFI
    from nervus.obd_link import BleDevice
    from nervus.obd_sim import serve_tcp

    dlg = window.show_obd()
    port, stop = serve_tcp(SimulatedEcu({"rpm": 1200.0, "speed": 30.0}))
    try:
        dlg.source.setCurrentText(WIFI)
        dlg.wifi_address.setText(f"127.0.0.1:{port}")
        assert dlg.connect_car(), dlg.status.text()
        assert "rpm" in dlg.chosen_pids()
    finally:
        stop()
    dlg.source.setCurrentText(BLE)
    dlg.show_devices([BleDevice("vLinker MC-IOS", "5D0C2F7A-1B6E-4C9A-9C1A-2E5B6A7C8D9E", -60)])
    assert dlg._ble_address() == "5D0C2F7A-1B6E-4C9A-9C1A-2E5B6A7C8D9E" and "1 named like" in dlg.status.text()
    dlg.ble_device.setCurrentText("vlinker")
    assert dlg._ble_address() == "vlinker"  # typed: part of a name, found by a scan when connecting
    dlg.close()


def test_a_failed_connect_closes_the_link_and_a_dropped_link_keeps_the_drive(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.obd import PIDS

    closed: list[str] = []

    class Silent(Elm327):
        """Ignition off: the adapter answers, the car does not."""

        def initialize(self) -> set[int]:
            raise ObdError("no answer from the car: is the ignition on and the adapter connected?")

        def close(self) -> None:
            closed.append("silent")

    dlg = window.show_obd()
    assert not dlg.connect_car(Silent(SimulatedEcu()))
    assert closed == ["silent"] and dlg.client is None and "ignition" in dlg.status.text()

    class Dropping(Elm327):
        """The engine is switched off before Stop: the adapter goes away mid-drive."""

        n = 0

        def command(self, cmd, expect=None, patience=0):  # type: ignore[no-untyped-def]
            if cmd.startswith("01") and len(cmd) > 4:  # a sweep: the link goes away after a few
                self.n += 1
                if self.n > 4:
                    raise OSError("Connection reset by peer")
            return super().command(cmd, expect, patience)

        def close(self) -> None:
            closed.append("dropping")

    assert dlg.connect_car(Dropping(SimulatedEcu({"rpm": 900.0, "speed": 20.0})))
    dlg.interval.setValue(0.01)
    assert dlg.start()
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    assert len(dlg.recording.t) >= 4 and dlg.save_button.isEnabled() and "kept" in dlg.status.text()
    assert dlg.recording.unit("rpm") == PIDS["rpm"].unit
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))  # connecting again closes the old link
    assert closed == ["silent", "dropping"]
    dlg.close()


def test_connect_in_background(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.obd_dialog import SIMULATED

    dlg = window.show_obd()
    dlg.source.setCurrentText(SIMULATED)
    from nervus.obd_sim import ecu

    ecu("bg").update({"rpm": 1000.0})
    dlg.ecu_name.setText("bg")
    dlg.connect_in_background()
    assert not dlg.connect_button.isEnabled()  # the window stays responsive meanwhile
    qtbot.waitUntil(lambda: dlg.client is not None, timeout=10000)
    assert dlg.connect_button.isEnabled() and dlg.record_button.isEnabled() and "rpm" in dlg.chosen_pids()
    dlg.close()


def test_closing_while_recording_does_not_hang(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    import time

    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0})))
    dlg.interval.setValue(0.02)
    assert dlg.start()
    qtbot.wait(100)
    t0 = time.monotonic()
    dlg.close()  # stops the recording and waits for it
    assert time.monotonic() - t0 < 5.0  # it used to wait 30 s: the thread's quit was queued behind the wait


def test_dashboard_and_a_triggered_recording(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import threading
    import time

    from nervus.dashboard import Dashboard, Instrument

    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0, "coolant_temp": 80.0})
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    dlg.interval.setValue(0.02)
    # the dashboard: one instrument for each ticked PID, fed with the live values
    dash = dlg.dashboard
    assert [n for n, _u in dash.available] == dlg.chosen_pids()
    dash.suggest()
    assert [i.signal for i in dash.dashboard.instruments] == dlg.chosen_pids() and len(dash.widgets) == 3
    dash.add_instrument(Instrument("rpm", "number", "Engine"))
    dash.move_instrument(3, -1)
    assert dash.dashboard.instruments[2].title == "Engine"
    dash._set_kind(2, "lamp")
    dash.remove_instrument(2)
    dash.columns.setValue(2)
    assert dash.dashboard.columns == 2 and len(dash.widgets) == 3
    dash.dashboard.save(tmp_path / "d.nervdash")
    dash.set_dashboard(Dashboard.load(tmp_path / "d.nervdash"))
    # a bad trigger is refused; a good one keeps only the stretch it describes
    dlg.start_when.setText("oil_temp > 90")
    assert not dlg.start() and "oil_temp" in dlg.status.text()
    dlg.start_when.setText("rpm > 3000")
    dlg.stop_when.setText("rpm < 2000")
    stop = threading.Event()

    def drive() -> None:
        t0 = time.monotonic()
        while not stop.is_set():
            x = time.monotonic() - t0
            car.update({"rpm": 900 + 6000 * x if x < 0.6 else 1500, "speed": 100 * x})
            time.sleep(0.01)

    threading.Thread(target=drive, daemon=True).start()
    try:
        assert dlg.start()
        qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    finally:
        stop.set()
    rec = dlg.recording
    assert rec["rpm"][0] > 3000 and rec["rpm"][-1] < 2000 and rec.t[0] == 0.0
    rpm = next(w for w in dash.widgets if w.instrument.signal == "rpm")
    assert rpm.peak is not None and rpm.peak > 3000
    qtbot.waitUntil(lambda: dash.widgets[0].value is not None, timeout=2000)
    dash.grab()  # paints every instrument
    dash.reset_peaks()
    assert rpm.peak is None
    dlg.close()


def test_manufacturer_pids(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.obd_custom import CustomPid

    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0})
    car.identifiers = {0x1310: bytes([130])}
    gearbox = SimulatedEcu({})
    gearbox.response_id = 0x7E9
    gearbox.identifiers = {0x1E12: bytes([3])}
    car.others = [gearbox]
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    # the editor: a Torque list imported, one PID written by hand, tested against the car
    (tmp_path / "car.csv").write_text("Name,ShortName,ModeAndPID,Equation,Min Value,Max Value,Units,Header\n"
                                      "Oil temperature,oil_t,0x221310,A-40,-40,160,°C,7E0\n", encoding="utf-8")  # fmt: skip
    ed = dlg.edit_custom()
    assert ed.import_file(str(tmp_path / "car.csv")) == 1
    ed._add_row(CustomPid("gear", 0x22, 0x1E12, "A", header="7E1", hi=8))
    assert ed.test(0) == 90.0 and "oil_t = 90" in ed.message.text()
    assert ed.test(1) == 3.0
    ed.table.item(1, 3).setText("A +")  # a broken formula: OK refuses, naming the row
    ed._accept()
    assert ed.isVisible() and "row 2" in ed.message.text()
    ed.table.item(1, 3).setText("A")
    ed._accept()
    assert [p.name for p in dlg.custom] == ["oil_t", "gear"]
    # listed after the standard PIDs (in the accent colour); ticked, recorded like them
    for k in range(dlg.pid_list.count()):
        item = dlg.pid_list.item(k)
        if item.data(0x0100) in ("oil_t", "gear"):
            item.setCheckState(Qt.CheckState.Checked)
    assert {"oil_t", "gear", "rpm"} <= set(dlg.chosen_pids())
    dlg.duration.setValue(0.3)
    dlg.interval.setValue(0.02)
    assert dlg.start()
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    rec = dlg.recording
    assert np.all(rec["oil_t"] == 90.0) and np.all(rec["gear"] == 3.0) and rec.unit("oil_t") == "°C"
    # kept for the next time
    again = window.show_obd()
    assert [p.name for p in again.custom] == ["oil_t", "gear"]
    again.close()
    dlg.close()


def test_codes_and_readiness(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0, "coolant_temp": 85.0}, {"P0302": CONFIRMED})
    car.freeze = {"rpm": 2900.0}
    dlg = window.show_obd()
    panel = dlg.diagnosis
    assert panel.read() is None  # not connected
    assert dlg.connect_car(Elm327(car))
    d = panel.read()
    assert d is not None and d.codes["stored"] == ["P0302"] and d.freeze_code == "P0302"
    text = panel.text.toPlainText()
    assert "Cylinder 2 misfire detected" in text and "stored when P0302 was set" in text and "2900" in text
    assert "inspection" in text and "Monitors" in text
    path = panel.save_report(str(tmp_path / "check"))
    assert path.endswith(".pdf") and (tmp_path / "check.pdf").read_bytes().startswith(b"%PDF")
    dlg.close()


def test_fuel_estimated_from_the_air_flow(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0, "maf": 10.0})
    dlg = window.show_obd()
    ed = dlg.edit_car()
    ed.displacement.setValue(1.4)
    ed.price.setValue(18.0)
    ed.accept()
    assert dlg.car().displacement == 1.4 and dlg.car().price == 18.0
    assert dlg.connect_car(Elm327(car))
    for k in range(dlg.pid_list.count()):
        item = dlg.pid_list.item(k)
        item.setCheckState(
            Qt.CheckState.Checked if item.data(0x0100) in ("rpm", "speed", "maf") else Qt.CheckState.Unchecked
        )
    dlg.duration.setValue(0.3)
    dlg.interval.setValue(0.02)
    assert dlg.start()
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    rec = dlg.recording
    assert rec.unit("fuel_rate_est") == "L/h" and float(rec["fuel_rate_est"][0]) == pytest.approx(3.29, abs=0.05)
    assert "estimated from the air flow" in dlg.status.text()
    assert rec.unit("wheel_power_est") == "kW" and "power at the wheels" in dlg.status.text()
    # at a steady 50 km/h only rolling and air: 1400 kg · 9.81 · 0.012 + ½ · 1.2 · 0.65 · 13.9² ≈ 240 N ≈ 3.3 kW
    assert float(rec["wheel_power_est"][-1]) == pytest.approx(3.3, abs=0.4)
    dlg.close()


def test_clearing_codes(window) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 0.0}, {"P0302": CONFIRMED})
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    assert dlg.diagnosis.clear(confirm=False)
    assert car.clear_requests == 1 and "were cleared" in dlg.diagnosis.text.toPlainText()
    d = dlg.diagnosis.result
    assert d is not None and not d.codes["stored"]
    dlg.close()


def test_record_when_connected_and_open_it(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0})
    dlg = window.show_obd()
    dlg.auto_record.setChecked(True)
    dlg.auto_inspect.setChecked(True)
    dlg.duration.setValue(0.2)
    dlg.interval.setValue(0.02)
    window.sim_model.clear_runs()
    assert dlg.connect_car(Elm327(car)) and dlg.is_recording
    qtbot.waitUntil(lambda: any(r.label == "OBD recording" for r in window.sim_model.runs), timeout=10000)
    again = window.show_obd()
    assert again.auto_record.isChecked() and again.auto_inspect.isChecked()  # kept for the next time
    again.auto_record.setChecked(False)
    again.auto_inspect.setChecked(False)
    again.close()
    dlg.close()


def test_live_map_and_full_screen_dashboard(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.dashboard import Instrument

    dlg = window.show_obd()
    m = dlg.live_map
    m.background.setChecked(False)  # no tiles from the network in tests
    for k in range(5):
        dlg._on_sample(k * 1.0, {"Latitude": 59.33 + k * 1e-4, "Longitude": 18.06, "Vehicle speed": 50.0 + k})
    dlg._on_sample(5.0, {"Latitude": float("nan"), "Longitude": float("nan")})  # no fix: left out
    dlg.views.setCurrentWidget(m)
    assert len(m.xs) == 5 and "5 positions" in m.status.text()
    (x0, x1), _ = m.plot.vb.viewRange()
    assert x0 < m.xs[-1] < x1  # following the car

    board = dlg.dashboard
    board.add_instrument(Instrument("Vehicle speed", "gauge", unit="km/h", lo=0, hi=200, warn=100, alarm=120))
    raised: list[str] = []
    board.alarm_raised.connect(raised.append)
    board.set_values({"Vehicle speed": 130.0})
    board.set_values({"Vehicle speed": 140.0})  # still in alarm: said once
    board.set_values({"Vehicle speed": 60.0})
    board.set_values({"Vehicle speed": 125.0})
    assert raised == ["Vehicle speed", "Vehicle speed"]
    hud = board.show_full_screen(full=False)
    assert len(hud.dashboard_widget.widgets) == 1 and hud.dashboard_widget.widgets[0].value == 125.0
    board.set_values({"Vehicle speed": 70.0})
    assert hud.dashboard_widget.widgets[0].value == 70.0
    hud.close()
    dlg.close()


def test_only_the_values_the_car_reports_are_listed(window) -> None:  # type: ignore[no-untyped-def]
    """Nervus knows the whole standard (some 150 values); after Connect only those the car reports are shown,
    and the search narrows them."""
    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0, "boost": 101.0, "boost_cmd": 101.0, "egt_b1s1": 200.0})
    dlg = window.show_obd()
    assert dlg.pid_list.count() > 140
    assert dlg.connect_car(Elm327(car))
    shown = [dlg.pid_list.item(k).data(256) for k in range(dlg.pid_list.count()) if not dlg.pid_list.item(k).isHidden()]
    assert set(shown) >= {"rpm", "speed", "boost", "boost_cmd", "egt_b1s1"} and "maf" not in shown
    assert "egt_b1s2" not in shown  # its PID is there, but the car says it has no such sensor
    assert "1 more it announces but answers empty" not in dlg.status.text() and "answers empty" in dlg.status.text()
    dlg.pid_filter.setText("boost")
    shown = [dlg.pid_list.item(k).data(256) for k in range(dlg.pid_list.count()) if not dlg.pid_list.item(k).isHidden()]
    assert shown == ["boost_cmd", "boost"]
    dlg.close()


def test_the_pid_finder_and_car_profiles(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Scan a (simulated, made-up) car for manufacturer identifiers, drive, match, keep them as PIDs and in a car
    profile, and open the profile again."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1]))
    import numpy as np
    from test_pid_discovery import _made_up_car

    car = _made_up_car()
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    finder = dlg.find_pids()
    finder.ranges.setEditText("0100-0102, 1310, 2005, 2010")
    finder.start_scan(wait=True)
    assert finder.found_table.rowCount() == 4 and finder.drive_btn.isEnabled()
    t = {"now": 0.0}

    def clock() -> float:  # each call: the car warms up, revs, builds boost
        t["now"] += 0.25
        k = t["now"]
        car.values.update(coolant_temp=20.0 + 1.5 * min(k, 9.0), rpm=800.0 + 600.0 * (1 + np.sin(k / 3)),
                          boost=101.0 + 40.0 * (1 + np.cos(k / 4)))  # fmt: skip
        return k

    assert {p.name for p in finder.references()} >= {"rpm", "coolant_temp", "boost"}
    finder.start_drive(duration=30.0, wait=True, clock=clock)
    matches = finder.show_matches()
    assert {(s.found.identifier, s.reference) for s in matches} >= {(0x0101, "coolant_temp"), (0x1310, "rpm"),
                                                                    (0x2005, "boost")}  # fmt: skip
    # the drive is kept by itself, and can be kept and opened again to match without the car
    assert finder.last_drive_path().exists() and finder.save_drive_btn.isEnabled()
    kept = finder.save_drive(str(tmp_path / "drive.nervdrive"))
    count = len(matches)
    finder.drive = None
    finder.open_drive(str(kept))
    assert len(finder.show_matches()) == count
    matches = finder.suggestions
    for r, s in enumerate(matches):
        if (s.found.identifier, s.reference) == (0x1310, "rpm"):
            finder.results.item(r, 1).setText("engine_speed_kia")
    kept = finder.kept()
    assert "engine_speed_kia" in {p.name for p in kept}
    assert finder.keep() == len(kept) and "engine_speed_kia" in {p.name for p in dlg.custom}
    path = finder.save_profile(str(tmp_path / "made_up.nervcar"), "Made-up car")
    # A match that cannot be made into a PID: the buttons say so (they did nothing before)
    warnings: list[str] = []

    def broken() -> list:  # type: ignore[type-arg]
        raise ValueError("bad formula")

    monkeypatch.setattr(finder, "kept", broken)
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda _p, _t, text, *a: warnings.append(text))
    finder.save_btn.click()
    finder.add_btn.click()
    assert len(warnings) == 2 and all("bad formula" in w for w in warnings)
    monkeypatch.undo()
    finder.close()

    dlg.set_custom([])
    profile = dlg.open_profile(str(path))
    assert "engine_speed_kia" in {p.name for p in dlg.custom}
    assert profile.sources["engine_speed_kia"].startswith("found by the PID finder")
    saved = dlg.save_profile(str(tmp_path / "made_up.nervcar"))
    assert saved.car.name == dlg.car().name and len(saved.pids) == len(kept)
    dlg.close()


def test_copy_the_cars_answers(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QApplication

    dlg = window.show_obd()
    dlg.copy_answers()
    assert "Connect first" in dlg.status.text()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0, "boost": 130.0})))
    QApplication.clipboard().clear()
    dlg.copy_answers()
    qtbot.waitUntil(lambda: "Copied" in dlg.status.text(), timeout=10000)
    text = QApplication.clipboard().text()
    assert "010C -> 41 0C 0E 10" in text and "0170 -> " in text
    assert "0902" not in text and "49 02" not in text  # live values only: never the VIN


def test_a_new_profile_is_named_after_its_file(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    dlg = window.show_obd()
    profile = dlg.save_profile(str(tmp_path / "kia_ceed_crdi_2016.nervcar"))
    assert profile.name == "kia ceed crdi 2016"


def test_tick_all_the_values_the_car_reports(window) -> None:  # type: ignore[no-untyped-def]
    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0, "coolant_temp": 80.0, "boost": 101.0, "boost_cmd": 101.0})
    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(car))
    dlg.untick_all_button.click()
    assert dlg.chosen_pids() == []
    dlg.pid_filter.setText("boost")
    dlg.tick_all_button.click()
    assert dlg.chosen_pids() == ["boost_cmd", "boost"]  # only what the search shows
    dlg.pid_filter.clear()
    dlg.tick_all_button.click()
    assert set(dlg.chosen_pids()) == {"rpm", "speed", "coolant_temp", "boost", "boost_cmd"}  # never what it lacks
    dlg.close()


def test_the_gps_test_button_says_what_is_wrong(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    import socket

    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    dlg = window.show_obd()
    dlg.gps_source.setText(f"tcp:127.0.0.1:{port}")
    dlg.gps_test_button.click()
    qtbot.waitUntil(lambda: dlg.gps_test_button.isEnabled(), timeout=10000)
    assert "nothing listens on port" in dlg.status.text()
    dlg.close()


def test_a_gps_that_fails_leaves_the_window_usable(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import socket

    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(SimulatedEcu({"rpm": 900.0, "speed": 0.0})))
    dlg.gps_source.setText(str(tmp_path / "no-such-gps"))  # a serial port that is not there
    assert not dlg.start()
    assert dlg.record_button.text() == "Record" and not dlg.is_recording and "Record again" in dlg.status.text()
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    dlg.gps_source.setText(f"tcp:127.0.0.1:{port}")  # a phone that does not answer: records anyway
    dlg.interval.setValue(0.05)
    assert dlg.start() and dlg.record_button.text() == "Stop"
    qtbot.waitUntil(lambda: "GPS: " in dlg.status.text() and "nothing listens" in dlg.status.text(), timeout=10000)
    dlg.record_button.click()  # Stop works
    qtbot.waitUntil(lambda: dlg.recording is not None, timeout=10000)
    assert dlg.record_button.text() == "Record" and "Latitude" in dlg.recording.names()
    dlg.close()
