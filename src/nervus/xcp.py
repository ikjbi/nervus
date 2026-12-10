"""XCP on CAN: live measurement and calibration (ASAM MCD-1 XCP), the protocol of INCA and CANape.

A calibration tool (the XCP **master**) connects to an ECU (the **slave**) and reads and writes its memory by
address. The addresses and data types of the ECU's variables come from its A2L file. Each command is one CAN
frame from the master (``request_id``) and the answer one frame from the slave (``response_id``): byte 0 is
the command code, the answer starts with ``0xFF`` (ok) or ``0xFE`` and an error code.

This module implements the commands for measurement (polling and DAQ lists), calibration (with working and
reference pages) and access protection (seed and key):

=============== ====== ===============================================================
CONNECT         0xFF   start a session; the slave reports its resources and byte order
DISCONNECT      0xFE   end the session
GET_STATUS      0xFD   session status
SET_MTA         0xF6   set the memory transfer address
UPLOAD          0xF5   read *n* bytes from the MTA (the MTA moves on)
SHORT_UPLOAD    0xF4   read up to 6 bytes from an address
DOWNLOAD        0xF0   write up to 6 bytes at the MTA (the MTA moves on)
SHORT_DOWNLOAD  0xED   write up to 2 bytes at an address (fits in 8 bytes with the address)
GET_SEED        0xF8   ask for a seed to unlock calibration (CAL/PAG) or measurement (DAQ)
UNLOCK          0xF7   send the key computed from the seed
SET_CAL_PAGE    0xEB   switch between the working page (0, RAM) and the reference page (1)
GET_CAL_PAGE    0xEA   the active page
BUILD_CHECKSUM  0xF3   a checksum (CRC-32) over a block from the MTA: compare memory without reading it
DAQ commands    0xE2,  FREE_DAQ, ALLOC_DAQ, ALLOC_ODT, ALLOC_ODT_ENTRY, SET_DAQ_PTR, WRITE_DAQ,
                0xE0,  SET_DAQ_LIST_MODE, START_STOP_DAQ_LIST, START_STOP_SYNCH, GET_DAQ_PROCESSOR_INFO:
                0xD3-  the slave sends the values of a list of addresses at every cycle of an event
                0xDE   (e.g. its 10 ms task), with a time stamp, without being asked
STIM            (PID)  a DAQ list the other way (direction STIM): the master sends the values and the slave
                       writes them at its event (bypassing, or calibrating every cycle)
SET_REQUEST     0xF9   store the DAQ lists for **resume**: after a restart the slave measures by itself, before
                       any master connects (the first seconds after starting the engine)
PGM commands    0xD2,  PROGRAM_START, PROGRAM_CLEAR, PROGRAM, PROGRAM_MAX, PROGRAM_RESET: flash new software
                0xD1,  or data into the ECU's flash (cleared before it is programmed), checked with
                0xD0,  BUILD_CHECKSUM, then the ECU restarts
                0xC9,
                0xCF
=============== ====== ===============================================================

Transports: CAN and CAN FD (:class:`CanTransport`, python-can), Ethernet (:class:`UdpTransport`,
:class:`TcpTransport`: each packet with a 4-byte header of length and counter), and :class:`DirectTransport` in
the same process. A slave can be served on them with :func:`serve_can` and :func:`serve_udp`.

* :class:`XcpServer` answers requests for a byte-addressed :class:`Memory`; the XCP Slave block uses it to make
  a simulated ECU reachable on a simulated or real CAN bus.
* :class:`XcpMaster` talks to a slave through a transport, e.g. :class:`CanTransport` (python-can), and reads
  and writes variables by name with an A2L file (:func:`read_a2l`).
"""

from __future__ import annotations

import contextlib
import re
import struct
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

CONNECT, DISCONNECT, GET_STATUS, SET_MTA, UPLOAD, SHORT_UPLOAD, DOWNLOAD, SHORT_DOWNLOAD = (
    0xFF, 0xFE, 0xFD, 0xF6, 0xF5, 0xF4, 0xF0, 0xED,
)  # fmt: skip
GET_SEED, UNLOCK, SET_CAL_PAGE, GET_CAL_PAGE = 0xF8, 0xF7, 0xEB, 0xEA
BUILD_CHECKSUM = 0xF3
SET_REQUEST = 0xF9
PROGRAM_START, PROGRAM_CLEAR, PROGRAM, PROGRAM_RESET, PROGRAM_MAX = 0xD2, 0xD1, 0xD0, 0xCF, 0xC9
STORE_DAQ_REQ_RESUME, CLEAR_DAQ_REQ = 0x04, 0x08
"""SET_REQUEST modes: store the DAQ lists for resume, forget them."""
SESSION_DAQ_RUNNING, SESSION_RESUME = 0x40, 0x80
"""GET_STATUS session bits: DAQ lists are running; they were started by resume."""
DIRECTION_STIM = 0x02
"""SET_DAQ_LIST_MODE: the list goes from the master to the slave."""
CRC_32 = 0x09
"""The checksum type XCP calls XCP_CRC_32 (the CRC of zlib and Ethernet)."""


def _crc16_table(poly: int, reflected: bool) -> list[int]:
    table = []
    for byte in range(256):
        if reflected:
            c = byte
            for _ in range(8):
                c = (c >> 1) ^ poly if c & 1 else c >> 1
        else:
            c = byte << 8
            for _ in range(8):
                c = ((c << 1) ^ poly if c & 0x8000 else c << 1) & 0xFFFF
        table.append(c)
    return table


_CRC16_ARC = _crc16_table(0xA001, True)  # XCP_CRC_16: polynomial 0x8005, reflected, start 0
_CRC16_CCITT = _crc16_table(0x1021, False)  # XCP_CRC_16_CITT: polynomial 0x1021, start 0xFFFF


def checksum_of(kind: int, data: bytes, byte_order: str = "little") -> int | None:
    """The BUILD_CHECKSUM value of *data* for the checksum type *kind* (ASAM XCP: 1-6 the ADD types, byte, word
    or double word elements added into a byte, word or double word; 7 CRC-16; 8 CRC-16 CCITT; 9 CRC-32), or None
    for a type it cannot compute (0xFF: the ECU's own) or a size that is not a whole number of elements."""
    import zlib

    if kind == CRC_32:
        return zlib.crc32(data)
    if kind == 7:
        crc = 0
        for b in data:
            crc = (crc >> 8) ^ _CRC16_ARC[(crc ^ b) & 0xFF]
        return crc
    if kind == 8:
        crc = 0xFFFF
        for b in data:
            crc = ((crc << 8) & 0xFFFF) ^ _CRC16_CCITT[((crc >> 8) ^ b) & 0xFF]
        return crc
    adds = {1: (1, 1), 2: (1, 2), 3: (1, 4), 4: (2, 2), 5: (2, 4), 6: (4, 4)}  # element size, result size
    if kind not in adds:
        return None
    import numpy as np

    element, result = adds[kind]
    if len(data) % element:
        return None
    dtype = np.dtype({1: "u1", 2: "u2", 4: "u4"}[element]).newbyteorder("<" if byte_order == "little" else ">")
    return int(np.frombuffer(data, dtype=dtype).sum(dtype=np.uint64)) % (1 << (8 * result))


