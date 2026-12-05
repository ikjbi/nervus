"""OBD-II over CAN (ISO 15765-4) with ``python-can``: no ELM327 needed.

Cars since about 2008 use CAN for OBD-II: 11-bit identifiers at 500 kbit/s. A tool sends a request to the
*functional* address 0x7DF (every ECU listens); the engine ECU answers from 0x7E8. Requests and answers are
packed into CAN frames with **ISO-TP** (ISO 15765-2): up to 7 bytes fit in one *single frame*; longer answers
(the VIN, many trouble codes) are split into a *first frame* and *consecutive frames*, after the receiver has
sent a *flow control* frame.

    from nervus.obd_can import CanObd
    obd = CanObd(interface="socketcan", channel="can0")    # or "pcan", "kvaser", "vector", ...
    obd.initialize()
    obd.read(PIDS["rpm"]), obd.trouble_codes("stored"), obd.vin()

:func:`serve_can` makes a :class:`nervus.obd_sim.SimulatedEcu` answer on a CAN bus, so a tool (or this
client, on the ``virtual`` interface) can be tested without a car. Needs ``python-can`` (``uv sync --extra can``).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from nervus.core.errors import install_hint
from nervus.obd import ObdError, Pid, decode_dtc, supported_from_bitmask, vin_from_bytes
from nervus.obd_sim import SimulatedEcu

FUNCTIONAL_ID = 0x7DF
ECU_REQUEST_ID = 0x7E0
ECU_RESPONSE_ID = 0x7E8
PAD = 0xCC


def _bus(interface: str, channel: str | None, bitrate: int) -> Any:
    try:
        import can
    except ImportError as exc:
        raise ObdError(f"OBD over CAN needs python-can: {install_hint('can')}") from exc
    kwargs: dict[str, Any] = {"interface": interface}
    if channel is not None:
        kwargs["channel"] = channel
    if interface not in ("virtual",):
        kwargs["bitrate"] = bitrate
    return can.Bus(**kwargs)


def _message(arbitration_id: int, data: bytes) -> Any:
    import can

    return can.Message(arbitration_id=arbitration_id, data=data.ljust(8, bytes([PAD])), is_extended_id=False)


def segment(payload: bytes) -> list[bytes]:
    """ISO-TP frames (without padding) for ``payload``: one single frame, or a first frame and consecutive
    frames."""
    if len(payload) <= 7:
        return [bytes([len(payload)]) + payload]
    n = len(payload)
    frames = [bytes([0x10 | (n >> 8), n & 0xFF]) + payload[:6]]
    seq = 1
    for k in range(6, n, 7):
        frames.append(bytes([0x20 | (seq & 0xF)]) + payload[k : k + 7])
        seq += 1
    return frames


def _receive(bus: Any, rx_id: int, fc_id: int, timeout: float) -> bytes | None:
    """One ISO-TP message from ``rx_id``; sends the flow control frame to ``fc_id`` for long messages."""
    deadline = time.monotonic() + timeout
    data = b""
    length = 0
    expected = 1
    while time.monotonic() < deadline:
        msg = bus.recv(timeout=max(0.0, deadline - time.monotonic()))
        if msg is None or msg.arbitration_id != rx_id:
            continue
        frame = bytes(msg.data)
        kind = frame[0] >> 4
        if kind == 0:  # single frame
            return frame[1 : 1 + (frame[0] & 0xF)]
        if kind == 1:  # first frame: ask for the rest, all at once, without delay
            length = ((frame[0] & 0xF) << 8) | frame[1]
            data = frame[2:8]
            expected = 1
            bus.send(_message(fc_id, bytes([0x30, 0x00, 0x00])))
        elif kind == 2 and length:
            if frame[0] & 0xF != expected & 0xF:
                raise ObdError("ISO-TP: a consecutive frame was lost")
            data += frame[1:8]
            expected += 1
            if len(data) >= length:
                return data[:length]
    return None


class CanObd:
    """OBD-II client over CAN (ISO 15765-4, 11-bit, 500 kbit/s): the same reads as :class:`nervus.obd.Elm327`."""

    def __init__(
        self,
        bus: Any = None,
        interface: str = "socketcan",
        channel: str | None = None,
        bitrate: int = 500000,
        timeout: float = 1.0,
    ) -> None:
        self.bus = bus if bus is not None else _bus(interface, channel, bitrate)
        self.timeout = timeout
        self.supported: set[int] = set()

    def request(self, service: bytes, to: int | None = None) -> bytes | None:
        """Send one OBD request (e.g. ``b"\\x01\\x0c"``) and return the engine ECU's reply bytes, or ``None``;
        with *to* (an ECU's request identifier, 0x7E0 … 0x7E7), to that ECU, which answers from *to* + 8.
        A late answer to an earlier request is never taken for this one: frames waiting on the bus are dropped
        first, and an answer must repeat the PID that was asked for (modes 01, 02 and 09)."""
        while self.bus.recv(timeout=0.0) is not None:
            pass
        request_id = ECU_REQUEST_ID if to is None else to
        response_id = ECU_RESPONSE_ID if to is None else to + 8
        self.bus.send(_message(FUNCTIONAL_ID if to is None else to, segment(bytes(service))[0]))
        deadline = time.monotonic() + self.timeout
        while (left := deadline - time.monotonic()) > 0:
            reply = _receive(self.bus, response_id, request_id, left)
            if reply is None:
                return None
            if (
                reply
                and reply[0] == service[0] + 0x40
                and (
                    service[0] not in (0x01, 0x02, 0x09)
                    or len(service) < 2
                    or (len(reply) > 1 and reply[1] == service[1])
                )
            ):
                return reply
        return None

    def initialize(self) -> set[int]:
        self.supported = set()
        base = 0
        while True:
            reply = self.request(bytes([0x01, base]))
            if reply is None or len(reply) < 6:
                break
            found = supported_from_bitmask(base, reply[2:6])
            self.supported |= found
            if base + 0x20 not in found:
                break
            base += 0x20
        if not self.supported:
            raise ObdError("no answer on the CAN bus: is the ignition on and the bitrate right?")
        return self.supported

    def read(self, pid: Pid) -> float | None:
        reply = self.request(bytes([0x01, pid.pid]))
        if reply is None or len(reply) < 2 + pid.n_bytes:
            return None
        return float(pid.decode(reply[2 : 2 + pid.n_bytes]))

    def read_identifier(self, service: int, identifier: int, header: str = "7E0") -> bytes | None:
        """The data bytes of a manufacturer identifier (service 22 or 21) from the ECU at *header* (11-bit)."""
        if service not in (0x21, 0x22):
            raise ValueError("only the read services 21 and 22")
        ask = bytes([service]) + identifier.to_bytes(2 if service == 0x22 else 1, "big")
        reply = self.request(ask, int(header, 16) if header else None)
        if reply is None or reply[: len(ask)] != bytes([service + 0x40]) + ask[1:]:
            return None
        return bytes(reply[len(ask) :])

    def read_custom(self, pid: Any) -> float | None:
        """A manufacturer PID (see :mod:`nervus.obd_custom`), from the ECU at its header (11-bit only)."""
        from nervus.obd_custom import bytes_needed

        to = int(pid.header, 16) if pid.header and len(pid.header) == 3 else None
        reply = self.request(bytes.fromhex(pid.request), to)
        prefix = pid.reply_prefix
        if reply is None or reply[: len(prefix)] != prefix or len(reply) - len(prefix) < bytes_needed(pid.formula):
            return None
        value = pid.decode(reply[len(prefix) :])
        return None if value != value else value  # NaN: the formula needs bytes the answer lacks

    def trouble_codes(self, kind: str = "stored") -> list[str]:
        mode = {"stored": 3, "pending": 7, "permanent": 0x0A}[kind]
        reply = self.request(bytes([mode]))
        if reply is None or len(reply) < 2:
            return []
        body = reply[2 : 2 + 2 * reply[1]]
        return [decode_dtc(body[k : k + 2]) for k in range(0, len(body) - 1, 2) if body[k : k + 2] != b"\x00\x00"]

    def freeze_frame(self, pid: Pid, frame: int = 0) -> float | None:
        reply = self.request(bytes([0x02, pid.pid, frame]))
        if reply is None or len(reply) < 3 + pid.n_bytes:
            return None
        return float(pid.decode(reply[3 : 3 + pid.n_bytes]))

    def readiness(self) -> Any:
        """The warning lamp, the number of codes and the emission monitors (mode 01 PID 01)."""
        from nervus.dtc import readiness

        reply = self.request(bytes([0x01, 0x01]))
        return readiness(reply[2:6]) if reply is not None and len(reply) >= 6 else None

    def freeze_frame_code(self, frame: int = 0) -> str | None:
        """The trouble code that stored the freeze frame (mode 02 PID 02), or None."""
        reply = self.request(bytes([0x02, 0x02, frame]))
        if reply is None or len(reply) < 5 or reply[3:5] == b"\x00\x00":
            return None
        return decode_dtc(reply[3:5])

    def vin(self) -> str | None:
        reply = self.request(bytes([0x09, 0x02]))
        if reply is None:
            return None
        return vin_from_bytes(reply[3:])

    def close(self) -> None:
        self.bus.shutdown()


def serve_can(
    sim: SimulatedEcu, interface: str = "virtual", channel: str | None = None, bitrate: int = 500000, bus: Any = None
) -> Callable[[], None]:
    """Answer OBD requests from 0x7DF / 0x7E0 on a CAN bus with ``sim``, from 0x7E8, in a background thread.
    Returns a function that stops serving."""
    own = bus is None
    bus = bus if bus is not None else _bus(interface, channel, bitrate)
    stop = threading.Event()

    def send(reply: bytes) -> None:
        frames = segment(reply)
        bus.send(_message(ECU_RESPONSE_ID, frames[0]))
        if len(frames) == 1:
            return
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:  # wait for the tester's flow control
            msg = bus.recv(timeout=0.1)
            if msg is not None and msg.arbitration_id == ECU_REQUEST_ID and msg.data[0] >> 4 == 3:
                st_min = msg.data[2] / 1000 if msg.data[2] <= 0x7F else 0.0
                for frame in frames[1:]:
                    bus.send(_message(ECU_RESPONSE_ID, frame))
                    if st_min:
                        time.sleep(st_min)
                return

    def loop() -> None:
        while not stop.is_set():
            msg = bus.recv(timeout=0.05)
            if msg is None or msg.arbitration_id not in (FUNCTIONAL_ID, ECU_REQUEST_ID):
                continue
            data = bytes(msg.data)
            if not data or data[0] >> 4 != 0:
                continue  # only single-frame requests (all OBD requests fit in one frame)
            reply = sim.request(data[1 : 1 + (data[0] & 0xF)])
            if reply is not None:
                send(reply)

    thread = threading.Thread(target=loop, name="obd-can", daemon=True)
    thread.start()

    def stop_serving() -> None:
        stop.set()
        thread.join(timeout=1.0)
        if own:
            bus.shutdown()

    return stop_serving
