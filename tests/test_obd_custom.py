import math

import pytest

from nervus.obd import Elm327, record
from nervus.obd_custom import (
    CustomPid,
    bytes_needed,
    compile_formula,
    export_torque_csv,
    import_torque_csv,
    load_pids,
    parse_reply,
    save_pids,
)
from nervus.obd_sim import SimulatedEcu

OIL = CustomPid("oil_temp_22", 0x22, 0x1310, "A-40", "°C", header="7E0", lo=-40, hi=160)
GEAR = CustomPid("gear", 0x22, 0x1E12, "A", "", header="7E1", hi=8)
BOOST = CustomPid("boost", 0x22, 0x2011, "signed16(A*256+B)/100", "bar")


def test_formulas() -> None:
    assert compile_formula("(A*256+B)/10")(bytes([1, 2])) == 25.8
    assert compile_formula("Signed(A)")(bytes([0xFE])) == -2
    assert compile_formula("{A:7}")(bytes([0x80])) == 1 and compile_formula("{B:0}")(bytes([0, 2])) == 0
    assert compile_formula("A > 3")(bytes([5])) == 1
    assert compile_formula("AB")(bytes(range(30))) == 27  # Torque's names after Z
    assert bytes_needed("(A*256+B)/10") == 2 and bytes_needed("{C:3}") == 3
    for bad in ("__import__('os')", "A.real", "open(A)", "lambda: 1", "A if B else C", "x + 1", ""):
        with pytest.raises(ValueError):
            compile_formula(bad)
    assert math.isnan(OIL.decode(b""))  # too short an answer
    with pytest.raises(ValueError):
        CustomPid("bad", 0x22, 1, "A", header="xyz")
    with pytest.raises(ValueError):
        CustomPid("clear", 0x04, 0, "A")  # only read requests


def test_replies() -> None:
    assert OIL.request == "221310" and GEAR.request == "221E12"
    assert parse_reply("62 13 10 82", OIL) == bytes([0x82])
    assert parse_reply("7F 22 31", OIL) is None  # not supported
    assert parse_reply("NO DATA", OIL) is None
    assert parse_reply("008\r0: 62 13 10 01 02 03\r1: 04 05 AA AA AA AA AA", OIL) == bytes([1, 2, 3, 4, 5])


def test_torque_files(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "car.csv"
    path.write_text(
        "Name,ShortName,ModeAndPID,Equation,Min Value,Max Value,Units,Header\n"
        "Oil temperature,OilT,0x221310,A-40,-40,160,°C,7E0\n"
        "Gear,Gear,221E12,A,0,8,,0x7E1\n"
        "Bad,Bad,0x221111,foo(A),0,1,,\n"  # a formula Nervus cannot evaluate: left out
        "Clear codes,Clr,0x04,A,0,1,,\n"  # not a read: left out
        "Oil temperature,OilT,0x221311,A-40,-40,160,°C,7E0\n",  # the same name: made unique
        encoding="utf-8",
    )
    pids = import_torque_csv(path)
    assert [p.name for p in pids] == ["OilT", "Gear", "OilT_2"]
    assert pids[0] == CustomPid("OilT", 0x22, 0x1310, "A-40", "°C", "7E0", -40, 160, "Oil temperature")
    assert pids[1].header == "7E1"
    assert load_pids(save_pids(pids, tmp_path / "car")) == pids
    assert import_torque_csv(export_torque_csv(pids, tmp_path / "again.csv")) == pids
    with pytest.raises(ValueError):
        load_pids(tmp_path / "again.csv.nervpid")


def _car() -> SimulatedEcu:
    sim = SimulatedEcu({"rpm": 2000.0, "speed": 50.0})
    sim.identifiers = {0x1310: bytes([130]), 0x2011: (-50).to_bytes(2, "big", signed=True)}
    gearbox = SimulatedEcu({})
    gearbox.response_id = 0x7E9  # the gearbox answers requests sent to 7E1
    gearbox.identifiers = {0x1E12: bytes([3])}
    sim.others = [gearbox]
    return sim


def test_reading_and_recording_manufacturer_pids() -> None:
    sim = _car()
    elm = Elm327(sim)
    elm.initialize()
    assert elm.read_custom(OIL) == 90.0 and sim.header == "7E0"
    assert elm.read_custom(GEAR) == 3.0 and sim.header == "7E1"
    assert elm.read_custom(CustomPid("boost7e0", 0x22, 0x2011, "signed16(A*256+B)/100", "bar", "7E0")) == -0.5
    assert elm.read_custom(CustomPid("nothing", 0x22, 0x9999, "A")) is None
    from nervus.obd import PIDS

    assert elm.read(PIDS["rpm"]) == 2000.0 and sim.header == "7DF"  # the standard PIDs to every ECU again
    clock = iter(x * 0.5 for x in range(100))
    res = record(elm, ["rpm", "oil_temp_22", "gear"], 2.0, clock=lambda: next(clock), sleep=lambda _s: None,
                 custom=[OIL, GEAR])  # fmt: skip
    assert list(res["oil_temp_22"])[:2] == [90.0, 90.0] and res.unit("oil_temp_22") == "°C"
    assert set(res["gear"]) == {3.0} and set(res["rpm"]) == {2000.0}
    with pytest.raises(Exception, match="unknown PIDs"):
        record(elm, ["nope"], 1.0)


def test_manufacturer_pids_over_can() -> None:
    can = pytest.importorskip("can")
    from nervus.obd_can import CanObd, serve_can

    sim = _car()
    stop = serve_can(sim, "virtual", "obd_custom_test")
    try:
        client = CanObd(can.Bus(interface="virtual", channel="obd_custom_test"))
        assert client.read_custom(OIL) == 90.0
        assert client.read_custom(CustomPid("nothing", 0x22, 0x9999, "A", header="7E0")) is None
        client.close()
    finally:
        stop()
