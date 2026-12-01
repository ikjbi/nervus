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
