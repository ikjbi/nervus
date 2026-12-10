"""GPS from NMEA sentences: a USB GPS receiver (a serial port) or a phone app that sends NMEA over the network, so
a recording made on a laptop gets a route on the map::

    gps = GpsReader("tcp:192.168.1.20:11123")   # the app's TCP server (GPS2IP, Share GPS)
    gps = GpsReader("hotspot")                  # an iPhone whose Personal Hotspot the laptop is on, GPS2IP
    gps = GpsReader("udp:11123")                # the app sends to the laptop (UDP push)
    gps.fix          # Fix(latitude=59.33, longitude=18.06, speed=42.0, time=...) or None
    gps.close()

A TCP link that drops (the phone locked, the WiFi gone a moment) is opened again by itself.

Only the position and the speed are read (``$..RMC`` and ``$..GGA`` sentences from any satellite system).
"""

from __future__ import annotations

import contextlib
import errno
import math
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any

HOTSPOT = "172.20.10.1"
"""An iPhone's address on its own Personal Hotspot (always this one)."""
GPS2IP_PORT = 11123
"""GPS2IP's port (TCP server and UDP push)."""


def resolve_source(source: str) -> str:
    """The GPS source with its shortcuts filled in: ``hotspot`` (or ``iphone``) is GPS2IP on the iPhone whose
    hotspot the laptop is on, ``hotspot:5000`` the same on another port; ``udp`` alone listens on GPS2IP's port."""
    text = source.strip()
    name, _, port = text.partition(":")
    if name.lower() in ("hotspot", "iphone"):
        return f"tcp:{HOTSPOT}:{port or GPS2IP_PORT}"
    if text.lower() == "udp":
        return f"udp:{GPS2IP_PORT}"
    return text


@dataclass
class Fix:
    latitude: float
    longitude: float
    speed: float
    """km/h (NaN if the sentence had none)."""
    received: float
    """When it arrived (time.monotonic())."""


def _degrees(value: str, hemisphere: str) -> float:
    """NMEA's ``ddmm.mmmm`` (latitude) or ``dddmm.mmmm`` (longitude) in decimal degrees."""
    if not value:
        return math.nan
    head, _, _ = value.partition(".")
    deg_len = len(head) - 2
    deg = float(value[:deg_len])
    minutes = float(value[deg_len:])
    out = deg + minutes / 60
    return -out if hemisphere in ("S", "W") else out


def _checksum_ok(line: str) -> bool:
    if "*" not in line:
        return True  # some apps leave it out
    body, _, given = line[1:].partition("*")
    value = 0
    for ch in body:
        value ^= ord(ch)
    try:
        return value == int(given[:2], 16)
    except ValueError:
        return False


def parse_nmea(line: str, received: float | None = None) -> Fix | None:
    """A fix from one NMEA sentence (RMC with a valid fix, or GGA with a fix), else None."""
    line = line.strip()
    if not line.startswith("$") or not _checksum_ok(line):
        return None
    fields = line.split("*")[0].split(",")
    kind = fields[0][3:]
    now = time.monotonic() if received is None else received
    try:
        if kind == "RMC" and len(fields) >= 8 and fields[2] == "A":
            speed = float(fields[7]) * 1.852 if fields[7] else math.nan
            return Fix(_degrees(fields[3], fields[4]), _degrees(fields[5], fields[6]), speed, now)
        if kind == "GGA" and len(fields) >= 7 and fields[6] not in ("", "0"):
            return Fix(_degrees(fields[2], fields[3]), _degrees(fields[4], fields[5]), math.nan, now)
    except ValueError:
        return None
    return None


LOCAL_NETWORK = "System Settings ▸ Privacy & Security ▸ Local Network"


def explain(host: str, port: int, exc: BaseException) -> str:
    """Why a phone's GPS app does not answer, in words: what to check for this error."""
    code = getattr(exc, "errno", None)
    if isinstance(exc, TimeoutError) or code == errno.ETIMEDOUT:
        return (f"no answer from {host}: is the laptop on the same network as the phone (on the iPhone's hotspot "
                "the phone is 172.20.10.1)?")  # fmt: skip
    if code == errno.ECONNREFUSED:
        return (f"the phone at {host} answers, but nothing listens on port {port}: switch the GPS app on (GPS2IP's "
                "main switch) and check its port")  # fmt: skip
    if code in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EPERM, errno.EACCES):
        return (f"cannot reach {host} ({getattr(exc, 'strerror', None) or exc}): is the laptop on the phone's hotspot or WiFi? On a "
                f"Mac, also allow the app that runs Nervus (Terminal, or Nervus) under {LOCAL_NETWORK}")  # fmt: skip
    return f"nothing answers at {host}:{port} ({exc}): is the phone's GPS app on, and the laptop on its network?"


def _close_quietly(conn: Any) -> None:
    """Close a socket that may already be closed."""
    with contextlib.suppress(OSError):
        conn.close()


MAX_LINE = 4096
"""The most text kept while waiting for a line break (an NMEA sentence is at most 82 characters)."""


