"""Diagnostics over UDS (ISO 14229) on CAN (ISO-TP, ISO 15765-2): what a workshop tester does with an ECU.

OBD-II (:mod:`nervus.obd`) is the small, standard part every car must answer. **UDS** is what the manufacturers'
testers use: diagnostic sessions, security access, reading and writing data by identifier (the VIN, part
numbers, software versions, calibration values), all trouble codes with their status, clearing them, starting
routines (a self-test, an actuator test), and resetting the ECU::

    from nervus.uds import UdsClient, CanTransport
    import can
    ecu = UdsClient(CanTransport(can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000),
                                 tx_id=0x7E0, rx_id=0x7E8))
    ecu.session(EXTENDED)
    ecu.read_did(0xF190)                     # b'WVWZZZ1KZAW123456' (the VIN)
    for dtc in ecu.dtcs():                   # P0171-00 confirmed, pending  System too lean (bank 1)
        print(dtc)
    ecu.unlock(lambda seed: my_key(seed))    # the key function comes from the ECU's supplier
    ecu.clear_dtcs()

:class:`UdsServer` is a simulated ECU that answers UDS: it serves a :class:`nervus.obd_sim.SimulatedEcu` (the
OBD Responder block of a model publishes into one), so the trouble codes a model's Diagnostic Monitors set can be
read with UDS as well as OBD-II. ``python -m nervus.uds simulate`` puts one on a CAN bus.

Reading is always allowed. Writing data, clearing codes, routines and resets change the ECU: do them on a bench or
a test vehicle, never on a car in traffic.
"""

from __future__ import annotations

import argparse
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from nervus.core.errors import NervusError, install_hint
from nervus.obd import describe_dtc

# sessions
DEFAULT, PROGRAMMING, EXTENDED = 0x01, 0x02, 0x03
SESSIONS = {DEFAULT: "default", PROGRAMMING: "programming", EXTENDED: "extended"}

# services
SESSION_CONTROL, ECU_RESET, CLEAR_DTC, READ_DTC, READ_DID, SECURITY_ACCESS = 0x10, 0x11, 0x14, 0x19, 0x22, 0x27
WRITE_DID, ROUTINE_CONTROL, TESTER_PRESENT = 0x2E, 0x31, 0x3E
REQUEST_DOWNLOAD, TRANSFER_DATA, TRANSFER_EXIT = 0x34, 0x36, 0x37
READ_MEMORY = 0x23
IO_CONTROL = 0x2F
RETURN_CONTROL, RESET_TO_DEFAULT, FREEZE, ADJUST = 0x00, 0x01, 0x02, 0x03
"""Input/output control: give control back to the ECU, set the default, hold the present value, set a value."""
IO_PARAMETERS = {RETURN_CONTROL: "return control to the ECU", RESET_TO_DEFAULT: "reset to default",
                 FREEZE: "freeze the present value", ADJUST: "set a value"}  # fmt: skip
ERASE_MEMORY, CHECK_MEMORY, CHECK_DEPENDENCIES = 0xFF00, 0x0202, 0xFF01
"""The routines of the flash sequence (the identifiers most bootloaders use; set others on the client)."""

NRC = {
    0x10: "general reject", 0x11: "service not supported", 0x12: "sub-function not supported",
    0x13: "incorrect message length or invalid format", 0x14: "response too long", 0x21: "busy, repeat request",
    0x22: "conditions not correct", 0x24: "request sequence error", 0x31: "request out of range",
    0x33: "security access denied", 0x35: "invalid key", 0x36: "exceeded number of attempts",
    0x37: "required time delay not expired", 0x72: "general programming failure",
    0x78: "response pending", 0x7E: "sub-function not supported in active session",
    0x7F: "service not supported in active session",
    0x70: "upload/download not accepted", 0x71: "transfer data suspended", 0x73: "wrong block sequence counter",
}  # fmt: skip
"""Negative response codes (ISO 14229-1)."""

DIDS = {
    0xF186: "active diagnostic session", 0xF187: "spare part number", 0xF188: "ECU software number",
    0xF189: "ECU software version", 0xF18A: "system supplier", 0xF18B: "ECU manufacturing date",
    0xF18C: "ECU serial number", 0xF190: "VIN", 0xF191: "ECU hardware number", 0xF192: "supplier hardware number",
    0xF193: "supplier hardware version", 0xF194: "supplier software number", 0xF195: "supplier software version",
    0xF197: "system name", 0xF19E: "ODX file",
}  # fmt: skip
"""Standard data identifiers (ISO 14229-1 annex C). 0xF400..0xF4FF are the OBD-II PIDs (0xF40C: engine speed)."""

STATUS_BITS = ("test failed", "failed this cycle", "pending", "confirmed", "not completed since clear",
               "failed since clear", "not completed this cycle", "warning indicator")  # fmt: skip
"""The DTC status bits, from bit 0."""


