"""Calibration data sets: Intel HEX and S-record images, DCM files, and the values in an image by its A2L file."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_calibration import A2L, ecu_memory

from nervus.a2l import parse_a2l
from nervus.datasets import (
    DataSetError,
    MemoryImage,
    Value,
    _main,
    apply,
    compare,
    dcm_text,
    from_image,
    merge,
    parse_dcm,
    read_dcm,
    write_dcm,
)


def test_memory_image_segments() -> None:
    img = MemoryImage([(0x100, b"\x01\x02"), (0x104, b"\x05")])
    assert img.segments == [(0x100, b"\x01\x02"), (0x104, b"\x05")]
    img.write(0x102, b"\x03\x04", extend=True)  # fills the hole: one segment
    assert img.segments == [(0x100, b"\x01\x02\x03\x04\x05")] and img.read(0x101, 3) == b"\x02\x03\x04"
    img.write(0x100, b"\xff")
    with pytest.raises(DataSetError, match="no data at 0x105"):
        img.write(0x105, b"\x00")  # a calibration does not make the image bigger
    with pytest.raises(DataSetError):
        img.read(0xFF, 2)
    other = MemoryImage([(0x100, b"\xff\x02\x03\x00\x05\x06")])
    assert img.differences(other) == [(0x103, 1), (0x105, 1)]


def test_hex_and_srec_round_trip(tmp_path: Path) -> None:
    data = bytes(range(256)) * 3
    img = MemoryImage([(0xFFF0, data[:40]), (0x0800_0000, data)], start=0x0800_0101)  # crosses 64 KiB, and high
    for suffix in (".hex", ".s19", ".s37"):
        back = MemoryImage.load(img.save(tmp_path / f"x{suffix}"))
        assert back.segments == img.segments and back.start == img.start
    text = (tmp_path / "x.hex").read_text()
    assert ":020000040001F9" in text and text.rstrip().endswith(":00000001FF")
    assert (tmp_path / "x.s19").read_text().startswith("S0")
    assert "S3" in (tmp_path / "x.s19").read_text()  # addresses above 16 MiB: S3 records
    small = MemoryImage([(0x1000, b"\x01\x02")])
    assert small.to_srec().splitlines()[1].startswith("S1")


@pytest.mark.parametrize(("text", "message"), [
    (":0300300002337A1F\n:00000001FF\n", "checksum"),  # last byte wrong
    (":0300300002337A\n", "length"),
    ("S1130000285F245F2212226A000424290008237C2B\n", "checksum"),  # 2A is right
])  # fmt: skip
def test_broken_files(text: str, message: str) -> None:
    with pytest.raises(DataSetError, match=message):
        MemoryImage.from_hex(text) if text.startswith(":") else MemoryImage.from_srec(text)


def test_reference_records() -> None:
    """Records from the format descriptions decode as documented."""
    img = MemoryImage.from_hex(":0B0010006164647265737320676170A7\n:00000001FF\n")
    assert img.read(0x10, 11) == b"address gap"
    img = MemoryImage.from_srec("S00F000068656C6C6F202020202000003C\nS11F00007C0802A6900100049421FFF07C6C1B787C8C23783C6000003863000026\n"
                                "S5030001FB\nS9030000FC\n")  # fmt: skip
    assert img.read(0, 4) == bytes.fromhex("7C0802A6") and img.start == 0


DCM = """
* a data set
KONSERVIERUNG_FORMAT 2.0

FESTWERT idle_rpm
   LANGNAME "idle speed"
   EINHEIT_W "rpm"
   WERT 850.0
END

FESTWERTEBLOCK gains 3
   WERT 1.5 -2.0
   WERT 0.5
END

KENNLINIE fan_curve 3
   EINHEIT_X "degC"
   ST/X -10.0 60.0 100.0
   WERT 0.0 60.0 -100.0
END

KENNFELD spark 3 2
   ST/X 1000.0 2000.0 3000.0
   ST/Y 0.0
   WERT 0.0 40.0 80.0
   ST/Y 50.0
   WERT 20.0 60.0 100.0
END

FESTWERT gear_default
   TEXT "D"
END

TEXTSTRING version
   TEXT "v1.2"
