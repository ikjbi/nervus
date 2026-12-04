"""The K-line: KWP2000 (ISO 14230) over the single diagnostic wire of cars from before CAN (roughly 1996 to 2008),
through a "KKL" or "VAG-COM" USB cable (an FTDI serial port that switches the K-line; not an ELM327)::

    from nervus.kline import KLineTransport
    from nervus.kwp import KwpClient

    ecu = KwpClient(KLineTransport("/dev/cu.usbserial-A10KZ1", target=0x01))  # fast init to the engine ECU
    ecu.read_did(0xF190)

Before it answers, the ECU is woken up by an **init**: *fast* (the line held low 25 ms, then
*StartCommunication*), as most KWP2000 ECUs want, or *slow* (the ECU's address sent at 5 baud; it answers 0x55
and two key bytes at 10400 baud), as older and ISO 9141 ECUs want. Each message then goes out with a header
(format byte, target, source, length) and a checksum, and the cable hears its own bytes back (the echo), which
are read and checked.

The timing follows ISO 14230-2 loosely: *byte_gap* (P4, the gap between the tester's bytes; 0 sends a message
at once, which most ECUs take, some want 5 ms) and the *timeout* of each answer. KWP2000 over the K-line keeps a
session open only while messages come at least every 5 seconds: send *tester present* (``ecu.tester_present()``)
when idle.

Only a K-line cable can do this: an ELM327 adapter does the init itself and is used by the OBD window instead.
"""

from __future__ import annotations

import time
from typing import Any

from nervus.uds import UdsError

BAUD = 10400
TESTER = 0xF1
"""The tester's address (ISO 14230: 0xF1 for an external tester)."""
START_COMMUNICATION = 0x81


def checksum(data: bytes) -> int:
    """The sum of the bytes, kept to 8 bits (ISO 14230-2)."""
    return sum(data) & 0xFF


def frame(target: int, source: int, data: bytes, functional: bool = False) -> bytes:
    """A message with its header: format byte (addressing and length, or a length byte after the addresses for
    more than 63 bytes), target, source, the data and the checksum."""
    mode = 0xC0 if functional else 0x80
    head = bytes([mode | len(data), target, source]) if len(data) < 64 else bytes([mode, target, source, len(data)])
    body = head + data
    return body + bytes([checksum(body)])


def parse(message: bytes) -> tuple[int, int, bytes]:
    """(target, source, data) of a message; raises UdsError if it is broken."""
    if len(message) < 4:
        raise UdsError(f"K-line: a message too short ({message.hex(' ')})")
    if checksum(message[:-1]) != message[-1]:
        raise UdsError(f"K-line: wrong checksum in {message.hex(' ')}")
    fmt = message[0]
    n, k = fmt & 0x3F, 1
    target = source = 0
    if fmt & 0x80:
        target, source, k = message[1], message[2], 3
    if n == 0:
        n, k = message[k], k + 1
    data = message[k : k + n]
    if len(data) != n:
        raise UdsError(f"K-line: a message shorter than its length ({message.hex(' ')})")
    return target, source, data


