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
from collections.abc import Sequence
from typing import Any

import can

PROTOCOLS = {500_000: ("6", "7"), 250_000: ("8", "9")}
"""ELM327 protocol numbers: ISO 15765-4 CAN with 11-bit and 29-bit identifiers at 500 and 250 kbit/s."""
CAN_PROTOCOLS = {"6": (500_000, False), "7": (500_000, True), "8": (250_000, False), "9": (250_000, True)}
"""What the adapter's protocol number (``AT DPN``) means: (bit rate, 29-bit identifiers)."""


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

    def __init__(self, transport: Any, bitrate: int | None = 500_000, extended: bool = False,
                 filter_id: int | None = None, mask: int | None = None, ask: Sequence[int] = (),
                 ask_every: float = 1.0, **kwargs: Any) -> None:  # fmt: skip
        """*bitrate* None: ask the car (see :meth:`detect`); ``self.bitrate`` and ``self.extended`` say what it is.

        *ask*: OBD-II PIDs (``0x0C`` engine speed, ``0x0D`` speed) to ask the car for every *ask_every* seconds
        while listening. The adapter stops listening for the question (some 0.1 s: frames in between are lost);
        the question and the answers come with the frames, so the Reverse tab can fit the car's own messages to
        them with only this one adapter."""
        self.transport = transport
        self.ask = list(ask)
        self.ask_every = ask_every
        self._next_ask = time.monotonic() + ask_every
        self.channel_info = "ELM327 monitor"
        self._queue: queue.Queue[can.Message] = queue.Queue(maxsize=100_000)
        self._stop = threading.Event()
        self.overflows = 0
        """How often the adapter's buffer overflowed (frames were lost)."""
        for cmd in ("ATZ", "ATE0", "ATL0", "ATS1", "ATH1"):
            self._command(cmd)
        if bitrate is None:
            bitrate, extended = self.detect()
        self.bitrate, self.extended = bitrate, extended
        protocol = PROTOCOLS.get(bitrate, PROTOCOLS[500_000])[1 if extended else 0]
        for cmd in ("ATCAF0", f"ATSP{protocol}"):
            self._command(cmd)
        if self.ask:  # the questions go to every emissions ECU
            self._command("ATSH18DB33F1" if extended else "ATSH7DF")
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

    def detect(self) -> tuple[int, bool]:
        """The car's CAN bit rate and identifier length: the adapter searches its protocols with one OBD request
        (``0100``, which every scan tool sends) and says which answered (``AT DPN``)."""
        self._command("ATSP0")
        answer = self._command("0100").upper()
        number = self._command("ATDPN").strip().strip(">").strip().upper().removeprefix("A")[-1:]
        if number in CAN_PROTOCOLS:
            return CAN_PROTOCOLS[number]
        if "UNABLE" in answer or "NO DATA" in answer or "ERROR" in answer or not number or number == "0":
            raise can.CanInitializationError("the car did not answer the adapter: switch the ignition on (or start "
                                             "the engine) and try again")  # fmt: skip
        raise can.CanInitializationError(f"the car answers on OBD protocol {number}, which is not CAN (an older car "
                                         "with K-line or J1850): there is no CAN bus to listen to on its OBD port")  # fmt: skip

    def _command(self, cmd: str) -> str:
        discard = getattr(self.transport, "discard", None)
        if callable(discard):
            discard()
        self.transport.write((cmd + "\r").encode("ascii"))
        return self.transport.read_until(b">").decode("ascii", errors="replace")

    def _put(self, text: str) -> None:
        found = parse_line(text)
        if found is not None:
            can_id, ext, data = found
            msg = can.Message(timestamp=time.time(), arbitration_id=can_id, is_extended_id=ext, data=data)
            with contextlib.suppress(queue.Full):
                self._queue.put_nowait(msg)

    def _ask_car(self) -> None:
        """Stop listening, ask the car for the PIDs in *ask* (each answer comes as a frame), listen again."""
        self.transport.write(b"\r")  # any character stops the monitor; its last frames come before the prompt
        for line in self.transport.read_until(b">").decode("ascii", errors="replace").replace(">", "").split("\r"):
            self._put(line)
        request_id = 0x18DB33F1 if self.extended else 0x7DF
        for pid in self.ask:
            data = bytes([2, 1, pid, 0, 0, 0, 0, 0])
            with contextlib.suppress(queue.Full):
                self._queue.put_nowait(can.Message(timestamp=time.time(), arbitration_id=request_id,
                                                   is_extended_id=self.extended, data=data))  # fmt: skip
            self.transport.write(data.hex().upper().encode("ascii") + b"\r")
            for line in self.transport.read_until(b">").decode("ascii", errors="replace").replace(">", "").split("\r"):
                self._put(line)
        self._next_ask = time.monotonic() + self.ask_every
        self.transport.write(self._monitor)

    def _read(self) -> None:
        pending = b""
        while not self._stop.is_set():
            if self.ask and time.monotonic() >= self._next_ask:
                try:
                    self._ask_car()
                except Exception:  # the link went away: the monitor ends
                    return
                pending = b""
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
                self._put(text)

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
