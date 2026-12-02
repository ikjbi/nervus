"""Checksums inside a memory image: computed, checked and corrected after an edit."""

from __future__ import annotations

import struct

import pytest

from nervus.datasets import MemoryImage
from nervus.examples import examples_dir
from nervus.image_checksums import (
    ChecksumBlock,
    ChecksumError,
    _main,
    check,
    correct,
    load_blocks,
    parse_blocks,
    save_blocks,
)

DATA = examples_dir() / "data"


def _image() -> MemoryImage:
    return MemoryImage([(0, bytes(range(16)) + b"\x00\x00\x00\x00")])


@pytest.mark.parametrize(("algorithm", "order", "form", "expected"), [
    ("sum8", "big", "plain", sum(range(16)) & 0xFF),
    ("sum16", "big", "complement", ~sum(range(16)) & 0xFFFF),
    ("sum16w", "big", "plain", sum(struct.unpack(">8H", bytes(range(16)))) & 0xFFFF),
    ("sum16w", "little", "plain", sum(struct.unpack("<8H", bytes(range(16)))) & 0xFFFF),
    ("sum32w", "little", "negate", -sum(struct.unpack("<4I", bytes(range(16)))) & 0xFFFFFFFF),
    ("xor8", "big", "plain", 0),  # 0 ^ 1 ^ … ^ 15
    ("crc32", "big", "plain", 0xCECEE288),
])  # fmt: skip
def test_algorithms(algorithm: str, order: str, form: str, expected: int) -> None:
    block = ChecksumBlock("b", 0, 15, 16, algorithm, order, form)
    assert block.compute(_image()) == expected


def test_crc16_and_a_checksum_inside_its_range() -> None:
    assert ChecksumBlock("c", 0, 8, 16, "crc16").compute(MemoryImage([(0, b"123456789" + b"\0" * 11)])) == 0x29B1
    image = _image()
    inside = ChecksumBlock("in", 0, 19, 18, "sum16", form="negate")  # the last two bytes hold it
    image.write(18, b"\xab\xcd")
    assert inside.compute(image) == (-sum(range(16))) & 0xFFFF  # its own bytes count as zero
    correct(image, [inside])
    total = sum(image.read(0, 18)) + int.from_bytes(image.read(18, 2), "big")
    assert total & 0xFFFF == 0  # negate: the range and the checksum add up to zero


def test_the_example_image_and_an_edit(tmp_path) -> None:  # type: ignore[no-untyped-def]
    blocks = load_blocks(DATA / "demo_ecu.nervsum")
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    assert [(n, ok) for n, ok, _s, _c in check(image, blocks)] == [("Calibration", True)]
    image.write(0x100, b"\x70\x00")  # a higher rev limit
    assert not check(image, blocks)[0][1]
    assert correct(image, blocks) == ["Calibration"] and check(image, blocks)[0][1]
    assert correct(image, blocks) == []
    again = load_blocks(save_blocks(blocks, tmp_path / "copy"))
    assert again == blocks


def test_command_line(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    image = MemoryImage.load(DATA / "demo_ecu.bin")
    image.write(0x102, b"\x60")
    image.save(tmp_path / "edited.bin")
    sums = str(DATA / "demo_ecu.nervsum")
    assert _main(["check", str(tmp_path / "edited.bin"), sums]) == 1 and "WRONG" in capsys.readouterr().out
    assert _main(["correct", str(tmp_path / "edited.bin"), sums]) == 0
    assert "corrected Calibration" in capsys.readouterr().out
    assert _main(["check", str(tmp_path / "edited.bin"), sums]) == 0


def test_bad_descriptions(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ChecksumError, match="algorithm is one of"):
        parse_blocks([{"start": 0, "end": 1, "store": 2, "algorithm": "md5"}])
    with pytest.raises(ChecksumError, match="not a number"):
        parse_blocks([{"start": "zero", "end": 1, "store": 2}])
    with pytest.raises(ChecksumError, match="ends before"):
        parse_blocks([{"start": 9, "end": 1, "store": 2}])
    with pytest.raises(ChecksumError, match="whole number"):
        ChecksumBlock("w", 0, 2, 16, "sum16w").compute(_image())
    (tmp_path / "x.nervsum").write_text("{")
    with pytest.raises(ChecksumError, match="not JSON"):
        load_blocks(tmp_path / "x.nervsum")