SET_DAQ_PTR, WRITE_DAQ, SET_DAQ_LIST_MODE, START_STOP_DAQ_LIST, START_STOP_SYNCH = 0xE2, 0xE1, 0xE0, 0xDE, 0xDD
GET_DAQ_PROCESSOR_INFO, FREE_DAQ, ALLOC_DAQ, ALLOC_ODT, ALLOC_ODT_ENTRY = 0xDA, 0xD6, 0xD5, 0xD4, 0xD3
OK, ERR = 0xFF, 0xFE
ERR_CMD_UNKNOWN, ERR_OUT_OF_RANGE, ERR_WRITE_PROTECTED, ERR_ACCESS_DENIED, ERR_ACCESS_LOCKED = (
    0x20,
    0x22,
    0x23,
    0x24,
    0x25,
)
ERR_PAGE_NOT_VALID, ERR_SEQUENCE, ERR_MEMORY_OVERFLOW = 0x26, 0x29, 0x30
ERR_DAQ_ACTIVE, ERR_PGM_ACTIVE, ERR_GENERIC, ERR_VERIFY = 0x11, 0x12, 0x31, 0x32
ERRORS = {ERR_CMD_UNKNOWN: "unknown command", ERR_OUT_OF_RANGE: "out of range", ERR_ACCESS_DENIED: "access denied",
          ERR_SEQUENCE: "not connected", ERR_WRITE_PROTECTED: "write protected (the reference page is active)",
          ERR_ACCESS_LOCKED: "locked (unlock with seed and key)", ERR_PAGE_NOT_VALID: "no such page",
          ERR_MEMORY_OVERFLOW: "too many DAQ lists or entries", ERR_DAQ_ACTIVE: "DAQ lists are running",
          ERR_PGM_ACTIVE: "the ECU is being programmed", ERR_GENERIC: "failed",
          ERR_VERIFY: "the flash is not cleared there (PROGRAM_CLEAR first)"}  # fmt: skip
RESOURCE_CAL_PAG, RESOURCE_DAQ, RESOURCE_STIM, RESOURCE_PGM = 0x01, 0x04, 0x08, 0x10
MAX_CTO = 8
WORKING_PAGE, REFERENCE_PAGE = 0, 1

_FORMATS = {"FLOAT64_IEEE": "<d", "FLOAT32_IEEE": "<f", "UBYTE": "<B", "SBYTE": "<b", "UWORD": "<H",
            "SWORD": "<h", "ULONG": "<I", "SLONG": "<i"}  # fmt: skip


class XcpError(RuntimeError):
    """The slave answered with an error, or did not answer."""


# ---------------------------------------------------------------------------- memory and slave


@dataclass
class Region:
    """A block of slave memory: ``size`` bytes at ``address``, read with ``read()`` and (if writable) written
    with ``write(offset, data)``."""

    address: int
    size: int
    read: Callable[[], bytes]
    write: Callable[[int, bytes], None] | None = None


class Memory:
    """The slave's address space as a list of regions."""

    def __init__(self, regions: list[Region] | None = None) -> None:
        self.regions = list(regions or [])

    def _find(self, address: int, n: int) -> Region:
        for r in self.regions:
            if r.address <= address and address + n <= r.address + r.size:
                return r
        raise IndexError(address)

    def read(self, address: int, n: int) -> bytes:
        r = self._find(address, n)
        off = address - r.address
        return r.read()[off : off + n]

    def write(self, address: int, data: bytes) -> None:
        r = self._find(address, len(data))
        if r.write is None:
            raise PermissionError(address)
        r.write(address - r.address, data)


@dataclass
class _DaqList:
    odts: list[list[tuple[int, int]]] = field(default_factory=list)
    """Per ODT: (address, size) entries."""
    event: int = 0
    prescaler: int = 1
    timestamp: bool = False
    selected: bool = False
    running: bool = False
    first_pid: int = 0
    cycles: int = 0
    stim: bool = False
    """The master sends this list's values (STIM); the slave writes them at its event."""
    resume: bool = False
    """Stored to start by itself after a restart (SET_REQUEST STORE_DAQ_REQ_RESUME)."""
    received: dict[int, bytes] = field(default_factory=dict)
    """STIM: the last values received for each ODT, written at the next event."""


