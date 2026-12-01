"""CCP (CAN Calibration Protocol 2.1), the predecessor of XCP that many ECUs from before about 2010 speak: read and
write memory through a command object (CRO) and its answers (DTO) on two CAN identifiers::

    master = CcpMaster(can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000), cro_id=0x7F0,
                       dto_id=0x7F1, station=0x0000)
    master.connect()
    master.upload(0x4000, 4)            # read
    master.download(0x4000, b"\\x00\\x10")  # write (calibrate)

The master has the methods of :class:`nervus.xcp.XcpMaster` that the Calibration window uses; CCP's own DAQ lists are
not used (the window measures by polling). :class:`CcpSlave` answers on a bus with a memory image, to try it.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from nervus.core.errors import NervusError

CONNECT, SET_MTA, DNLOAD, UPLOAD, DISCONNECT = 0x01, 0x02, 0x03, 0x04, 0x07
SHORT_UP, GET_SEED, UNLOCK, EXCHANGE_ID, GET_CCP_VERSION = 0x0F, 0x12, 0x13, 0x17, 0x1B
RESOURCE_CAL, RESOURCE_DAQ, RESOURCE_PGM = 0x01, 0x02, 0x40

ERRORS = {0x10: "busy", 0x11: "processor busy (DAQ)", 0x12: "internal timeout", 0x18: "key request",
          0x19: "session status request", 0x20: "cold start request", 0x21: "calibration data initialization request",
          0x22: "DAQ list initialization request", 0x23: "code update request", 0x30: "unknown command",
          0x31: "command syntax", 0x32: "parameter out of range", 0x33: "access denied", 0x34: "overload",
          0x35: "access locked", 0x36: "resource not available"}  # fmt: skip


class CcpError(NervusError):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class CcpMaster:
    """A CCP master on a python-can bus. Addresses are in the ECU's byte order (*byte_order*: ``big`` for
    Motorola, ``little`` for Intel, as the A2L file's CCP section says)."""

    def __init__(self, bus: Any, cro_id: int = 0x7F0, dto_id: int = 0x7F1, station: int = 0, timeout: float = 0.5,
                 byte_order: str = "big", extended: bool | None = None) -> None:  # fmt: skip
        self.bus, self.cro_id, self.dto_id, self.station = bus, cro_id, dto_id, station
        self.timeout, self.byte_order = timeout, byte_order
        self.extended = cro_id > 0x7FF if extended is None else extended
        self._ctr = 0
        self.version: tuple[int, int] | None = None

    def _cmd(self, command: int, params: bytes = b"") -> bytes:
        """Send a command; the answer's data (bytes 3 to 7). Raises CcpError on an error code or no answer."""
        import can

        self._ctr = (self._ctr + 1) & 0xFF
        while self.bus.recv(timeout=0.0) is not None:  # late answers
            pass
        frame = bytes([command, self._ctr]) + bytes(params)
        self.bus.send(can.Message(arbitration_id=self.cro_id, data=frame.ljust(8, b"\xff")[:8],
                                  is_extended_id=self.extended))  # fmt: skip
        end = time.monotonic() + self.timeout
        while (left := end - time.monotonic()) > 0:
            msg = self.bus.recv(timeout=left)
            if msg is None or msg.arbitration_id != self.dto_id or len(msg.data) < 3:
                continue
            d = bytes(msg.data)
            if d[0] != 0xFF or d[2] != self._ctr:  # an event or DAQ message, or an old answer
                continue
            if d[1] != 0:
                raise CcpError(f"CCP command 0x{command:02X}: {ERRORS.get(d[1], f'error 0x{d[1]:02X}')}", d[1])
            return d[3:]
        raise CcpError(f"CCP command 0x{command:02X}: no answer on 0x{self.dto_id:X}")

    def connect(self) -> dict[str, int]:
        self._cmd(CONNECT, self.station.to_bytes(2, "little"))  # the station address is always Intel
        info = {"max_cto": 8, "max_dto": 8}
        try:
            v = self._cmd(GET_CCP_VERSION, bytes([2, 1]))
            self.version = (v[0], v[1])
            info["version"] = v[0] * 10 + v[1]
        except CcpError:
            pass  # some ECUs do not answer it
        return info

    def disconnect(self) -> None:
        self._cmd(DISCONNECT, bytes([0x01, 0x00]) + self.station.to_bytes(2, "little"))

    def unlock(self, seed_key: Callable[[bytes], bytes], resources: int = RESOURCE_CAL | RESOURCE_DAQ) -> None:
        """Unlock calibration (and DAQ) with the supplier's seed-and-key function."""
        for res in (RESOURCE_CAL, RESOURCE_DAQ, RESOURCE_PGM):
            if not resources & res:
                continue
            a = self._cmd(GET_SEED, bytes([res]))
            if not a[0]:  # not protected
                continue
            if hasattr(seed_key, "level"):  # a library: the resource is its level
                seed_key.level = res
            key = bytes(seed_key(bytes(a[1:5])))
            if len(key) > 6:
                raise CcpError(f"CCP keys have at most 6 bytes; the key function gave {len(key)}")
            self._cmd(UNLOCK, key)

    def _address(self, address: int) -> bytes:
        return address.to_bytes(4, "big" if self.byte_order == "big" else "little")

    def upload(self, address: int, n: int) -> bytes:
        """Read *n* bytes from *address* (5 at a time)."""
        out = b""
        while len(out) < n:
            size = min(5, n - len(out))
            out += self._cmd(SHORT_UP, bytes([size, 0]) + self._address(address + len(out)))[:size]
        return out

    def download(self, address: int, data: bytes) -> None:
        """Write *data* at *address* (5 bytes per command after setting the memory pointer)."""
        self._cmd(SET_MTA, bytes([0, 0]) + self._address(address))
        for k in range(0, len(data), 5):
            chunk = data[k : k + 5]
            self._cmd(DNLOAD, bytes([len(chunk)]) + chunk)

    def start_daq_lists(self, *_args: Any) -> None:
        raise ValueError("CCP: measuring by polling")

    def read_daq(self, *_args: Any) -> dict[str, list[tuple[float, float]]]:
        return {}

    def stop_daq(self) -> None:
        pass

    def set_page(self, *_args: Any) -> None:
        raise ValueError("CCP: this ECU's pages are not switched by Nervus")


