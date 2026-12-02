"""SOME/IP: the service-oriented messages of a car's Ethernet (ECUs offer *services*; others call their *methods*
and subscribe to their *events*), read from a network capture (Wireshark's ``.pcap`` or ``.pcapng``)::

    messages = read_capture("car.pcapng")             # every SOME/IP message, over UDP and TCP
    print(summary(messages))                          # services, methods and events: how many, how often
    for entry in sd_entries(messages):                # service discovery: offers and subscriptions
        print(entry)
    channels = decode(messages, {"0x1234.0x8001": [("Speed", 0, "u16", 0.01, "km/h")]})

A SOME/IP message is a 16-byte header (service and method or event identifier, length, client and session
identifiers, versions, message type, return code) and a payload; a UDP datagram can carry several. Methods have
identifiers below 0x8000, events from 0x8000. **Service discovery** (SOME/IP-SD: service 0xFFFF, method 0x8100)
says which ECU offers which service instance at which address, and who subscribes to which event group.

Payloads are not self-describing: their layout is in the car maker's ARXML or FIBEX files. :func:`decode` takes
a small layout instead: for a ``"service.method"`` key, the values' (name, byte offset, type, scale, unit), with
the types ``u8``, ``s8``, ``u16``, ``s16``, ``u32``, ``s32``, ``f32``, ``f64`` (big-endian, as SOME/IP sends
them). TCP segments are read one by one (a message split over two segments is skipped). From the command line::

    python -m nervus.someip car.pcapng               # the summary and the service discovery
"""

from __future__ import annotations

import argparse
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nervus.core.errors import NervusError

SD_SERVICE, SD_METHOD = 0xFFFF, 0x8100
MESSAGE_TYPES = {0x00: "request", 0x01: "request (no return)", 0x02: "notification", 0x80: "response",
                 0x81: "error", 0x20: "TP request", 0x21: "TP request (no return)", 0x22: "TP notification",
                 0xA0: "TP response", 0xA1: "TP error"}  # fmt: skip
RETURN_CODES = {0x00: "OK", 0x01: "not OK", 0x02: "unknown service", 0x03: "unknown method", 0x04: "not ready",
                0x05: "not reachable", 0x06: "timeout", 0x07: "wrong protocol version",
                0x08: "wrong interface version", 0x09: "malformed message", 0x0A: "wrong message type"}  # fmt: skip
SD_TYPES = {0x00: "find service", 0x01: "offer service", 0x06: "subscribe event group",
            0x07: "subscribe event group ack"}  # fmt: skip
TYPES = {"u8": ">B", "s8": ">b", "u16": ">H", "s16": ">h", "u32": ">I", "s32": ">i", "f32": ">f", "f64": ">d"}


class SomeIpError(NervusError):
    pass


@dataclass
class Message:
    t: float
    src: str
    """``address:port`` of the sender."""
    dst: str
    transport: str
    """``udp`` or ``tcp``."""
    service: int
    method: int
    client: int
    session: int
    interface_version: int
    message_type: int
    return_code: int
    payload: bytes

    @property
    def is_event(self) -> bool:
        return self.method >= 0x8000

    @property
    def key(self) -> str:
        return f"0x{self.service:04X}.0x{self.method:04X}"

    def __str__(self) -> str:
        kind = MESSAGE_TYPES.get(self.message_type, f"type 0x{self.message_type:02X}")
        rc = "" if self.return_code == 0 else f", {RETURN_CODES.get(self.return_code, hex(self.return_code))}"
        return f"{self.t:10.6f} {self.src} -> {self.dst} {self.key} {kind}{rc}, {len(self.payload)} bytes"


@dataclass
class SdEntry:
    t: float
    sender: str
    kind: str
    """``offer service``, ``stop offer service``, ``find service``, ``subscribe event group``, …"""
    service: int
    instance: int
    major: int
    ttl: int
    eventgroup: int | None = None
    endpoints: list[str] = field(default_factory=list)
    """``address:port/udp`` where the service (or the subscriber) is."""

    def __str__(self) -> str:
        group = f" event group 0x{self.eventgroup:04X}" if self.eventgroup is not None else ""
        at = f" at {', '.join(self.endpoints)}" if self.endpoints else ""
        return (f"{self.t:10.6f} {self.sender}: {self.kind} 0x{self.service:04X} instance 0x{self.instance:04X} "
                f"v{self.major}{group}{at}")  # fmt: skip


# ---------------------------------------------------------------------- captures