class XcpServer:
    """The slave's protocol handler: :meth:`handle` takes a request packet and returns the answer packet;
    :meth:`event` returns the DAQ packets (DTOs) to send when an event (a task cycle) happens.

    *seed_key* protects calibration and DAQ: ``seed_key(seed) -> key`` must match what the master computes.
    *cal_regions* (start, size) are the calibration memory: its contents when the server starts are the reference
    page; the working page is the RAM, which the master changes. *flash_regions* (start, size) are flash: written
    only while programming (PROGRAM_START), and only where cleared first. *max_cto* is 8 on CAN, up to 64 on CAN
    FD. :meth:`restart` is the ECU starting again (DAQ lists stored for resume start by themselves)."""

    def __init__(self, memory: Memory, seed_key: Callable[[bytes], bytes] | None = None,
                 cal_regions: list[tuple[int, int]] | None = None, max_cto: int = MAX_CTO,
                 max_dto: int | None = None, flash_regions: list[tuple[int, int]] | None = None) -> None:  # fmt: skip
        self.memory = memory
        self.connected = False
        self.mta = 0
        self.seed_key = seed_key
        self.locked = self.PROTECTED if seed_key is not None else 0
        self.flash_regions = list(flash_regions or [])
        self.programming = False
        self.restarts = 0
        self._stored: list[_DaqList] = []
        """The DAQ lists stored for resume (copies), and :attr:`session_id` with them."""
        self.session_id = 0
        self.resumed = False
        self._seed = b""
        self.max_cto = max_cto
        self.max_dto = max_dto or max_cto
        self.page = WORKING_PAGE
        self.cal_regions = list(cal_regions or [])
        self._reference = [memory.read(a, n) for a, n in self.cal_regions]
        self._working: list[bytes] = []
        self.daq: list[_DaqList] = []
        self._ptr = (0, 0, 0)
        self.t0 = time.monotonic()

    PROTECTED = RESOURCE_CAL_PAG | RESOURCE_DAQ | RESOURCE_STIM | RESOURCE_PGM

    def handle(self, req: bytes) -> bytes:
        if not req:
            return b""
        cmd = req[0]
        if cmd < 0xC0:  # a STIM packet (its PID), not a command: kept for the next event, not answered
            if self.connected:
                self._stim(req)
            return b""
        try:
            if cmd == CONNECT:
                self.connected = True
                # resources, comm mode basic (bit 0 = 0: Intel byte order), MAX_CTO, MAX_DTO (2), versions
                res = RESOURCE_CAL_PAG | RESOURCE_DAQ
                return bytes([OK, res, 0x00, self.max_cto, *self.max_dto.to_bytes(2, "little"), 0x01, 0x01])
            if not self.connected:
                return bytes([ERR, ERR_SEQUENCE])
            return self._command(cmd, req)
        except IndexError:
            return bytes([ERR, ERR_OUT_OF_RANGE])
        except PermissionError:
            return bytes([ERR, ERR_ACCESS_DENIED])

    def _locked(self, resource: int) -> bytes | None:
        return bytes([ERR, ERR_ACCESS_LOCKED]) if self.locked & resource else None

    def _command(self, cmd: int, req: bytes) -> bytes:
        n = req[1] if len(req) > 1 else 0
        if cmd == DISCONNECT:
            self.connected = False
            self.locked = self.PROTECTED if self.seed_key is not None else 0
            return bytes([OK])
        if cmd == GET_STATUS:
            session = (SESSION_DAQ_RUNNING if any(d.running for d in self.daq) else 0) | (
                SESSION_RESUME if self.resumed else 0)  # fmt: skip
            return bytes([OK, session, self.locked, 0x00, *self.session_id.to_bytes(2, "little")])
        if self.programming and cmd not in (SET_MTA, PROGRAM_CLEAR, PROGRAM, PROGRAM_MAX, PROGRAM_RESET,
                                            BUILD_CHECKSUM, UPLOAD, SHORT_UPLOAD, GET_SEED, UNLOCK):  # fmt: skip
            return bytes([ERR, ERR_PGM_ACTIVE])
        if cmd in (PROGRAM_START, PROGRAM_CLEAR, PROGRAM, PROGRAM_MAX, PROGRAM_RESET):
            return self._pgm_command(cmd, req)
        if cmd == SET_REQUEST:
            return self._set_request(req)
        if cmd == SET_MTA:
            self.mta = int.from_bytes(req[4:8], "little")
            return bytes([OK])
        if cmd in (UPLOAD, SHORT_UPLOAD):
            if n > self.max_cto - 1:
                return bytes([ERR, ERR_OUT_OF_RANGE])
            addr = self.mta if cmd == UPLOAD else int.from_bytes(req[4:8], "little")
            data = self.memory.read(addr, n)
            if cmd == UPLOAD:
                self.mta += n
            return bytes([OK]) + data
        if cmd in (DOWNLOAD, SHORT_DOWNLOAD):
            locked = self._locked(RESOURCE_CAL_PAG)
            if locked:
                return locked
            limit = self.max_cto - 2 if cmd == DOWNLOAD else self.max_cto - 8
            if n > max(limit, 2 if cmd == SHORT_DOWNLOAD else 0):
                return bytes([ERR, ERR_OUT_OF_RANGE])
            addr = self.mta if cmd == DOWNLOAD else int.from_bytes(req[4:8], "little")
            data = bytes(req[2 : 2 + n]) if cmd == DOWNLOAD else bytes(req[8 : 8 + n]) if self.max_cto > 8 else bytes(
                req[2 : 2 + n])  # fmt: skip
            if self.page == REFERENCE_PAGE and self._in_cal(addr, len(data)):
                return bytes([ERR, ERR_WRITE_PROTECTED])
            if self._in_flash(addr, len(data)):  # flash is programmed, not downloaded
                return bytes([ERR, ERR_ACCESS_DENIED])
            self.memory.write(addr, data)
            if cmd == DOWNLOAD:
                self.mta += n
            return bytes([OK])
        if cmd == BUILD_CHECKSUM:
            import zlib

            size = int.from_bytes(req[4:8], "little")
            try:
                crc = zlib.crc32(self.memory.read(self.mta, size))
            except (IndexError, PermissionError):
                return bytes([ERR, ERR_OUT_OF_RANGE])
            self.mta += size
            return bytes([OK, CRC_32, 0, 0]) + crc.to_bytes(4, "little")
        if cmd == GET_SEED:
            resource = req[2] if len(req) > 2 else RESOURCE_CAL_PAG
            if self.seed_key is None or not self.locked & resource:
                return bytes([OK, 0])  # not protected: no seed needed
            self._seed = bytes(int(time.monotonic() * 1e6 + k * 7919) & 0xFF for k in range(4))
            self._seed_for = resource
            return bytes([OK, len(self._seed), *self._seed])
        if cmd == UNLOCK:
            if self.seed_key is None or not self._seed:
                return bytes([ERR, ERR_SEQUENCE])
            if bytes(req[2 : 2 + n]) != self.seed_key(self._seed):
                self.connected = False  # a wrong key ends the session (as the standard says)
                return bytes([ERR, ERR_ACCESS_LOCKED])
            self.locked &= ~self._seed_for
            self._seed = b""
            return bytes([OK, self.locked])
        if cmd == GET_CAL_PAGE:
            return bytes([OK, 0, 0, self.page])
        if cmd == SET_CAL_PAGE:
            locked = self._locked(RESOURCE_CAL_PAG)
            if locked:
                return locked
            page = req[3] if len(req) > 3 else 0
            if page not in (WORKING_PAGE, REFERENCE_PAGE):
                return bytes([ERR, ERR_PAGE_NOT_VALID])
            self.set_page(page)
            return bytes([OK])
        if cmd in (FREE_DAQ, ALLOC_DAQ, ALLOC_ODT, ALLOC_ODT_ENTRY, SET_DAQ_PTR, WRITE_DAQ, SET_DAQ_LIST_MODE,
                   START_STOP_DAQ_LIST, START_STOP_SYNCH, GET_DAQ_PROCESSOR_INFO):  # fmt: skip
            locked = self._locked(RESOURCE_DAQ)
            return locked or self._daq_command(cmd, req)
        return bytes([ERR, ERR_CMD_UNKNOWN])

    def _in_cal(self, address: int, n: int) -> bool:
        return any(a <= address < a + size or address <= a < address + n for a, size in self.cal_regions)

    def _in_flash(self, address: int, n: int) -> bool:
        return any(a <= address < a + size or address <= a < address + n for a, size in self.flash_regions)

    def _within_flash(self, address: int, n: int) -> bool:
        return any(a <= address and address + n <= a + size for a, size in self.flash_regions)

    # programming ----------------------------------------------------------------------------------------------

    def _pgm_command(self, cmd: int, req: bytes) -> bytes:
        if cmd == PROGRAM_START:
            locked = self._locked(RESOURCE_PGM)
            if locked:
                return locked
            if any(d.running for d in self.daq):
                return bytes([ERR, ERR_DAQ_ACTIVE])
            self.programming = True
            # COMM_MODE_PGM 0 (no block mode), MAX_CTO_PGM, MAX_BS_PGM, MIN_ST_PGM, QUEUE_SIZE_PGM
            return bytes([OK, 0, 0, self.max_cto, 0, 0, 0])
        if not self.programming:
            return bytes([ERR, ERR_SEQUENCE])
        if cmd == PROGRAM_CLEAR:  # mode 0: an absolute range from the MTA
            size = int.from_bytes(req[4:8], "little")
            if req[1] != 0 or not self._within_flash(self.mta, size):
                return bytes([ERR, ERR_OUT_OF_RANGE])
            self.memory.write(self.mta, b"\xff" * size)
            return bytes([OK])
        if cmd in (PROGRAM, PROGRAM_MAX):
            data = bytes(req[2 : 2 + req[1]]) if cmd == PROGRAM else bytes(req[1 : self.max_cto])
            if not data:  # PROGRAM with 0 bytes: the end of a sequence
                return bytes([OK])
            if not self._within_flash(self.mta, len(data)):
                return bytes([ERR, ERR_OUT_OF_RANGE])
            if self.memory.read(self.mta, len(data)) != b"\xff" * len(data):
                return bytes([ERR, ERR_VERIFY])
            self.memory.write(self.mta, data)
            self.mta += len(data)
            return bytes([OK])
        # PROGRAM_RESET: the ECU starts again with what was programmed
        self.restart()
        return bytes([OK])

    def restart(self) -> None:
        """The ECU starts again (power on, or after programming): no master is connected, protection is back,
        and the DAQ lists stored for resume start sending by themselves."""
        import copy

        self.connected = self.programming = False
        self.locked = self.PROTECTED if self.seed_key is not None else 0
        self.restarts += 1
        self.page = WORKING_PAGE
        self.daq = copy.deepcopy(self._stored)
        for dl in self.daq:
            dl.running, dl.cycles, dl.selected = dl.resume, 0, False
        self.resumed = any(dl.running for dl in self.daq)
        self.t0 = time.monotonic()

    def _set_request(self, req: bytes) -> bytes:
        import copy

        mode = req[1] if len(req) > 1 else 0
        if mode & CLEAR_DAQ_REQ:
            self._stored, self.session_id = [], 0
        if mode & STORE_DAQ_REQ_RESUME:
            locked = self._locked(RESOURCE_DAQ)
            if locked:
                return locked
            self.session_id = int.from_bytes(req[2:4], "little")
            self._stored = copy.deepcopy(self.daq)
            for dl in self._stored:  # the lists selected (START_STOP_DAQ_LIST, mode 2) or running resume
                dl.resume = dl.selected or dl.running
        return bytes([OK])

    # STIM -----------------------------------------------------------------------------------------------------

    def _stim(self, packet: bytes) -> None:
        pid = packet[0]
        for dl in self.daq:
            if dl.stim and dl.first_pid <= pid < dl.first_pid + len(dl.odts):
                dl.received[pid - dl.first_pid] = bytes(packet[1:])
                return

    def set_page(self, page: int) -> None:
        """Switch the calibration memory to the working page (0) or the reference page (1)."""
        if page == self.page:
            return
        if page == REFERENCE_PAGE:
            self._working = [self.memory.read(a, n) for a, n in self.cal_regions]
            for (a, _n), data in zip(self.cal_regions, self._reference, strict=True):
                self.memory.write(a, data)
        else:
            for (a, _n), data in zip(self.cal_regions, self._working, strict=True):
                self.memory.write(a, data)
        self.page = page

    def _daq_command(self, cmd: int, req: bytes) -> bytes:
        def u16(k: int) -> int:
            return int.from_bytes(req[k : k + 2], "little")

        if cmd == GET_DAQ_PROCESSOR_INFO:  # dynamic DAQ, time stamps, no predefined lists, 1 event channel
            return bytes([OK, 0x11, 0xFF, 0xFF, 0, 0, 0, 0])
        if cmd == FREE_DAQ:
            self.daq, self.resumed = [], False
            return bytes([OK])
        if cmd == ALLOC_DAQ:
            self.daq = [_DaqList() for _ in range(u16(2))]
            return bytes([OK])
        if cmd == ALLOC_ODT:
            self.daq[u16(2)].odts = [[] for _ in range(req[4])]
            return bytes([OK])
        if cmd == ALLOC_ODT_ENTRY:
            self.daq[u16(2)].odts[req[4]] = [(0, 0)] * req[5]
            return bytes([OK])
        if cmd == SET_DAQ_PTR:
            self._ptr = (u16(2), req[4], req[5])
            return bytes([OK])
        if cmd == WRITE_DAQ:
            d, o, e = self._ptr
            self.daq[d].odts[o][e] = (int.from_bytes(req[4:8], "little"), req[2])
            self._ptr = (d, o, e + 1)
            return bytes([OK])
        if cmd == SET_DAQ_LIST_MODE:
            dl = self.daq[u16(2)]
            dl.timestamp = bool(req[1] & 0x10)
            dl.stim = bool(req[1] & DIRECTION_STIM)
            if dl.stim and self.locked & RESOURCE_STIM:
                return bytes([ERR, ERR_ACCESS_LOCKED])
            dl.event, dl.prescaler = u16(4), max(1, req[6])
            return bytes([OK])
        if cmd == START_STOP_DAQ_LIST:
            self.resumed = False
            k = u16(2)
            dl = self.daq[k]
            dl.first_pid = sum(len(x.odts) for x in self.daq[:k])
            if dl.first_pid + len(dl.odts) > (0xC0 if dl.stim else 0xFC):  # answers' codes; STIM: the commands'
                return bytes([ERR, ERR_MEMORY_OVERFLOW])
            if req[1] == 0:
                dl.running = dl.selected = False
            elif req[1] == 1:
                dl.running, dl.cycles = True, 0
            else:
                dl.selected = True
            return bytes([OK, dl.first_pid])
        if cmd == START_STOP_SYNCH:
            for dl in self.daq:
                if req[1] == 0 or (req[1] == 2 and dl.selected):
                    dl.running = False
                elif req[1] == 1 and dl.selected:
                    dl.running, dl.cycles = True, 0
                dl.selected = False
            return bytes([OK])
        return bytes([ERR, ERR_CMD_UNKNOWN])

    def event(self, channel: int = 0, timestamp: float | None = None) -> list[bytes]:
        """The DTO packets of the running DAQ lists on this event channel: PID, a 4-byte time stamp in
        microseconds (first ODT, if enabled), then the values."""
        out = []
        ts = int(((time.monotonic() - self.t0) if timestamp is None else timestamp) * 1e6) & 0xFFFFFFFF
        for dl in self.daq:  # the stimulated values first: this cycle computes with them
            if dl.stim and dl.running and dl.event == channel:
                for k, data in sorted(dl.received.items()):
                    at = 0
                    for a, n in dl.odts[k] if k < len(dl.odts) else []:
                        with contextlib.suppress(IndexError, PermissionError):
                            if at + n <= len(data):
                                self.memory.write(a, data[at : at + n])
                        at += n
                dl.received.clear()
        for dl in self.daq:
            if not dl.running or dl.event != channel or dl.stim:
                continue
            dl.cycles += 1
            if (dl.cycles - 1) % dl.prescaler:
                continue
            for k, odt in enumerate(dl.odts):
                head = bytes([dl.first_pid + k]) + (ts.to_bytes(4, "little") if dl.timestamp and k == 0 else b"")
                try:
                    out.append(head + b"".join(self.memory.read(a, n) for a, n in odt))
                except (IndexError, PermissionError):
                    continue
        return out


