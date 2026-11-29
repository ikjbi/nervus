"""Wireless links to an ELM327: WiFi (TCP, against the simulated ECU) and Bluetooth LE (against a fake device)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from nervus.obd import PIDS, Elm327, _main
from nervus.obd_link import BleDevice, BleTransport, LinkError, TcpTransport, _looks_like_address, pick_characteristics
from nervus.obd_sim import SimulatedEcu, ecu, serve_tcp


@pytest.fixture
def car() -> SimulatedEcu:
    sim = ecu("link")
    sim.update({"rpm": 1500, "speed": 40, "coolant_temp": 85})
    return sim


def test_wifi_against_the_simulated_ecu(car: SimulatedEcu) -> None:
    port, stop = serve_tcp(car)
    try:
        elm = Elm327(TcpTransport.parse(f"127.0.0.1:{port}"))
        assert PIDS["rpm"].pid in elm.initialize()
        assert elm.read(PIDS["rpm"]) == 1500.0 and elm.read(PIDS["coolant_temp"]) == 85.0
        elm.close()
        elm = Elm327(TcpTransport("127.0.0.1", port))  # the server takes the next client
        elm.initialize()
        assert elm.read(PIDS["speed"]) == 40.0
        elm.close()
    finally:
        stop()


def test_wifi_cli(car: SimulatedEcu, capsys: pytest.CaptureFixture[str]) -> None:
    port, stop = serve_tcp(car)
    try:
        assert _main(["supported", "--wifi", f"127.0.0.1:{port}"]) == 0
    finally:
        stop()
    assert "rpm" in capsys.readouterr().out


def test_wifi_unreachable() -> None:
    with pytest.raises(LinkError, match="WiFi network"):
        TcpTransport("127.0.0.1", 1, timeout=0.5)


# ---------------------------------------------------------------------------------------------- Bluetooth LE


@dataclass
class Char:
    uuid: str
    properties: list[str]
    max_write_without_response_size: int = 20


@dataclass
class Service:
    uuid: str
    characteristics: list[Char] = field(default_factory=list)


def std(short: str) -> str:
    return f"0000{short}-0000-1000-8000-00805f9b34fb"


class FakeBleAdapter:
    """A BLE ELM327: what is written to its write characteristic is answered as notifications, in small pieces
    as real adapters do."""

    def __init__(self, sim: SimulatedEcu, services: list[Service]) -> None:
        self.sim, self.services = sim, services
        self.callback: Any = None
        self.written: list[bytes] = []
        self._line = b""

    async def connect(self) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def start_notify(self, char: Char, callback: Any) -> None:
        self.callback = callback

    async def write_gatt_char(self, char: Char, data: bytes, response: bool = False) -> None:
        self.written.append(bytes(data))
        self._line += data
        while b"\r" in self._line:
            line, self._line = self._line.split(b"\r", 1)
            reply = (self.sim.elm327(line.decode()) + "\r\r>").encode()
            for k in range(0, len(reply), 7):
                self.callback(char, bytearray(reply[k : k + 7]))


def test_ble_with_a_fake_adapter(car: SimulatedEcu) -> None:
    notify_write = Char("bef8d6c9-9c21-4c9e-b632-bd58c1009f9f", ["read", "write", "notify"])
    services = [Service(std("1800"), [Char(std("2a00"), ["read"])]),
                Service("e7810a71-73ae-499d-8c15-faa9aef0c3f2", [notify_write])]  # fmt: skip
    fake = FakeBleAdapter(car, services)
    link = BleTransport("vLinker", client_factory=lambda _d: fake)
    elm = Elm327(link)
    assert PIDS["rpm"].pid in elm.initialize()
    assert elm.read(PIDS["rpm"]) == 1500.0
    elm.command("0100 0D 0C 05 0B")  # longer than one BLE packet: written in pieces of 20 bytes
    assert max(len(w) for w in fake.written) <= 20
    elm.close()


def test_pick_characteristics() -> None:
    fff = Service(std("fff0"), [Char(std("fff1"), ["notify"]), Char(std("fff2"), ["write-without-response"])])
    notify, write = pick_characteristics([Service(std("180a")), fff])
    assert notify.uuid == std("fff1") and write.uuid == std("fff2")
    # an unknown vendor service: one notifying and one writable characteristic
    vendor = Service("12345678-aaaa-bbbb-cccc-1234567890ab",
                     [Char("a1", ["notify"]), Char("a2", ["write"])])  # fmt: skip
    battery = Service(std("180f"), [Char(std("2a19"), ["read", "notify"])])
    notify, write = pick_characteristics([battery, vendor])
    assert (notify.uuid, write.uuid) == ("a1", "a2")
    with pytest.raises(LinkError, match="not an OBD adapter"):
        pick_characteristics([battery])


def test_addresses_and_names() -> None:
    assert _looks_like_address("AA:BB:CC:DD:EE:FF")
    assert _looks_like_address("5D0C2F7A-1B6E-4C9A-9C1A-2E5B6A7C8D9E")  # macOS
    assert not _looks_like_address("vLinker MC-IOS")
    assert BleDevice("vLinker MC-IOS", "x").looks_like_obd and not BleDevice("JBL Flip 5", "y").looks_like_obd
