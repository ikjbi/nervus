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
