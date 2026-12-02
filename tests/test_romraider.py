"""RomRaider definitions, read as an A2L description, on a raw (.bin) image."""

from __future__ import annotations

import pytest

from nervus.datasets import MemoryImage
from nervus.examples import examples_dir
from nervus.romraider import RomRaiderError, find_rom, is_romraider, load_romraider, rom_list, romraider_to_a2l
from nervus.xdf import load_xdf

DATA = examples_dir() / "data"
DEFS = DATA / "demo_ecu_romraider.xml"


def _values(a2l, image, name):  # type: ignore[no-untyped-def]
    c = a2l.characteristics[name]
    com = {}
    for ax in c.axes:
        if ax.attribute == "COM_AXIS":
            pts = a2l.axis_pts[ax.reference]
            com[ax.reference] = pts.decode(image.read(pts.address, pts.size(a2l)), a2l)
    return c.decode(image.read(c.address, c.size(a2l)), a2l, com)


def test_the_rom_is_found_by_its_id_and_reads_as_the_xdf_does() -> None:
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    roms = rom_list(DEFS.read_text())
    assert [r.xmlid for r in roms] == ["NERVDEMO1", "NERVDEMO2"]  # the base is not a ROM an image can be
    assert find_rom(roms, image).label() == "NERVDEMO1 (Nervus Demo ECU 2026)"  # type: ignore[union-attr]
    a2l = load_romraider(DEFS, image=image)
    assert a2l.skipped == ["Lambda control: switches are not read"]
    xdf = load_xdf(DATA / "demo_ecu.xdf")
    for name in ("Rev_limit", "Idle_speed", "Ignition_advance", "Warm_up_enrichment"):
        assert _values(a2l, image, name) == _values(xdf, image, name), name
    assert a2l.characteristics["Ignition_advance"].description == "Ignition advance"


def test_inherited_tables_at_another_roms_addresses() -> None:
    a2l = load_romraider(DEFS, xmlid="NERVDEMO2")
    assert a2l.characteristics["Rev_limit"].address == 0x200
    assert a2l.axis_pts["Ignition_advance_x_axis"].address == 0x580
    assert "Lambda_control" not in a2l.characteristics  # NERVDEMO2 gives it no address


def test_written_through_the_inverse_scaling(tmp_path) -> None:  # type: ignore[no-untyped-def]
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    a2l = load_romraider(DEFS, image=image)
    warm = a2l.characteristics["Warm_up_enrichment"]
    old = image.read(warm.address, warm.size(a2l))
    image.write(warm.address, warm.encode([1.25, 1.0, 0.9, 0.8, 0.7, 0.5], a2l, old))
    assert image.read(warm.address, 6) == bytes([75, 50, 40, 30, 20, 0])


def test_little_endian_swapped_float_map() -> None:
    import struct

    text = """<roms><rom><romid><xmlid>T1</xmlid><internalidaddress>10</internalidaddress>
      <internalidstring>T1</internalidstring></romid>
      <table type="3D" name="Map" storagetype="float" endian="little" sizex="2" sizey="2" swapxy="true"
             storageaddress="0x20"><scaling expression="x" />
        <table type="X Axis" storageaddress="0x40" storagetype="uint8" />
        <table type="Y Axis" storageaddress="0x42" storagetype="uint8" /></table>
      <table type="3D" name="Flipped" storagetype="uint8" sizex="2" sizey="2" flipy="true" storageaddress="0x60" />
      <table type="1D" name="Blob" storagetype="bloblist" storageaddress="0x70" />
    </rom></roms>"""
    a2l_text = romraider_to_a2l(text)
    assert "left out: Flipped: a flipped table" in a2l_text and "left out: Blob: bloblist storage" in a2l_text
    from nervus.a2l import parse_a2l

    a2l = parse_a2l(a2l_text)
    image = MemoryImage([(0x10, b"T1"), (0x20, struct.pack("<4f", 1, 2, 3, 4)), (0x40, bytes([5, 6, 7, 8]))])
    got = _values(a2l, image, "Map")
    assert got["axes"] == [[5, 6], [7, 8]] and got["values"] == [[1, 2], [3, 4]]  # column by column


def test_errors() -> None:
    with pytest.raises(RomRaiderError, match="not a RomRaider definition"):
        romraider_to_a2l("<XDFFORMAT/>")
    with pytest.raises(RomRaiderError, match="describes 2 ROMs"):
        romraider_to_a2l(DEFS.read_text())
    with pytest.raises(RomRaiderError, match="none of the definition's ROMs"):
        romraider_to_a2l(DEFS.read_text(), image=MemoryImage([(0, b"SOMETHING ELSE")]))
    with pytest.raises(RomRaiderError, match="not in the file"):
        romraider_to_a2l(
            "<roms><rom base='X'><romid><xmlid>A</xmlid><internalidstring>A</internalidstring></romid></rom></roms>"
        )
    assert is_romraider(DEFS) and not is_romraider(DATA / "demo_ecu.xdf")