def _packets(data: bytes) -> list[tuple[float, int, bytes]]:
    """(time, link type, frame) of each packet of a pcap or pcapng file."""
    if len(data) < 24:
        raise SomeIpError("not a capture file (too short)")
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        end = "<" if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
        frac = 1e-9 if magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 1e-6
        link = struct.unpack(end + "I", data[20:24])[0]
        out, pos = [], 24
        while pos + 16 <= len(data):
            sec, sub, incl, _orig = struct.unpack(end + "IIII", data[pos : pos + 16])
            out.append((sec + sub * frac, link, data[pos + 16 : pos + 16 + incl]))
            pos += 16 + incl
        return out
    if magic == b"\x0a\x0d\x0d\x0a":
        return _pcapng(data)
    raise SomeIpError("not a pcap or pcapng capture")


def _pcapng(data: bytes) -> list[tuple[float, int, bytes]]:
    out: list[tuple[float, int, bytes]] = []
    interfaces: list[tuple[int, float]] = []
    end = "<"
    pos = 0
    while pos + 12 <= len(data):
        if data[pos : pos + 4] == b"\x0a\x0d\x0d\x0a":
            end = "<" if data[pos + 8 : pos + 12] == b"\x4d\x3c\x2b\x1a" else ">"
            interfaces = []
        kind, length = struct.unpack(end + "II", data[pos : pos + 8])
        if length < 12 or pos + length > len(data):
            break
        body = data[pos + 8 : pos + length - 4]
        if kind == 1 and len(body) >= 8:  # an interface: its link type and time resolution
            link = struct.unpack(end + "H", body[:2])[0]
            resolution = 1e-6
            opt = 8
            while opt + 4 <= len(body):
                code, olen = struct.unpack(end + "HH", body[opt : opt + 4])
                if code == 0:
                    break
                if code == 9 and olen >= 1:
                    r = body[opt + 4]
                    resolution = 2.0 ** -(r & 0x7F) if r & 0x80 else 10.0**-r
                opt += 4 + (olen + 3) // 4 * 4
            interfaces.append((link, resolution))
        elif kind == 6 and len(body) >= 20:  # an enhanced packet
            iface, high, low, cap, _orig = struct.unpack(end + "IIIII", body[:20])
            link, resolution = interfaces[iface] if iface < len(interfaces) else (1, 1e-6)
            out.append((((high << 32) | low) * resolution, link, body[20 : 20 + cap]))
        elif kind == 3 and len(body) >= 4 and interfaces:  # a simple packet: no time stamp
            out.append((0.0, interfaces[0][0], body[4:]))
        pos += length
    return out


def _ip_payload(link: int, frame: bytes) -> tuple[str, str, str, bytes] | None:
    """(source, destination, ``udp``/``tcp``, payload) of an IPv4 or IPv6 packet in a frame, or None."""
    if link == 1:  # Ethernet, with VLAN tags
        if len(frame) < 14:
            return None
        ethertype, pos = struct.unpack(">H", frame[12:14])[0], 14
        while ethertype in (0x8100, 0x88A8) and len(frame) >= pos + 4:
            ethertype, pos = struct.unpack(">H", frame[pos + 2 : pos + 4])[0], pos + 4
        packet = frame[pos:]
    elif link == 101:  # raw IP
        packet = frame
        ethertype = 0x0800 if packet[:1] and packet[0] >> 4 == 4 else 0x86DD
    else:
        return None
    if ethertype == 0x0800 and len(packet) >= 20:
        ihl = (packet[0] & 0x0F) * 4
        proto = packet[9]
        src, dst = ".".join(map(str, packet[12:16])), ".".join(map(str, packet[16:20]))
        rest = packet[ihl:]
    elif ethertype == 0x86DD and len(packet) >= 40:
        proto = packet[6]
        src = ":".join(f"{x:x}" for x in struct.unpack(">8H", packet[8:24]))
        dst = ":".join(f"{x:x}" for x in struct.unpack(">8H", packet[24:40]))
        rest = packet[40:]
    else:
        return None
    if proto == 17 and len(rest) >= 8:
        sport, dport = struct.unpack(">HH", rest[:4])
        return f"{src}:{sport}", f"{dst}:{dport}", "udp", rest[8:]
    if proto == 6 and len(rest) >= 20:
        sport, dport = struct.unpack(">HH", rest[:4])
        offset = (rest[12] >> 4) * 4
        return f"{src}:{sport}", f"{dst}:{dport}", "tcp", rest[offset:]
    return None


