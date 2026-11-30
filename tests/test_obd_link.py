"""Wireless links to an ELM327: WiFi (TCP, against the simulated ECU) and Bluetooth LE (against a fake device)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest

from nervus.obd import PIDS, Elm327, RecordingInterruptedError, _main, record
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


# ------------------------------------------------------------------------------------- failures of the link


class _SlowThenFine:
    """A transport whose first reply comes after its time-out: the late rest must not be read as the next
    command's reply."""

    def __init__(self, sim: SimulatedEcu) -> None:
        self.sim = sim
        self.pending = b""
        self.late = b""
        self.calls = 0

    def write(self, data: bytes) -> int:
        self.calls += 1
        reply = (self.sim.elm327(data.decode().strip()) + "\r\r>").encode()
        if self.calls == 1:  # timed out: only half arrives now, the rest later
            self.pending, self.late = reply[:4], reply[4:]
        else:
            self.pending += self.late + reply  # the late rest arrives first
            self.late = b""
        return len(data)

    def read_until(self, expected: bytes) -> bytes:
        k = self.pending.find(expected)
        out, self.pending = (self.pending, b"") if k < 0 else (self.pending[: k + 1], self.pending[k + 1 :])
        return out

    def discard(self) -> None:
        self.pending = b""


def test_a_late_reply_does_not_shift_the_answers(car: SimulatedEcu) -> None:
    link = _SlowThenFine(car)
    elm = Elm327(link)
    assert elm.read(PIDS["speed"]) is None  # timed out
    assert elm.read(PIDS["rpm"]) == 1500.0  # its own answer, not the late rest of the speed reply
    assert elm.read(PIDS["coolant_temp"]) == 85.0


def test_wifi_discard_drops_waiting_input(car: SimulatedEcu) -> None:
    port, stop = serve_tcp(car)
    try:
        link = TcpTransport("127.0.0.1", port)
        link.write(b"010C\r")
        time.sleep(0.3)  # the reply is waiting in the socket
        link.discard()
        link.write(b"010D\r")
        assert "41 0D" in link.read_until(b">").decode()
        link.close()
    finally:
        stop()


def test_a_recording_keeps_what_came_before_the_link_failed() -> None:
    class Failing:
        def __init__(self) -> None:
            self.n = 0
            self.supported: set[int] = set()

        def read(self, pid: Any) -> float:
            self.n += 1
            if self.n > 6:
                raise LinkError("the Bluetooth LE adapter stopped answering")
            return 1000.0

    with pytest.raises(RecordingInterruptedError) as info:
        record(Failing(), ["rpm", "speed"], duration=0)
    res = info.value.result
    assert len(res.t) == 3 and res.unit("rpm") == "rpm" and "after 3 samples" in str(info.value)


