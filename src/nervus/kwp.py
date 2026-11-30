"""KWP2000 (ISO 14230): the diagnostics of ECUs from before UDS (roughly 1998 to 2010), on CAN or the K-line.

:class:`KwpClient` speaks KWP2000 with the same methods as :class:`nervus.uds.UdsClient`, so the Diagnostics
window and scripts work with either: the identification is ``read_did(0xF190)`` (KWP2000 *ReadEcuIdentification*
``1A 90``, which UDS took over as F190), a *local identifier* is ``read_did(0x01)`` (``21 01``), and the
trouble codes come from *ReadDiagnosticTroubleCodesByStatus* (``18``)::

    ecu = KwpClient(CanTransport(bus, tx_id=0x7E0, rx_id=0x7E8))
    ecu.session(EXTENDED)            # 10 92 (sessions differ between makers; 81 default, 85 programming)
    ecu.read_did(0xF190)             # the VIN
    for dtc in ecu.dtcs():           # P0171  stored, present now
        print(dtc)

Flashing over KWP2000 is maker-specific and not offered. :class:`KwpServer` is a simulated KWP2000 ECU (the
trouble codes of a :class:`nervus.obd_sim.SimulatedEcu`), for trying a tool without a car.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from nervus.uds import DEFAULT, EXTENDED, NRC, PROGRAMMING, Transport, UdsError

START_SESSION, ECU_RESET, CLEAR, READ_DTC_BY_STATUS, READ_ID, READ_LOCAL = 0x10, 0x11, 0x14, 0x18, 0x1A, 0x21
SECURITY_ACCESS, WRITE_LOCAL, TESTER_PRESENT = 0x27, 0x3B, 0x3E
SESSION_CODES = {DEFAULT: 0x81, PROGRAMMING: 0x85, EXTENDED: 0x92}
"""The UDS session names mapped to KWP2000's (ISO 14230-3; 0x92 is the common *extended* session, some makers
use 0x89 or 0x90: pass the number itself to :meth:`KwpClient.session`)."""
STATES = {0: "no fault now", 1: "stored, not present now", 2: "intermittent", 3: "present now"}
"""Bits 6-5 of a code's status (ISO 14230-3; some makers use them differently)."""


@dataclass
class KwpDtc:
    """A KWP2000 trouble code: two bytes (as SAE J2012) and its status."""

    raw: int
    status: int

    @property
    def code(self) -> str:
        from nervus.obd import decode_dtc

        return decode_dtc(self.raw.to_bytes(2, "big"))

    @property
    def flags(self) -> list[str]:
        out = [STATES[(self.status >> 5) & 0x3]]
        if self.status & 0x80:
            out.append("warning lamp")
        return out

    def __str__(self) -> str:
        from nervus.obd import describe_dtc

        return f"{self.code} {', '.join(self.flags)}  {describe_dtc(self.code)}"


class KwpClient:
    """A KWP2000 tester with the methods of :class:`nervus.uds.UdsClient` (see the module docs)."""

    protocol = "KWP2000"

    def __init__(self, transport: Transport, timeout: float = 1.0, pending_timeout: float = 5.0) -> None:
        from nervus.uds import UdsClient

        self._uds = UdsClient(transport, timeout, pending_timeout)  # the same request/answer handling
        self.transport = transport

    def request(self, payload: bytes) -> bytes:
        try:
            return self._uds.request(payload)
        except UdsError as exc:  # the same negative response codes; named for KWP2000
            raise UdsError(str(exc).replace("service 0x", "KWP2000 service 0x"), exc.code) from None

    def session(self, kind: int = DEFAULT) -> dict[str, float]:
        """Start a diagnostic session: DEFAULT, PROGRAMMING, EXTENDED (or a KWP2000 code such as 0x89)."""
        self.request(bytes([START_SESSION, SESSION_CODES.get(kind, kind)]))
        return {}

    def tester_present(self) -> None:
        self.request(bytes([TESTER_PRESENT, 0x01]))

    def reset(self, kind: int = 0x01) -> None:
        self.request(bytes([ECU_RESET, kind]))

    def unlock(self, seed_key: Callable[[bytes], bytes], level: int = 0x01) -> None:
        seed = self.request(bytes([SECURITY_ACCESS, level]))[2:]
        if not any(seed):
            return
        self.request(bytes([SECURITY_ACCESS, level + 1]) + bytes(seed_key(bytes(seed))))

    def read_did(self, did: int) -> bytes:
        """``0xF1xx``: ECU identification ``1A xx`` (F190 the VIN, F187 the part number, …); ``0x00``-``0xFF``: a
        local identifier (``21 xx``)."""
        if 0xF100 <= did <= 0xF1FF:
            a = self.request(bytes([READ_ID, did & 0xFF]))
        elif did <= 0xFF:
            a = self.request(bytes([READ_LOCAL, did]))
        else:
            raise UdsError(f"KWP2000 has no data identifier 0x{did:04X} (identification is F1xx, local ids 00-FF)")
        return a[2:]

    def write_did(self, did: int, data: bytes) -> None:
        if did > 0xFF:
            raise UdsError("KWP2000 writes local identifiers (00-FF)")
        self.request(bytes([WRITE_LOCAL, did]) + bytes(data))

    def vin(self) -> str:
        return self.read_did(0xF190).decode("ascii", errors="replace").strip("\0 ")

    def dtcs(self, mask: int = 0xFF) -> list[KwpDtc]:
        """The trouble codes (every stored one; *mask* is ignored: KWP2000 asks by status group)."""
        a = self.request(bytes([READ_DTC_BY_STATUS, 0x02, 0xFF, 0x00]))
        n, body = a[1], a[2:]
        return [KwpDtc(int.from_bytes(body[3 * k : 3 * k + 2], "big"), body[3 * k + 2]) for k in range(n)
                if 3 * k + 2 < len(body)]  # fmt: skip

    def clear_dtcs(self, group: int = 0xFF00) -> None:
        self.request(bytes([CLEAR, group >> 8, group & 0xFF]))

    def flash(self, *_args: Any, **_kwargs: Any) -> Any:
        raise UdsError("flashing over KWP2000 is maker-specific: Nervus flashes over UDS")