class UdsError(NervusError):
    """A negative response from the ECU (``code`` is the NRC), or no response."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Dtc:
    """A trouble code: 3 bytes (the SAE J2012 code and a failure type) and its status byte."""

    raw: int
    status: int

    @property
    def code(self) -> str:
        """``P0171-00``: the code as a scan tool shows it, with the failure type byte."""
        from nervus.obd import decode_dtc

        return f"{decode_dtc(bytes([self.raw >> 16, (self.raw >> 8) & 0xFF]))}-{self.raw & 0xFF:02X}"

    @property
    def flags(self) -> list[str]:
        return [name for k, name in enumerate(STATUS_BITS) if self.status >> k & 1]

    def __str__(self) -> str:
        shown = [f for f in self.flags if f in ("confirmed", "pending", "test failed", "warning indicator")]
        if not shown:  # known to the ECU, but not failing (e.g. a monitor that passed, or has not run since a clear)
            shown = ["failed since clear"] if "failed since clear" in self.flags else ["no fault"]
        return f"{self.code} {', '.join(shown)}  {describe_dtc(self.code[:5])}"


# ------------------------------------------------------------------------------------------------- transports


class Transport(Protocol):
    def request(self, payload: bytes, timeout: float) -> bytes | None: ...


class CanTransport:
    """UDS on CAN with ISO-TP: requests of any length (first frame, flow control, consecutive frames), and
    answers of any length. *tx_id* is where the tester sends (physical addressing, e.g. 0x7E0 for the engine
    ECU); *rx_id* where the ECU answers (0x7E8). Frames are padded with 0xCC to 8 bytes."""

    def __init__(self, bus: Any, tx_id: int = 0x7E0, rx_id: int = 0x7E8, padding: int = 0xCC) -> None:
        self.bus, self.tx_id, self.rx_id, self.padding = bus, tx_id, rx_id, padding

    def _send_frame(self, can_id: int, data: bytes) -> None:
        import can

        self.bus.send(can.Message(arbitration_id=can_id, data=data.ljust(8, bytes([self.padding])),
                                  is_extended_id=can_id > 0x7FF))  # fmt: skip

    def request(self, payload: bytes, timeout: float) -> bytes | None:
        while self.bus.recv(timeout=0.0) is not None:  # late frames of an earlier exchange
            pass
        send_isotp(self.bus, self.tx_id, self.rx_id, payload, self._send_frame, timeout)
        return receive_isotp(self.bus, self.rx_id, self.tx_id, timeout, self._send_frame)


def send_isotp(bus: Any, tx_id: int, fc_id: int, payload: bytes, send: Callable[[int, bytes], None],
               timeout: float = 1.0) -> None:  # fmt: skip
    """Send an ISO-TP message: a single frame, or a first frame and consecutive frames as the receiver's flow
    control allows (block size, minimum separation time)."""
    n = len(payload)
    if n <= 7:
        send(tx_id, bytes([n]) + payload)
        return
    if n > 0xFFF:
        raise UdsError(f"a message of {n} bytes is longer than ISO-TP's 4095")
    send(tx_id, bytes([0x10 | (n >> 8), n & 0xFF]) + payload[:6])
    k, seq = 6, 1
    while k < n:
        block, st_min = _flow_control(bus, fc_id, timeout)
        sent = 0
        while k < n and (block == 0 or sent < block):
            send(tx_id, bytes([0x20 | (seq & 0xF)]) + payload[k : k + 7])
            k, seq, sent = k + 7, seq + 1, sent + 1
            if st_min and k < n:
                time.sleep(st_min)


def _flow_control(bus: Any, fc_id: int, timeout: float) -> tuple[int, float]:
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        msg = bus.recv(timeout=left)
        if msg is None or msg.arbitration_id != fc_id or not msg.data or msg.data[0] >> 4 != 3:
            continue
        flag, block, st = msg.data[0] & 0xF, msg.data[1], msg.data[2]
        if flag == 1:  # wait
            deadline = time.monotonic() + timeout
            continue
        if flag == 2:
            raise UdsError("ISO-TP: the receiver has no room for the message (overflow)")
        st_min = st / 1000 if st <= 0x7F else (st - 0xF0) / 10000 if 0xF1 <= st <= 0xF9 else 0.127
        return block, st_min
    raise UdsError("ISO-TP: no flow control from the receiver")


def receive_isotp(bus: Any, rx_id: int, fc_id: int, timeout: float,
                  send: Callable[[int, bytes], None]) -> bytes | None:  # fmt: skip
    """One ISO-TP message from *rx_id* (None after *timeout*); the flow control frame goes to *fc_id*."""
    deadline = time.monotonic() + timeout
    data, length, expected = b"", 0, 1
    while (left := deadline - time.monotonic()) > 0:
        msg = bus.recv(timeout=left)
        if msg is None or msg.arbitration_id != rx_id or not msg.data:
            continue
        frame = bytes(msg.data)
        kind = frame[0] >> 4
        if kind == 0:
            n = frame[0] & 0xF
            return frame[1 : 1 + n]
        if kind == 1:
            length = ((frame[0] & 0xF) << 8) | frame[1]
            data, expected = frame[2:8], 1
            send(fc_id, bytes([0x30, 0x00, 0x00]))  # continue, no block limit, no separation time
        elif kind == 2 and length:
            if frame[0] & 0xF != expected & 0xF:
                raise UdsError("ISO-TP: a consecutive frame was lost")
            data += frame[1:8]
            expected += 1
            if len(data) >= length:
                return data[:length]
    return None


class DirectTransport:
    """A :class:`UdsServer` in the same process (tests, examples)."""

    def __init__(self, server: UdsServer) -> None:
        self.server = server

    def request(self, payload: bytes, timeout: float) -> bytes | None:
        return self.server.handle(payload)


# ------------------------------------------------------------------------------------------------- client


class UdsClient:
    """A UDS tester: each method sends one service and returns the answer's data (or raises :class:`UdsError`).
    A *response pending* answer (NRC 0x78) is waited for, up to *pending_timeout* seconds."""

    def __init__(self, transport: Transport, timeout: float = 1.0, pending_timeout: float = 5.0) -> None:
        self.transport, self.timeout, self.pending_timeout = transport, timeout, pending_timeout

    def request(self, payload: bytes) -> bytes:
        """Send a request; the positive answer (its first byte is the service + 0x40)."""
        sid = payload[0]
        answer = self.transport.request(bytes(payload), self.timeout)
        deadline = time.monotonic() + self.pending_timeout
        while answer is not None and len(answer) >= 3 and answer[0] == 0x7F and answer[2] == 0x78:
            if time.monotonic() > deadline:
                raise UdsError(f"service 0x{sid:02X}: still pending after {self.pending_timeout:g} s", 0x78)
            answer = self._wait()
        if answer is None:
            raise UdsError(f"service 0x{sid:02X}: no answer from the ECU")
        if answer[0] == 0x7F:
            code = answer[2] if len(answer) > 2 else 0
            raise UdsError(f"service 0x{sid:02X}: {NRC.get(code, f'negative response 0x{code:02X}')}", code)
        if answer[0] != sid + 0x40:
            raise UdsError(f"service 0x{sid:02X}: unexpected answer {answer.hex(' ')}")
        return answer

    def _wait(self) -> bytes | None:
        """The answer that follows *response pending*, without sending again."""
        receive = getattr(self.transport, "receive", None)
        if callable(receive):  # DoIP: the next answer on the connection
            return receive(self.pending_timeout)
        bus = getattr(self.transport, "bus", None)
        if bus is None:
            return self.transport.request(b"", self.timeout)
        t = self.transport
        return receive_isotp(bus, t.rx_id, t.tx_id, self.pending_timeout, t._send_frame)  # type: ignore[attr-defined]

    # ---- services

    def session(self, kind: int = DEFAULT) -> dict[str, float]:
        """Change the diagnostic session; the ECU's timing (P2, P2* in seconds)."""
        a = self.request(bytes([SESSION_CONTROL, kind]))
        if len(a) >= 6:
            return {"p2": int.from_bytes(a[2:4], "big") / 1000, "p2_star": int.from_bytes(a[4:6], "big") / 100}
        return {}

    def tester_present(self) -> None:
        self.request(bytes([TESTER_PRESENT, 0x00]))

    def reset(self, kind: int = 0x01) -> None:
        """Reset the ECU (1: hard reset, 3: soft reset)."""
        self.request(bytes([ECU_RESET, kind]))

    def unlock(self, seed_key: Callable[[bytes], bytes], level: int = 0x01) -> None:
        """Security access: ask for a seed (odd *level*), send ``seed_key(seed)``. A seed of zeros means the
        level is already unlocked."""
        seed = self.request(bytes([SECURITY_ACCESS, level]))[2:]
        if not any(seed):
            return
        self.request(bytes([SECURITY_ACCESS, level + 1]) + bytes(seed_key(bytes(seed))))

    def read_did(self, did: int) -> bytes:
        """Read data by identifier (``0xF190``: the VIN)."""
        a = self.request(bytes([READ_DID, did >> 8, did & 0xFF]))
        if a[1:3] != bytes([did >> 8, did & 0xFF]):
            raise UdsError(f"read 0x{did:04X}: the answer is for 0x{a[1]:02X}{a[2]:02X}")
        return a[3:]

    def write_did(self, did: int, data: bytes) -> None:
        self.request(bytes([WRITE_DID, did >> 8, did & 0xFF]) + bytes(data))

    def vin(self) -> str:
        return self.read_did(0xF190).decode("ascii", errors="replace").strip("\0 ")

    def dtc_count(self, mask: int = 0xFF) -> int:
        a = self.request(bytes([READ_DTC, 0x01, mask]))
        return int.from_bytes(a[4:6], "big")

    def dtcs(self, mask: int = 0xFF) -> list[Dtc]:
        """The trouble codes whose status has any bit of *mask* (0xFF: every stored code; 0x08: confirmed)."""
        a = self.request(bytes([READ_DTC, 0x02, mask]))
        body = a[3:]
        return [Dtc(int.from_bytes(body[k : k + 3], "big"), body[k + 3]) for k in range(0, len(body) - 3, 4)]

    def snapshot(self, dtc: Dtc, record: int = 0xFF) -> list[tuple[int, dict[int, bytes]]]:
        """The snapshot records (freeze frames) of a trouble code: [(record number, {data identifier: bytes})].
        The OBD-II identifiers (0xF400-0xF4FF) are cut by their known length; an unknown identifier takes the
        rest of its record (its length is in the ECU's ODX description)."""
        a = self.request(bytes([READ_DTC, 0x04]) + dtc.raw.to_bytes(3, "big") + bytes([record]))
        body = a[6:]  # 59 04, the code (3 bytes) and its status
        out: list[tuple[int, dict[int, bytes]]] = []
        while len(body) >= 2:
            number, count, k = body[0], body[1], 2
            values: dict[int, bytes] = {}
            for _ in range(count):
                if k + 2 > len(body):
                    break
                did = int.from_bytes(body[k : k + 2], "big")
                n = _did_length(did)
                end = len(body) if n is None else k + 2 + n
                values[did] = bytes(body[k + 2 : end])
                k = end
            out.append((number, values))
            body = body[k:]
        return out

    def clear_dtcs(self, group: int = 0xFFFFFF) -> None:
        """Clear the trouble codes (every group: 0xFFFFFF)."""
        self.request(bytes([CLEAR_DTC]) + group.to_bytes(3, "big"))

    def read_memory(self, address: int, length: int, chunk: int = 0x400,
                    progress: Callable[[int, int], None] | None = None) -> bytes:  # fmt: skip
        """Read memory by address (service 0x23), in pieces of *chunk* bytes: what a bootloader may allow in the
        extended or programming session, to back up the software before it is overwritten."""
        out = bytearray()
        while len(out) < length:
            n = min(chunk, length - len(out))
            a = self.request(bytes([READ_MEMORY, 0x44]) + (address + len(out)).to_bytes(4, "big")
                             + n.to_bytes(4, "big"))  # fmt: skip
            piece = a[1:]
            if len(piece) != n:
                raise UdsError(f"read memory at 0x{address + len(out):X}: {len(piece)} bytes instead of {n}")
            out += piece
            if progress is not None:
                progress(len(out), length)
        return bytes(out)

    def io_control(self, did: int, parameter: int = ADJUST, state: bytes = b"", mask: bytes = b"") -> bytes:
        """Input/output control of an actuator or input (*did*): :data:`ADJUST` sets it to *state*,
        :data:`FREEZE` holds it, :data:`RESET_TO_DEFAULT` and :data:`RETURN_CONTROL` give it back. Returns the
        state the ECU reports. Usually needs the extended session and security access, and the car standing."""
        a = self.request(bytes([IO_CONTROL, did >> 8, did & 0xFF, parameter]) + bytes(state) + bytes(mask))
        return a[4:]

    def routine(self, rid: int, control: int = 0x01, data: bytes = b"") -> bytes:
        """Start (1), stop (2) or ask the result of (3) a routine; its answer data."""
        a = self.request(bytes([ROUTINE_CONTROL, control, rid >> 8, rid & 0xFF]) + bytes(data))
        return a[4:]

    def flash(self, image: Any, seed_key: Callable[[bytes], bytes] | None = None, level: int = 0x11,
              progress: Callable[[int, int], None] | None = None, reset: bool = True) -> list[tuple[int, int]]:  # fmt: skip
        """Program a memory image (:class:`nervus.datasets.MemoryImage`, e.g. from a HEX or S-record file) into the
        ECU through its bootloader: the programming session, security access (*level*), and for every segment:
        erase, request download, transfer the data in blocks, exit, and check (CRC-32); then the dependency check
        and a reset. ``progress(bytes sent, bytes in all)``. Returns the (address, length) of the segments
        written. Raises :class:`UdsError` at the first refusal (nothing more is sent)."""
        import zlib

        segments = image.segments
        total = sum(len(d) for _a, d in segments)
        self.session(PROGRAMMING)
        if seed_key is not None:
            self.unlock(seed_key, level)
        sent = 0
        for address, data in segments:
            where = address.to_bytes(4, "big") + len(data).to_bytes(4, "big")
            self.routine(ERASE_MEMORY, data=bytes([0x44]) + where)
            a = self.request(bytes([REQUEST_DOWNLOAD, 0x00, 0x44]) + where)
            n_len = a[1] >> 4
            block = int.from_bytes(a[2 : 2 + n_len], "big") - 2  # the answer counts the service and the counter
            if block < 1:
                raise UdsError(f"request download: the ECU allows blocks of {block + 2} bytes")
            counter = 1
            for k in range(0, len(data), block):
                piece = data[k : k + block]
                answer = self.request(bytes([TRANSFER_DATA, counter]) + piece)
                if answer[1] != counter:
                    raise UdsError(f"transfer data: block {counter} acknowledged as {answer[1]}")
                counter = (counter + 1) & 0xFF
                sent += len(piece)
                if progress is not None:
                    progress(sent, total)
            self.request(bytes([TRANSFER_EXIT]))
            result = self.routine(CHECK_MEMORY, data=zlib.crc32(data).to_bytes(4, "big"))
            if result[:1] not in (b"", b"\x00"):
                raise UdsError(f"the ECU's check of the memory at 0x{address:X} failed (result {result.hex()})")
        result = self.routine(CHECK_DEPENDENCIES)
        if result[:1] not in (b"", b"\x00"):
            raise UdsError(f"the ECU's dependency check failed (result {result.hex()}): the software is not valid")
        if reset:
            self.reset()
        return [(a, len(d)) for a, d in segments]


