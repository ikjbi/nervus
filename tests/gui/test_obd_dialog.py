"""Tools → Record from OBD-II, against a simulated ECU."""

import numpy as np

from nervus.obd import Elm327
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
