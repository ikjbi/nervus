"""ODX-F flash containers: sessions, data blocks, checksums, and what cannot be flashed."""

from __future__ import annotations

import zipfile

import pytest

from nervus.datasets import MemoryImage
from nervus.examples import examples_dir
from nervus.odx_flash import FlashContainerError, describe, load_flash_container, missing_idents

DATA = examples_dir() / "data"


def test_the_example_container() -> None:
    c = load_flash_container(DATA / "ecu_tuned.odx-f")
    assert [s.name for s in c.sessions] == ["Calibration", "Application"]
    cal = c.session("Calibration")
    assert cal.problems == [] and cal.checks == ["CRC-32 0x80000-0x803FF: matches"]
    assert cal.expected == {"Part number": "NV-0001"}
    assert cal.image().segments == MemoryImage.load(DATA / "ecu_tuned.s19").segments
    app = c.session("Application")
    assert app.signatures == ["RSA-2048: checked by the ECU, sent as it is"]
    assert "compressed or encrypted (method 11)" in app.problems[0]
    with pytest.raises(FlashContainerError, match="encrypted"):
        app.image()
    assert "Brings: Calibration CAL-TUNED-1" in describe(cal)
    assert missing_idents(cal, {"part number": "NV-0001"}) == []
    assert missing_idents(cal, {"part number": "XX-9"}) == ["Part number NV-0001"]


def _pdx(tmp_path, odx: str, files: dict[str, bytes]):  # type: ignore[no-untyped-def]
    path = tmp_path / "pkg.pdx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("index.xml", "<CATALOG/>")
        z.writestr("ECU.odx-f", odx)
        for name, data in files.items():
            z.writestr(f"data/{name}", data)
    return path


def test_a_package_with_binary_segments_and_a_wrong_checksum(tmp_path) -> None:  # type: ignore[no-untyped-def]
    text = (DATA / "ecu_tuned.odx-f").read_text()
    pdx = _pdx(tmp_path, text, {"ecu_tuned.s19": (DATA / "ecu_tuned.s19").read_bytes()})
    assert load_flash_container(pdx).session("Calibration").problems == []  # the data file found in the package
    binary = text.replace('SELECTION="MOTOROLA-S"', 'SELECTION="BINARY"').replace(
        '<DATAFILE LATEBOUND-DATAFILE="false">ecu_tuned.s19</DATAFILE>', "<DATA>" + "AB" * 1024 + "</DATA>"
    )
    binary = binary.replace('xsi:type="EXTERN-FLASHDATA"', 'xsi:type="INTERN-FLASHDATA"')
    cal = load_flash_container(_pdx(tmp_path, binary, {})).session("Calibration")
    assert cal.blocks[0].data.read(0x80000, 2) == b"\xab\xab"  # type: ignore[union-attr]
    assert cal.problems == ["CRC-32 0x80000-0x803FF: DOES NOT MATCH"]
    short = binary.replace("AB" * 1024, "AB" * 10)
    assert "the data is 10 bytes" in load_flash_container(_pdx(tmp_path, short, {})).session("Calibration").problems[0]
    missing = load_flash_container(_pdx(tmp_path, text, {})).session("Calibration")
    assert "ecu_tuned.s19 is not in the container" in missing.problems[0]


def test_an_external_file_outside_the_folder_is_not_read(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "sub").mkdir()
    text = (DATA / "ecu_tuned.odx-f").read_text().replace(">ecu_tuned.s19<", ">../secret.s19<")
    (tmp_path / "secret.s19").write_bytes((DATA / "ecu_tuned.s19").read_bytes())
    (tmp_path / "sub" / "x.odx-f").write_text(text)
    assert "not in the container" in load_flash_container(tmp_path / "sub" / "x.odx-f").sessions[0].problems[0]


def test_not_a_container(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(FlashContainerError, match="no FLASH"):
        load_flash_container(DATA / "engine_ecu.odx")
    (tmp_path / "bad.pdx").write_bytes(b"not a zip")
    with pytest.raises(FlashContainerError, match="not a PDX package"):
        load_flash_container(tmp_path / "bad.pdx")