class CcpSlave:
    """A simulated CCP ECU on a python-can bus: *memory* (anything with ``read(address, n)`` and
    ``write(address, data)``, such as a :class:`nervus.datasets.MemoryImage`), protected by *seed_key* if given."""

    def __init__(self, bus: Any, memory: Any, cro_id: int = 0x7F0, dto_id: int = 0x7F1, station: int = 0,
                 seed_key: Callable[[bytes], bytes] | None = None, byte_order: str = "big") -> None:  # fmt: skip
        self.bus, self.memory, self.cro_id, self.dto_id, self.station = bus, memory, cro_id, dto_id, station
        self.seed_key, self.byte_order = seed_key, byte_order
        self.connected = False
        self.unlocked = 0 if seed_key is not None else 0xFF
        self._seed = b""
        self._mta = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="ccp-slave", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        import can

        while not self._stop.is_set():
            msg = self.bus.recv(timeout=0.05)
            if msg is None or msg.arbitration_id != self.cro_id or len(msg.data) < 2:
                continue
            d = bytes(msg.data).ljust(8, b"\xff")
            code, data = self._handle(d)
            if code is None:
                continue
            answer = bytes([0xFF, code, d[1]]) + data
            self.bus.send(can.Message(arbitration_id=self.dto_id, data=answer.ljust(8, b"\xff")[:8],
                                      is_extended_id=self.dto_id > 0x7FF))  # fmt: skip

    def _addr(self, raw: bytes) -> int:
        return int.from_bytes(raw, "big" if self.byte_order == "big" else "little")

    def _handle(self, d: bytes) -> tuple[int | None, bytes]:
        cmd = d[0]
        if cmd == CONNECT:
            if int.from_bytes(d[2:4], "little") != self.station:
                return None, b""  # another ECU's station address: stay silent
            self.connected = True
            return 0, b""
        if not self.connected:
            return None, b""
        try:
            if cmd == GET_CCP_VERSION:
                return 0, bytes([2, 1])
            if cmd == DISCONNECT:
                self.connected = False
                return 0, b""
            if cmd == EXCHANGE_ID:
                return 0, bytes([0, 0, RESOURCE_CAL, 0xFF ^ self.unlocked & RESOURCE_CAL])
            if cmd == GET_SEED:
                resource = d[2]
                if self.seed_key is None or self.unlocked & resource:
                    return 0, bytes([0, 0, 0, 0, 0])
                self._seed = bytes((int(time.monotonic() * 1e6) >> (8 * k)) & 0xFF or 1 for k in range(4))
                self._resource = resource
                return 0, bytes([1]) + self._seed
            if cmd == UNLOCK:
                if not self._seed or self.seed_key is None:
                    return 0x33, b""
                key = self.seed_key(self._seed)
                if d[2 : 2 + len(key)] != key:
                    self._seed = b""
                    return 0x35, b""
                self.unlocked |= self._resource
                self._seed = b""
                return 0, bytes([self.unlocked])
            if cmd == SET_MTA:
                self._mta = self._addr(d[4:8])
                return 0, b""
            if cmd in (UPLOAD, SHORT_UP):
                size = d[2]
                if not 1 <= size <= 5:
                    return 0x32, b""
                address = self._addr(d[4:8]) if cmd == SHORT_UP else self._mta
                data = bytes(self.memory.read(address, size))
                if cmd == UPLOAD:
                    self._mta += size
                return 0, data
            if cmd == DNLOAD:
                if not self.unlocked & RESOURCE_CAL:
                    return 0x33, b""
                size = d[2]
                if not 1 <= size <= 5:
                    return 0x32, b""
                self.memory.write(self._mta, d[3 : 3 + size])
                self._mta += size
                return 0, bytes([0]) + self._mta.to_bytes(4, "big" if self.byte_order == "big" else "little")
        except (KeyError, ValueError, IndexError, NervusError):
            return 0x32, b""  # outside the memory
        return 0x30, b""

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)
