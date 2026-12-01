import threading

import pytest

from nervus.can import load_dbc, pack
from nervus.can_monitor import BusMonitor, Transmit, frame_bits, parse_data, parse_filter, replay

DBC = "examples/data/chassis.dbc"


def test_frames_per_identifier() -> None:
    mon = BusMonitor(bitrate=500_000)
    for k in range(5):
        mon.feed(0.1 * k, 0x100, False, bytes([1, 2, k]))
        mon.feed(0.1 * k + 0.05, 0x18DAF110, True, bytes([9]))
    mon.feed(0.5, 0, False, b"", error=True)
    rows = mon.rows()
    assert [r.label for r in rows] == ["100", "18DAF110"]  # standard identifiers first
    first = rows[0]
    assert first.count == 5 and first.cycle == pytest.approx(0.1) and first.data == bytes([1, 2, 4])
    assert first.changed[0] == -float("inf") and first.changed[2] == pytest.approx(0.4)  # only byte 2 changes
    assert mon.errors == 1 and len(mon.trace) == 10
    assert mon.load() == pytest.approx(5 * (frame_bits(3, False) + frame_bits(1, True)) / 500_000, rel=0.3)
    assert mon.rows(parse_filter("!100")) == [rows[1]]
    mon.clear()
    assert not mon.rows() and mon.errors == 0


def test_filters_and_data() -> None:
    keep = parse_filter("7E8-7EF, 100, 18DA*, !7EA")
    assert [i for i in (0x7E8, 0x7EA, 0x7EF, 0x100, 0x101, 0x18DAF110) if keep(i)] == [0x7E8, 0x7EF, 0x100, 0x18DAF110]
    assert parse_filter("")(0x123)
    with pytest.raises(ValueError):
        parse_filter("xyz")
    assert parse_data("01 02 0a") == parse_data("01020A") == parse_data("01-02-0A") == bytes([1, 2, 10])
    with pytest.raises(ValueError):
        parse_data("123")


def test_decoding_with_a_dbc_file() -> None:
    pytest.importorskip("cantools")
    msgs = load_dbc(DBC)
    mon = BusMonitor(msgs)
    status = msgs["TransmissionStatus"]
    data = bytes(int(x) for x in pack(status, {"CurrentGear": 3, "OutputSpeed": 1500}))
    mon.watch(["CurrentGear"])
    mon.feed(1.0, status.frame_id, False, data)
    mon.feed(1.1, status.frame_id, False, data)
    decoded = mon.decode(status.frame_id, False, data)
    assert decoded["CurrentGear"][0] == 3 and decoded["OutputSpeed"][:2] == (1500, "rpm")
    assert mon.values["OutputSpeed"] == (1.1, 1500) and list(mon.history["CurrentGear"][1]) == [3, 3]
    assert mon.rows()[0].name == "TransmissionStatus"
    assert ("OilTemp", "degC") in mon.signals()


def test_send_replay_and_record_on_a_virtual_bus(tmp_path) -> None:  # type: ignore[no-untyped-def]
    can = pytest.importorskip("can")
    log = tmp_path / "drive.asc"
    with can.Bus(interface="virtual", channel="mon_rec") as tx, can.Bus(interface="virtual", channel="mon_rec") as rx:
        logger = can.Logger(str(log))
        seen = can.BufferedReader()
        notifier = can.Notifier(rx, [logger, seen])
        for k in range(3):
            tx.send(Transmit(0x123, bytes([k, 1])).frame())
        tx.send(Transmit(0x18DAF110, bytes(range(12)), extended=True).frame())  # 12 bytes: CAN FD
        assert all(seen.get_message(1.0) is not None for _ in range(4))
        notifier.stop()
        logger.stop()
    assert log.read_text().count(" 123 ") >= 3
    with can.Bus(interface="virtual", channel="mon_play") as tx, can.Bus(interface="virtual", channel="mon_play") as rx:
        got = []
        assert replay(tx, log, threading.Event(), speed=50.0, on_frame=got.append) == 4
        frames = [rx.recv(0.5) for _ in range(4)]
        assert [f.arbitration_id for f in frames] == [0x123, 0x123, 0x123, 0x18DAF110] and len(got) == 4


def test_diagnostic_frames_are_named() -> None:
    from nervus.can_monitor import IsoTp, describe_frame

    iso = IsoTp()
    assert describe_frame(0x7DF, bytes([2, 0x01, 0x0C, 0, 0, 0, 0, 0]), iso) == "OBD live data engine speed"
    assert describe_frame(0x7E8, bytes([4, 0x41, 0x0C, 0x1F, 0x40, 0, 0, 0]), iso) == (
        "answer: OBD live data engine speed = 2000 rpm"
    )
    assert describe_frame(0x7E0, bytes([3, 0x22, 0xF1, 0x90, 0, 0, 0, 0]), iso) == "read data F190 (VIN)"
    assert describe_frame(0x7E8, bytes([3, 0x7F, 0x22, 0x31, 0, 0, 0, 0]), iso) == (
        "refused read data: request out of range"
    )
    vin = b"WVWZZZ1KZAW123456"
    payload = bytes([0x62, 0xF1, 0x90]) + vin  # 20 bytes: a first frame and two consecutive frames
    assert describe_frame(0x7E8, bytes([0x10, len(payload)]) + payload[:6], iso) == "first frame of 20 bytes"
    assert describe_frame(0x7E0, bytes([0x30, 0, 0, 0, 0, 0, 0, 0]), iso) == "flow control"
    assert describe_frame(0x7E8, bytes([0x21]) + payload[6:13], iso).startswith("consecutive frame")
    assert describe_frame(0x7E8, bytes([0x22]) + payload[13:20], iso) == "last frame: answer: read data F190 (VIN)"
    assert describe_frame(0x123, bytes([1, 2]), iso) == ""


def test_writing_a_dbc_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("cantools")
    from nervus.can import write_dbc

    msgs = load_dbc(DBC)
    again = load_dbc(write_dbc(msgs.values(), tmp_path / "copy"))
    assert again == msgs  # signals, value tables, cycle times, CAN FD, start values


def test_error_frames_give_the_error_state() -> None:
    from nervus.can_monitor import BusMonitor, ErrorState, bus_state, read_error_frame

    st = read_error_frame(0x004 | 0x200, bytes([0, 0x08, 0, 0, 0, 0, 100, 3]))  # TX warning, counters given
    assert (st.state, st.tx, st.rx) == ("warning", 100, 3) and "error warning" in st.last
    read_error_frame(0x004, bytes([0, 0x20]), st)
    assert st.state == "passive" and st.text().startswith("error passive (TX 100")
    read_error_frame(0x040 | 0x020, b"", st)
    assert st.state == "bus off" and "no acknowledge" in st.last
    read_error_frame(0x100, b"", st)
    assert st.state == "active"
    assert ErrorState().text() == ""
    mon = BusMonitor()
    mon.feed(0.0, 0x004 | 0x200, False, bytes([0, 0x10, 0, 0, 0, 0, 0, 140]), error=True)
    assert mon.errors == 1 and mon.error_state.state == "passive" and mon.error_state.rx == 140

    class Fixed:
        state = type("S", (), {"name": "PASSIVE"})()

    class Unknown:
        @property
        def state(self) -> None:
            raise NotImplementedError

    assert bus_state(Fixed()) == "passive" and bus_state(Unknown()) is None
