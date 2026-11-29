"""Diagnostics over UDS: the client against the simulated ECU, in the process and on a (virtual) CAN bus."""

from __future__ import annotations

import pytest

from nervus.obd_sim import CONFIRMED, PENDING, SimulatedEcu
from nervus.uds import (
    EXTENDED,
    CanTransport,
    DirectTransport,
    Dtc,
    UdsClient,
    UdsError,
    UdsServer,
    _main,
    serve_can,
)


def key(seed: bytes) -> bytes:
    return bytes(b ^ 0x5A for b in seed)


def server() -> UdsServer:
    ecu = SimulatedEcu({"rpm": 1500.0, "speed": 40.0}, {"P0171": CONFIRMED | 0x01, "P0302": PENDING},
                       "WVWZZZ1KZAW123456")  # fmt: skip
    return UdsServer(ecu, dids={0xF195: b"sw 1.2.3", 0x0100: b"\x00\x10"}, writable={0x0100},
                     routines={0x0203: lambda data: b"\x00" + data[::-1]}, seed_key=key)  # fmt: skip


def test_reading_needs_nothing_writing_needs_a_session_and_a_key() -> None:
    srv = server()
    ecu = UdsClient(DirectTransport(srv))
    assert ecu.vin() == "WVWZZZ1KZAW123456"
    assert ecu.read_did(0xF195) == b"sw 1.2.3"
    assert ecu.read_did(0xF40C) == bytes([0x17, 0x70])  # the OBD-II PID 0C through UDS: 1500 rpm
    codes = ecu.dtcs()
    assert [d.code for d in codes] == ["P0171-00", "P0302-00"] and ecu.dtc_count() == 2
    assert "confirmed" in codes[0].flags and "System too lean" in str(codes[0])
    assert [d.code for d in ecu.dtcs(mask=CONFIRMED)] == ["P0171-00"]
    with pytest.raises(UdsError, match="service not supported in active session") as info:
        ecu.clear_dtcs()  # the default session: not allowed
    assert info.value.code == 0x7F
    assert ecu.session(EXTENDED) == {"p2": 0.05, "p2_star": 5.0}
    with pytest.raises(UdsError, match="security access denied"):
        ecu.write_did(0x0100, b"\x00\x20")
    with pytest.raises(UdsError, match="invalid key"):
        ecu.unlock(lambda seed: b"\x00\x00\x00\x00")
    ecu.unlock(key)
    ecu.write_did(0x0100, b"\x00\x20")
    assert ecu.read_did(0x0100) == b"\x00\x20"
    assert ecu.routine(0x0203, data=b"\x01\x02") == b"\x00\x02\x01"
    ecu.clear_dtcs()
    assert srv.ecu.clear_requests == 1 and not any("confirmed" in d.flags for d in ecu.dtcs())
    with pytest.raises(UdsError, match="request out of range"):
        ecu.read_did(0x1234)
    ecu.reset()
    assert srv.resets == 1 and srv.session == 1 and not srv.unlocked
    assert Dtc(0x013300, 0x09).code == "P0133-00"


def test_pending_answers_are_waited_for() -> None:
    answers = [bytes([0x7F, 0x22, 0x78]), bytes([0x7F, 0x22, 0x78]), bytes([0x62, 0xF1, 0x90]) + b"VIN"]

    class Slow:
        def request(self, payload: bytes, timeout: float) -> bytes | None:
            return answers.pop(0)

    assert UdsClient(Slow()).read_did(0xF190) == b"VIN"


def test_on_a_can_bus_with_long_messages(capsys: pytest.CaptureFixture[str]) -> None:
    can = pytest.importorskip("can")
    srv = server()
    srv.writable.add(0x0200)
    ecu_bus = can.Bus(interface="virtual", channel="uds_test")
    tester_bus = can.Bus(interface="virtual", channel="uds_test")
    stop = serve_can(srv, ecu_bus)
    try:
        ecu = UdsClient(CanTransport(tester_bus))
        assert ecu.vin() == "WVWZZZ1KZAW123456"  # 20 bytes: first frame, flow control, consecutive frames
        ecu.session(EXTENDED)
        ecu.unlock(key)
        long = bytes(range(40))
        ecu.write_did(0x0200, long)  # a long request: the ECU sends the flow control
        assert ecu.read_did(0x0200) == long
        assert len(ecu.dtcs()) == 2
    finally:
        stop()
        tester_bus.shutdown()
        ecu_bus.shutdown()
    cli_bus = can.Bus(interface="virtual", channel="uds_cli")
    stop = serve_can(server(), cli_bus)
    try:
        assert _main(["--interface", "virtual", "--channel", "uds_cli", "info"]) == 0
        assert _main(["--interface", "virtual", "--channel", "uds_cli", "dtc"]) == 0
        assert _main(["--interface", "virtual", "--channel", "uds_cli", "read", "F195", "0xF40D"]) == 0
    finally:
        stop()
        cli_bus.shutdown()
    out = capsys.readouterr().out
    assert "WVWZZZ1KZAW123456" in out and "P0171-00 test failed, confirmed" in out and "sw 1.2.3" in out
    assert "F40D : 28" in out  # 40 km/h, as hex