def parse_messages(t: float, src: str, dst: str, transport: str, payload: bytes) -> list[Message]:
    """The SOME/IP messages in one UDP datagram or TCP segment (none if it does not look like SOME/IP)."""
    out = []
    pos = 0
    while pos + 16 <= len(payload):
        service, method, length, client, session, proto, iface, mtype, rc = struct.unpack(
            ">HHIHHBBBB", payload[pos : pos + 16])  # fmt: skip
        if proto != 0x01 or length < 8 or pos + 8 + length > len(payload):
            break  # not SOME/IP (protocol version 1), or a message split over segments
        out.append(Message(t, src, dst, transport, service, method, client, session, iface, mtype, rc,
                           payload[pos + 16 : pos + 8 + length]))  # fmt: skip
        pos += 8 + length
    return out


def read_capture(path: str | Path) -> list[Message]:
    """Every SOME/IP message in a capture (see the module docs), in time order."""
    p = Path(path)
    try:
        packets = _packets(p.read_bytes())
    except OSError as exc:
        raise SomeIpError(f"cannot read {p.name}: {exc}") from exc
    out: list[Message] = []
    for t, link, frame in packets:
        found = _ip_payload(link, frame)
        if found is not None:
            out += parse_messages(t, *found)
    if not out:
        raise SomeIpError(f"{p.name}: no SOME/IP messages in the capture ({len(packets)} packets)")
    t0 = out[0].t
    for m in out:
        m.t -= t0
    return out


# ---------------------------------------------------------------------- service discovery


def _sd(m: Message) -> list[SdEntry]:
    p = m.payload
    if len(p) < 12:
        return []
    n_entries = struct.unpack(">I", p[4:8])[0]
    entries_raw = p[8 : 8 + n_entries]
    opt_pos = 8 + n_entries
    options: list[str | None] = []
    if len(p) >= opt_pos + 4:
        opt_len = struct.unpack(">I", p[opt_pos : opt_pos + 4])[0]
        raw, k = p[opt_pos + 4 : opt_pos + 4 + opt_len], 0
        while k + 3 <= len(raw):
            olen, otype = struct.unpack(">HB", raw[k : k + 3])
            body = raw[k + 4 : k + 3 + olen]
            if otype in (0x04, 0x14) and len(body) >= 8:  # IPv4 endpoint (unicast or multicast)
                proto = {6: "tcp", 17: "udp"}.get(body[5], str(body[5]))
                port = struct.unpack(">H", body[6:8])[0]
                options.append(f"{'.'.join(map(str, body[:4]))}:{port}/{proto}")
            else:
                options.append(None)
            k += 3 + olen
    out = []
    for k in range(0, len(entries_raw) - 15, 16):
        e = entries_raw[k : k + 16]
        etype, idx1, idx2, counts, service, instance, major = struct.unpack(">BBBBHHB", e[:9])
        ttl = int.from_bytes(e[9:12], "big")
        kind = SD_TYPES.get(etype, f"entry 0x{etype:02X}")
        if ttl == 0:
            kind = {0x01: "stop offer service", 0x06: "stop subscribe event group",
                    0x07: "subscribe event group nack"}.get(etype, kind)  # fmt: skip
        group = struct.unpack(">H", e[14:16])[0] if etype in (0x06, 0x07) else None
        refs = list(range(idx1, idx1 + (counts >> 4))) + list(range(idx2, idx2 + (counts & 0x0F)))
        endpoints = [o for i in refs if i < len(options) and (o := options[i]) is not None]
        out.append(SdEntry(m.t, m.src.rsplit(":", 1)[0], kind, service, instance, major, ttl, group, endpoints))
    return out


def sd_entries(messages: Sequence[Message]) -> list[SdEntry]:
    """The service discovery entries in *messages*: offers, finds and subscriptions, in time order."""
    return [e for m in messages if m.service == SD_SERVICE and m.method == SD_METHOD for e in _sd(m)]


# ---------------------------------------------------------------------- what was sent, and values


