"""Wireless links to an ELM327 adapter: Bluetooth Low Energy and WiFi.

An ELM327 adapter talks a text protocol (``010C`` in, ``41 0C 1A F8`` and a ``>`` prompt out) over one of three
links. :class:`nervus.obd.Elm327` works over any of them:

- a **serial port**: USB adapters, and *classic* Bluetooth adapters (Bluetooth SPP; after pairing they appear as
  a serial port, ``/dev/cu.OBDII`` on macOS or ``COM5`` on Windows): :class:`nervus.obd.SerialTransport`;
- **Bluetooth Low Energy** (BLE; adapters made for iPhones, such as the vLinker MC+ for iOS, OBDLink CX, Veepeak
  BLE): they do not appear as a serial port, Nervus finds them by a scan: :class:`BleTransport` (needs ``bleak``);
- **WiFi**: the adapter is a small WiFi network; join it and connect to its address, usually ``192.168.0.10``
  port ``35000``: :class:`TcpTransport`.

::

    uv run python -m nervus.obd scan                       # Bluetooth LE adapters nearby
    uv run python -m nervus.obd dtc --ble vLinker          # by name (or the address from the scan)
    uv run python -m nervus.obd record --wifi 192.168.0.10:35000 --pids rpm,speed
"""

from __future__ import annotations

import asyncio
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from nervus.core.errors import install_hint

WIFI_HOST, WIFI_PORT = "192.168.0.10", 35000
"""Where most WiFi ELM327 adapters listen."""

OBD_NAMES = ("obd", "elm", "vlinker", "vgate", "icar", "veepeak", "obdlink", "konnwei", "kiwi", "carista", "v-link",
             "ios-vlink", "android-vlink", "scan", "torque")  # fmt: skip
"""Parts of the names that OBD adapters advertise; they are listed first by a scan."""

# (service, notify characteristic, write characteristic) of known BLE OBD adapters. Others are found by looking
# for a vendor service with a characteristic that notifies and one that can be written.
_KNOWN = (
    (
        "e7810a71-73ae-499d-8c15-faa9aef0c3f2",
        "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f",
        "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f",
    ),  # Vgate/vLinker
    (
        "0000fff0-0000-1000-8000-00805f9b34fb",
        "0000fff1-0000-1000-8000-00805f9b34fb",
        "0000fff2-0000-1000-8000-00805f9b34fb",
    ),
    (
        "000018f0-0000-1000-8000-00805f9b34fb",
        "00002af0-0000-1000-8000-00805f9b34fb",
        "00002af1-0000-1000-8000-00805f9b34fb",
    ),
    (
        "0000ffe0-0000-1000-8000-00805f9b34fb",
        "0000ffe1-0000-1000-8000-00805f9b34fb",
        "0000ffe1-0000-1000-8000-00805f9b34fb",
    ),
)
# Standard services every device has (GAP, GATT, device information, battery, time): never the OBD link.
_STANDARD = {"1800", "1801", "180a", "180f", "1805"}


class LinkError(OSError):
    """The adapter could not be found or reached."""