END
"""


def test_dcm_read_write() -> None:
    data = parse_dcm(DCM)
    assert data["idle_rpm"].values == 850.0 and data["idle_rpm"].unit == "rpm"
    assert data["gains"].values == [1.5, -2.0, 0.5]
    assert data["fan_curve"].axes == [[-10.0, 60.0, 100.0]] and data["fan_curve"].values == [0.0, 60.0, -100.0]
    assert data["spark"].values == [[0.0, 20.0], [40.0, 60.0], [80.0, 100.0]]  # values[x][y]
    assert data["spark"].axes == [[1000.0, 2000.0, 3000.0], [0.0, 50.0]]
    assert data["gear_default"].text == "D" and data["version"].values == "v1.2"
    again = parse_dcm(dcm_text(data))
    assert compare(data, again) == [] and again["spark"].values == data["spark"].values
    with pytest.raises(DataSetError, match="has no END"):
        parse_dcm("FESTWERT x\n   WERT 1\n")
    with pytest.raises(DataSetError, match="3 values for 2 axis points"):
        parse_dcm("KENNLINIE c 2\n ST/X 1 2\n WERT 1 2 3\nEND\n")


def test_values_of_an_image_by_its_a2l_file(tmp_path: Path) -> None:
    a2l = parse_a2l(A2L)
    img = MemoryImage([(0, bytes(ecu_memory()))])
    data = from_image(img, a2l)
    assert data["idle_rpm"].values == 800.0
    assert data["gains"].values == [1.5, -2.0, 0.25]
    assert data["fan_curve"].axes == [[-10.0, 60.0, 100.0]] and data["fan_curve"].values == [0, 50, -100]
    assert data["rpm_axis"].kind == "AXIS_PTS" and data["rpm_axis"].values == [1000.0, 2000.0, 3000.0]
    assert data["spark"].axes[0] == [1000.0, 2000.0, 3000.0]
    write_dcm(data, tmp_path / "ecu.dcm")
    assert compare(data, read_dcm(tmp_path / "ecu.dcm"), tolerance=1e-6) == []

    tuned = merge(data, parse_dcm(DCM), ["idle_rpm", "gains", "fan_curve"])
    tuned["out_of_range"] = Value("VALUE", 1.0)
    tuned["fan_curve"].values = [0.0, 60.0, -100.0]
    res = apply(img, a2l, tuned)
    assert "idle_rpm" in res.written and "gains" in res.written and res.unknown == ["out_of_range"]
    assert from_image(img, a2l)["idle_rpm"].values == 850.0
    diffs = {d.name: d for d in compare(data, from_image(img, a2l))}
    assert set(diffs) == {"idle_rpm", "gains", "fan_curve"} and diffs["gains"].changed == 1
    assert diffs["idle_rpm"].max_delta == pytest.approx(50.0)
    too_fast = {"idle_rpm": Value("VALUE", 5000.0)}  # the A2L allows 500 .. 1200 rpm
    assert apply(img, a2l, too_fast).outside == ["idle_rpm"]
    assert from_image(img, a2l)["idle_rpm"].values == 850.0  # unchanged


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a2l_path = tmp_path / "ecu.a2l"
    a2l_path.write_text(A2L)
    image = MemoryImage([(0, bytes(ecu_memory()))]).save(tmp_path / "ecu.hex")
    assert _main(["convert", str(image), str(tmp_path / "ecu.s19")]) == 0
    assert _main(["read", str(tmp_path / "ecu.s19"), "--a2l", str(a2l_path), "--out", str(tmp_path / "a.dcm")]) == 0
    (tmp_path / "t.dcm").write_text(DCM.split("KENNFELD")[0])
    assert _main(["write", str(image), str(tmp_path / "t.dcm"), "--a2l", str(a2l_path),
                  "--out", str(tmp_path / "new.hex")]) == 0  # fmt: skip
    assert _main(["compare", str(image), str(tmp_path / "new.hex"), "--a2l", str(a2l_path)]) == 1
    out = capsys.readouterr().out
    assert "idle_rpm: 1 values differ, by up to 50" in out and "3 differences" in out
    assert _main(["merge", str(tmp_path / "a.dcm"), str(tmp_path / "t.dcm"), "--names", "idle_rpm",
                  "--out", str(tmp_path / "m.dcm")]) == 0  # fmt: skip
    assert read_dcm(tmp_path / "m.dcm")["idle_rpm"].values == 850.0
    assert _main(["info", str(image)]) == 0 and "12288 bytes" in capsys.readouterr().out
    assert _main(["read", str(image), "--a2l", str(tmp_path / "missing.a2l"), "--out", "x.dcm"]) == 2


CDF = """<?xml version="1.0" encoding="UTF-8"?>
<MSRSW><SHORT-NAME>x</SHORT-NAME><CATEGORY>CDF20</CATEGORY><SW-SYSTEMS><SW-SYSTEM><SHORT-NAME>ECU</SHORT-NAME>
<SW-INSTANCE-SPEC><SW-INSTANCE-TREE><SHORT-NAME>t</SHORT-NAME><CATEGORY>NO_VCD</CATEGORY>
<SW-INSTANCE><SHORT-NAME>idle_rpm</SHORT-NAME><CATEGORY>VALUE</CATEGORY>
  <SW-VALUE-CONT><UNIT-DISPLAY-NAME>rpm</UNIT-DISPLAY-NAME><SW-VALUES-PHYS><V>850</V></SW-VALUES-PHYS></SW-VALUE-CONT>