# ------------------------------------------------------------------------------------------------- server


@dataclass
class KwpServer:
    """A simulated KWP2000 ECU: the trouble codes of *ecu* (a :class:`nervus.obd_sim.SimulatedEcu`), its VIN, and
    *identification* (``1A`` options) and *local* (``21`` identifiers) data."""

    ecu: Any = None
    identification: dict[int, bytes] = field(default_factory=dict)
    local: dict[int, bytes] = field(default_factory=dict)
    session: int = 0x81

    def handle(self, req: bytes) -> bytes | None:
        if not req:
            return None
        sid = req[0]
        try:
            return self._service(sid, bytes(req))
        except (IndexError, KeyError):
            return bytes([0x7F, sid, 0x12 if sid != READ_LOCAL else 0x31])

    def _service(self, sid: int, req: bytes) -> bytes | None:
        if sid == START_SESSION:
            if req[1] not in (0x81, 0x85, 0x89, 0x90, 0x92):
                return bytes([0x7F, sid, 0x12])
            self.session = req[1]
            return bytes([0x50, req[1]])
        if sid == TESTER_PRESENT:
            return bytes([0x7E])
        if sid == ECU_RESET:
            self.session = 0x81
            return bytes([0x51, req[1]])
        if sid == SECURITY_ACCESS:
            return bytes([0x67, req[1]]) + (b"\x00\x00" if req[1] % 2 else b"")
        if sid == READ_ID:
            if req[1] == 0x90 and self.ecu is not None and 0x90 not in self.identification:
                return bytes([0x5A, 0x90]) + self.ecu.vin.encode("ascii")[:17]
            return bytes([0x5A, req[1]]) + self.identification[req[1]]
        if sid == READ_LOCAL:
            return bytes([0x61, req[1]]) + self.local[req[1]]
        if sid == READ_DTC_BY_STATUS:
            codes = self._codes()
            return bytes([0x58, len(codes)]) + b"".join(raw.to_bytes(2, "big") + bytes([st]) for raw, st in codes)
        if sid == CLEAR:
            if self.session == 0x81:
                return bytes([0x7F, sid, 0x22])  # conditions not correct: not in the default session
            if self.ecu is not None:
                self.ecu.request(bytes([0x04]))
            return bytes([0x54]) + req[1:3]
        return bytes([0x7F, sid, 0x11])

    def _codes(self) -> list[tuple[int, int]]:
        if self.ecu is None:
            return []
        from nervus.obd_sim import encode_dtc

        out = []
        for code, status in self.ecu.dtcs.items():
            failing, confirmed, pending = status & 0x01, status & 0x08, status & 0x04
            if not (confirmed or pending):
                continue
            state = 3 if failing and confirmed else 1 if confirmed else 2
            out.append((int.from_bytes(encode_dtc(code), "big"), (state << 5) | (0x80 if status & 0x80 else 0)))
        return out


__all__ = ["NRC", "KwpClient", "KwpDtc", "KwpServer"]
