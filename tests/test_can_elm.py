import threading
import time

import pytest

can = pytest.importorskip("can")

from nervus.can_elm import ElmBus, parse_line  # noqa: E402


class _Monitor:
    """An adapter in monitor mode: OK to every command, then the frames of a car, a line at a time."""

    def __init__(self, lines: list[str]) -> None:
        self.lines = list(lines)
        self.written: list[bytes] = []
        self.monitoring = False
        self.lock = threading.Lock()
        self.sti = b"?"

    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        if data in (b"ATMA\r", b"STMA\r"):
            self.monitoring = True
        elif self.monitoring and data == b"\r":
            self.monitoring = False
        return len(data)

    def read_until(self, expected: bytes) -> bytes:
        if expected == b">":
            return (self.sti if self.written[-1] == b"STI\r" else b"OK") + b"\r\r>"
        with self.lock:
            if self.monitoring and self.lines:
                return (self.lines.pop(0) + "\r").encode()
        time.sleep(0.01)
        return b""


def test_parsing_monitor_lines() -> None:
    assert parse_line("7E8 03 41 0D 32 00 00 00 00") == (0x7E8, False, bytes([3, 0x41, 0x0D, 0x32, 0, 0, 0, 0]))
    assert parse_line("18DAF110 03 41 0D 32") == (0x18DAF110, True, bytes([3, 0x41, 0x0D, 0x32]))
    assert parse_line("7E80341") == (0x7E8, False, bytes([3, 0x41]))
    assert parse_line("BUFFER FULL") is None and parse_line("") is None


def test_an_elm327_as_a_listener() -> None:
    lines = ["100 01 02 03", "BUFFER FULL", "3E9 12 34 10 00 00 00 00 00", "7E8 03 41 0D 32 00 00 00 00"]
    adapter = _Monitor(lines)
    bus = ElmBus(adapter, 500_000)
    try:
        got = [bus.recv(1.0) for _ in range(3)]
        assert [m.arbitration_id for m in got] == [0x100, 0x3E9, 0x7E8] and bytes(got[0].data) == b"\x01\x02\x03"
        assert bus.overflows == 1 and adapter.written.count(b"ATMA\r") == 2  # monitoring started again
        assert b"ATSP6\r" in adapter.written and b"ATCAF0\r" in adapter.written
        with pytest.raises(can.CanOperationError):
            bus.send(can.Message(arbitration_id=1, data=b"x"))
    finally:
        bus.shutdown()
    assert not adapter.monitoring


def test_an_obdlink_uses_its_own_monitor() -> None:
    adapter = _Monitor(["7E8 03 41 0D 32 00 00 00 00"])
    adapter.sti = b"STN1110 v4.0.1"
    bus = ElmBus(adapter, 500_000)
    try:
        assert bus.stn and bus.recv(1.0).arbitration_id == 0x7E8 and b"STMA\r" in adapter.written
    finally:
        bus.shutdown()