class _Buffer:
    """Bytes as they arrive (from a socket or BLE notifications), read up to a prompt with a time-out."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._data = bytearray()
        self._cond = threading.Condition()

    def put(self, data: bytes) -> None:
        with self._cond:
            self._data += data
            self._cond.notify_all()

    def clear(self) -> None:
        """Forget what has arrived (the late rest of a reply that timed out)."""
        with self._cond:
            self._data.clear()

    def read_until(self, expected: bytes, fill: Callable[[], bool] | None = None) -> bytes:
        """Up to and including *expected*, or what came before the time-out. *fill*, if given, reads more data
        itself (a socket) and returns False when the link is closed."""
        with self._cond:
            while expected not in self._data:
                if fill is not None:
                    self._cond.release()
                    try:
                        more = fill()
                    finally:
                        self._cond.acquire()
                    if not more:
                        break
                elif not self._cond.wait(self.timeout):
                    break
            end = self._data.find(expected)
            end = len(self._data) if end < 0 else end + len(expected)
            out = bytes(self._data[:end])
            del self._data[:end]
            return out


# ------------------------------------------------------------------------------------------------------- WiFi


class TcpTransport:
    """An ELM327 over WiFi (or any TCP connection: ``ser2net``, the simulated ECU's ``--tcp``)."""

    def __init__(self, host: str = WIFI_HOST, port: int = WIFI_PORT, timeout: float = 5.0) -> None:
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as exc:
            raise LinkError(
                f"no WiFi adapter at {host}:{port} ({exc}). Is the computer on the adapter's WiFi network?"
            ) from exc
        self.sock.settimeout(timeout)
        self._buf = _Buffer(timeout)

    @classmethod
    def parse(cls, spec: str, timeout: float = 5.0) -> TcpTransport:
        """``'192.168.0.10'``, ``'192.168.0.10:35000'`` or ``''`` (the usual address)."""
        host, _, port = spec.strip().rpartition(":") if ":" in spec else (spec.strip(), "", "")
        return cls(host or WIFI_HOST, int(port) if port else WIFI_PORT, timeout)

    def write(self, data: bytes) -> int:
        self.sock.sendall(data)
        return len(data)

    def _fill(self) -> bool:
        try:
            chunk = self.sock.recv(4096)
        except TimeoutError:
            return False
        if chunk:
            self._buf.put(chunk)
        return bool(chunk)

    def discard(self) -> None:
        """Drop input that is waiting (a reply that came after its time-out), so the next reply is the right one."""
        self._buf.clear()
        self.sock.setblocking(False)
        try:
            while self.sock.recv(4096):
                pass
        except (BlockingIOError, InterruptedError):
            pass
        finally:
            self.sock.settimeout(self._buf.timeout)

    def read_until(self, expected: bytes) -> bytes:
        return self._buf.read_until(expected, self._fill)

    def close(self) -> None:
        self.sock.close()


# -------------------------------------------------------------------------------------------- Bluetooth LE


@dataclass(frozen=True)
class BleDevice:
    name: str
    address: str  # a MAC address, or on macOS a UUID that CoreBluetooth gives the device
    rssi: int | None = None

    @property
    def looks_like_obd(self) -> bool:
        return any(k in self.name.lower() for k in OBD_NAMES)

    def __str__(self) -> str:
        return f"{self.name or '(no name)'}  [{self.address}]"


def _bleak() -> Any:
    try:
        import bleak
    except ImportError as exc:
        raise LinkError(f"Bluetooth LE adapters need bleak: {install_hint('obd')}") from exc
    return bleak


_ACCESS = {"checked": False}

MACOS_ACCESS_HELP = (
    "macOS does not let this program use Bluetooth: the app that started Nervus (the terminal, or the editor "
    "whose terminal it is) has no permission for Bluetooth, and macOS stops a program that tries without it. "
    "Start Nervus from Terminal or iTerm and allow Bluetooth when macOS asks (System Settings ▸ Privacy & "
    "Security ▸ Bluetooth), or use the Nervus app from the release page, which asks for Bluetooth itself."
)


def check_bluetooth_access() -> None:
    """On macOS, find out in a separate process whether Bluetooth may be used: macOS ends a program that uses
    Bluetooth without permission at once (SIGABRT), which no error handling can catch. Raises :class:`LinkError`
    with what to do; the standalone application has the permission and is not checked."""
    if sys.platform != "darwin" or getattr(sys, "frozen", False) or _ACCESS["checked"]:
        return
    probe = "import asyncio, bleak; asyncio.run(bleak.BleakScanner.discover(timeout=0.3))"
    try:
        result = subprocess.run([sys.executable, "-c", probe], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return  # cannot tell: the real scan reports what goes wrong
    if result.returncode in (-6, 134):  # SIGABRT: macOS refused Bluetooth to this program
        raise LinkError(MACOS_ACCESS_HELP)
    _ACCESS["checked"] = True


def scan_ble(timeout: float = 5.0) -> list[BleDevice]:
    """Bluetooth LE devices nearby, OBD adapters first (by their names), then by signal strength."""
    bleak = _bleak()
    check_bluetooth_access()

    async def discover() -> Any:
        return await bleak.BleakScanner.discover(timeout=timeout, return_adv=True)

    try:
        found = asyncio.run(discover())
    except Exception as exc:  # no Bluetooth, switched off, or no permission
        raise LinkError(f"Bluetooth scan failed: {exc}. Is Bluetooth on, and may Nervus use it?") from exc
    devices = [BleDevice(d.name or adv.local_name or "", d.address, adv.rssi) for d, adv in found.values()]
    return sorted(devices, key=lambda d: (not d.looks_like_obd, not d.name, -(d.rssi or -999)))


def _short(uuid: str) -> str:
    u = uuid.lower()
    return u[4:8] if u.startswith("0000") and u.endswith("-0000-1000-8000-00805f9b34fb") else u


def pick_characteristics(services: Iterable[Any]) -> tuple[Any, Any]:
    """The characteristics to read from (notify) and write to, among a device's GATT *services* (bleak's, or
    anything with ``uuid`` and ``characteristics``, which have ``uuid`` and ``properties``)."""
    services = list(services)
    by_uuid = {c.uuid.lower(): c for s in services for c in s.characteristics}
    for _service, notify, write in _KNOWN:
        if notify in by_uuid and write in by_uuid:
            return by_uuid[notify], by_uuid[write]
    for s in services:
        if _short(s.uuid) in _STANDARD:
            continue
        notifying = [c for c in s.characteristics if {"notify", "indicate"} & set(c.properties)]
        writable = [c for c in s.characteristics if {"write", "write-without-response"} & set(c.properties)]
        if notifying and writable:
            both = [c for c in notifying if c in writable]
            return (both[0], both[0]) if both else (notifying[0], writable[0])
    found = ", ".join(_short(s.uuid) for s in services) or "none"
    raise LinkError(
        f"this Bluetooth device has no serial-like service, so it is not an OBD adapter (services: {found})"
    )


class BleTransport:
    """An ELM327 over Bluetooth Low Energy. The commands are written to one characteristic and the replies come
    as notifications of another; bleak's asyncio runs in a thread of its own, so this looks like a serial port.

    *device* is an address from :func:`scan_ble` or part of a name (``'vLinker'``)."""

    def __init__(self, device: str, timeout: float = 5.0, scan_time: float = 5.0,
                 client_factory: Callable[[Any], Any] | None = None) -> None:  # fmt: skip
        self._buf = _Buffer(timeout)
        self.timeout = timeout
        self.client: Any = None
        if client_factory is None:
            bleak = _bleak()
            check_bluetooth_access()
            client_factory = bleak.BleakClient
            device = self._resolve(device, scan_time)  # before the thread starts: nothing is left if it fails
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="obd-ble", daemon=True)
        self._thread.start()
        try:
            self.client = client_factory(device)
            self._run(self.client.connect(), 30.0)
            self.notify, self.write_char = pick_characteristics(self.client.services)
            self._run(self.client.start_notify(self.notify, lambda _c, data: self._buf.put(bytes(data))))
        except Exception as exc:
            self.close()
            if isinstance(exc, LinkError):
                raise
            raise LinkError(f"could not connect to {device} over Bluetooth LE: {exc}") from exc
        props = set(self.write_char.properties)
        self._response = "write-without-response" not in props
        self._chunk = max(20, int(getattr(self.write_char, "max_write_without_response_size", 20) or 20))

    @staticmethod
    def _resolve(device: str, scan_time: float) -> str:
        """An address stays; a name is looked up by a scan."""
        if _looks_like_address(device):
            return device
        want = device.lower().strip()
        for d in scan_ble(scan_time):
            if want and want in d.name.lower():
                return d.address
        raise LinkError(f"no Bluetooth LE device named like {device!r} nearby. Is the adapter plugged in, the "
                        "ignition on, and the adapter not connected to a phone?")  # fmt: skip

    def _run(self, coro: Any, timeout: float | None = None) -> Any:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout or self.timeout)
        except TimeoutError:
            future.cancel()
            raise

    def write(self, data: bytes) -> int:
        try:
            for k in range(0, len(data), self._chunk):
                chunk = data[k : k + self._chunk]
                self._run(self.client.write_gatt_char(self.write_char, chunk, response=self._response))
        except OSError:
            raise
        except Exception as exc:  # bleak's errors: the adapter went away (engine off, out of range)
            raise LinkError(f"the Bluetooth LE adapter stopped answering: {exc}") from exc
        return len(data)

    def read_until(self, expected: bytes) -> bytes:
        return self._buf.read_until(expected)

    def discard(self) -> None:
        self._buf.clear()

    def close(self) -> None:
        try:
            if self.client is not None:
                self._run(self.client.disconnect(), 5.0)
        except Exception:  # already gone
            pass
        self.client = None
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(2.0)
        if not self._loop.is_running() and not self._loop.is_closed():
            self._loop.close()


def _looks_like_address(text: str) -> bool:
    t = text.strip()
    mac = len(t) == 17 and t.count(":") == 5
    uuid = len(t) == 36 and t.count("-") == 4
    return mac or uuid


# ------------------------------------------------------------------------------------------------- choosing


def open_transport(port: str | None = None, ble: str | None = None, wifi: str | None = None) -> Any:
    """The link to an ELM327: a serial port, a Bluetooth LE device (name or address) or a WiFi address."""
    if ble is not None:
        return BleTransport(ble)
    if wifi is not None:
        return TcpTransport.parse(wifi)
    if port:
        from nervus.obd import SerialTransport

        return SerialTransport(port)
    raise LinkError("give a serial port, a Bluetooth LE device or a WiFi address")


def describe(devices: Sequence[BleDevice]) -> str:
    if not devices:
        return "no Bluetooth LE devices found"
    return "\n".join(f"{'*' if d.looks_like_obd else ' '} {d}  {d.rssi if d.rssi is not None else ''} dBm"
                     for d in devices)  # fmt: skip
