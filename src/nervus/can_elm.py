"""An ELM327 (or OBDLink) adapter as a CAN bus listener: its *monitor all* mode (``AT MA``) prints every frame on the
car's OBD-port CAN, so the CAN Monitor and the Reverse tab work with the adapter a car owner already has::

    bus = ElmBus(open_transport(ble="vLinker"), bitrate=500_000)
    msg = bus.recv(1.0)            # a can.Message: arbitration_id, data, timestamp

It only listens (an ELM327 cannot send arbitrary frames in this mode). A cheap adapter's buffer overflows on a busy
bus (``BUFFER FULL``): the frames in between are lost, so use the identifier filter (``filter_id``/``mask``), or an
OBDLink adapter, whose STN chip keeps up much better. Many cars' OBD port carries only the diagnostic answers;
the cars that put their own traffic there show far more.
"""

from __future__ import annotations

import contextlib
import queue
import threading
import time
from typing import Any

import can

PROTOCOLS = {500_000: ("6", "8"), 250_000: ("7", "9")}
"""ELM327 protocol numbers: ISO 15765-4 CAN 11-bit and 29-bit identifiers at 500 and 250 kbit/s."""


def parse_line(line: str) -> tuple[int, bool, bytes] | None:
    """A frame from a monitor line such as ``7E8 03 41 0D 32 00 00 00 00`` (spaces optional), or None."""
    text = line.strip().upper()
    if not text or text.startswith(("BUFFER", "STOPPED", "SEARCHING", "?", "CAN ERROR", ">", "AT", "OK")):
        return None
    parts = text.split()
    if len(parts) == 1:  # spaces off: the header is 3 or 8 hex digits, then the data
        compact = parts[0]
        head = 8 if len(compact) % 2 == 0 and len(compact) >= 8 and len(compact) - 8 <= 16 else 3
        parts = [compact[:head], *[compact[k : k + 2] for k in range(head, len(compact), 2)]]
    try:
        can_id = int(parts[0], 16)
        data = bytes(int(x, 16) for x in parts[1:9])
    except ValueError:
        return None
    if len(parts[0]) not in (3, 8):
        return None
    return can_id, len(parts[0]) == 8, data


class ElmBus(can.BusABC):
    """A python-can bus (receive only) on an ELM327's monitor mode (see the module docs)."""

    def __init__(self, transport: Any, bitrate: int = 500_000, extended: bool = False, filter_id: int | None = None,
                 mask: int | None = None, **kwargs: Any) -> None:  # fmt: skip
        self.transport = transport
        self.channel_info = "ELM327 monitor"
        self._queue: queue.Queue[can.Message] = queue.Queue(maxsize=100_000)
        self._stop = threading.Event()
        self.overflows = 0
        """How often the adapter's buffer overflowed (frames were lost)."""
        protocol = PROTOCOLS.get(bitrate, PROTOCOLS[500_000])[1 if extended else 0]
        for cmd in ("ATZ", "ATE0", "ATL0", "ATS1", "ATH1", "ATCAF0", f"ATSP{protocol}"):
            self._command(cmd)
        if filter_id is not None:
            self._command(f"ATCF{filter_id:03X}" if not extended else f"ATCF{filter_id:08X}")
            self._command(f"ATCM{(mask if mask is not None else 0x7FF):03X}" if not extended
                          else f"ATCM{(mask if mask is not None else 0x1FFFFFFF):08X}")  # fmt: skip
        self.stn = "STN" in self._command("STI").upper()
        """An OBDLink adapter: its STN chip's own monitor (``STMA``), with a larger buffer, is used."""
        self._monitor = b"STMA\r" if self.stn else b"ATMA\r"
        self.transport.write(self._monitor)
        self._thread = threading.Thread(target=self._read, name="elm-monitor", daemon=True)
        self._thread.start()
        super().__init__(channel="elm327", **kwargs)

    def _command(self, cmd: str) -> str:
        discard = getattr(self.transport, "discard", None)
        if callable(discard):
            discard()
        self.transport.write((cmd + "\r").encode("ascii"))
        return self.transport.read_until(b">").decode("ascii", errors="replace")

    def _read(self) -> None:
        pending = b""
        while not self._stop.is_set():
            try:
                chunk = self.transport.read_until(b"\r")
            except Exception:  # the link went away: the monitor ends
                return
            if not chunk:
                continue
            pending += chunk
            while b"\r" in pending:
                line, pending = pending.split(b"\r", 1)
                text = line.decode("ascii", errors="replace").replace(">", "")
                if "BUFFER FULL" in text.upper():
                    self.overflows += 1
                    if not self._stop.is_set():  # monitoring stops on an overflow: start it again
                        self.transport.write(self._monitor)
                    continue
                found = parse_line(text)
                if found is not None:
                    can_id, ext, data = found
                    msg = can.Message(timestamp=time.time(), arbitration_id=can_id, is_extended_id=ext, data=data)
                    with contextlib.suppress(queue.Full):
                        self._queue.put_nowait(msg)

    def _recv_internal(self, timeout: float | None) -> tuple[can.Message | None, bool]:
        try:
            return self._queue.get(timeout=timeout if timeout is not None else None), False
        except queue.Empty:
            return None, False

    def send(self, msg: can.Message, timeout: float | None = None) -> None:
        raise can.CanOperationError("an ELM327 in monitor mode only listens")

    def shutdown(self) -> None:
        self._stop.set()
        try:
            self.transport.write(b"\r")  # any character stops the monitor
            self._thread.join(timeout=2.0)
            close = getattr(self.transport, "close", None)
            if callable(close):
                close()
        finally:
            super().shutdown()