class GpsReader:
    """Reads NMEA in a thread from a serial port (a USB receiver) or ``tcp:host:port`` (a phone app); the newest
    fix is :attr:`fix` (None until one arrives, or after *stale* seconds without one)."""

    def __init__(self, source: str, baudrate: int = 9600, stale: float = 5.0, keep_trying: bool = False) -> None:
        """*keep_trying*: a phone that does not answer yet is no error: the reader tries again every few seconds
        (:attr:`problem` says why it has no link), so a recording can start before the phone is ready."""
        source = resolve_source(source)
        self.source = source
        self.stale = stale
        self._fix: Fix | None = None
        self._stop = threading.Event()
        self._conn: Any = None
        self._address: tuple[str, int] | None = None
        self.problem = ""
        """What is wrong with the link now ("" while it works): shown while recording."""
        if source.lower().startswith("tcp:"):
            host, _, port = source[4:].rpartition(":")
            self._address = (host or "127.0.0.1", int(port))
            if keep_trying:  # connected in the reader's thread: the caller (a window) does not wait
                self.problem = "connecting…"
            else:
                try:
                    self._conn = socket.create_connection(self._address, timeout=5.0)
                    self._conn.settimeout(1.0)
                except OSError as exc:
                    raise OSError(explain(*self._address, exc)) from exc
            self._read_raw = self._read_socket
        elif source.lower().startswith("udp:"):
            self._conn = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._conn.bind(("", int(source[4:])))
            self._conn.settimeout(1.0)
            self._read_raw = self._read_datagram
        else:
            import serial

            self._conn = serial.Serial(source, baudrate=baudrate, timeout=1.0)
            self._read_raw = self._conn.readline
        self._thread = threading.Thread(target=self._run, name="gps", daemon=True)
        self._thread.start()

    def _read_socket(self) -> bytes:
        if self._conn is None:  # not connected yet (keep_trying)
            self._reconnect()
            return b""
        try:
            data = bytes(self._conn.recv(4096))
        except TimeoutError:
            return b""
        except OSError:
            data = b""
        if not data:  # the phone closed the link: open it again until it answers (or the reader is closed)
            self._reconnect()
        return data

    def _reconnect(self) -> None:
        if self._conn is not None:
            _close_quietly(self._conn)
            self.problem = "the GPS link dropped: connecting again…"
        self._conn = None
        while not self._stop.is_set():
            try:
                assert self._address is not None
                conn = socket.create_connection(self._address, timeout=2.0)
                conn.settimeout(1.0)
                self._conn = conn
                self.problem = ""
                return
            except OSError as exc:
                host, port = self._address or ("", 0)
                self.problem = explain(host, port, exc) + " (trying again)"
                self._stop.wait(2.0)

    def _read_datagram(self) -> bytes:
        try:
            return bytes(self._conn.recvfrom(4096)[0])
        except TimeoutError:
            return b""

    def _run(self) -> None:
        pending = ""
        while not self._stop.is_set():
            try:
                chunk = self._read_raw()
            except OSError as exc:  # a serial GPS unplugged
                self.problem = f"the GPS stopped: {exc}"
                return
            if not chunk:
                continue
            pending += chunk.decode("ascii", errors="replace")
            while "\n" in pending:
                line, pending = pending.split("\n", 1)
                fix = parse_nmea(line)
                if fix is not None:
                    self._fix = self._merged(fix)
            pending = pending[-MAX_LINE:]  # not NMEA (no line breaks): keep no more than one sentence's worth

    def _merged(self, fix: Fix) -> Fix:
        """GGA has no speed: it keeps the speed of an RMC up to two seconds old (receivers send RMC, then GGA)."""
        old = self._fix
        if math.isnan(fix.speed) and old is not None and not math.isnan(old.speed) and fix.received - old.received < 2:
            return Fix(fix.latitude, fix.longitude, old.speed, fix.received)
        return fix

    @property
    def fix(self) -> Fix | None:
        f = self._fix
        if f is None or time.monotonic() - f.received > self.stale:
            return None
        return f

    def values(self) -> dict[str, float]:
        """The newest position and speed for a recording (NaN without a fix)."""
        f = self.fix
        if f is None:
            return {"Latitude": math.nan, "Longitude": math.nan, "Speed (GPS)": math.nan}
        return {"Latitude": f.latitude, "Longitude": f.longitude, "Speed (GPS)": f.speed}

    def close(self) -> None:
        self._stop.set()
        try:
            if self._conn is not None:
                self._conn.close()
        finally:
            self._thread.join(timeout=3.0)


def try_source(source: str, wait: float = 10.0) -> tuple[bool, str]:
    """Connect to a GPS for up to *wait* seconds: whether it gave a position, and what to tell the user."""
    try:
        gps = GpsReader(source)
    except (OSError, ValueError) as exc:
        return False, str(exc)
    except Exception as exc:  # a serial port that is not there (pyserial's own error)
        return False, f"cannot open {source}: {exc}"
    try:
        deadline = time.monotonic() + wait
        while gps.fix is None and time.monotonic() < deadline and not gps.problem:
            time.sleep(0.1)
        f = gps.fix
        if f is not None:
            return True, f"the GPS works: {f.latitude:.5f}, {f.longitude:.5f}"
        if gps.problem:
            return False, gps.problem
        return False, (f"connected, but no position in {wait:g} s: is the phone's location on and the app allowed "
                       "to use it? Indoors a GPS may take a while")  # fmt: skip
    finally:
        gps.close()


GPS_UNITS = {"Latitude": "°", "Longitude": "°", "Speed (GPS)": "km/h"}