# ---------------------------------------------------------------------------- A2L


@dataclass(frozen=True)
class A2lObject:
    name: str
    address: int
    datatype: str
    count: int = 1
    kind: str = "MEASUREMENT"
    unit: str = ""

    @property
    def size(self) -> int:
        return struct.calcsize(_FORMATS[self.datatype]) * self.count


_BLOCK = re.compile(r"/begin\s+(MEASUREMENT|CHARACTERISTIC)\s+(\S+)(.*?)/end\s+\1", re.S)


def read_a2l(path: str | Path) -> dict[str, A2lObject]:
    """The measurements and characteristics of an A2L file with their address and data type (a subset of
    ASAM MCD-2 MC: enough for the files Nervus writes and simple ECU files)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    layouts = dict(re.findall(r"/begin\s+RECORD_LAYOUT\s+(\S+)\s+FNC_VALUES\s+\d+\s+(\S+)", text))
    out = {}
    for kind, name, body in _BLOCK.findall(re.sub(r"/\*.*?\*/", " ", text, flags=re.S)):
        tokens = re.sub(r'"[^"]*"', '""', body).split()
        if kind == "MEASUREMENT":  # "desc" datatype conversion resolution accuracy lower upper ... ECU_ADDRESS a
            addr = re.search(r"ECU_ADDRESS\s+(0x[0-9A-Fa-f]+|\d+)", body)
            if addr is None or len(tokens) < 2:
                continue
            address, datatype = int(addr.group(1), 0), tokens[1]
            count_m = re.search(r"ARRAY_SIZE\s+(\d+)", body)
        else:  # "desc" VALUE|VAL_BLK|... address record_layout ...
            if len(tokens) < 4:
                continue
            address, datatype = int(tokens[2], 0), layouts.get(tokens[3], "FLOAT64_IEEE")
            count_m = re.search(r"(?:NUMBER|MATRIX_DIM)\s+(\d+)", body)
        unit = re.search(r'PHYS_UNIT\s+"([^"]*)"', body)
        out[name] = A2lObject(name, address, datatype, int(count_m.group(1)) if count_m else 1, kind,
                              unit.group(1) if unit else "")  # fmt: skip
    return out


# ---------------------------------------------------------------------------- master


class Transport(Protocol):
    def request(self, frame: bytes, timeout: float) -> bytes | None: ...

    def send(self, frame: bytes) -> None:
        """A packet that is not answered (a STIM packet)."""


class DirectTransport:
    """Calls a server in the same process (for tests and examples). :meth:`event` runs the server's DAQ."""

    def __init__(self, server: XcpServer) -> None:
        self.server = server
        self.dtos: deque[tuple[float, bytes]] = deque()

    def request(self, frame: bytes, timeout: float) -> bytes | None:
        return self.server.handle(frame)

    def send(self, frame: bytes) -> None:
        self.server.handle(frame)

    def event(self, channel: int = 0, timestamp: float | None = None) -> None:
        for dto in self.server.event(channel, timestamp):
            self.dtos.append((time.monotonic(), dto))

    def receive(self, timeout: float) -> list[tuple[float, bytes]]:
        out = list(self.dtos)
        self.dtos.clear()
        return out


