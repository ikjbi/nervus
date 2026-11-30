import pytest

from nervus.kwp import KwpClient, KwpServer
from nervus.obd_sim import CONFIRMED, PENDING, SimulatedEcu
from nervus.uds import EXTENDED, DirectTransport, UdsClient, UdsError, UdsServer, snapshot_values


def _car() -> SimulatedEcu:
    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0, "coolant_temp": 85.0}, vin="WVWZZZ1JZ3W000000")
    car.dtcs = {"P0171": CONFIRMED | 0x01 | 0x80, "P0420": PENDING}
    car.freeze = {"rpm": 3100.0}
    return car


def test_kwp2000_codes_identification_and_local_data() -> None:
    car = _car()
    srv = KwpServer(car, identification={0x87: b"1J0907115"}, local={0x01: bytes([0x10, 0x20])})
    ecu = KwpClient(DirectTransport(srv))  # type: ignore[arg-type]
    assert ecu.vin() == "WVWZZZ1JZ3W000000" and ecu.read_did(0xF187) == b"1J0907115"
    assert ecu.read_did(0x01) == bytes([0x10, 0x20])
    codes = ecu.dtcs()
    assert [str(c) for c in codes] == ["P0171 present now, warning lamp  System too lean (bank 1)",
                                       "P0420 intermittent  Catalyst system efficiency below threshold (bank 1)"]  # fmt: skip
    with pytest.raises(UdsError, match="KWP2000 service 0x14: conditions not correct"):
        ecu.clear_dtcs()  # not in the default session
    ecu.session(EXTENDED)
    assert srv.session == 0x92
    ecu.clear_dtcs()
    with pytest.raises(UdsError, match="request out of range"):
        ecu.read_did(0x05)
    with pytest.raises(UdsError, match="maker-specific"):
        ecu.flash(None)


def test_uds_snapshot_records() -> None:
    car = _car()
    ecu = UdsClient(DirectTransport(UdsServer(car)))
    code = next(d for d in ecu.dtcs() if d.code.startswith("P0171"))
    records = ecu.snapshot(code)
    assert [n for n, _v in records] == [1]
    values = snapshot_values(records[0][1])
    assert values["rpm"] == (3100.0, "rpm") and values["speed"] == (50.0, "km/h")
    assert values["coolant_temp"][0] == 85.0
