import zipfile

import pytest

from nervus.examples import examples_dir
from nervus.odx import OdxError, load_odx

ODX = examples_dir() / "data" / "engine_ecu.odx"


def test_reading_an_odx_description() -> None:
    db = load_odx(ODX)
    assert db.name == "EngineECU" and set(db.dids) == {0xF40C, 0x1001, 0xF190}
    assert db.dids[0xF40C].text(bytes([0x1F, 0x40])) == "2000 rpm"
    assert db.dids[0x1001].decode(bytes([130, 2])) == [("Coolant temperature", 90.0, "°C"), ("Fan", "fast", "")]
    assert db.dids[0xF190].text(b"WVWZZZ1KZAW000001") == "WVWZZZ1KZAW000001"
    assert db.dids[0x1001].decode(b"\x82") == [("Coolant temperature", 90.0, "°C"), ("Fan", None, "")]  # too short
    assert db.dtc_text(0x010100) == "Mass air flow sensor range" and db.dtc_text(0x030012) == "Random misfire detected"
    assert db.dtc_text(0x999999) == ""


def test_a_pdx_package(tmp_path) -> None:  # type: ignore[no-untyped-def]
    pdx = tmp_path / "engine.pdx"
    with zipfile.ZipFile(pdx, "w") as z:
        z.write(ODX, "engine_ecu.odx-d")
        z.writestr("index.xml", "<CATALOG/>")
    assert 0xF40C in load_odx(pdx).dids
    (tmp_path / "bad.pdx").write_bytes(b"no zip")
    with pytest.raises(OdxError, match="not a PDX"):
        load_odx(tmp_path / "bad.pdx")
    (tmp_path / "bad.odx").write_text("<ODX><unclosed></ODX>")
    with pytest.raises(OdxError, match="not ODX"):
        load_odx(tmp_path / "bad.odx")


def test_services_with_parameters() -> None:
    db = load_odx(ODX)
    fan, idle, rpm = db.services["Fan_Test"], db.services["Write_Idle_Target"], db.services["Read_RPM"]
    assert fan.title == "Radiator fan test" and fan.sid == 0x31 and fan.changes_the_ecu and not rpm.changes_the_ecu
    assert [p.name for p in fan.parameters()] == ["Fan speed", "Duration"]
    assert fan.parameters()[0].choices() == ["off", "slow", "fast"] and fan.parameters()[1].unit == "s"
    assert fan.request_bytes({"Fan speed": "fast", "Duration": 5}) == bytes.fromhex("31 01 02 04 02 05")
    assert idle.request_bytes({"Idle speed": 850}) == bytes.fromhex("2E 10 10 03 52")
    assert fan.decode(bytes.fromhex("71 01 02 04 01")) == [("Result", "failed", "")]
    assert rpm.request_bytes() == bytes.fromhex("22 F4 0C") and rpm.decode(bytes.fromhex("62 F4 0C 1F 40")) == [
        ("Engine speed", 2000.0, "rpm")
    ]
    with pytest.raises(OdxError, match="give a value for Duration"):
        fan.request_bytes({"Fan speed": "slow"})
    with pytest.raises(OdxError, match="one of off, slow, fast"):
        fan.request_bytes({"Fan speed": "medium", "Duration": 1})
    with pytest.raises(OdxError, match="outside what 8 bits hold"):
        fan.request_bytes({"Fan speed": "slow", "Duration": 300})
    with pytest.raises(OdxError, match="has no parameter Colour"):
        rpm.request_bytes({"Colour": 1})
    assert db.routines[0x0204] == "Radiator fan test"