class KLineTransport:
    """KWP2000 on the K-line through a serial port (*port*: its name, or an open pyserial-like object), to the ECU
    at *target* (0x01 or 0x10 for an engine on many cars; the ECU's address, which the maker chose). *init*:
    ``"fast"`` or ``"slow"`` (5 baud); :attr:`key_bytes` are what the ECU said it speaks."""

    def __init__(self, port: str | Any, target: int = 0x01, source: int = TESTER, init: str = "fast",
                 timeout: float = 1.0, byte_gap: float = 0.0) -> None:  # fmt: skip
        if isinstance(port, str):
            try:
                import serial
            except ImportError as exc:
                raise UdsError("the K-line needs pyserial: uv sync --all-extras") from exc
            port = serial.Serial(port, BAUD, timeout=0.05)
        self.serial = port
        self.target, self.source, self.timeout, self.byte_gap = target, source, timeout, byte_gap
        self.key_bytes = b""
        if init == "fast":
            self.fast_init()
        elif init == "slow":
            self.slow_init()
        else:
            raise ValueError(f"init is fast or slow, not {init!r}")

    # ------------------------------------------------------------------ the line

    def _read(self, n: int, timeout: float) -> bytes:
        out = b""
        end = time.monotonic() + timeout
        while len(out) < n and time.monotonic() < end:
            out += self.serial.read(n - len(out))
        return out

    def _write(self, data: bytes) -> None:
        """Send *data* and read back its echo (the K-line is one wire: the cable hears itself)."""
        if self.byte_gap > 0:
            for b in data:
                self.serial.write(bytes([b]))
                time.sleep(self.byte_gap)
        else:
            self.serial.write(data)
        echo = self._read(len(data), 0.2 + len(data) * 0.002)
        if echo != data:
            raise UdsError("K-line: the cable did not hear its own bytes back (is it a K-line (KKL) cable, and is "
                           f"the ignition on?): sent {data.hex(' ')}, heard {echo.hex(' ') or 'nothing'}")  # fmt: skip

    def _message(self, timeout: float) -> tuple[int, int, bytes] | None:
        """The next message on the line (target, source, data), or None."""
        head = self._read(1, timeout)
        if not head:
            return None
        fmt = head[0]
        rest = self._read(2 if fmt & 0x80 else 0, 0.1)
        n = fmt & 0x3F
        if n == 0:
            length = self._read(1, 0.1)
            if not length:
                raise UdsError("K-line: a message without its length")
            rest += length
            n = length[0]
        rest += self._read(n + 1, 0.1 + n * 0.002)
        return parse(head + rest)

    # ------------------------------------------------------------------ waking the ECU up

    def fast_init(self) -> bytes:
        """The line low for 25 ms and high for 25 ms, then *StartCommunication*; returns the key bytes."""
        self.serial.reset_input_buffer()
        time.sleep(0.3)  # W5: the line idle before the init
        self.serial.break_condition = True
        time.sleep(0.025)
        self.serial.break_condition = False
        time.sleep(0.025)
        answer = self.request(bytes([START_COMMUNICATION]), self.timeout)
        if not answer or answer[0] != START_COMMUNICATION + 0x40:
            raise UdsError(f"K-line: no answer to the fast init from ECU 0x{self.target:02X} (is the address right? "
                           "some ECUs want the slow init)")  # fmt: skip
        self.key_bytes = answer[1:3]
        return self.key_bytes

    def slow_init(self) -> bytes:
        """The ECU's address at 5 baud (start bit, 8 bits, stop bit; 200 ms each), the ECU's 0x55 and two key
        bytes, the second inverted back, and the ECU's address inverted; returns the key bytes."""
        self.serial.reset_input_buffer()
        time.sleep(0.3)
        bits = [0] + [(self.target >> k) & 1 for k in range(8)] + [1]
        for bit in bits:
            self.serial.break_condition = bit == 0
            time.sleep(0.2)
        self.serial.break_condition = False
        sync = self._read(1, 0.5)
        if sync != b"\x55":
            raise UdsError(f"K-line: no answer to the slow init from ECU 0x{self.target:02X} (heard "
                           f"{sync.hex() or 'nothing'})")  # fmt: skip
        self.key_bytes = self._read(2, 0.1)
        if len(self.key_bytes) != 2:
            raise UdsError("K-line: the ECU did not send its key bytes")
        time.sleep(0.03)  # W4
        self._write(bytes([~self.key_bytes[1] & 0xFF]))
        back = self._read(1, 0.1)
        if back != bytes([~self.target & 0xFF]):
            raise UdsError(f"K-line: the ECU did not confirm the init (heard {back.hex() or 'nothing'})")
        time.sleep(0.03)
        return self.key_bytes

    # ------------------------------------------------------------------ messages

    def request(self, payload: bytes, timeout: float) -> bytes | None:
        """Send a KWP2000 request; the ECU's answer (from *target* to the tester), or None."""
        if payload:
            self.serial.reset_input_buffer()
            self._write(frame(self.target, self.source, payload))
        return self.receive(timeout)

    def receive(self, timeout: float) -> bytes | None:
        """The next answer for the tester (after *response pending*, say)."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            got = self._message(left)
            if got is None:
                return None
            target, source, data = got
            if target in (0, self.source) and source in (0, self.target):
                return data
            # a message for another tester, or from another ECU on the line: not ours
        return None

    def close(self) -> None:
        close = getattr(self.serial, "close", None)
        if callable(close):
            close()


class SimulatedKLine:
    """A K-line cable with a simulated ECU on it (a :class:`nervus.kwp.KwpServer`, say) at *address*, in place of
    a serial port: it echoes what is sent, wakes up on a fast or a slow init and answers in KWP2000 messages. For
    trying the K-line without a car: ``KLineTransport(SimulatedKLine(KwpServer(...)))``."""

    def __init__(self, server: Any, address: int = 0x01, key_bytes: bytes = b"\xef\x8f") -> None:
        self.server, self.address, self.key_bytes = server, address, key_bytes
        self._rx = bytearray()
        self._tx = bytearray()
        self._levels: list[bool] = []
        """The break condition set since the last byte (True: the line held low)."""
        self.awake = False
        self.init = ""
        """How it was woken: fast or slow."""
        self._fast = False
        self._confirm = False

    @property
    def break_condition(self) -> bool:
        return bool(self._levels and self._levels[-1])

    @break_condition.setter
    def break_condition(self, low: bool) -> None:
        self._levels.append(bool(low))

    def _levels_done(self) -> None:
        """The line was toggled and now bytes come: a fast init (low, high) or 5 baud (10 bits, then high)."""
        levels, self._levels = self._levels, []
        if levels[:2] == [True, False] and len(levels) == 2:
            self._fast, self.awake = True, False
        elif len(levels) >= 10 and levels[0]:
            address = sum((0 if low else 1) << k for k, low in enumerate(levels[1:9]))
            if address == self.address and not levels[9]:
                self._rx += b"\x55" + self.key_bytes
                self._confirm, self.awake = True, False

    def reset_input_buffer(self) -> None:
        if self._levels:
            self._levels_done()
        self._rx.clear()

    def read(self, n: int = 1) -> bytes:
        if self._levels:
            self._levels_done()
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def write(self, data: bytes) -> int:
        if self._levels:
            self._levels_done()
        self._rx += data  # the echo
        if self._confirm and len(data) == 1:
            if data[0] == ~self.key_bytes[1] & 0xFF:
                self._rx.append(~self.address & 0xFF)
                self._confirm, self.awake, self.init = False, True, "slow"
            return len(data)
        self._tx += data
        while self._tx:
            fmt = self._tx[0]
            n, k = fmt & 0x3F, 3 if fmt & 0x80 else 1
            if n == 0:
                if len(self._tx) <= k:
                    break
                n, k = self._tx[k], k + 1
            if len(self._tx) < k + n + 1:
                break
            message, self._tx = bytes(self._tx[: k + n + 1]), self._tx[k + n + 1 :]
            target, source, payload = parse(message)
            if target != self.address:
                continue
            if payload == bytes([START_COMMUNICATION]) and self._fast:
                self._fast, self.awake, self.init = False, True, "fast"
                self._rx += frame(source, self.address, bytes([START_COMMUNICATION + 0x40]) + self.key_bytes)
            elif self.awake:
                answer = self.server.handle(payload)
                if answer:
                    self._rx += frame(source, self.address, answer)
        return len(data)

    def close(self) -> None:
        self.awake = False