class CanTransport:
    """XCP on CAN (and CAN FD: ``fd=True``, packets up to 64 bytes) through python-can: requests with
    ``request_id``, answers and DAQ packets on ``response_id``."""

    def __init__(self, bus: Any, request_id: int = 0x7F0, response_id: int = 0x7F1, fd: bool = False,
                 extended: bool | None = None) -> None:  # fmt: skip
        self.bus, self.request_id, self.response_id, self.fd = bus, request_id, response_id, fd
        self.extended = request_id > 0x7FF if extended is None else extended
        self.dtos: deque[tuple[float, bytes]] = deque()
        self.events: deque[bytes] = deque(maxlen=100)

    def _keep(self, msg: Any) -> bytes | None:
        """An answer (first byte 0xFF or 0xFE); DAQ packets go to the DTO queue, events (0xFD) and service
        requests (0xFC) of the slave to :attr:`events`."""
        if msg is None or msg.arbitration_id != self.response_id:
            return None
        return _sort_packet(bytes(msg.data), float(msg.timestamp or time.monotonic()), self.dtos, self.events)

    def send(self, frame: bytes) -> None:
        import can

        length = len(frame) if self.fd else 8
        if self.fd and length > 8:
            length = next(n for n in (12, 16, 20, 24, 32, 48, 64) if n >= length)
        self.bus.send(can.Message(arbitration_id=self.request_id, data=frame.ljust(length, b"\0"),
                                  is_extended_id=self.extended, is_fd=self.fd and length > 8))  # fmt: skip

    def request(self, frame: bytes, timeout: float) -> bytes | None:
        while (msg := self.bus.recv(timeout=0.0)) is not None:  # late answers; keep DAQ packets
            self._keep(msg)
        self.send(frame)
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            answer = self._keep(self.bus.recv(timeout=left))
            if answer is not None:
                return answer
        return None

    def receive(self, timeout: float) -> list[tuple[float, bytes]]:
        """DAQ packets received so far (waiting up to *timeout* for the first)."""
        msg = self.bus.recv(timeout=timeout) if not self.dtos else None
        while msg is not None:
            self._keep(msg)
            msg = self.bus.recv(timeout=0.0)
        out = list(self.dtos)
        self.dtos.clear()
        return out


_NOTHING = object()


def _sort_packet(data: bytes, arrival: float, dtos: deque[tuple[float, bytes]], events: deque[bytes]) -> bytes | None:
    """A packet from the slave: the answer to a command (0xFF, 0xFE) is returned; a DAQ packet (PID < 0xFC) goes
    to *dtos*; an event (0xFD, such as EV_SESSION_TERMINATED) or a service request (0xFC) goes to *events*, so it
    is never taken as the answer to the command that is waiting."""
    if not data:
        return None
    if data[0] < 0xFC:
        dtos.append((arrival, data))
        return None
    if data[0] in (0xFD, 0xFC):
        events.append(data)
        return None
    return data


class _IpTransport:
    """XCP on Ethernet: every packet has a header of its length and a counter (2 bytes each, Intel)."""

    def __init__(self) -> None:
        self.counter = 0
        self.dtos: deque[tuple[float, bytes]] = deque()
        self.events: deque[bytes] = deque(maxlen=100)

    def _frame(self, packet: bytes) -> bytes:
        self.counter = (self.counter + 1) & 0xFFFF
        return len(packet).to_bytes(2, "little") + self.counter.to_bytes(2, "little") + packet

    @staticmethod
    def _split(data: bytes) -> list[bytes]:
        out, k = [], 0
        while k + 4 <= len(data):
            n = int.from_bytes(data[k : k + 2], "little")
            out.append(data[k + 4 : k + 4 + n])
            k += 4 + n
        return out

    def _sort(self, packets: list[bytes]) -> bytes | None:
        answer = None
        for p in packets:
            a = _sort_packet(p, time.monotonic(), self.dtos, self.events)
            if a is not None and answer is None:
                answer = a
        return answer

    def receive(self, timeout: float) -> list[tuple[float, bytes]]:
        if not self.dtos:
            self._read(timeout)
        while self._read(0.0) is not _NOTHING:  # everything that is waiting
            pass
        out = list(self.dtos)
        self.dtos.clear()
        return out

    def _read(self, timeout: float) -> Any:
        """Read what arrived: the answer in it, None (only DAQ packets) or _NOTHING (nothing arrived)."""
        raise NotImplementedError

    def send(self, frame: bytes) -> None:
        self._send(self._frame(frame))

    def request(self, frame: bytes, timeout: float) -> bytes | None:
        self._send(self._frame(frame))
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            answer = self._read(left)
            if answer is not None and answer is not _NOTHING:
                return answer
        return None

    def _send(self, data: bytes) -> None:
        raise NotImplementedError


class UdpTransport(_IpTransport):
    """XCP on UDP/IP (the ECU's address and port, often 5555)."""

    def __init__(self, host: str, port: int = 5555) -> None:
        import socket

        super().__init__()
        self.address = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def _send(self, data: bytes) -> None:
        self.sock.sendto(data, self.address)

    def _read(self, timeout: float) -> Any:

        self.sock.settimeout(timeout if timeout > 0 else 0.0)
        try:
            data, _addr = self.sock.recvfrom(65536)
        except (TimeoutError, BlockingIOError):
            return _NOTHING
        return self._sort(self._split(data))

    def close(self) -> None:
        self.sock.close()


