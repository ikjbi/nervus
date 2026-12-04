"""The K-line: KWP2000 messages, the fast and the slow init, the echo, through a simulated cable and ECU."""

from __future__ import annotations

import pytest

from nervus.kline import KLineTransport, SimulatedKLine, checksum, frame, parse
from nervus.kwp import KwpClient, KwpServer
from nervus.obd_sim import CONFIRMED, SimulatedEcu
from nervus.uds import UdsError


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):  # type: ignore[no-untyped-def]
    """The inits wait for the line (2 s for 5 baud): not in tests."""
    monkeypatch.setattr("nervus.kline.time.sleep", lambda _s: None)


def _ecu() -> KwpServer:
    car = SimulatedEcu({"rpm": 900.0}, vin="WVWZZZ1JZXW000001")
    car.dtcs = {"P0171": CONFIRMED | 0x01}
    return KwpServer(car)


def test_messages() -> None:
    m = frame(0x01, 0xF1, bytes([0x1A, 0x90]))
    assert m[:3] == bytes([0x82, 0x01, 0xF1]) and m[-1] == checksum(m[:-1])
    assert parse(m) == (0x01, 0xF1, bytes([0x1A, 0x90]))
    long = frame(0xF1, 0x01, bytes(range(100)))
    assert long[0] == 0x80 and long[3] == 100 and parse(long)[2] == bytes(range(100))
    with pytest.raises(UdsError, match="checksum"):
        parse(m[:-1] + bytes([m[-1] ^ 1]))


@pytest.mark.parametrize("init", ["fast", "slow"])
def test_kwp2000_over_the_k_line(init: str) -> None:
    line = SimulatedKLine(_ecu(), address=0x01)
    transport = KLineTransport(line, target=0x01, init=init)
    assert line.init == init and transport.key_bytes == b"\xef\x8f"
    client = KwpClient(transport)
    assert client.read_did(0xF190) == b"WVWZZZ1JZXW000001"
    assert [d.code for d in client.dtcs()] == ["P0171"]
    transport.close()


def test_a_wrong_address_or_no_cable() -> None:
    with pytest.raises(UdsError, match="fast init"):
        KLineTransport(SimulatedKLine(_ecu(), address=0x01), target=0x10, init="fast", timeout=0.05)
    with pytest.raises(UdsError, match="slow init"):
        KLineTransport(SimulatedKLine(_ecu(), address=0x01), target=0x10, init="slow")

    class Silent:  # a serial port with nothing on it: no echo
        break_condition = False

        def write(self, data: bytes) -> int:
            return len(data)

        def read(self, n: int = 1) -> bytes:
            return b""

        def reset_input_buffer(self) -> None:
            pass

    with pytest.raises(UdsError, match="its own bytes"):
        KLineTransport(Silent(), init="fast")