def test_ble_errors_become_link_errors(car: SimulatedEcu) -> None:
    notify_write = Char("bef8d6c9-9c21-4c9e-b632-bd58c1009f9f", ["read", "write", "notify"])
    fake = FakeBleAdapter(car, [Service("e7810a71-73ae-499d-8c15-faa9aef0c3f2", [notify_write])])
    link = BleTransport("x", client_factory=lambda _d: fake)

    async def gone(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("Not connected")  # what bleak raises (BleakError is not an OSError)

    fake.write_gatt_char = gone  # type: ignore[method-assign]
    with pytest.raises(LinkError, match="stopped answering"):
        link.write(b"010C\r")
    link.close()
    assert not link._thread.is_alive() and link._loop.is_closed()


def test_no_thread_is_left_when_no_adapter_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    monkeypatch.setattr("nervus.obd_link.scan_ble", lambda _t=5.0: [BleDevice("JBL Flip 5", "AA:BB:CC:DD:EE:FF")])
    monkeypatch.setattr("nervus.obd_link._bleak", lambda: type("B", (), {"BleakClient": object}))
    monkeypatch.setattr("nervus.obd_link.check_bluetooth_access", lambda: None)
    before = threading.active_count()
    with pytest.raises(LinkError, match="no Bluetooth LE device named like"):
        BleTransport("vLinker")
    assert threading.active_count() == before


def test_macos_bluetooth_permission_is_checked_in_a_separate_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS ends a program that uses Bluetooth without permission at once (SIGABRT): the check runs in a child
    process, and the program itself gets an error with what to do instead of being killed."""
    import subprocess

    import nervus.obd_link as link

    calls: list[list[str]] = []

    def aborted(cmd, **_kw):  # type: ignore[no-untyped-def]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, -6)

    monkeypatch.setattr(link.sys, "platform", "darwin")
    monkeypatch.setattr(link, "_ACCESS", {"checked": False})
    monkeypatch.setattr(link.subprocess, "run", aborted)
    with pytest.raises(LinkError, match="Privacy & Security"):
        link.check_bluetooth_access()
    monkeypatch.setattr(link.subprocess, "run", lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0))
    link.check_bluetooth_access()
    link.check_bluetooth_access()  # checked once
    assert link._ACCESS["checked"] and len(calls) == 1
    monkeypatch.setattr(link.sys, "frozen", True, raising=False)  # the app from the release page has the permission
    monkeypatch.setattr(link, "_ACCESS", {"checked": False})
    monkeypatch.setattr(link.subprocess, "run", aborted)
    link.check_bluetooth_access()


def test_a_slow_protocol_search_is_waited_for(car: SimulatedEcu) -> None:
    """The first request makes the adapter search the car's protocol, which can take longer than the time-out:
    the answer comes in pieces, the last one after two time-outs."""

    class Searching:
        def __init__(self) -> None:
            self.chunks: list[bytes] = []

        def write(self, data: bytes) -> int:
            reply = car.elm327(data.decode().strip())
            if data.startswith(b"0100"):
                self.chunks = [b"SEARCHING...", b"", (reply + "\r\r>").encode()]  # two time-outs, then the answer
            else:
                self.chunks = [(reply + "\r\r>").encode()]
            return len(data)

        def read_until(self, expected: bytes) -> bytes:
            return self.chunks.pop(0) if self.chunks else b""

    elm = Elm327(Searching())
    assert PIDS["rpm"].pid in elm.initialize()
    assert elm.read(PIDS["rpm"]) == 1500.0


def test_several_pids_per_request(car: SimulatedEcu) -> None:
    car.update({"speed": 40, "engine_load": 30, "throttle": 20, "intake_temp": 25, "maf": 12.5, "map": 50})
    elm = Elm327(car)
    elm.initialize()
    names = ["rpm", "speed", "coolant_temp", "engine_load", "throttle", "intake_temp", "maf", "map"]
    before = len(car.log)
    values = elm.read_many([PIDS[n] for n in names])
    assert len(car.log) - before == 2  # 8 values: 6 + 2, in two requests (one is a multi-frame answer)
    assert values["rpm"] == 1500.0 and values["coolant_temp"] == 85.0 and values["map"] == 50.0
    assert values["maf"] == pytest.approx(12.5)
    res = record(elm, ["rpm", "speed", "coolant_temp"], duration=0, should_stop=lambda: len(car.log) > before + 6)
    assert np.all(res["rpm"] == 1500.0) and len(res.t) >= 3


def test_older_cars_get_one_pid_per_request(car: SimulatedEcu) -> None:
    """A K-line car answers only the first PID of a request for several: Nervus then asks one at a time."""

    class OnlyFirst:
        def __init__(self) -> None:
            self.reply = b""
            self.requests: list[str] = []

        def write(self, data: bytes) -> int:
            cmd = data.decode().strip()
            self.requests.append(cmd)
            if len(cmd) > 4 and cmd.startswith("01"):
                cmd = cmd[:4]  # only the first PID is answered
            self.reply = (car.elm327(cmd) + "\r\r>").encode()
            return len(data)

        def read_until(self, expected: bytes) -> bytes:
            return self.reply

    link = OnlyFirst()
    elm = Elm327(link)
    elm.initialize()
    pids = [PIDS["rpm"], PIDS["speed"], PIDS["coolant_temp"]]
    assert elm.read_many(pids) == {"rpm": 1500.0, "speed": 40.0, "coolant_temp": 85.0}
    n = len(link.requests)
    assert elm.read_many(pids)["speed"] == 40.0 and len(link.requests) - n == 3  # one by one from now on