class TcpTransport(_IpTransport):
    """XCP on TCP/IP."""

    def __init__(self, host: str, port: int = 5555) -> None:
        import socket

        super().__init__()
        self.sock = socket.create_connection((host, port), timeout=2.0)
        self.buffer = b""

    def _send(self, data: bytes) -> None:
        self.sock.sendall(data)

    def _read(self, timeout: float) -> Any:

        self.sock.settimeout(timeout if timeout > 0 else 0.0)
        try:
            chunk = self.sock.recv(65536)
        except (TimeoutError, BlockingIOError):
            return _NOTHING
        self.buffer += chunk
        packets, k = [], 0
        while k + 4 <= len(self.buffer):
            n = int.from_bytes(self.buffer[k : k + 2], "little")
            if k + 4 + n > len(self.buffer):
                break
            packets.append(self.buffer[k + 4 : k + 4 + n])
            k += 4 + n
        self.buffer = self.buffer[k:]
        return self._sort(packets)

    def close(self) -> None:
        self.sock.close()


@dataclass
class DaqSignal:
    """A value in a DAQ list: where it is and how to decode it."""

    name: str
    address: int
    size: int
    decode: Callable[[bytes], float]
    encode: Callable[[float], bytes] | None = None
    """For STIM: the value as the slave's bytes (else a float or double by the size)."""