# ------------------------------------------------------------------------------------------------- server


@dataclass
class UdsServer:
    """A simulated ECU that answers UDS. Trouble codes and OBD values come from *ecu* (a
    :class:`nervus.obd_sim.SimulatedEcu`, as an OBD Responder block fills it); *dids* are further data
    identifiers (bytes, or a function returning bytes); *writable* the ones a tester may write (in the extended
    session, after security access if *seed_key* is given); *routines* routine identifier -> function(data) ->
    result bytes. Clearing codes and routines need the extended session."""

    ecu: Any = None
    dids: dict[int, bytes | Callable[[], bytes]] = field(default_factory=dict)
    writable: set[int] = field(default_factory=set)
    routines: dict[int, Callable[[bytes], bytes]] = field(default_factory=dict)
    outputs: dict[int, bytes] = field(default_factory=dict)
    """Identifiers a tester may control with service 0x2F (input/output control), with their default values."""
    controlled: dict[int, bytes] = field(default_factory=dict)
    """The values the tester has taken control of (read back by 0x22 while controlled)."""
    seed_key: Callable[[bytes], bytes] | None = None
    session: int = DEFAULT
    unlocked: bool = False
    resets: int = 0
    flash_memory: Any = None
    """A :class:`nervus.datasets.MemoryImage`: the ECU's flash. With it the server is also a bootloader: in the
    programming session (and unlocked, with *seed_key*) it erases, takes downloads and checks them."""
    block_size: int = 0x402
    """The longest TransferData request it accepts (service, counter and 1024 bytes of data)."""
    _seed: bytes = b""
    _attempts: int = 0
    _download: list[int] = field(default_factory=list)
    """Address, length, bytes received and the next block counter of the download in progress."""
    _last: tuple[int, int] | None = None
    """The last completed download (address, length), for the memory check."""

    def handle(self, req: bytes) -> bytes | None:
        if not req:
            return None
        sid = req[0]
        try:
            answer = self._service(sid, bytes(req))
        except _NegativeResponseError as neg:
            return bytes([0x7F, sid, neg.code])
        except (IndexError, ValueError):
            return bytes([0x7F, sid, 0x13])
        return answer

    def _service(self, sid: int, req: bytes) -> bytes | None:
        if sid == SESSION_CONTROL:
            kind = req[1] & 0x7F
            if kind not in SESSIONS:
                raise _NegativeResponseError(0x12)
            self.session, self.unlocked = kind, False
            self.controlled.clear()  # leaving a session gives every output back to the ECU
            return None if req[1] & 0x80 else bytes([0x50, kind, 0x00, 0x32, 0x01, 0xF4])  # P2 50 ms, P2* 5 s
        if sid == TESTER_PRESENT:
            return None if req[1] & 0x80 else bytes([0x7E, 0x00])
        if sid == ECU_RESET:
            self.resets += 1
            self.session, self.unlocked = DEFAULT, False
            self.controlled.clear()
            return bytes([0x51, req[1]])
        if sid == READ_DID:
            out = bytearray([0x62])
            for k in range(1, len(req) - 1, 2):
                did = int.from_bytes(req[k : k + 2], "big")
                out += req[k : k + 2] + self._did(did)
            if len(out) == 1:
                raise _NegativeResponseError(0x13)
            return bytes(out)
        if sid == WRITE_DID:
            did = int.from_bytes(req[1:3], "big")
            if did not in self.writable:
                raise _NegativeResponseError(0x31)
            self._need_extended(secure=True)
            self.dids[did] = bytes(req[3:])
            return bytes([0x6E]) + req[1:3]
        if sid == SECURITY_ACCESS:
            return self._security(req)
        if sid == IO_CONTROL:
            did = int.from_bytes(req[1:3], "big")
            if did not in self.outputs:
                raise _NegativeResponseError(0x31)
            self._need_extended(secure=True)
            parameter = req[3]
            if parameter == RETURN_CONTROL:
                self.controlled.pop(did, None)
            elif parameter == RESET_TO_DEFAULT:
                self.controlled[did] = self.outputs[did]
            elif parameter == FREEZE:
                self.controlled[did] = self._did(did)
            elif parameter == ADJUST:
                size = len(self.outputs[did])
                if len(req) < 4 + size:
                    raise _NegativeResponseError(0x13)
                self.controlled[did] = bytes(req[4 : 4 + size])
            else:
                raise _NegativeResponseError(0x31)
            return bytes([0x6F]) + req[1:4] + self._did(did)
        if sid == READ_DTC:
            return self._read_dtc(req)
        if sid == CLEAR_DTC:
            self._need_extended()
            if self.ecu is not None:
                self.ecu.request(bytes([0x04]))  # as OBD mode 04: the model sees the clear request
            return bytes([0x54])
        if sid == ROUTINE_CONTROL:
            rid = int.from_bytes(req[2:4], "big")
            if self.flash_memory is not None and rid in (ERASE_MEMORY, CHECK_MEMORY, CHECK_DEPENDENCIES):
                return bytes([0x71, req[1]]) + req[2:4] + self._flash_routine(rid, bytes(req[4:]))
            if rid not in self.routines:
                raise _NegativeResponseError(0x31)
            self._need_extended(secure=True)
            return bytes([0x71, req[1]]) + req[2:4] + self.routines[rid](bytes(req[4:]))
        if sid == READ_MEMORY and self.flash_memory is not None:
            if self.session == DEFAULT:
                raise _NegativeResponseError(0x7F)
            if self.seed_key is not None and not self.unlocked:
                raise _NegativeResponseError(0x33)
            address, length = self._range(req[1:])
            return bytes([0x63]) + self.flash_memory.read(address, length)
        if sid in (REQUEST_DOWNLOAD, TRANSFER_DATA, TRANSFER_EXIT) and self.flash_memory is not None:
            return self._download_service(sid, req)
        raise _NegativeResponseError(0x11)

    # ---- the bootloader

    def _need_programming(self) -> None:
        if self.session != PROGRAMMING:
            raise _NegativeResponseError(0x7F)
        if self.seed_key is not None and not self.unlocked:
            raise _NegativeResponseError(0x33)

    def _range(self, data: bytes) -> tuple[int, int]:
        """(address, length) after an addressAndLengthFormatIdentifier."""
        fmt = data[0]
        na, nl = fmt & 0xF, fmt >> 4
        if len(data) < 1 + na + nl or not na or not nl:
            raise _NegativeResponseError(0x13)
        address = int.from_bytes(data[1 : 1 + na], "big")
        length = int.from_bytes(data[1 + na : 1 + na + nl], "big")
        if not self.flash_memory.covers(address, length):
            raise _NegativeResponseError(0x31)  # not flash memory of this ECU
        return address, length

    def _flash_routine(self, rid: int, data: bytes) -> bytes:
        import zlib

        self._need_programming()
        if rid == ERASE_MEMORY:
            address, length = self._range(data)
            self.flash_memory.write(address, b"\xff" * length)
            return b"\x00"
        if rid == CHECK_MEMORY:
            if self._last is None:
                raise _NegativeResponseError(0x24)
            address, length = self._last
            ok = zlib.crc32(self.flash_memory.read(address, length)) == int.from_bytes(data[:4], "big")
            return b"\x00" if ok else b"\x01"
        return b"\x00"  # dependencies: every downloaded segment was checked

    def _download_service(self, sid: int, req: bytes) -> bytes:
        self._need_programming()
        if sid == REQUEST_DOWNLOAD:
            if req[1] != 0x00:  # compressed or encrypted data
                raise _NegativeResponseError(0x31)
            address, length = self._range(req[2:])
            self._download = [address, length, 0, 1]
            return bytes([0x74, 0x20]) + self.block_size.to_bytes(2, "big")
        if not self._download:
            raise _NegativeResponseError(0x24)
        address, length, done, counter = self._download
        if sid == TRANSFER_DATA:
            if req[1] != counter:
                raise _NegativeResponseError(0x73)  # wrong block sequence counter
            data = req[2:]
            if len(req) > self.block_size or done + len(data) > length:
                raise _NegativeResponseError(0x71)  # transfer data suspended
            self.flash_memory.write(address + done, data)
            self._download = [address, length, done + len(data), (counter + 1) & 0xFF]
            return bytes([0x76, req[1]])
        if done != length:  # TRANSFER_EXIT before everything arrived
            raise _NegativeResponseError(0x24)
        self._last = (address, length)
        self._download = []
        return bytes([0x77])

    def _need_extended(self, secure: bool = False) -> None:
        if self.session != EXTENDED:
            raise _NegativeResponseError(0x7F)
        if secure and self.seed_key is not None and not self.unlocked:
            raise _NegativeResponseError(0x33)

    def _did(self, did: int) -> bytes:
        if did in self.controlled:
            return self.controlled[did]
        if did in self.outputs and did not in self.dids:
            return self.outputs[did]
        if did == 0xF186:
            return bytes([self.session])
        if did == 0xF190 and self.ecu is not None and did not in self.dids:
            return self.ecu.vin.encode("ascii")[:17].ljust(17, b"0")
        if 0xF400 <= did <= 0xF4FF and self.ecu is not None:  # the OBD-II PIDs
            answer = self.ecu.request(bytes([0x01, did & 0xFF]))
            if answer is None:
                raise _NegativeResponseError(0x31)
            return answer[2:]
        value = self.dids.get(did)
        if value is None:
            raise _NegativeResponseError(0x31)
        return value() if callable(value) else bytes(value)

    def _security(self, req: bytes) -> bytes:
        level = req[1]
        if level % 2:  # request seed
            if self.seed_key is None or self.unlocked:
                return bytes([0x67, level, 0, 0, 0, 0])
            self._seed = bytes((int(time.monotonic() * 1e6) >> (8 * k)) & 0xFF or 1 for k in range(4))
            return bytes([0x67, level]) + self._seed
        if not self._seed or self.seed_key is None:
            raise _NegativeResponseError(0x24)
        if bytes(req[2:]) != self.seed_key(self._seed):
            self._attempts += 1
            self._seed = b""
            raise _NegativeResponseError(0x36 if self._attempts >= 3 else 0x35)
        self.unlocked, self._seed, self._attempts = True, b"", 0
        return bytes([0x67, level])

    def _codes(self) -> list[tuple[int, int]]:
        if self.ecu is None:
            return []
        from nervus.obd_sim import encode_dtc

        return [(int.from_bytes(encode_dtc(code), "big") << 8, status) for code, status in self.ecu.dtcs.items()]

    def _read_dtc(self, req: bytes) -> bytes:
        sub = req[1]
        if sub == 0x04:  # the snapshot record of one code: the freeze frame of the OBD part
            raw = int.from_bytes(req[2:5], "big")
            status = next((st for r, st in self._codes() if r == raw), None)
            if status is None:
                raise _NegativeResponseError(0x31)
            from nervus.obd import PIDS

            body = bytearray()
            n = 0
            for name in ("rpm", "speed", "coolant_temp", "engine_load"):
                if self.ecu is not None and name in self.ecu.values:
                    spec = PIDS[name]
                    value = self.ecu.freeze.get(name, self.ecu.values[name])
                    body += bytes([0xF4, spec.pid]) + spec.encode(value)
                    n += 1
            return bytes([0x59, 0x04]) + req[2:5] + bytes([status, 0x01, n]) + bytes(body)
        if sub not in (0x01, 0x02, 0x0A):
            raise _NegativeResponseError(0x12)
        mask = req[2] if sub != 0x0A else 0xFF
        found = [(raw, st) for raw, st in self._codes() if st & mask or sub == 0x0A]
        available = 0xFF
        if sub == 0x01:  # the number of codes
            return bytes([0x59, 0x01, available, 0x01]) + len(found).to_bytes(2, "big")
        return bytes([0x59, sub, available]) + b"".join(raw.to_bytes(3, "big") + bytes([st]) for raw, st in found)


