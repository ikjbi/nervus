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
        self.answers = {b"0100\r": b"SEARCHING...\r7E8 06 41 00 BE 3F A8 13", b"ATDPN\r": b"A6"}
        """What a car on 11-bit CAN at 500 kbit/s answers while the adapter searches (``ATSP0``)."""

    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        if data in (b"ATMA\r", b"STMA\r"):
            self.monitoring = True
        elif self.monitoring and data == b"\r":
            self.monitoring = False
        return len(data)

    def read_until(self, expected: bytes) -> bytes:
        if expected == b">":
            last = self.written[-1]
            return (self.sti if last == b"STI\r" else self.answers.get(last, b"OK")) + b"\r\r>"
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


@pytest.mark.parametrize(
    ("dpn", "expected", "protocol"),
    [(b"A6", (500_000, False), b"ATSP6\r"), (b"A7", (500_000, True), b"ATSP7\r"), (b"8", (250_000, False), b"ATSP8\r"),
     (b"A9", (250_000, True), b"ATSP9\r")],
)  # fmt: skip
def test_the_bit_rate_is_asked_from_the_car(dpn: bytes, expected: tuple[int, bool], protocol: bytes) -> None:
    adapter = _Monitor([])
    adapter.answers[b"ATDPN\r"] = dpn
    bus = ElmBus(adapter, None)
    try:
        assert (bus.bitrate, bus.extended) == expected
        assert adapter.written.index(b"ATSP0\r") < adapter.written.index(b"0100\r") < adapter.written.index(protocol)
        assert adapter.written.index(b"0100\r") < adapter.written.index(b"ATCAF0\r")  # formatted while asking
    finally:
        bus.shutdown()


def test_a_250_kbit_bus_uses_protocol_8() -> None:
    """6 and 7 are 500 kbit/s (11- and 29-bit identifiers), 8 and 9 are 250 kbit/s."""
    for bitrate, extended, protocol in [(250_000, False, b"ATSP8\r"), (500_000, True, b"ATSP7\r")]:
        adapter = _Monitor([])
        bus = ElmBus(adapter, bitrate, extended=extended)
        bus.shutdown()
        assert protocol in adapter.written


@pytest.mark.parametrize(("answer", "dpn", "says"), [(b"UNABLE TO CONNECT", b"0", "ignition"),
                                                    (b"41 00 BE 3F A8 13", b"A3", "not CAN")])  # fmt: skip
def test_a_car_without_can_or_switched_off_is_explained(answer: bytes, dpn: bytes, says: str) -> None:
    adapter = _Monitor([])
    adapter.answers = {b"0100\r": answer, b"ATDPN\r": dpn}
    with pytest.raises(can.CanInitializationError, match=says):
        ElmBus(adapter, None)


def test_asking_the_car_while_listening() -> None:
    """With one adapter: it stops listening once a second, asks for engine speed and speed, and listens again; the
    questions and answers come with the frames, so the Reverse tab has a reference to fit to."""
    from nervus.can_reverse import obd_references

    adapter = _Monitor(["0C9 00 1F 40 00 00 00 00 01"] * 50)
    adapter.answers[b"02010C0000000000\r"] = b"7E8 04 41 0C 1F 40 00 00 00"
    adapter.answers[b"02010D0000000000\r"] = b"7E8 03 41 0D 32 00 00 00 00"
    bus = ElmBus(adapter, 500_000, ask=[0x0C, 0x0D], ask_every=0.05)
    try:
        frames = []
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            m = bus.recv(0.05)
            if m is not None:
                frames.append((m.timestamp, m.arbitration_id, m.is_extended_id, bytes(m.data)))
    finally:
        bus.shutdown()
    ids = {f[1] for f in frames}
    assert {0x0C9, 0x7DF, 0x7E8} <= ids and b"ATSH7DF\r" in adapter.written
    assert adapter.written.count(b"ATMA\r") >= 2  # listening again after asking
    refs = obd_references(frames)
    assert any(abs(v[1][0] - 2000) < 1 for v in refs.values()), refs.keys()
