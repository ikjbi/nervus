"""LIN: LDF files, frames on the wire, a simulated schedule and frame logs."""

from __future__ import annotations

import pytest

from nervus.examples import examples_dir
from nervus.lin import (
    LinError,
    LinFrame,
    check_schedule,
    checksum,
    decode,
    frame_time,
    is_frame_log,
    load_ldf,
    parse_ldf,
    protected_id,
    read_lin_log,
    simulate,
    write_frames,
)

LDF = examples_dir() / "data" / "body.ldf"


def test_the_wire() -> None:
    assert [protected_id(i) for i in (0x00, 0x10, 0x20, 0x21, 0x3C, 0x3D)] == [0x80, 0x50, 0x20, 0x61, 0x3C, 0x7D]
    assert checksum(0x3C, bytes([0x4A, 0x55, 0x93, 0xE5])) == 0xE6  # classic: the diagnostic frames
    assert checksum(0x10, bytes([0x4A, 0x55, 0x93, 0xE5]), enhanced=False) == 0xE6
    assert checksum(0x10, bytes([0x4A, 0x55, 0x93, 0xE5])) != 0xE6  # enhanced: the protected id counts
    nominal, longest = frame_time(8, 19200)
    assert nominal == pytest.approx(124 / 19200) and longest == pytest.approx(1.4 * nominal)
    with pytest.raises(LinError):
        protected_id(64)


def test_the_example_ldf() -> None:
    ldf = load_ldf(LDF)
    assert ldf.protocol == "2.1" and ldf.bitrate == 19200 and ldf.master == "BCM" and ldf.time_base == 0.005
    assert ldf.slaves == ["DoorDriver", "MirrorDriver"]
    door = ldf.frames["DoorStatus"]
    assert door.frame_id == 0x20 and door.length == 3 and door.publisher == "DoorDriver"
    assert door.decode(bytes([80, 0b10, 25])) == {"WindowPos": 40.0, "WindowFault": 0.0, "PinchDetected": 1.0,
                                                  "MotorCurrent": pytest.approx(2.5)}  # fmt: skip
    cmd = ldf.frames["BCM_Command"]
    assert cmd.encode({"WindowCmd": "down", "ChildLock": "on", "MirrorCmd": 5}) == bytes([0b110, 5])
    assert ldf.signals["WindowCmd"].encoding.text(1) == "up"  # type: ignore[union-attr]
    assert ldf.signals["WindowPos"].encoding.text(255) == "invalid"  # type: ignore[union-attr]
    assert ldf.frames["MirrorStatus"].encode() == bytes([0, 40])  # the initial values: 0 °C
    assert ldf.frames["MasterReq"].length == 8
    assert ldf.schedules["Normal"] == [("BCM_Command", 0.01), ("DoorStatus", 0.01), ("MirrorStatus", 0.01)]
    assert check_schedule(ldf) == []
    assert check_schedule(ldf, "TooFast") == ["DoorStatus: a 5 ms slot, but the frame may take 5.4 ms"]
    with pytest.raises(LinError, match="no signal"):
        cmd.encode({"Nothing": 1})


def test_simulated_and_logged_and_read_back(tmp_path) -> None:  # type: ignore[no-untyped-def]
    ldf = load_ldf(LDF)
    frames = simulate(ldf, 0.3, {"WindowPos": lambda t: 100 * t, "WindowCmd": "up"})
    assert len(frames) == 30 and frames[1].t == pytest.approx(0.01) and all(f.valid() for f in frames)
    channels = decode(ldf, frames)
    t, pos, unit = channels["WindowPos"]
    assert unit == "%" and len(t) == 10 and pos[-1] == pytest.approx(28.0)  # 100 * 0.28 s, in 0.5 % steps
    assert channels["WindowCmd"][1][0] == 1.0
    log = write_frames(frames, tmp_path / "door.csv")
    assert is_frame_log(log)
    again = read_lin_log(log, LDF)
    assert list(again["WindowPos"][1]) == list(pos)
    broken = log.read_text().replace(log.read_text().splitlines()[2], log.read_text().splitlines()[2][:-2] + "00")
    (tmp_path / "broken.csv").write_text(broken)  # one checksum wrong: that frame is left out
    assert len(read_lin_log(tmp_path / "broken.csv", LDF)["WindowPos"][0]) == 9


def test_the_log_reader_and_the_data_inspector_path(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.logs import read_log

    ldf = load_ldf(LDF)
    log = write_frames(simulate(ldf, 1.0, {"MotorCurrent": 3.2}), tmp_path / "lin.csv")
    result = read_log(log, dbc=LDF)
    assert "MotorCurrent" in result.names() and result["MotorCurrent"][-1] == pytest.approx(3.2)


def test_bad_ldf() -> None:
    with pytest.raises(LinError, match="missing"):
        parse_ldf("Frames { A: 1, M, 1 { x, 0; }")
    with pytest.raises(LinError, match="no signal"):
        parse_ldf("Signals { } Frames { A: 1, M, 1 { x, 0; } }")
    with pytest.raises(LinError, match="no frames"):
        parse_ldf('LIN_protocol_version = "2.1";')


def test_command_line(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    from nervus.lin import _main

    assert _main(["show", str(LDF)]) == 0 and "DoorStatus: 3 bytes from DoorDriver" in capsys.readouterr().out
    out = tmp_path / "f.csv"
    assert _main(["simulate", str(LDF), "--seconds", "0.1", "--set", "WindowCmd=up", "--out", str(out)]) == 0
    assert out.read_text().splitlines()[1].startswith("0.000000,0x10,01")
    assert _main(["show", str(tmp_path / "none.ldf")]) == 2


def test_a_frame_without_checksum_column_is_taken_as_valid() -> None:
    assert LinFrame(0.0, 0x10, b"\x01").valid()