def _did_length(did: int) -> int | None:
    """The data length of an OBD-II identifier (0xF4xx: the PID's bytes), None for others."""
    from nervus.obd import BY_NUMBER

    if 0xF400 <= did <= 0xF4FF and (did & 0xFF) in BY_NUMBER:
        return BY_NUMBER[did & 0xFF].n_bytes
    return None


def snapshot_values(values: dict[int, bytes]) -> dict[str, tuple[float, str]]:
    """The OBD-II values of a snapshot record, decoded: {"rpm": (2100.0, "rpm"), ...}."""
    from nervus.obd import BY_NUMBER

    out = {}
    for did, data in values.items():
        spec = BY_NUMBER.get(did & 0xFF) if 0xF400 <= did <= 0xF4FF else None
        if spec is not None and len(data) >= spec.n_bytes:
            out[spec.name] = (float(spec.decode(data[: spec.n_bytes])), spec.unit)
    return out


class _NegativeResponseError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(NRC.get(code, hex(code)))
        self.code = code


def serve_can(server: UdsServer, bus: Any, rx_id: int = 0x7E0, tx_id: int = 0x7E8,
              functional_id: int = 0x7DF) -> Callable[[], None]:  # fmt: skip
    """Answer UDS requests on a python-can bus in a thread (physical requests on *rx_id* and functional ones on
    *functional_id*, answers on *tx_id*). Returns a function that stops it."""
    import can

    stop = threading.Event()

    def send(can_id: int, data: bytes) -> None:
        bus.send(can.Message(arbitration_id=can_id, data=data.ljust(8, b"\xcc"), is_extended_id=can_id > 0x7FF))

    def loop() -> None:
        while not stop.is_set():
            msg = bus.recv(timeout=0.05)
            if msg is None or msg.arbitration_id not in (rx_id, functional_id) or not msg.data:
                continue
            frame = bytes(msg.data)
            kind = frame[0] >> 4
            if kind == 0:
                req = frame[1 : 1 + (frame[0] & 0xF)]
            elif kind == 1 and msg.arbitration_id == rx_id:  # a long request: flow control, then the rest
                length = ((frame[0] & 0xF) << 8) | frame[1]
                send(tx_id, bytes([0x30, 0x00, 0x00]))
                rest = b""
                deadline = time.monotonic() + 1.0
                while len(rest) < length - 6 and time.monotonic() < deadline:
                    m = bus.recv(timeout=0.1)
                    if m is not None and m.arbitration_id == rx_id and m.data and m.data[0] >> 4 == 2:
                        rest += bytes(m.data[1:8])
                req = (frame[2:8] + rest)[:length]
            else:
                continue
            answer = server.handle(req)
            if answer is not None:
                try:
                    send_isotp(bus, tx_id, rx_id, answer, send)
                except UdsError:
                    continue  # the tester went away

    thread = threading.Thread(target=loop, name="uds-can", daemon=True)
    thread.start()

    def stop_serving() -> None:
        stop.set()
        thread.join(timeout=1.0)

    return stop_serving