</SW-INSTANCE>
<SW-INSTANCE><SHORT-NAME>gear_default</SHORT-NAME><CATEGORY>VALUE</CATEGORY>
  <SW-VALUE-CONT><SW-VALUES-PHYS><VT>D</VT></SW-VALUES-PHYS></SW-VALUE-CONT></SW-INSTANCE>
<SW-INSTANCE><SHORT-NAME>spark</SHORT-NAME><CATEGORY>MAP</CATEGORY>
  <SW-VALUE-CONT><SW-VALUES-PHYS><VG><V>1</V><V>2</V></VG><VG><V>3</V><V>4</V></VG><VG><V>5</V><V>6</V></VG>
  </SW-VALUES-PHYS></SW-VALUE-CONT>
  <SW-AXIS-CONTS><SW-AXIS-CONT><CATEGORY>STD_AXIS</CATEGORY><SW-VALUES-PHYS><V>1000</V><V>2000</V><V>3000</V>
  </SW-VALUES-PHYS></SW-AXIS-CONT><SW-AXIS-CONT><CATEGORY>STD_AXIS</CATEGORY><SW-VALUES-PHYS><V>0</V><V>50</V>
  </SW-VALUES-PHYS></SW-AXIS-CONT></SW-AXIS-CONTS></SW-INSTANCE>
</SW-INSTANCE-TREE></SW-INSTANCE-SPEC></SW-SYSTEM></SW-SYSTEMS></MSRSW>
"""


def test_cdf_read_write(tmp_path: Path) -> None:
    from nervus.datasets import cdf_text, parse_cdf, read_data_file, write_data_file

    data = parse_cdf(CDF)
    assert data["idle_rpm"].values == 850.0 and data["idle_rpm"].unit == "rpm"
    assert data["gear_default"].text == "D"
    assert data["spark"].values == [[1, 2], [3, 4], [5, 6]] and data["spark"].axes == [[1000, 2000, 3000], [0, 50]]
    full = parse_dcm(DCM)
    again = parse_cdf(cdf_text(full))
    assert compare(full, again) == [] and again["spark"].values == full["spark"].values
    assert again["version"].values == "v1.2" and again["gear_default"].text == "D"
    # DCM <-> CDF by the file suffix
    write_data_file(full, tmp_path / "a.cdfx")
    write_data_file(read_data_file(tmp_path / "a.cdfx"), tmp_path / "b.dcm")
    assert compare(full, read_data_file(tmp_path / "b.dcm")) == []
    with pytest.raises(DataSetError, match="not a CDF file"):
        parse_cdf("<MSRSW>")


def test_cdf_from_an_image_and_the_command_line(tmp_path: Path) -> None:
    a2l_path = tmp_path / "ecu.a2l"
    a2l_path.write_text(A2L)
    image = MemoryImage([(0, bytes(ecu_memory()))]).save(tmp_path / "ecu.hex")
    assert _main(["read", str(image), "--a2l", str(a2l_path), "--out", str(tmp_path / "ecu.cdfx")]) == 0
    assert "<CATEGORY>MAP</CATEGORY>" in (tmp_path / "ecu.cdfx").read_text()
    assert _main(["compare", str(tmp_path / "ecu.cdfx"), str(image), "--a2l", str(a2l_path)]) == 0


def test_convert_dcm_and_cdf(tmp_path: Path) -> None:
    (tmp_path / "a.dcm").write_text(DCM)
    assert _main(["convert", str(tmp_path / "a.dcm"), str(tmp_path / "a.cdfx")]) == 0
    assert compare(parse_dcm(DCM), read_dcm(tmp_path / "a.dcm")) == []
    from nervus.datasets import read_cdf

    assert compare(parse_dcm(DCM), read_cdf(tmp_path / "a.cdfx")) == []