class XcpMaster:
    """A calibration tool in Python: connect, then read and write memory, or variables by A2L name.

    master = XcpMaster(CanTransport(can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000)),
                       a2l="ecu.a2l")
    master.connect()
    master.read("engine_rpm")
    master.write("Kp_idle", 0.8)
    master.unlock(my_seed_key)                 # if the ECU is protected
    master.set_page(REFERENCE_PAGE)            # the safe calibration, in one step
    master.start_daq(["engine_rpm", "lambda"], event=0)
    master.read_daq()                          # {"engine_rpm": [(t, value), ...], ...}
    """

    def __init__(self, transport: Transport, a2l: str | Path | dict[str, A2lObject] | None = None,
                 timeout: float = 0.1) -> None:  # fmt: skip
        self.transport = transport
        self.timeout = timeout
        self.objects = read_a2l(a2l) if isinstance(a2l, str | Path) else dict(a2l or {})
        self.byte_order: Literal["little", "big"] = "little"
        """The slave's byte order (BYTE_ORDER in the CONNECT answer): addresses in commands and multi-byte values
        are sent in it."""
        self.max_cto = MAX_CTO
        self.max_dto = MAX_CTO
        self._daq: dict[int, tuple[bool, list[DaqSignal]]] = {}
        """PID -> (time stamp in the packet, signals in the ODT)."""
        self._stim: list[tuple[int, list[DaqSignal]]] = []
        """The STIM list's ODTs: (PID, signals)."""
        self._stim_last: dict[str, float] = {}
        """The last value sent of each STIM signal."""
        self._ts_raw: int | None = None
        self._ts_wraps = 0

    def _cmd(self, frame: bytes) -> bytes:
        answer = self.transport.request(bytes(frame), self.timeout)
        if answer is None:
            raise XcpError(f"no answer to command 0x{frame[0]:02X}")
        if answer[0] != OK:
            code = answer[1] if len(answer) > 1 else 0
            raise XcpError(f"command 0x{frame[0]:02X}: {ERRORS.get(code, f'error 0x{code:02X}')}")
        return answer

    def _u16(self, v: int) -> bytes:
        return v.to_bytes(2, self.byte_order)

    def connect(self) -> dict[str, int]:
        a = self._cmd(bytes([CONNECT, 0]))
        if len(a) < 6:
            raise XcpError(f"CONNECT: answer too short ({len(a)} bytes)")
        self.byte_order = "big" if a[2] & 0x01 else "little"  # COMM_MODE_BASIC bit 0: BYTE_ORDER (1 = Motorola)
        self.max_cto = max(8, a[3])
        self.max_dto = int.from_bytes(a[4:6], self.byte_order)
        return {"resources": a[1], "comm_mode": a[2], "max_cto": a[3], "max_dto": self.max_dto}

    def disconnect(self) -> None:
        self._cmd(bytes([DISCONNECT]))

    def status(self) -> dict[str, int]:
        a = self._cmd(bytes([GET_STATUS]))
        return {"session": a[1], "protection": a[2]}

    def unlock(self, seed_key: Callable[[bytes], bytes], resources: int = RESOURCE_CAL_PAG | RESOURCE_DAQ) -> None:
        """Unlock protected resources: ask for a seed, send ``seed_key(seed)``. The function comes from the ECU
        supplier: a Python function, or its library (:func:`nervus.seedkey.load_seed_key`), which is told the
        resource as its level (the XCP key interface's *privilege*)."""
        for res in (RESOURCE_CAL_PAG, RESOURCE_DAQ, RESOURCE_STIM, RESOURCE_PGM):
            if not resources & res:
                continue
            a = self._cmd(bytes([GET_SEED, 0, res]))
            n = a[1]
            if n == 0:
                continue  # not protected
            if hasattr(seed_key, "level"):
                seed_key.level = res
            key = seed_key(bytes(a[2 : 2 + n]))
            self._cmd(bytes([UNLOCK, len(key)]) + key)

    def upload(self, address: int, n: int) -> bytes:
        """Read ``n`` bytes from ``address`` (in pieces of up to MAX_CTO - 1 bytes)."""
        self._cmd(bytes([SET_MTA, 0, 0, 0]) + address.to_bytes(4, self.byte_order))
        out = b""
        while len(out) < n:
            k = min(self.max_cto - 1, n - len(out))
            out += self._cmd(bytes([UPLOAD, k]))[1 : 1 + k]
        return out

    def download(self, address: int, data: bytes) -> None:
        """Write ``data`` at ``address`` (in pieces of up to MAX_CTO - 2 bytes)."""
        self._cmd(bytes([SET_MTA, 0, 0, 0]) + address.to_bytes(4, self.byte_order))
        for k in range(0, len(data), self.max_cto - 2):
            piece = data[k : k + self.max_cto - 2]
            self._cmd(bytes([DOWNLOAD, len(piece)]) + piece)

    def checksum(self, address: int, size: int) -> tuple[int, int]:
        """The ECU's checksum over *size* bytes from *address* (BUILD_CHECKSUM): (its type, the value). Type 9 is
        CRC-32 (``zlib.crc32`` of the same bytes)."""
        self._cmd(bytes([SET_MTA, 0, 0, 0]) + address.to_bytes(4, self.byte_order))
        a = self._cmd(bytes([BUILD_CHECKSUM, 0, 0, 0]) + size.to_bytes(4, self.byte_order))
        return a[1], int.from_bytes(a[4:8], self.byte_order)

    def page(self) -> int:
        return self._cmd(bytes([GET_CAL_PAGE, 0x01, 0]))[3]

    def set_page(self, page: int) -> None:
        """Switch the ECU and the tool to the working (0) or the reference page (1), all segments."""
        self._cmd(bytes([SET_CAL_PAGE, 0x83, 0, page]))

    # DAQ --------------------------------------------------------------------------------------------------------

    def start_daq(self, signals: list[str | DaqSignal], event: int = 0, prescaler: int = 1,
                  timestamps: bool = True) -> None:  # fmt: skip
        """Ask the slave to send these values at every cycle of *event* (names from the A2L file, or
        :class:`DaqSignal`), or every *prescaler*-th cycle. Read them with :meth:`read_daq`."""
        self.start_daq_lists([(signals, event, prescaler)], timestamps)

    def start_daq_lists(self, lists: list[tuple[list[str | DaqSignal], int, int]], timestamps: bool = True,
                        stim: tuple[list[str | DaqSignal], int] | None = None) -> None:  # fmt: skip
        """Several DAQ lists at once, each ``(signals, event, prescaler)``: fast values every cycle and slow ones
        every 10th or 100th, say, so the slow ones do not take room in every packet. :meth:`read_daq` reads them
        all; each list's first packet carries the slave's time stamp.

        *stim* ``(signals, event)`` adds a list the other way: :meth:`stim` sends values that the slave writes
        at that event (bypassing a function of the ECU, or calibrating every cycle)."""
        lists = [(sigs, ev, ps) for sigs, ev, ps in lists if sigs]
        plans: list[tuple[list[list[DaqSignal]], int, int, bool]] = []

        def odts_of(signals: list[str | DaqSignal], first_room: int) -> list[list[DaqSignal]]:
            odts: list[list[DaqSignal]] = [[]]
            used = 0
            for s in (self._daq_signal(x) for x in signals):
                room = first_room if len(odts) == 1 else self.max_dto - 1
                if s.size > first_room:
                    raise XcpError(f"{s.name}: {s.size} bytes do not fit in a DAQ packet")
                if used + s.size > room:
                    odts.append([])
                    used = 0
                odts[-1].append(s)
                used += s.size
            return odts

        for signals, event, prescaler in lists:
            odts = odts_of(signals, self.max_dto - 1 - (4 if timestamps else 0))
            plans.append((odts, event, max(1, min(255, int(prescaler))), False))
        if stim is not None and stim[0]:
            plans.append((odts_of(stim[0], self.max_cto - 1), stim[1], 1, True))
        self._cmd(bytes([FREE_DAQ]))
        self._daq, self._stim, self._stim_last = {}, [], {}
        if not plans:
            return
        self._cmd(bytes([ALLOC_DAQ, 0]) + self._u16(len(plans)))
        for d, (odts, _e, _p, _s) in enumerate(plans):
            self._cmd(bytes([ALLOC_ODT, 0]) + self._u16(d) + bytes([len(odts)]))
        for d, (odts, _e, _p, _s) in enumerate(plans):
            for k, odt in enumerate(odts):
                self._cmd(bytes([ALLOC_ODT_ENTRY, 0]) + self._u16(d) + bytes([k, len(odt)]))
        for d, (odts, event, prescaler, is_stim) in enumerate(plans):
            for k, odt in enumerate(odts):
                self._cmd(bytes([SET_DAQ_PTR, 0]) + self._u16(d) + bytes([k, 0]))
                for s in odt:
                    self._cmd(bytes([WRITE_DAQ, 0xFF, s.size, 0]) + s.address.to_bytes(4, self.byte_order))
            mode = DIRECTION_STIM if is_stim else 0x10 if timestamps else 0x00
            self._cmd(bytes([SET_DAQ_LIST_MODE, mode]) + self._u16(d) + self._u16(event) + bytes([prescaler, 0]))
            first = self._cmd(bytes([START_STOP_DAQ_LIST, 2]) + self._u16(d))[1]
            if is_stim:
                self._stim = [(first + k, odt) for k, odt in enumerate(odts)]
            else:
                self._daq.update({first + k: (timestamps and k == 0, odt) for k, odt in enumerate(odts)})
        self._ts_raw, self._ts_wraps = None, 0
        self._cmd(bytes([START_STOP_SYNCH, 1]))

    def stop_daq(self) -> None:
        self._cmd(bytes([START_STOP_SYNCH, 0]))
        self._daq, self._stim = {}, []

    def stim(self, values: dict[str, float]) -> int:
        """Send values of the STIM list (see :meth:`start_daq_lists`): the slave writes them at its next event.
        Signals of the list not given keep the last value sent (0 at first). Returns the packets sent."""
        if not self._stim:
            raise XcpError("no STIM list: start_daq_lists(..., stim=(signals, event)) first")
        last = self._stim_last
        last.update(values)
        sent = 0
        for pid, odt in self._stim:
            if not any(s.name in values for s in odt):
                continue
            data = b"".join(self._encode(s, last.get(s.name, 0.0)) for s in odt)
            self.transport.send(bytes([pid]) + data)
            sent += 1
        return sent

    def _encode(self, s: DaqSignal, value: float) -> bytes:
        if s.encode is not None:
            return s.encode(value)
        if s.size not in (4, 8):
            raise XcpError(f"{s.name}: how to send it is not known (give the DaqSignal an encode)")
        return struct.pack(self._format("FLOAT64_IEEE" if s.size == 8 else "FLOAT32_IEEE"), value)

    # resume -----------------------------------------------------------------------------------------------------

    def store_resume(self, session_id: int) -> dict[str, Any]:
        """Store the running DAQ lists in the ECU for resume (SET_REQUEST): after a restart it measures them by
        itself, before a master connects. Returns what the master needs to read them again with :meth:`resume`
        (keep it in a file): the session id and each packet's signals."""
        self._cmd(bytes([SET_REQUEST, STORE_DAQ_REQ_RESUME]) + session_id.to_bytes(2, self.byte_order))
        return {"session": session_id,
                "packets": {str(pid): [ts, [s.name for s in sigs]] for pid, (ts, sigs) in self._daq.items()}}  # fmt: skip

    def clear_resume(self) -> None:
        """Forget the DAQ lists stored for resume."""
        self._cmd(bytes([SET_REQUEST, CLEAR_DAQ_REQ, 0, 0]))

    def resume(self, plan: dict[str, Any]) -> bool:
        """Connect to an ECU that measures by resume and read its packets again: True if it runs the session of
        *plan* (from :meth:`store_resume`), then :meth:`read_daq` reads them; False if it does not."""
        self.connect()
        a = self._cmd(bytes([GET_STATUS]))
        session = int.from_bytes(a[4:6], self.byte_order) if len(a) >= 6 else -1
        if not a[1] & SESSION_RESUME or session != int(plan.get("session", -2)):
            return False
        self._daq = {int(pid): (bool(ts), [self._daq_signal(n) for n in names])
                     for pid, (ts, names) in plan.get("packets", {}).items()}  # fmt: skip
        self._ts_raw, self._ts_wraps = None, 0
        return True

    # programming ------------------------------------------------------------------------------------------------

    def program(self, segments: list[tuple[int, bytes]], progress: Callable[[float], None] | None = None,
                reset: bool = True, verify: bool = True) -> list[tuple[int, int]]:  # fmt: skip
        """Flash *segments* ``(address, data)`` into the ECU (XCP PGM): PROGRAM_START, then for each segment
        PROGRAM_CLEAR, PROGRAM in pieces and a check of the ECU's checksum (BUILD_CHECKSUM, any standard type: see
        :func:`checksum_of`), then PROGRAM_RESET (the ECU starts again with them). Unlock with :meth:`unlock`
        (``RESOURCE_PGM``) first if the ECU asks. Returns each segment's (address, CRC-32 of the image); raises
        :class:`XcpError` if a check fails, or if the ECU's checksum is its own kind that cannot be checked (the
        ECU stays in programming, to try again). *verify* False skips the check."""
        import zlib

        a = self._cmd(bytes([PROGRAM_START]))
        room = max(8, a[3] if len(a) > 3 else self.max_cto) - 2
        total = sum(len(d) for _a, d in segments) or 1
        done, out = 0, []
        for address, data in segments:
            self._cmd(bytes([SET_MTA, 0, 0, 0]) + address.to_bytes(4, self.byte_order))
            self._cmd(bytes([PROGRAM_CLEAR, 0, 0, 0]) + len(data).to_bytes(4, self.byte_order))
            self._cmd(bytes([SET_MTA, 0, 0, 0]) + address.to_bytes(4, self.byte_order))
            for k in range(0, len(data), room):
                piece = data[k : k + room]
                self._cmd(bytes([PROGRAM, len(piece)]) + piece)
                done += len(piece)
                if progress is not None:
                    progress(done / total)
            self._cmd(bytes([PROGRAM, 0]))  # the end of the segment
            if verify:
                kind, crc = self.checksum(address, len(data))
                want = checksum_of(kind, data, self.byte_order)
                if want is None:
                    raise XcpError(f"0x{address:X}: the ECU's checksum is of type 0x{kind:02X}, which Nervus cannot "
                                   "compute: the segment is written but not checked (program with verify=False to "
                                   "accept that)")  # fmt: skip
                if crc != want:
                    raise XcpError(f"0x{address:X}: the ECU's checksum (type 0x{kind:02X}) is 0x{crc:X}, the image's "
                                   f"0x{want:X}")  # fmt: skip
            out.append((address, zlib.crc32(data)))
        if reset:
            with contextlib.suppress(XcpError):  # many ECUs restart without answering
                self._cmd(bytes([PROGRAM_RESET]))
        return out

    def _daq_signal(self, s: str | DaqSignal) -> DaqSignal:
        if isinstance(s, DaqSignal):
            return s
        obj = self.objects[s]
        fmt = self._format(obj.datatype)

        def decode(raw: bytes) -> float:
            return float(struct.unpack(fmt, raw)[0])

        def encode(value: float) -> bytes:
            return struct.pack(fmt, value if fmt[-1] in "fd" else round(value))

        return DaqSignal(s, obj.address, struct.calcsize(fmt), decode, encode)

    def read_daq(self, timeout: float = 0.05) -> dict[str, list[tuple[float, float]]]:
        """The DAQ values received since the last call: name -> [(time [s], value), ...]. The time is the
        slave's time stamp, else the time of arrival."""
        out: dict[str, list[tuple[float, float]]] = {}
        receive = getattr(self.transport, "receive", None)
        if receive is None:
            return out
        last_ts = None
        for arrival, packet in receive(timeout):
            entry = self._daq.get(packet[0]) if packet else None
            if entry is None:
                continue
            has_ts, sigs = entry
            if len(packet) < 1 + (4 if has_ts else 0) + sum(s.size for s in sigs):
                continue  # sent for the lists before they were set up again (more or other values): not these
            k = 1
            if has_ts:
                last_ts = self._timestamp(int.from_bytes(packet[1:5], self.byte_order))
                k = 5
            t = last_ts if last_ts is not None else arrival
            for s in sigs:
                out.setdefault(s.name, []).append((t, s.decode(packet[k : k + s.size])))
                k += s.size
        return out

    def _timestamp(self, raw: int) -> float:
        """Seconds from the slave's 32-bit time stamp in microseconds, which starts again at 0 every 71.6
        minutes: counted on, so a long measurement keeps going forward."""
        if self._ts_raw is not None and raw < self._ts_raw and self._ts_raw - raw > 0x80000000:
            self._ts_wraps += 1
        self._ts_raw = raw
        return (raw + self._ts_wraps * 0x100000000) / 1e6

    def _format(self, datatype: str) -> str:
        """The struct format of an A2L data type in the slave's byte order."""
        return (">" if self.byte_order == "big" else "<") + _FORMATS[datatype][1:]

    def read(self, name: str) -> float | list[float]:
        """The value of a measurement or characteristic from the A2L file."""
        obj = self.objects[name]
        fmt = self._format(obj.datatype)
        raw = self.upload(obj.address, obj.size)
        values = [v[0] for v in struct.iter_unpack(fmt, raw)]
        return values[0] if obj.count == 1 else values

    def write(self, name: str, value: float | list[float]) -> None:
        """Calibrate: write a characteristic (scalar or array)."""
        obj = self.objects[name]
        values = value if isinstance(value, list) else [value]
        fmt = self._format(obj.datatype)
        if fmt[-1] not in "fd":
            values = [round(v) for v in values]
        self.download(obj.address, b"".join(struct.pack(fmt, v) for v in values))


