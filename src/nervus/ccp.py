"""CCP (CAN Calibration Protocol 2.1), the predecessor of XCP that many ECUs from before about 2010 speak: read and
write memory through a command object (CRO) and its answers (DTO) on two CAN identifiers::

    master = CcpMaster(can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000), cro_id=0x7F0,
                       dto_id=0x7F1, station=0x0000)
    master.connect()
    master.upload(0x4000, 4)            # read
    master.download(0x4000, b"\\x00\\x10")  # write (calibrate)

The master has the methods of :class:`nervus.xcp.XcpMaster` that the Calibration window uses, including CCP's DAQ
lists: the ECU sends the chosen values by itself, every cycle of an event channel (or every n-th), each list in
packets (ODTs) of up to 7 bytes. :class:`CcpSlave` answers on a bus with a memory image, to try it::

    master.start_daq_lists([([DaqSignal("rpm", 0x4000, 2, decode)], 0, 1)])   # event 0, every cycle
    master.read_daq()          # {"rpm": [(t, value), ...]}
    master.stop_daq()
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from nervus.core.errors import NervusError

CONNECT, SET_MTA, DNLOAD, UPLOAD, DISCONNECT = 0x01, 0x02, 0x03, 0x04, 0x07
START_STOP, START_STOP_ALL, GET_DAQ_SIZE, SET_DAQ_PTR, WRITE_DAQ = 0x06, 0x08, 0x14, 0x15, 0x16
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
        self._daq: dict[int, list[tuple[Any, int]]] = {}
        """PID -> the values in that packet (each with its byte position), while DAQ runs."""
        self._dtos: deque[tuple[float, bytes]] = deque(maxlen=100_000)

    def _cmd(self, command: int, params: bytes = b"") -> bytes:
        """Send a command; the answer's data (bytes 3 to 7). Raises CcpError on an error code or no answer."""
        import can

        self._ctr = (self._ctr + 1) & 0xFF
        while (late := self.bus.recv(timeout=0.0)) is not None:  # late answers; DAQ packets are kept
            self._keep(late)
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
                self._keep(msg)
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

    def _keep(self, msg: Any) -> None:
        """A DAQ packet (its first byte a PID, not 0xFF or 0xFE) is kept for :meth:`read_daq`."""
        if msg is not None and msg.arbitration_id == self.dto_id and len(msg.data) and msg.data[0] < 0xFE:
            self._dtos.append((float(msg.timestamp or time.monotonic()), bytes(msg.data)))

    def start_daq_lists(self, lists: list[tuple[list[Any], int, int]], timestamps: bool = True) -> None:
        """Several DAQ lists, each ``(signals, event channel, prescaler)`` with :class:`nervus.xcp.DaqSignal`
        values: CCP list *k* gets the k-th; its values are packed into packets (ODTs) of 7 bytes, each written as
        elements of 1, 2 or 4 bytes. CCP has no time stamps: a value's time is when its packet arrived. Raises
        ValueError (measure by polling) when a list does not fit in what the ECU offers."""
        del timestamps  # CCP 2.1 packets have none
        self.stop_daq()
        plans = []
        for number, (signals, event, prescaler) in enumerate(lists):
            if not signals:
                continue
            odts: list[list[Any]] = [[]]
            used = 0
            for sig in signals:
                if sig.size > 7:
                    raise ValueError(f"{sig.name}: {sig.size} bytes do not fit in a CCP packet")
                if used + sig.size > 7:
                    odts.append([])
                    used = 0
                odts[-1].append(sig)
                used += sig.size
            answer = self._cmd(GET_DAQ_SIZE, bytes([number, 0]) + self.dto_id.to_bytes(4, "big"))
            available, first_pid = answer[0], answer[1]
            if len(odts) > available:
                raise ValueError(f"CCP DAQ list {number}: {len(odts)} packets needed, the ECU offers {available}")
            plans.append((number, odts, first_pid, event, max(1, min(0xFFFF, int(prescaler)))))
        if not plans:
            raise ValueError("CCP: nothing to measure")
        daq: dict[int, list[tuple[Any, int]]] = {}
        for number, odts, first_pid, event, prescaler in plans:
            for k, odt in enumerate(odts):
                element, byte = 0, 1
                placed = []
                for sig in odt:
                    placed.append((sig, byte))
                    offset = 0
                    while offset < sig.size:
                        size = next(n for n in (4, 2, 1) if n <= sig.size - offset)
                        self._cmd(SET_DAQ_PTR, bytes([number, k, element]))
                        self._cmd(WRITE_DAQ, bytes([size, 0]) + self._address(sig.address + offset))
                        element, offset = element + 1, offset + size
                    byte += sig.size
                daq[first_pid + k] = placed
            self._cmd(START_STOP, bytes([2, number, len(odts) - 1, event]) + prescaler.to_bytes(2, "big"))
        self._dtos.clear()
        self._daq = daq
        self._cmd(START_STOP_ALL, bytes([1]))

    def read_daq(self, timeout: float = 0.05) -> dict[str, list[tuple[float, float]]]:
        """The DAQ values received since the last call: name -> [(time [s], value), ...]."""
        out: dict[str, list[tuple[float, float]]] = {}
        end = time.monotonic() + timeout
        while True:
            msg = self.bus.recv(timeout=max(0.0, end - time.monotonic()) if not self._dtos else 0.0)
            if msg is None:
                break
            self._keep(msg)
        while self._dtos:
            arrival, packet = self._dtos.popleft()
            for sig, byte in self._daq.get(packet[0], []):
                raw = packet[byte : byte + sig.size]
                if len(raw) == sig.size:
                    out.setdefault(sig.name, []).append((arrival, sig.decode(raw)))
        return out

    def stop_daq(self) -> None:
        if self._daq:
            self._cmd(START_STOP_ALL, bytes([0]))
        self._daq = {}
        self._dtos.clear()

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
        self.odts_per_list = 8
        self.period = 0.01
        """Event channel 0's cycle, in seconds."""
        self._lists: dict[int, dict[int, list[tuple[int, int]]]] = {}
        """DAQ list -> ODT -> its elements (size, address)."""
        self._prepared: dict[int, tuple[int, int]] = {}
        """DAQ list -> (last ODT, prescaler), ready to start."""
        self._running: dict[int, tuple[int, int]] = {}
        self._ptr = (0, 0, 0)
        self._daq_thread: threading.Thread | None = None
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
            if cmd == GET_DAQ_SIZE:
                number = d[2]
                self._lists[number] = {}
                self._running.pop(number, None)
                return 0, bytes([self.odts_per_list, number * self.odts_per_list])
            if cmd == SET_DAQ_PTR:
                if d[2] not in self._lists or d[3] >= self.odts_per_list or d[4] > 6:
                    return 0x32, b""
                self._ptr = (d[2], d[3], d[4])
                return 0, b""
            if cmd == WRITE_DAQ:
                number, odt, element = self._ptr
                if d[2] not in (1, 2, 4):
                    return 0x32, b""
                elements = self._lists[number].setdefault(odt, [])
                del elements[element:]
                elements.append((d[2], self._addr(d[4:8])))
                return 0, b""
            if cmd == START_STOP:
                mode, number, last, prescaler = d[2], d[3], d[4], int.from_bytes(d[6:8], "big") or 1
                if mode == 0:
                    self._running.pop(number, None)
                elif mode in (1, 2):
                    (self._prepared if mode == 2 else self._running)[number] = (last, prescaler)
                return 0, b""
            if cmd == START_STOP_ALL:
                if d[2] == 1:
                    self._running.update(self._prepared)
                    self._prepared = {}
                    self._start_daq()
                else:
                    self._running = {}
                return 0, b""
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

    def _start_daq(self) -> None:
        if self._daq_thread is not None and self._daq_thread.is_alive():
            return
        self._daq_thread = threading.Thread(target=self._send_daq, name="ccp-daq", daemon=True)
        self._daq_thread.start()

    def _send_daq(self) -> None:
        """Every cycle, the packets of the running lists (a list with prescaler n: every n-th cycle)."""
        import can

        cycle = 0
        while not self._stop.is_set() and self._running:
            cycle += 1
            for number, (last, prescaler) in list(self._running.items()):
                if cycle % prescaler:
                    continue
                for odt in range(last + 1):
                    data = b"".join(bytes(self.memory.read(a, n)) for n, a in self._lists.get(number, {}).get(odt, []))
                    packet = bytes([number * self.odts_per_list + odt]) + data
                    try:
                        self.bus.send(can.Message(arbitration_id=self.dto_id, data=packet.ljust(8, b"\0")[:8],
                                                  is_extended_id=self.dto_id > 0x7FF))  # fmt: skip
                    except Exception:  # a closed bus: the slave is closing
                        return
            time.sleep(self.period)

    def close(self) -> None:
        self._stop.set()
        self._running = {}
        self._thread.join(timeout=1.0)
        if self._daq_thread is not None:
            self._daq_thread.join(timeout=1.0)
