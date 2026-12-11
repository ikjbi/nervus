"""Tools → Diagnostics (UDS), against the simulated ECU of the OBD example model."""

from __future__ import annotations

from pathlib import Path

import pytest

EXAMPLES = Path(__file__).parents[2] / "examples"


def key(seed: bytes) -> bytes:
    return bytes(b ^ 0x5A for b in seed)


def test_codes_data_and_flashing(window, tmp_path, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus import load, simulate
    from nervus.datasets import MemoryImage
    from nervus.gui.views.uds_dialog import SIMULATED

    simulate(load(EXAMPLES / "obd_ecu.nervus"))  # the monitors set P0302 in the simulated ECU "ecu"
    w = window.show_uds()
    assert w is window.show_uds()  # one window
    w.source.setCurrentText(SIMULATED)
    w.seed_key = key
    assert w.connect_ecu() and w.connect_button.text() == "Disconnect"
    codes = w.read_codes()
    assert any(c.code == "P0302-00" for c in codes)
    assert w.codes.item(0, 0).text() == "P0302-00" and "confirmed" in w.codes.item(0, 1).text()
    assert w.read_identification() >= 2 and w.data.item(0, 2).text() == "NERVUS0SIMULATED0"
    assert w.read_data("F40C") is not None  # engine speed, as the OBD-II PID 0C
    assert w.read_data("1234") is None and "request out of range" in w.status.text()
    assert w.clear_codes(confirm=False)
    assert not any("confirmed" in c.flags for c in w.read_codes())

    image = MemoryImage([(0x8000, bytes(range(256)) * 4)])
    image.save(tmp_path / "app.hex")
    w.image_path.setText(str(tmp_path / "app.hex"))
    assert w.flash(confirm=False, wait=True)
    qtbot.waitUntil(lambda: w.progress.value() == 100, timeout=5000)
    assert w.server.flash_memory.read(0x8000, 1024) == bytes(range(256)) * 4
    assert w.last_result.ok and "flashed" in w.log.item(w.log.count() - 1).text()
    assert w.last_result.backup is not None and w.last_result.backup.exists()  # the software from before
    # again with another image; then back to the last one that worked (from the history)
    MemoryImage([(0x8000, b"v2!!" * 256)]).save(tmp_path / "v2.hex")
    w.image_path.setText(str(tmp_path / "v2.hex"))
    assert w.flash(confirm=False, wait=True)
    qtbot.waitUntil(lambda: w.server.flash_memory.read(0x8000, 4) == b"v2!!", timeout=5000)
    assert w.flash_last_good(confirm=False, wait=True)
    qtbot.waitUntil(lambda: w.flash_button.isEnabled(), timeout=5000)
    assert w.server.flash_memory.read(0x8000, 4) == b"v2!!"  # v2 was the last that worked
    w.close()
    assert w.client is None


def test_snapshot_and_kwp2000(window) -> None:  # type: ignore[no-untyped-def]
    from nervus import load, simulate
    from nervus.gui.views.uds_dialog import KWP, SIMULATED

    simulate(load(EXAMPLES / "obd_ecu.nervus"))  # P0302 in the simulated ECU "ecu"
    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    w.seed_key = key
    assert w.connect_ecu()
    codes = w.read_codes()
    row = next(k for k, c in enumerate(codes) if c.code.startswith("P0302"))
    values = w.read_snapshot(row)
    assert values is not None and "rpm" in values and "Snapshot of P0302" in w.status.text()
    w.disconnect_ecu()
    w.protocol.setCurrentText(KWP)
    assert w.connect_ecu()
    codes = w.read_codes()
    assert any(c.code == "P0302" for c in codes) and "Cylinder 2 misfire" in w.codes.item(0, 2).text()
    assert w.read_identification() >= 1  # the VIN (1A 90) and the part number (1A 87)
    assert w.read_snapshot(0) is None  # snapshots are read over UDS
    w.close()


def test_report_and_tester_present(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus import load, simulate
    from nervus.gui.views.uds_dialog import SIMULATED
    from nervus.uds import DEFAULT, EXTENDED

    simulate(load(EXAMPLES / "obd_ecu.nervus"))
    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    w.protocol.setCurrentIndex(0)
    assert w.connect_ecu()
    assert w.change_session(EXTENDED) and w.keep_alive.isActive()
    w._tester_present()
    assert w.server.session == EXTENDED  # kept open
    assert w.change_session(DEFAULT) and not w.keep_alive.isActive()
    path = w.save_report(str(tmp_path / "ecu"))
    assert (tmp_path / "ecu.pdf").read_bytes().startswith(b"%PDF") and path.endswith(".pdf")
    assert "P0302" in w.report_html() and "NV-0001" in w.report_html()
    w.close()


def test_uds_over_doip(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.doip import DoipServer
    from nervus.gui.views.uds_dialog import DOIP_SOURCE
    from nervus.uds import UdsServer

    gateway = DoipServer(UdsServer(dids={0xF190: b"WVWZZZ1KZAW000001"}), vin="WVWZZZ1KZAW000001",
                         address=0x1010, port=0)  # fmt: skip
    dlg = window.show_uds()
    try:
        dlg.source.setCurrentText(DOIP_SOURCE)
        found = dlg.find_vehicles(0.5, "127.0.0.1", gateway.port)
        assert found and dlg.doip_target.text() == "1010" and dlg.doip_host.text().endswith(f":{gateway.port}")
        assert dlg.connect_ecu()
        assert dlg.client.read_did(0xF190) == b"WVWZZZ1KZAW000001"
    finally:
        dlg.disconnect_ecu()
        gateway.close()
        dlg.close()


def test_uds_over_doip_with_tls(window, tmp_path, make_pki) -> None:  # type: ignore[no-untyped-def]
    from nervus.doip import DoipServer
    from nervus.gui.views.uds_dialog import DOIP_SOURCE
    from nervus.uds import UdsServer

    pki = make_pki(tmp_path)
    gateway = DoipServer(UdsServer(dids={0xF190: b"WVWZZZ1KZAW000001"}), port=0, tls_port=0, tls_only=True,
                         tls_cert=pki["vehicle"], tls_key=pki["vehicle_key"], tls_ca=pki["ca"])  # fmt: skip
    dlg = window.show_uds()
    try:
        dlg.source.setCurrentText(DOIP_SOURCE)
        dlg.doip_host.setText(f"127.0.0.1:{gateway.tls_port}")
        dlg.choose_certificates(pki["ca"], pki["tester"], pki["tester_key"])
        assert dlg.doip_tls.isChecked() and "ca.pem" in dlg.doip_tls.toolTip()
        assert dlg.connect_ecu()
        assert dlg.client.read_did(0xF190) == b"WVWZZZ1KZAW000001"
        assert any("TLSv1." in dlg.log.item(k).text() for k in range(dlg.log.count()))
    finally:
        dlg.disconnect_ecu()
        gateway.close()
        dlg.close()


def test_output_control(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.uds_dialog import SIMULATED
    from nervus.uds import ADJUST, EXTENDED, RETURN_CONTROL

    dlg = window.show_uds()
    dlg.source.setCurrentText(SIMULATED)
    assert dlg.connect_ecu()
    assert dlg.io_control(0xD001, ADJUST, b"\x01") is None  # the default session: refused
    assert dlg.change_session(EXTENDED)
    assert dlg.io_control(0xD001, ADJUST, b"\x01") == b"\x01"
    assert dlg.read_data("D001") == b"\x01"
    assert dlg.io_control(0xD001, RETURN_CONTROL) == b"\x00"
    dlg.disconnect_ecu()
    dlg.close()


def test_an_odx_description(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.uds_dialog import SIMULATED
    from nervus.obd_sim import ecu

    ecu("ecu").update({"rpm": 2000.0}, {})  # as an OBD Responder in a running model would (not left by another test)
    dlg = window.show_uds()
    dlg.source.setCurrentText(SIMULATED)
    assert dlg.connect_ecu()
    assert dlg.load_odx(str(examples_dir() / "data" / "engine_ecu.odx")) and "3 data identifiers" in dlg.status.text()
    assert dlg.read_described() >= 1  # the simulated ECU answers F40C (engine speed) and F190 (its VIN)
    names = {dlg.data.item(r, 1).text(): dlg.data.item(r, 2).text() for r in range(dlg.data.rowCount())}
    assert names["Engine speed"].endswith(" rpm")
    dlg.disconnect_ecu()
    dlg.close()


def test_every_ecu_on_the_bus(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    can = pytest.importorskip("can")
    from nervus.uds import UdsServer, serve_can

    ecu_bus = can.Bus(interface="virtual", channel="scan_test")
    gearbox_bus = can.Bus(interface="virtual", channel="scan_test")
    stops = [serve_can(UdsServer(dids={0xF190: b"WVWZZZ1KZAW000001", 0xF187: b"03L906018"}), ecu_bus),
             serve_can(UdsServer(dids={0xF187: b"0AM927769"}), gearbox_bus, 0x7E1, 0x7E9)]  # fmt: skip
    dlg = window.show_uds()
    try:
        dlg.interface.setCurrentText("virtual")
        dlg.channel.setText("scan_test")
        assert dlg.connect_ecu()
        ecus = dlg.scan_all(timeout=0.1)
        assert [(e.request_id, e.name) for e in ecus] == [(0x7E0, "Engine (ECM)"), (0x7E1, "Transmission (TCM)")]
        assert ecus[0].vin == "WVWZZZ1KZAW000001" and ecus[1].identification["part number"] == "0AM927769"
        pdf = dlg.save_scan_report(str(tmp_path / "ecus"))
        assert pdf.endswith(".pdf") and (tmp_path / "ecus.pdf").read_bytes()[:4] == b"%PDF"
    finally:
        dlg.disconnect_ecu()
        for stop in stops:
            stop()
        ecu_bus.shutdown()
        gearbox_bus.shutdown()
        dlg.close()


def test_routine_library(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.uds_dialog import SIMULATED
    from nervus.routines import load_routines, save_routines
    from nervus.uds import EXTENDED

    dlg = window.show_uds()
    dlg.source.setCurrentText(SIMULATED)
    assert dlg.connect_ecu() and dlg.load_odx(str(examples_dir() / "data" / "engine_ecu.odx"))
    assert dlg.routines_from_odx() == 2 and dlg.routines()[0].name == "Throttle body learn"
    assert dlg.run_routine(0x01, row=0) is None  # the default session: refused
    assert dlg.change_session(EXTENDED)
    assert dlg.run_routine(0x01, row=0) == b"\x00" and "Throttle body learn" in dlg.routine_result.text()
    out = save_routines(dlg.routines(), tmp_path / "engine")
    dlg.set_routines([])
    dlg.set_routines(load_routines(out))
    assert [(r.name, r.rid) for r in dlg.routines()] == [("Throttle body learn", 0x0203), ("Radiator fan test", 0x0204)]
    dlg.disconnect_ecu()
    dlg.close()


def test_flashing_a_session_of_a_flash_container(window, tmp_path, qtbot, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from nervus import load, simulate
    from nervus.datasets import MemoryImage
    from nervus.gui.views.uds_dialog import SIMULATED

    simulate(load(EXAMPLES / "obd_ecu.nervus"))
    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    w.seed_key = key
    assert w.connect_ecu()
    container = str(EXAMPLES / "data" / "ecu_tuned.odx-f")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_a: ("Application (cannot be flashed)", True))
    w.image_path.setText(container)
    assert w._describe_image(container) is None and "encrypted" in w.image_info.text()  # the maker's tools only
    w.flash_session = "Calibration"
    asked: list[str] = []

    def answer(_parent, _title, text, *_args):  # type: ignore[no-untyped-def]
        asked.append(text)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", answer)
    assert w.flash(confirm=True, wait=True)
    assert "CRC-32 0x80000-0x803FF: matches" in w.image_info.text()
    assert "! The container expects" not in asked[0]  # the simulated ECU is NV-0001, as the session expects
    qtbot.waitUntil(lambda: w.flash_button.isEnabled(), timeout=5000)
    tuned = MemoryImage.load(EXAMPLES / "data" / "ecu_tuned.s19")
    assert w.server.flash_memory.read(0x80000, 1024) == tuned.read(0x80000, 1024)
    w.container_session.expected = {"Part number": "OTHER-ECU"}
    w._describe_image = lambda _p: tuned  # type: ignore[method-assign]  # keep the changed expectation
    assert w.flash(confirm=True, wait=True)
    assert "! The container expects Part number OTHER-ECU, which the ECU does not report" in asked[1]
    qtbot.waitUntil(lambda: w.flash_button.isEnabled(), timeout=5000)
    w.close()


def test_services_of_the_description_with_parameters(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from nervus import load, simulate
    from nervus.gui.views.uds_dialog import SIMULATED
    from nervus.uds import EXTENDED

    simulate(load(EXAMPLES / "obd_ecu.nervus"))
    w = window.show_uds()
    w.source.setCurrentText(SIMULATED)
    w.seed_key = key
    assert w.show_services() is None and "Description" in w.status.text()  # no description yet
    assert w.connect_ecu()
    asked: list[str] = []
    w.server.writable.add(0x1010)
    w.server.dids[0x1010] = b"\x03\x20"
    w.server.routines[0x0204] = lambda data: bytes([0 if data[:1] == b"\x02" else 1])  # passes at full speed
    assert w.load_odx(str(EXAMPLES / "data" / "engine_ecu.odx"))
    dlg = w.show_services()
    dlg.choose("Read_RPM")
    assert dlg.fields == {} and dlg.send() is not None and "Engine speed" in dlg.answer.text()
    dlg.choose("Fan_Test")
    assert list(dlg.fields) == ["Fan speed", "Duration"]
    dlg.set_value("Fan speed", "fast")
    dlg.set_value("Duration", 5)
    assert dlg.request.text() == "Request: 31 01 02 04 02 05"
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.No)
    assert dlg.send() is None and "changes the ECU" in asked[0]  # asked, and not sent
    assert w.change_session(EXTENDED) and w.unlock(0x01)
    assert dlg.send(confirm=False) == [("Result", "passed", "")]
    dlg.set_value("Fan speed", "slow")
    assert dlg.send(confirm=False) == [("Result", "failed", "")]
    dlg.choose("Write_Idle_Target")
    dlg.set_value("Idle speed", 850)
    assert dlg.send(confirm=False) == [] and w.server.dids[0x1010] == b"\x03\x52"
    from nervus.uds import DEFAULT

    assert w.change_session(DEFAULT)
    assert dlg.send(confirm=False) is None and "Refused" in dlg.answer.text()  # writing: not in the default session
    dlg.close()
    w.close()


def test_kwp2000_over_the_k_line(window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.uds_dialog import KLINE_SOURCE, KWP
    from nervus.kline import SimulatedKLine
    from nervus.kwp import KwpServer
    from nervus.obd_sim import SimulatedEcu

    monkeypatch.setattr("nervus.kline.time.sleep", lambda _s: None)
    dlg = window.show_uds()
    try:
        dlg.source.setCurrentText(KLINE_SOURCE)
        assert dlg.protocol.currentText() == KWP  # the K-line speaks KWP2000
        dlg.kline_serial = SimulatedKLine(KwpServer(SimulatedEcu({}, vin="WVWZZZ1JZXW000001")), address=0x10)
        dlg.kline_address.setText("10")
        dlg.kline_init.setCurrentIndex(1)  # slow (5 baud)
        assert dlg.connect_ecu()
        assert dlg.client.read_did(0xF190) == b"WVWZZZ1JZXW000001"
        assert dlg.kline_serial.init == "slow" and dlg.keep_alive.isActive()  # kept awake, also by default
        assert any("woke up" in dlg.log.item(k).text() for k in range(dlg.log.count()))
    finally:
        dlg.disconnect_ecu()
        dlg.close()
