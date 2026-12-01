"""J1939 (trucks, buses, tractors, boats and machines): the parts of a 29-bit identifier, the transport protocol
that carries messages longer than 8 bytes (BAM broadcasts and RTS/CTS connections), and the DM1 trouble codes::

    j = J1939()
    for msg in bus:
        done = j.feed(msg.arbitration_id, bytes(msg.data))   # a whole message, when one is complete
        if done and done.pgn == DM1:
            print(parse_dm1(done.data))

:func:`send_bam` and :func:`request` send the other way (a simulated ECU, a request for a PGN).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

TP_CM = 0xEC00
"""Transport protocol, connection management."""
TP_DT = 0xEB00
"""Transport protocol, data transfer."""
REQUEST = 0xEA00
DM1 = 0xFECA
"""Active trouble codes."""
DM2 = 0xFECB
"""Previously active trouble codes."""
GLOBAL = 0xFF

RTS, CTS, EOM_ACK, BAM, ABORT = 16, 17, 19, 32, 255

PGN_NAMES = {
    0xF004: "EEC1 engine speed", 0xF003: "EEC2 accelerator", 0xFEEE: "ET1 engine temperature",
    0xFEF1: "CCVS vehicle speed", 0xFEF2: "LFE fuel economy", 0xFEE9: "LFC fuel consumption",
    0xFEEF: "EFL/P1 engine fluids", 0xFEF5: "AMB ambient conditions", 0xFEE5: "HOURS engine hours",
    0xFEEC: "VI vehicle identification", 0xFEDA: "SOFT software identification", 0xFECA: "DM1 active codes",
    0xFECB: "DM2 previous codes", 0xEA00: "request", 0xEC00: "TP.CM transport", 0xEB00: "TP.DT transport data",
    0xEE00: "address claimed", 0xE800: "acknowledgement",
}  # fmt: skip


@dataclass(frozen=True)
class Identifier:
    priority: int
    pgn: int
    """The parameter group number (for PDU1 groups without the destination)."""
    source: int
    destination: int
    """GLOBAL (0xFF) for broadcasts and PDU2 groups."""


def split_id(can_id: int) -> Identifier:
    """The priority, PGN, source and destination address of a 29-bit J1939 identifier."""
    priority = (can_id >> 26) & 0x7
    dp = (can_id >> 24) & 0x3
    pf = (can_id >> 16) & 0xFF
    ps = (can_id >> 8) & 0xFF
    source = can_id & 0xFF
    if pf < 240:  # PDU1: PS is the destination
        return Identifier(priority, (dp << 16) | (pf << 8), source, ps)
    return Identifier(priority, (dp << 16) | (pf << 8) | ps, source, GLOBAL)


def make_id(pgn: int, source: int, destination: int = GLOBAL, priority: int = 6) -> int:
    pf = (pgn >> 8) & 0xFF
    low = destination if pf < 240 else pgn & 0xFF
    return ((priority & 7) << 26) | ((pgn & 0x30000) << 8) | (pf << 16) | (low << 8) | (source & 0xFF)


@dataclass
class Message:
    pgn: int
    source: int
    destination: int
    data: bytes


@dataclass
class _Transfer:
    pgn: int
    size: int
    packets: int
    data: bytearray = field(default_factory=bytearray)
    next_seq: int = 1


class J1939:
    """Joins transport-protocol messages (BAM and RTS/CTS) per sender; single frames pass straight through."""

    def __init__(self) -> None:
        self._open: dict[tuple[int, int], _Transfer] = {}

    def feed(self, can_id: int, data: bytes) -> Message | None:
        ident = split_id(can_id)
        if ident.pgn == TP_CM and len(data) >= 8:
            control = data[0]
            key = (ident.source, ident.destination)
            if control in (RTS, BAM):
                size = int.from_bytes(data[1:3], "little")
                self._open[key] = _Transfer(int.from_bytes(data[5:8], "little"), size, data[3])
            elif control == ABORT:
                self._open.pop(key, None)
            return None
        if ident.pgn == TP_DT and data:
            key = (ident.source, ident.destination)
            t = self._open.get(key)
            if t is None or data[0] != t.next_seq:
                if t is not None:
                    del self._open[key]  # a packet lost: the message is incomplete
                return None
            t.data += data[1:8]
            t.next_seq += 1
            if len(t.data) >= t.size:
                del self._open[key]
                return Message(t.pgn, ident.source, ident.destination, bytes(t.data[: t.size]))
            return None
        return Message(ident.pgn, ident.source, ident.destination, bytes(data))

    def describe(self, can_id: int, data: bytes) -> str:
        """What a frame is, for the CAN Monitor's trace (and the message, once joined)."""
        ident = split_id(can_id)
        if ident.pgn == TP_CM and len(data) >= 8:
            pgn = int.from_bytes(data[5:8], "little")
            kind = {RTS: "request to send", CTS: "clear to send", EOM_ACK: "end of message", BAM: "broadcast",
                    ABORT: "abort"}.get(data[0], f"control {data[0]}")  # fmt: skip
            self.feed(can_id, data)
            return f"J1939 transport {kind}: {pgn_name(pgn)}" + (
                f", {int.from_bytes(data[1:3], 'little')} bytes" if data[0] in (RTS, BAM) else "")  # fmt: skip
        done = self.feed(can_id, data)
        if ident.pgn == TP_DT:
            if done is None:
                return f"J1939 transport packet {data[0] if data else '?'}"
            return f"J1939 {pgn_name(done.pgn)} from {done.source:02X}, {len(done.data)} bytes" + _dm_text(done)
        return f"J1939 {pgn_name(ident.pgn)} from {ident.source:02X}" + (_dm_text(done) if done else "")


