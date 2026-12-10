"""DoIP (ISO 13400): UDS over Ethernet, as newer cars speak it through their diagnostic Ethernet port (an "ENET"
cable from the OBD connector to the computer)::

    vehicles = discover()                          # who answers on the network: address, VIN, logical address
    client = UdsClient(DoipTransport(vehicles[0].ip, target=vehicles[0].address))
    client.read_did(0xF190)                        # the VIN

The tester opens TCP port 13400, activates routing for its own logical address (*tester*, 0x0E00 by default) and
sends each UDS request to the ECU's logical address (*target*). :class:`DoipServer` puts a :class:`UdsServer` on
the network the same way, to try a tester without a car.

**TLS** (ISO 13400-2:2019): newer vehicles only accept diagnostics over TLS on TCP port 3496, and answer a plain
routing activation with "a secured connection (TLS) needed". ``DoipTransport(..., tls=TlsOptions(ca="oem_ca.pem",
cert="tester.pem", key="tester.key"))`` connects that way: the vehicle's certificate is checked against the
maker's CA, and the tester shows its own certificate if the vehicle asks for one. The certificates come from the
vehicle maker (their diagnostic PKI); Nervus does not make or bypass them.
"""

from __future__ import annotations

import contextlib
import socket
import ssl
import struct
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from nervus.uds import UdsError, UdsServer

PORT = 13400
TLS_PORT = 3496
"""The TCP port of DoIP over TLS (ISO 13400-2:2019)."""
VERSION = 0x02  # ISO 13400-2:2012

GENERIC_NACK = 0x0000
VEHICLE_ID_REQUEST = 0x0001
VEHICLE_ANNOUNCEMENT = 0x0004
ROUTING_REQUEST = 0x0005
ROUTING_RESPONSE = 0x0006
ALIVE_REQUEST = 0x0007
ALIVE_RESPONSE = 0x0008
DIAGNOSTIC = 0x8001
DIAGNOSTIC_ACK = 0x8002
DIAGNOSTIC_NACK = 0x8003

ROUTING_CODES = {
    0x00: "unknown source address", 0x01: "all sockets taken", 0x02: "a different source address on this socket",
    0x03: "the source address is active on another socket", 0x04: "authentication missing",
    0x05: "confirmation rejected", 0x06: "unsupported activation type", 0x07: "a secured connection (TLS) needed",
    0x10: "activated", 0x11: "activated, confirmation required",
}  # fmt: skip
NACK_CODES = {0x02: "invalid source address", 0x03: "unknown target address", 0x04: "message too large",
              0x05: "out of memory", 0x06: "target unreachable", 0x07: "unknown network", 0x08: "transport error"}  # fmt: skip


def message(kind: int, payload: bytes = b"", version: int = VERSION) -> bytes:
    """A DoIP message: the 8-byte header (version, its inverse, payload type, length) and the payload."""
    return struct.pack(">BBHI", version, version ^ 0xFF, kind, len(payload)) + payload


def parse_header(header: bytes) -> tuple[int, int]:
    """(payload type, payload length) of a header; raises UdsError if it is not DoIP."""
    version, inverse, kind, length = struct.unpack(">BBHI", header)
    if version ^ 0xFF != inverse:
        raise UdsError(f"not a DoIP message (header {header.hex(' ')})")
    return kind, length


@dataclass
class Vehicle:
    """A DoIP entity that answered a vehicle identification request."""

    ip: str
    vin: str
    address: int
    """Its logical address (the gateway's, to send diagnostics to)."""
    eid: str
    gid: str


def parse_announcement(ip: str, payload: bytes) -> Vehicle:
    vin = payload[:17].decode("ascii", errors="replace").strip("\x00 ")
    address = int.from_bytes(payload[17:19], "big")
    return Vehicle(ip, vin, address, payload[19:25].hex(":"), payload[25:31].hex(":"))