def summary(messages: Sequence[Message]) -> str:
    """A table of the services' methods and events: how many messages, how often, from where, how large."""
    groups: dict[str, list[Message]] = {}
    for m in messages:
        if not (m.service == SD_SERVICE and m.method == SD_METHOD):
            groups.setdefault(m.key, []).append(m)
    lines = ["service.method   kind       count   per s  bytes   from"]
    for key in sorted(groups):
        ms = groups[key]
        span = ms[-1].t - ms[0].t
        rate = (len(ms) - 1) / span if span > 0 else 0.0
        kinds = sorted({MESSAGE_TYPES.get(m.message_type, hex(m.message_type)) for m in ms})
        kind = "event" if ms[0].is_event else "method"
        sizes = sorted({len(m.payload) for m in ms})
        size = str(sizes[0]) if len(sizes) == 1 else f"{sizes[0]}-{sizes[-1]}"
        senders = ", ".join(sorted({m.src.rsplit(":", 1)[0] for m in ms}))
        errors = sum(1 for m in ms if m.return_code != 0)
        note = f"  ({', '.join(kinds)}{f'; {errors} errors' if errors else ''})" if kind == "method" else ""
        lines.append(f"{key}  {kind:<8} {len(ms):7} {rate:7.1f} {size:>6}   {senders}{note}")
    return "\n".join(lines)


def decode(messages: Sequence[Message], layout: Mapping[str, Sequence[tuple[str, int, str, float, str]]],
           ) -> dict[str, tuple[np.ndarray, np.ndarray, str]]:  # fmt: skip
    """Values from the payloads, by *layout*: ``"0xSSSS.0xMMMM"`` -> (name, byte offset, type, scale, unit) (see
    the module docs). Returns name -> (times, values, unit), as the Data Inspector reads logs."""
    wanted = {k.upper().replace("0X", "0x"): v for k, v in layout.items()}
    for fields in wanted.values():
        for name, _off, kind, _scale, _unit in fields:
            if kind not in TYPES:
                raise SomeIpError(f"{name}: the type is one of {', '.join(TYPES)}, not {kind!r}")
    samples: dict[str, tuple[list[float], list[float], str]] = {}
    for m in messages:
        for name, offset, kind, scale, unit in wanted.get(m.key, ()):
            fmt = TYPES[kind]
            size = struct.calcsize(fmt)
            if offset + size > len(m.payload):
                continue
            value = struct.unpack(fmt, m.payload[offset : offset + size])[0] * scale
            ts, vs, _u = samples.setdefault(name, ([], [], unit))
            ts.append(m.t)
            vs.append(float(value))
    return {n: (np.array(ts), np.array(vs), u) for n, (ts, vs, u) in samples.items()}


# ---------------------------------------------------------------------- writing captures (for tests and examples)


def message_bytes(service: int, method: int, payload: bytes, message_type: int = 0x02, client: int = 0,
                  session: int = 1, interface_version: int = 1, return_code: int = 0) -> bytes:  # fmt: skip
    """A SOME/IP message as it goes on the wire."""
    return struct.pack(">HHIHHBBBB", service, method, 8 + len(payload), client, session, 1, interface_version,
                       message_type, return_code) + payload  # fmt: skip


def write_pcap(path: str | Path, datagrams: Sequence[tuple[float, str, str, bytes]]) -> Path:
    """A pcap file of UDP datagrams over Ethernet and IPv4: (time, ``address:port`` from, to, payload)."""
    p = Path(path)
    out = bytearray(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for t, src, dst, payload in datagrams:
        (sa, sp), (da, dp) = (s.rsplit(":", 1) for s in (src, dst))
        udp = struct.pack(">HHHH", int(sp), int(dp), 8 + len(payload), 0) + payload
        ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0,
                         bytes(map(int, sa.split("."))), bytes(map(int, da.split(".")))) + udp  # fmt: skip
        frame = b"\x02\x00\x00\x00\x00\x02" + b"\x02\x00\x00\x00\x00\x01" + b"\x08\x00" + ip
        sec = int(t)
        out += struct.pack("<IIII", sec, round((t - sec) * 1e6), len(frame), len(frame)) + frame
    p.write_bytes(bytes(out))
    return p


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.someip", description="SOME/IP in a network capture")
    ap.add_argument("capture", help="a .pcap or .pcapng file (Wireshark, tcpdump)")
    ap.add_argument("--messages", action="store_true", help="list every message too")
    args = ap.parse_args(argv)
    try:
        messages = read_capture(args.capture)
    except SomeIpError as exc:
        print(f"error: {exc}")
        return 2
    print(f"{len(messages)} SOME/IP messages over {messages[-1].t:.3f} s\n")
    print(summary(messages))
    entries = sd_entries(messages)
    if entries:
        print("\nService discovery:")
        for e in entries:
            print(f"  {e}")
    if args.messages:
        print()
        for m in messages:
            print(m)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