def _dm_text(m: Message) -> str:
    if m.pgn not in (DM1, DM2):
        return ""
    codes = parse_dm1(m.data).codes
    return ": " + (", ".join(str(c) for c in codes) if codes else "no codes")


def pgn_name(pgn: int) -> str:
    name = PGN_NAMES.get(pgn)
    return f"PGN {pgn} ({name})" if name else f"PGN {pgn}"


@dataclass(frozen=True)
class Dm1Code:
    spn: int
    """The suspect parameter number: what is wrong (e.g. 110 is the coolant temperature)."""
    fmi: int
    """The failure mode: how (e.g. 0 above the normal range, 1 below it, 4 voltage low)."""
    occurrences: int

    def __str__(self) -> str:
        return f"SPN {self.spn} FMI {self.fmi} ({FMI.get(self.fmi, 'failure mode')}), {self.occurrences}×"


@dataclass(frozen=True)
class Dm1:
    lamps: dict[str, bool]
    """Malfunction (MIL), red stop, amber warning and protect: on or not."""
    codes: list[Dm1Code]


FMI = {
    0: "above the normal range, most severe", 1: "below the normal range, most severe", 2: "erratic",
    3: "voltage high", 4: "voltage low", 5: "current low or open circuit", 6: "current high or short circuit",
    7: "mechanical system not responding", 8: "abnormal frequency", 9: "abnormal update rate",
    10: "abnormal rate of change", 11: "root cause not known", 12: "bad device", 13: "out of calibration",
    14: "special instructions", 15: "above the normal range, least severe", 16: "above the normal range",
    17: "below the normal range, least severe", 18: "below the normal range", 19: "received network data in error",
    31: "condition exists",
}  # fmt: skip


def parse_dm1(data: bytes) -> Dm1:
    """The lamps and the trouble codes of a DM1 (or DM2) message."""
    lamps = {}
    if len(data) >= 1:
        b = data[0]
        lamps = {"protect": (b & 0x03) == 1, "amber warning": (b >> 2 & 0x03) == 1, "red stop": (b >> 4 & 0x03) == 1,
                 "malfunction": (b >> 6 & 0x03) == 1}  # fmt: skip
    codes = []
    for k in range(2, len(data) - 3, 4):
        b0, b1, b2, b3 = data[k : k + 4]
        spn = b0 | (b1 << 8) | ((b2 & 0xE0) << 11)
        if spn == 0 and b2 & 0x1F == 0:
            continue  # "no codes" is sent as zeros
        if spn == 0x7FFFF:
            continue  # padding
        codes.append(Dm1Code(spn, b2 & 0x1F, b3 & 0x7F))
    return Dm1(lamps, codes)


def dm1_bytes(codes: list[Dm1Code], amber: bool = False, malfunction: bool = False) -> bytes:
    """A DM1 message (for a simulated ECU)."""
    lamps = (0x01 << 2 if amber else 0) | (0x01 << 6 if malfunction else 0)
    out = bytearray([lamps, 0xFF])
    for c in codes or [Dm1Code(0, 0, 0)]:
        out += bytes([c.spn & 0xFF, (c.spn >> 8) & 0xFF, ((c.spn >> 11) & 0xE0) | (c.fmi & 0x1F), c.occurrences & 0x7F])
    return bytes(out)


def frames(pgn: int, data: bytes, source: int, destination: int = GLOBAL) -> list[tuple[int, bytes]]:
    """The frames of a message: one frame up to 8 bytes, else a BAM announcement and its packets (identifier,
    data). Sent 50 ms apart, as BAM asks."""
    if len(data) <= 8:
        return [(make_id(pgn, source, destination), bytes(data))]
    packets = (len(data) + 6) // 7
    cm = bytes([BAM]) + len(data).to_bytes(2, "little") + bytes([packets, 0xFF]) + pgn.to_bytes(3, "little")
    out = [(make_id(TP_CM, source, GLOBAL, 7), cm)]
    for n in range(packets):
        chunk = data[7 * n : 7 * n + 7].ljust(7, b"\xff")
        out.append((make_id(TP_DT, source, GLOBAL, 7), bytes([n + 1]) + chunk))
    return out


def send_bam(bus: Any, pgn: int, data: bytes, source: int, gap: float = 0.05) -> None:
    import time

    import can

    for k, (can_id, payload) in enumerate(frames(pgn, data, source)):
        if k:
            time.sleep(gap)
        bus.send(can.Message(arbitration_id=can_id, data=payload, is_extended_id=True))


def request(bus: Any, pgn: int, source: int = 0xF9, destination: int = GLOBAL) -> None:
    """Ask for a parameter group (e.g. DM2, or the VIN: 0xFEEC); the answer comes as a normal message."""
    import can

    bus.send(can.Message(arbitration_id=make_id(REQUEST, source, destination), data=pgn.to_bytes(3, "little"),
                         is_extended_id=True))  # fmt: skip
