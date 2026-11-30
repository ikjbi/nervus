"""GPS from NMEA sentences: a USB GPS receiver (a serial port) or a phone app that sends NMEA over the network
(``tcp:192.168.1.20:11123``), so a recording made on a laptop gets a route on the map::

    gps = GpsReader("tcp:192.168.1.20:11123")
    gps.fix          # Fix(latitude=59.33, longitude=18.06, speed=42.0, time=...) or None
    gps.close()

Only the position and the speed are read (``$..RMC`` and ``$..GGA`` sentences from any satellite system).
"""

from __future__ import annotations

import math
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any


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


class GpsReader:
    """Reads NMEA in a thread from a serial port (a USB receiver) or ``tcp:host:port`` (a phone app); the newest
    fix is :attr:`fix` (None until one arrives, or after *stale* seconds without one)."""

    def __init__(self, source: str, baudrate: int = 9600, stale: float = 5.0) -> None:
        self.source = source
        self.stale = stale
        self._fix: Fix | None = None
        self._stop = threading.Event()
        self._conn: Any = None
        if source.lower().startswith("tcp:"):
            host, _, port = source[4:].rpartition(":")
            self._conn = socket.create_connection((host or "127.0.0.1", int(port)), timeout=5.0)
            self._conn.settimeout(1.0)
            self._read_raw = self._read_socket
        else:
            import serial

            self._conn = serial.Serial(source, baudrate=baudrate, timeout=1.0)
            self._read_raw = self._conn.readline
        self._thread = threading.Thread(target=self._run, name="gps", daemon=True)
        self._thread.start()

    def _read_socket(self) -> bytes:
        try:
            return bytes(self._conn.recv(4096))
        except TimeoutError:
            return b""

    def _run(self) -> None:
        pending = ""
        while not self._stop.is_set():
            try:
                chunk = self._read_raw()
            except OSError:
                return
            if not chunk:
                continue
            pending += chunk.decode("ascii", errors="replace")
            while "\n" in pending:
                line, pending = pending.split("\n", 1)
                fix = parse_nmea(line)
                if fix is not None:
                    self._fix = fix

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
            self._conn.close()
        finally:
            self._thread.join(timeout=2.0)


GPS_UNITS = {"Latitude": "°", "Longitude": "°", "Speed (GPS)": "km/h"}