# ------------------------------------------------------------------------------------------------- command line


def _parse_did(text: str) -> int:
    return int(text, 16) if not text.lower().startswith("0x") else int(text, 0)


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.uds", description="Diagnostics over UDS on CAN.")
    ap.add_argument("--interface", default="socketcan", help="python-can interface (pcan, kvaser, socketcan, ...)")
    ap.add_argument("--channel", default=None, help="CAN channel, e.g. can0 or PCAN_USBBUS1")
    ap.add_argument("--bitrate", type=int, default=500000)
    ap.add_argument("--tx", type=lambda s: int(s, 16), default=0x7E0, help="request identifier (hex, default 7E0)")
    ap.add_argument("--rx", type=lambda s: int(s, 16), default=0x7E8, help="answer identifier (hex, default 7E8)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="the ECU's identification (VIN, part and software numbers)")
    sub.add_parser("dtc", help="the trouble codes with their status")
    sub.add_parser("clear", help="clear the trouble codes (extended session)")
    rd = sub.add_parser("read", help="read data identifiers, e.g. F190 F195")
    rd.add_argument("dids", nargs="+")
    fl = sub.add_parser("flash", help="program a HEX or S-record image through the ECU's bootloader")
    fl.add_argument("image", help="the memory image (.hex, .s19, ...) or a flash container (.pdx, .odx-f)")
    fl.add_argument("--session", help="the session of a flash container to flash (default: the only one)")
    fl.add_argument("--key", help="a Python file defining key(seed) -> bytes, for security access")
    fl.add_argument("--level", type=lambda s: int(s, 0), default=0x11, help="security access level (default 0x11)")
    fl.add_argument("--history", default=str(Path.home() / "Documents" / "Nervus" / "flash"),
                    help="where the backups, images and the log of flashes are kept")  # fmt: skip
    sm = sub.add_parser("simulate", help="answer UDS on the bus as a simulated ECU (until Ctrl+C)")
    sm.add_argument("--vin", default="NERVUS0SIMULATED0")
    args = ap.parse_args(argv)
    try:
        import can
    except ImportError:
        print(f"UDS on CAN needs python-can: {install_hint('can')}")
        return 2
    kwargs: dict[str, Any] = {"interface": args.interface}
    if args.channel is not None:
        kwargs["channel"] = args.channel
    if args.interface != "virtual":
        kwargs["bitrate"] = args.bitrate
    bus = can.Bus(**kwargs)
    try:
        if args.cmd == "simulate":
            from nervus.obd_sim import SimulatedEcu

            stop = serve_can(UdsServer(SimulatedEcu({"rpm": 800.0, "speed": 0.0}, {"P0171": 0x2F}, args.vin),
                                       dids={0xF195: b"nervus-1.0"}), bus, args.tx, args.rx)  # fmt: skip
            print(f"simulated UDS ECU on {args.interface} {args.channel or ''}: requests 0x{args.tx:X}, answers "
                  f"0x{args.rx:X}; Ctrl+C stops")  # fmt: skip
            try:
                while True:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                stop()
            return 0
        ecu = UdsClient(CanTransport(bus, args.tx, args.rx))
        if args.cmd == "info":
            for did in (0xF190, 0xF187, 0xF188, 0xF189, 0xF191, 0xF195, 0xF18C):
                try:
                    data = ecu.read_did(did)
                except UdsError:
                    continue
                print(f"{DIDS[did]:28s} {_show(data)}")
        elif args.cmd == "dtc":
            codes = ecu.dtcs()
            for d in codes:
                print(d)
            print(f"{len(codes)} trouble codes")
        elif args.cmd == "clear":
            ecu.session(EXTENDED)
            ecu.clear_dtcs()
            print("cleared")
        elif args.cmd == "flash":
            from nervus.datasets import MemoryImage

            key = None
            if args.key:
                namespace: dict[str, Any] = {}
                with open(args.key, encoding="utf-8") as fh:
                    exec(compile(fh.read(), args.key, "exec"), namespace)
                key = namespace["key"]
            if args.image.lower().endswith((".pdx", ".odx-f")):
                from nervus.flashing import identification
                from nervus.odx_flash import describe, load_flash_container, missing_idents

                container = load_flash_container(args.image)
                if args.session is None and len(container.sessions) > 1:
                    print("the container has the sessions " + ", ".join(s.name for s in container.sessions) +
                          ": choose one with --session")  # fmt: skip
                    return 2
                session = container.session(args.session) if args.session else container.sessions[0]
                print(describe(session))
                missing = missing_idents(session, identification(ecu))
                if missing:
                    print(f"the container expects {', '.join(missing)}, which the ECU does not report: not flashed")
                    return 1
                image = session.image()
            else:
                image = MemoryImage.load(args.image)

            def show(done: int, total: int) -> None:
                print(f"\r{100 * done / total:5.1f} % of {total} bytes", end="", flush=True)

            from nervus.flashing import FlashHistory, flash_safely

            history = FlashHistory(args.history)
            result = flash_safely(ecu, image, history, key, args.level, show, name=Path(args.image).stem)
            print(f"\n{result.message}")
            if result.backup is not None:
                print(f"the software from before: {result.backup}")
            if not result.ok:
                return 1
        else:
            for text in args.dids:
                did = _parse_did(text)
                print(f"{did:04X} {DIDS.get(did, '')}: {_show(ecu.read_did(did))}")
    except NervusError as exc:  # a refusal of the ECU (UdsError), or a container or image that cannot be read
        print(f"error: {exc}")
        return 1
    finally:
        bus.shutdown()
    return 0


def _show(data: bytes) -> str:
    """Printable text (three characters or more) as text, other bytes as hex."""
    if len(data.rstrip(b"\0")) >= 3 and all(32 <= b < 127 for b in data.rstrip(b"\0")):
        return data.rstrip(b"\0").decode("ascii")
    return data.hex(" ").upper()


if __name__ == "__main__":
    raise SystemExit(_main())