# ---------------------------------------------------------------------------- serving a slave


def serve_can(server: XcpServer, bus: Any, request_id: int = 0x7F0, response_id: int = 0x7F1,
              stop: threading.Event | None = None, fd: bool = False) -> threading.Thread:  # fmt: skip
    """Answer requests on a python-can bus in a thread (until *stop* is set). DAQ packets are sent by
    :meth:`XcpServer.event` through the returned thread's ``send_dtos(packets)``."""
    import can

    stop = stop or threading.Event()

    def send(data: bytes) -> None:
        n = 8 if not fd or len(data) <= 8 else next(k for k in (12, 16, 20, 24, 32, 48, 64) if k >= len(data))
        bus.send(can.Message(arbitration_id=response_id, data=data.ljust(n, b"\0"), is_extended_id=response_id > 0x7FF,
                             is_fd=fd and n > 8))  # fmt: skip

    def loop() -> None:
        while not stop.is_set():
            msg = bus.recv(timeout=0.05)
            if msg is not None and msg.arbitration_id == request_id:
                answer = server.handle(bytes(msg.data))
                if answer:
                    send(answer)

    thread = threading.Thread(target=loop, daemon=True, name="xcp-can")

    def send_dtos(packets: list[bytes]) -> None:
        for p in packets:
            send(p)

    thread.send_dtos = send_dtos  # type: ignore[attr-defined]
    thread.stop = stop  # type: ignore[attr-defined]
    thread.start()
    return thread


def serve_udp(server: XcpServer, port: int = 5555, host: str = "127.0.0.1",
              stop: threading.Event | None = None) -> threading.Thread:  # fmt: skip
    """Answer XCP-on-UDP requests in a thread. DAQ packets go to the last master that sent a request, through
    the returned thread's ``send_dtos(packets)``."""
    import socket

    stop = stop or threading.Event()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.settimeout(0.05)
    peer: list[Any] = [None]
    counter = [0]

    def frame(p: bytes) -> bytes:
        counter[0] = (counter[0] + 1) & 0xFFFF
        return len(p).to_bytes(2, "little") + counter[0].to_bytes(2, "little") + p

    def loop() -> None:
        while not stop.is_set():
            try:
                data, addr = sock.recvfrom(65536)
            except TimeoutError:
                continue
            except OSError:
                break
            peer[0] = addr
            for packet in _IpTransport._split(data):
                answer = server.handle(packet)
                if answer:
                    sock.sendto(frame(answer), addr)
        sock.close()

    def send_dtos(packets: list[bytes]) -> None:
        if peer[0] is not None and packets:
            sock.sendto(b"".join(frame(p) for p in packets), peer[0])

    thread = threading.Thread(target=loop, daemon=True, name="xcp-udp")
    thread.send_dtos = send_dtos  # type: ignore[attr-defined]
    thread.stop = stop  # type: ignore[attr-defined]
    thread.port = sock.getsockname()[1]  # type: ignore[attr-defined]
    thread.start()
    return thread