def discover(timeout: float = 1.0, broadcast: str = "255.255.255.255", port: int = PORT) -> list[Vehicle]:
    """Every DoIP entity that answers a vehicle identification request (UDP broadcast) within *timeout*."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.1)
    found: dict[tuple[str, int], Vehicle] = {}
    try:
        sock.sendto(message(VEHICLE_ID_REQUEST), (broadcast, port))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, (ip, _port) = sock.recvfrom(4096)
            except (TimeoutError, OSError):
                continue
            try:
                kind, length = parse_header(data[:8])
            except (UdsError, struct.error):
                continue
            if kind == VEHICLE_ANNOUNCEMENT and length >= 19:
                v = parse_announcement(ip, data[8 : 8 + length])
                found[(ip, v.address)] = v
    finally:
        sock.close()
    return list(found.values())


@dataclass
class TlsOptions:
    """How to connect over TLS: *ca* the vehicle maker's CA certificates (PEM) the vehicle's certificate must be
    signed by; *cert* and *key* the tester's own certificate and key, for vehicles that ask for one. *verify*
    False accepts any certificate (a test bench only: anyone could pose as the vehicle)."""

    ca: str = ""
    cert: str = ""
    key: str = ""
    verify: bool = True
    alpn: list[str] = field(default_factory=list)

    def client_context(self) -> ssl.SSLContext:
        """The TLS settings. The vehicle's certificate is checked against *ca* only, never the public CAs of the
        system (any web site's certificate would pass as the vehicle's); without *ca*, *verify* must be False."""
        if self.verify and not self.ca:
            raise ValueError("give the vehicle maker's CA certificate, or turn checking off (verify=False) on a test "
                             "bench")  # fmt: skip
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.check_hostname = False  # a vehicle is known by its address, not a host name; its chain is checked
        if self.verify:
            ctx.load_verify_locations(cafile=self.ca)
        else:
            ctx.verify_mode = ssl.CERT_NONE
        if self.cert:
            ctx.load_cert_chain(self.cert, self.key or None)
        if self.alpn:
            ctx.set_alpn_protocols(self.alpn)
        return ctx


def tls_description(sock: Any) -> str:
    """What a TLS connection is: ``TLSv1.3, TLS_AES_256_GCM_SHA384, vehicle certificate "CN=…"``."""
    if not isinstance(sock, ssl.SSLSocket):
        return "not encrypted"
    cipher = sock.cipher()
    peer = sock.getpeercert() or {}
    subject = ", ".join("=".join(x) for rdn in peer.get("subject", ()) for x in rdn)
    return f"{sock.version()}, {cipher[0] if cipher else '?'}" + (f', vehicle certificate "{subject}"' if subject
                                                                   else ", the vehicle's certificate not checked")  # fmt: skip


class DoipTransport:
    """UDS over DoIP: a TCP connection to *host*, routing activated for *tester*, requests to *target*. With
    *tls*, over TLS (port 3496 unless *port* is given)."""

    def __init__(self, host: str, target: int = 0x1001, tester: int = 0x0E00, port: int | None = None,
                 timeout: float = 2.0, activation: int = 0x00, tls: TlsOptions | None = None) -> None:  # fmt: skip
        self.host, self.target, self.tester = host, target, tester
        port = port if port is not None else TLS_PORT if tls is not None else PORT
        raw = socket.create_connection((host, port), timeout=timeout)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        if tls is not None:
            try:
                self.sock: Any = tls.client_context().wrap_socket(raw)
            except (ssl.SSLError, OSError, ValueError) as exc:
                raw.close()
                raise UdsError(f"DoIP: no TLS connection to {host}:{port}: {exc}") from exc
        else:
            self.sock = raw
        self.secure = tls_description(self.sock)
        self._buffer = b""
        self.send(ROUTING_REQUEST, struct.pack(">HB", tester, activation) + bytes(4))
        deadline = time.monotonic() + timeout
        while True:
            got = self._read(deadline)
            if got is None:
                self.close()
                raise UdsError(f"DoIP: no routing activation answer from {host}")
            kind, payload = got
            if kind == ROUTING_RESPONSE and len(payload) >= 5:
                code = payload[4]
                if code not in (0x10, 0x11):
                    self.close()
                    hint = " (connect over TLS, port 3496, with the maker's certificates)" if code == 0x07 else ""
                    raise UdsError(f"DoIP routing activation refused: {ROUTING_CODES.get(code, hex(code))}{hint}",
                                   code)  # fmt: skip
                self.entity = int.from_bytes(payload[2:4], "big")
                return
            if kind == GENERIC_NACK:
                self.close()
                raise UdsError(f"DoIP: {host} refused the routing activation (code {payload[:1].hex()})")

    def send(self, kind: int, payload: bytes) -> None:
        try:
            self.sock.sendall(message(kind, payload))
        except (ssl.SSLError, ConnectionResetError, BrokenPipeError) as exc:  # TLS: a refused tester certificate
            self.close()  # can end the connection as soon as the tester sends
            if isinstance(self.sock, ssl.SSLSocket):
                reason = getattr(exc, "reason", None) or exc
                raise UdsError(f"DoIP: the vehicle ended the TLS connection: {reason}") from exc
            raise UdsError(f"DoIP: {self.host} closed the connection") from exc

    def _read(self, deadline: float) -> tuple[int, bytes] | None:
        """The next message (payload type, payload), or None at *deadline*."""
        while True:
            if len(self._buffer) >= 8:
                kind, length = parse_header(self._buffer[:8])
                if len(self._buffer) >= 8 + length:
                    payload = self._buffer[8 : 8 + length]
                    self._buffer = self._buffer[8 + length :]
                    return kind, payload
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                chunk = self.sock.recv(65536)
            except (TimeoutError, ssl.SSLWantReadError):
                return None
            except (ssl.SSLError, ConnectionResetError) as exc:  # TLS 1.3: a refused tester certificate shows on
                self.close()  # the first read, as an alert or (newer Pythons) as a reset connection
                if not isinstance(self.sock, ssl.SSLSocket) and isinstance(exc, ConnectionResetError):
                    raise UdsError(f"DoIP: {self.host} reset the connection") from exc
                reason = getattr(exc, "reason", None) or exc
                raise UdsError(f"DoIP: the vehicle ended the TLS connection: {reason}") from exc
            if not chunk:
                raise UdsError(f"DoIP: {self.host} closed the connection")
            self._buffer += chunk

    def receive(self, timeout: float) -> bytes | None:
        """The next UDS answer from the target (alive checks are answered on the way)."""
        deadline = time.monotonic() + timeout
        while True:
            got = self._read(deadline)
            if got is None:
                return None
            kind, payload = got
            if kind == ALIVE_REQUEST:
                self.send(ALIVE_RESPONSE, self.tester.to_bytes(2, "big"))
            elif kind == DIAGNOSTIC_NACK:
                code = payload[4] if len(payload) > 4 else 0
                raise UdsError(f"DoIP: the gateway refused the request: {NACK_CODES.get(code, hex(code))}")
            elif kind == DIAGNOSTIC and len(payload) >= 4:
                source = int.from_bytes(payload[:2], "big")
                if source == self.target:
                    return payload[4:]
            # DIAGNOSTIC_ACK (the gateway took it) and anything else: go on waiting

    def request(self, payload: bytes, timeout: float) -> bytes | None:
        self.send(DIAGNOSTIC, struct.pack(">HH", self.tester, self.target) + payload)
        return self.receive(timeout)

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.sock.close()


class DoipServer:
    """A DoIP entity in front of a :class:`UdsServer`: answers vehicle identification on UDP and diagnostics on
    TCP. ``port=0`` picks a free port (see :attr:`port`).

    With *tls_cert* and *tls_key* (PEM) it also listens for TLS on *tls_port* (3496; 0: a free one, see
    :attr:`tls_port`); *tls_ca* makes it ask for the tester's certificate, signed by that CA; *tls_only* answers a
    plain routing activation with "TLS needed", as newer vehicles do."""

    def __init__(self, server: UdsServer, vin: str = "NERVUS0SIMULATED", address: int = 0x1001,
                 host: str = "127.0.0.1", port: int = PORT, tls_cert: str = "", tls_key: str = "",
                 tls_ca: str = "", tls_port: int = TLS_PORT, tls_only: bool = False) -> None:  # fmt: skip
        self.server, self.vin, self.address = server, vin, address
        self.tls_only = tls_only
        self._stop = threading.Event()
        self.tls: socket.socket | None = None
        self.tls_port = 0
        self._context: ssl.SSLContext | None = None
        if tls_cert:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.load_cert_chain(tls_cert, tls_key or None)
            if tls_ca:
                ctx.load_verify_locations(tls_ca)
                ctx.verify_mode = ssl.CERT_REQUIRED
            self._context = ctx
            self.tls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.tls.bind((host, tls_port))
            self.tls.listen(4)
            self.tls.settimeout(0.1)
            self.tls_port = self.tls.getsockname()[1]
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind((host, port))
        self.tcp.listen(4)
        self.tcp.settimeout(0.1)
        self.port = self.tcp.getsockname()[1]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp.bind((host, self.port))
        self.udp.settimeout(0.1)
        self._threads = [threading.Thread(target=self._accept, args=(self.tcp, False), name="doip-tcp", daemon=True),
                         threading.Thread(target=self._identify, name="doip-udp", daemon=True)]  # fmt: skip
        if self.tls is not None:
            self._threads.append(threading.Thread(target=self._accept, args=(self.tls, True), name="doip-tls",
                                                  daemon=True))  # fmt: skip
        for t in self._threads:
            t.start()

    def announcement(self) -> bytes:
        vin = self.vin.encode("ascii", errors="replace")[:17].ljust(17, b"\x00")
        return message(VEHICLE_ANNOUNCEMENT, vin + self.address.to_bytes(2, "big") + bytes(12) + b"\x00")

    def _identify(self) -> None:
        while not self._stop.is_set():
            try:
                data, peer = self.udp.recvfrom(4096)
            except (TimeoutError, OSError):
                continue
            with contextlib.suppress(UdsError, struct.error, OSError):
                if parse_header(data[:8])[0] == VEHICLE_ID_REQUEST:
                    self.udp.sendto(self.announcement(), peer)

    def _accept(self, listener: socket.socket, secure: bool) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = listener.accept()
            except (TimeoutError, OSError):
                continue
            threading.Thread(target=self._serve, args=(conn, secure), name="doip-conn", daemon=True).start()

    def _serve(self, conn: Any, secure: bool = False) -> None:
        if secure and self._context is not None:
            try:
                conn.settimeout(5.0)
                conn = self._context.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):  # a tester without the right certificate
                conn.close()
                return
        conn.settimeout(0.2)
        buffer = b""
        tester: int | None = None
        try:
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(65536)
                except (TimeoutError, ssl.SSLWantReadError):
                    continue
                if not chunk:
                    return
                buffer += chunk
                while len(buffer) >= 8:
                    kind, length = parse_header(buffer[:8])
                    if len(buffer) < 8 + length:
                        break
                    payload, buffer = buffer[8 : 8 + length], buffer[8 + length :]
                    if kind == ROUTING_REQUEST and len(payload) >= 2:
                        if self.tls_only and not secure:  # 0x07: a secured connection needed
                            conn.sendall(message(ROUTING_RESPONSE, payload[:2] + self.address.to_bytes(2, "big")
                                                 + b"\x07" + bytes(4)))  # fmt: skip
                            continue
                        tester = int.from_bytes(payload[:2], "big")
                        conn.sendall(message(ROUTING_RESPONSE, payload[:2] + self.address.to_bytes(2, "big")
                                             + b"\x10" + bytes(4)))  # fmt: skip
                    elif kind == DIAGNOSTIC and len(payload) >= 4:
                        source, target = struct.unpack(">HH", payload[:4])
                        if tester is None or source != tester:
                            conn.sendall(message(DIAGNOSTIC_NACK, payload[2:4] + payload[:2] + b"\x02"))
                            continue
                        if target != self.address:
                            conn.sendall(message(DIAGNOSTIC_NACK, payload[2:4] + payload[:2] + b"\x03"))
                            continue
                        conn.sendall(message(DIAGNOSTIC_ACK, payload[2:4] + payload[:2] + b"\x00"))
                        answer = self.server.handle(payload[4:])
                        if answer is not None:
                            conn.sendall(message(DIAGNOSTIC, payload[2:4] + payload[:2] + answer))
                    elif kind == ALIVE_REQUEST:
                        conn.sendall(message(ALIVE_RESPONSE, self.address.to_bytes(2, "big")))
        except (OSError, UdsError):
            return
        finally:
            conn.close()

    def close(self) -> None:
        self._stop.set()
        for s in (self.tcp, self.udp, self.tls):
            if s is not None:
                with contextlib.suppress(OSError):
                    s.close()
        for t in self._threads:
            t.join(timeout=1.0)
