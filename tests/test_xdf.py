"""TunerPro XDF definitions, read as an A2L description, on a raw (.bin) image."""

from __future__ import annotations

import pytest

from nervus.datasets import MemoryImage
from nervus.examples import examples_dir
from nervus.xdf import XdfError, load_xdf, xdf_to_a2l

DATA = examples_dir() / "data"


def _values(a2l, image, name):  # type: ignore[no-untyped-def]
    c = a2l.characteristics[name]
    com = {}
    for ax in c.axes:
        if ax.attribute == "COM_AXIS":
            pts = a2l.axis_pts[ax.reference]
            com[ax.reference] = pts.decode(image.read(pts.address, pts.size(a2l)), a2l)
    return c.decode(image.read(c.address, c.size(a2l)), a2l, com)


def test_the_demo_definition() -> None:
    a2l = load_xdf(DATA / "demo_ecu.xdf")
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    assert sorted(a2l.characteristics) == ["Idle_speed", "Ignition_advance", "Rev_limit", "Warm_up_enrichment"]
    assert a2l.skipped == ["Lambda control on: flags are not read"]
    rev = a2l.characteristics["Rev_limit"]
    assert rev.description == "Rev limit" and (rev.lower, rev.upper) == (3000, 8000)
    assert _values(a2l, image, "Rev_limit")["values"] == [6500.0]
    advance = _values(a2l, image, "Ignition_advance")
    assert advance["axes"] == [[800, 1500, 2000, 2500, 3000, 4000, 5000, 6000], [0, 20, 40, 60, 80, 100]]
    assert advance["values"][0][:3] == [10.0, 6.0, 2.0] and advance["values"][0][3] == -2.0  # signed bytes
    warm = _values(a2l, image, "Warm_up_enrichment")
    assert warm["axes"] == [[-20, 0, 20, 40, 60, 80]] and warm["values"][0] == pytest.approx(1.6)


def test_edited_and_saved_as_a_raw_image(tmp_path) -> None:  # type: ignore[no-untyped-def]
    a2l = load_xdf(DATA / "demo_ecu.xdf")
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    rev = a2l.characteristics["Rev_limit"]
    image.write(rev.address, rev.encode([6800.0], a2l, image.read(rev.address, rev.size(a2l))))
    out = image.save(tmp_path / "tuned.bin")
    assert out.stat().st_size == 0x1000  # the same size as the original read-out
    again = MemoryImage.load(out)
    assert _values(a2l, again, "Rev_limit")["values"] == [6800.0]
    assert again.read(0x400, 48) == MemoryImage.load(DATA / "demo_ecu.bin").read(0x400, 48)  # nothing else changed


def test_little_endian_column_order_and_base_offset() -> None:
    text = """<XDFFORMAT version="1.60"><XDFHEADER><BASEOFFSET offset="0x1000" subtract="1" />
      <DEFAULTS lsbfirst="1" /></XDFHEADER>
      <XDFTABLE><title>Small map</title>
        <XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
        <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x1010" mmedelementsizebits="16" mmedtypeflags="0x06"
          mmedrowcount="2" mmedcolcount="2" /></XDFAXIS></XDFTABLE>
      <XDFTABLE><title>Strided</title><XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8"
        mmedmajorstridebits="16" mmedrowcount="2" mmedcolcount="2" /></XDFAXIS></XDFTABLE>
    </XDFFORMAT>"""
    a2l_text = xdf_to_a2l(text)
    assert "left out: Strided: gaps between the elements (strides)" in a2l_text
    from nervus.a2l import parse_a2l

    a2l = parse_a2l(a2l_text)
    c = a2l.characteristics["Small_map"]
    assert c.address == 0x10 and c.byte_order == "MSB_LAST"
    image = MemoryImage([(0x10, bytes([1, 0, 2, 0, 3, 0, 4, 0]))])  # column by column: x0 (y0, y1), x1 (y0, y1)
    assert _values(a2l, image, "Small_map")["values"] == [[1, 2], [3, 4]]


def test_not_an_xdf_file() -> None:
    with pytest.raises(XdfError, match="not an XDF file"):
        xdf_to_a2l("<A2L/>")
    with pytest.raises(XdfError, match="nothing Nervus can read"):
        xdf_to_a2l("<XDFFORMAT><XDFFLAG><title>x</title></XDFFLAG></XDFFORMAT>")
