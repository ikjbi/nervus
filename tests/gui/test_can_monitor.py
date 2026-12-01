"""Tools → CAN Monitor on python-can's virtual bus."""

import pytest

can = pytest.importorskip("can")
pytest.importorskip("cantools")

from nervus.can import load_dbc, pack  # noqa: E402
from nervus.can_monitor import Transmit  # noqa: E402

DBC = "examples/data/chassis.dbc"


def test_monitor_send_and_record(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    mon = window.show_can_monitor()
    car = can.Bus(interface="virtual", channel="monitor_test")  # the rest of the car
    assert mon.connect_bus(can.Bus(interface="virtual", channel="monitor_test"))
    assert mon.load_dbc(DBC) and mon.signal_list.count() > 5
    status = load_dbc(DBC)["TransmissionStatus"]
    try:
        assert mon.start_recording(str(tmp_path / "bus.asc"))
        for k in range(6):
            data = bytes(int(x) for x in pack(status, {"CurrentGear": 2 + (k >= 3), "OutputSpeed": 1000 + 10 * k}))
            car.send(can.Message(arbitration_id=status.frame_id, data=data, is_extended_id=False))
            car.send(can.Message(arbitration_id=0x7E8, data=bytes([3, 0x41, 0x0D, k]), is_extended_id=False))
        qtbot.waitUntil(lambda: mon.poll() == 0 and mon.monitor.total >= 12, timeout=3000)
        rows = mon.monitor.rows()
        assert [r.label for r in rows] == ["500", "7E8"] and rows[0].name == "TransmissionStatus"
        assert mon.table.rowCount() == 2 and mon.table.item(0, 1).text() == "TransmissionStatus"
        assert mon.table.item(1, 3 + 3).background().color().alpha() > 0  # the byte that changes, highlighted
        mon.table.selectRow(0)
        names = [mon.decoded.item(r, 0).text() for r in range(mon.decoded.rowCount())]
        assert "CurrentGear" in names and "OutputSpeed" in names
        assert "41 0D 05" in mon.trace.toPlainText()
        # a filter hides the OBD answers
        mon.filter.setText("!7E8")
        assert mon.table.rowCount() == 1
        mon.filter.setText("")
        # a signal plotted and on the dashboard
        for k in range(mon.signal_list.count()):
            if mon.signal_list.item(k).data(0x0100) == "OutputSpeed":
                mon.signal_list.item(k).setCheckState(can_checked())
        assert mon.watched() == ["OutputSpeed"]
        car.send(
            can.Message(
                arbitration_id=status.frame_id,
                data=bytes(int(x) for x in pack(status, {"OutputSpeed": 2000})),
                is_extended_id=False,
            )
        )
        qtbot.waitUntil(
            lambda: mon.poll() == 0 and mon.monitor.values.get("OutputSpeed", (0, 0))[1] == 2000, timeout=3000
        )
        assert list(mon.monitor.history["OutputSpeed"][1]) == [2000]
        # sending: refused while listening only, then allowed
        mon.ask = False
        row = mon.add_transmit(Transmit(0x321, bytes([1, 2, 3])))
        assert mon.send_selected([row]) == 0 and "Listen only" in mon.tx_note.text()
        mon.listen_only.setChecked(False)
        assert mon.send_selected([row]) == 1
        got = car.recv(1.0)
        assert got.arbitration_id == 0x321 and bytes(got.data) == bytes([1, 2, 3])
        assert any(r.label == "321" and r.direction == "tx" for r in mon.monitor.rows())
        mon.tx_table.item(row, 2).setText("1 2 3")  # odd hex: refused, naming the row
        with pytest.raises(ValueError, match="row 1"):
            mon.transmit(row)
        path = mon.stop_recording()
        assert path.endswith("bus.asc") and " 7E8 " in (tmp_path / "bus.asc").read_text()
        # the recording opens in the Data Inspector, decoded with the DBC file
        from nervus.logs import read_log

        rec = read_log(path, dbc=DBC)
        assert {2.0, 3.0} <= set(rec["CurrentGear"])
        mon.clear()
        assert mon.table.rowCount() == 0
    finally:
        mon.disconnect_bus()
        car.shutdown()
    assert mon.bus is None and mon.connect_btn.text() == "Connect"


def can_checked():  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    return Qt.CheckState.Checked


def test_reverse_engineering_tab(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.can_reverse import example_capture

    mon = window.show_can_monitor()
    rev = mon.reverse
    for t, cid, ext, data in example_capture():  # as if captured live
        if not rev.capturing:
            rev.set_capturing(True)
        rev.add(t, cid, ext, data)
    rev.set_capturing(False)
    rev.capturing = False
    rev._refresh()
    assert "identifiers" in rev.info.text() and rev.ident.count() == 3
    rev.ident.setCurrentText("3E9")
    assert rev.bits.item(2, 7 - 4).text() == "2"  # byte 2 bit 4: pressed and released
    rev.quiet_from.setValue(0)
    rev.quiet_to.setValue(5)
    rev.action_from.setValue(5.5)
    rev.action_to.setValue(9)
    assert rev.find_bits()[0].label == "3E9 byte 2 bit 4"
    rev.fit_id.setText("0C9")
    rev.reference.setCurrentIndex(
        next(
            k
            for k in range(rev.reference.count())
            if "rpm" in rev.reference.itemText(k).lower() or "speed" in rev.reference.itemText(k).lower()
        )
    )
    fits = rev.fit()
    assert fits and fits[0].start == 1 and fits[0].length == 16
    assert rev.keep("EngineSpeed", "rpm") is not None
    path = rev.save_dbc(str(tmp_path / "found.dbc"))
    assert (path.endswith("found.dbc") and "MSG_C9" in mon.dbc_label.text()) or "1 messages" in mon.dbc_label.text()
    mon.close()


def test_dbc_editor(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    mon = window.show_can_monitor()
    ed = mon.edit_dbc()
    ed.open_file(DBC)
    assert ed.msg_table.rowCount() == 3
    m = ed.add_message()
    row = ed.msg_table.rowCount() - 1
    ed.msg_table.item(row, 1).setText("Pedals")
    ed.msg_table.item(row, 0).setText("1A0")
    ed.add_signal()
    ed.sig_table.item(0, 0).setText("Brake")
    ed.sig_table.item(0, 1).setText("20")  # byte 2 bit 4
    ed.sig_table.item(0, 2).setText("1")
    ed.add_signal()
    ed.sig_table.item(1, 0).setText("Accelerator")
    ed.sig_table.item(1, 1).setText("8")
    ed.sig_table.item(1, 5).setText("0.4")
    ed.sig_table.item(1, 9).setText("%")
    path = ed.save(str(tmp_path / "car.dbc"))
    pedals = load_dbc(path)["Pedals"]
    assert pedals.frame_id == 0x1A0 and {s.name for s in pedals.signals} == {"Brake", "Accelerator"}
    assert pedals.signal("Accelerator").factor == 0.4 and pedals.signal("Accelerator").unit == "%"
    assert m.name.startswith("MSG_")
    ed.sig_table.item(0, 2).setText("200")  # more bits than the message has
    assert not ed.use() and "bits must lie" in ed.message.text()
    ed.sig_table.item(0, 2).setText("1")
    assert ed.use() and "4 messages" in mon.dbc_label.text()
    assert mon.monitor.decode(0x1A0, False, bytes([0, 250, 0x10]))["Brake"][0] == 1
    assert mon.monitor.decode(0x1A0, False, bytes([0, 250, 0x10]))["Accelerator"][0] == 100
    ed.close()
    mon.close()


def test_scripts_on_bus_events(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    mon = window.show_can_monitor()
    car = can.Bus(interface="virtual", channel="script_test")
    assert mon.connect_bus(can.Bus(interface="virtual", channel="script_test"))
    try:
        seen = []
        mon.on_message(0x3E9, lambda m: seen.append(bytes(m.data)))
        broken = mon.on_message(None, lambda m: 1 / 0)
        mon.listen_only.setChecked(False)
        mon.ask = False
        # an answer from a script: when 3E9 says the brake is pressed, send 3F0
        mon.on_message(0x3E9, lambda m: mon.send(0x3F0, b"\x01") if m.data[2] & 0x10 else None)
        car.send(can.Message(arbitration_id=0x3E9, data=bytes([0, 0, 0x10]), is_extended_id=False))
        qtbot.waitUntil(lambda: mon.poll() == 0 and bool(seen), timeout=3000)
        assert seen == [bytes([0, 0, 0x10])] and all(f is not broken for _i, f in mon.handlers)
        got = car.recv(1.0)
        assert got is not None and got.arbitration_id == 0x3F0
    finally:
        mon.disconnect_bus()
        car.shutdown()
    mon.close()


def test_j1939_in_the_trace(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.j1939 import DM1, Dm1Code, dm1_bytes, frames

    mon = window.show_can_monitor()
    truck = can.Bus(interface="virtual", channel="j1939_test")
    assert mon.connect_bus(can.Bus(interface="virtual", channel="j1939_test"))
    try:
        mon.j1939.setChecked(True)
        for can_id, data in frames(DM1, dm1_bytes([Dm1Code(110, 0, 3), Dm1Code(100, 1, 1)], amber=True), 0x00):
            truck.send(can.Message(arbitration_id=can_id, data=data, is_extended_id=True))

        def text() -> str:
            return mon.trace.toPlainText() + "\n".join(mon._trace_lines)

        qtbot.waitUntil(lambda: mon.poll() == 0 and "SPN 100" in text(), timeout=3000)
        assert "transport broadcast" in text()
    finally:
        mon.disconnect_bus()
        truck.shutdown()
    mon.close()
