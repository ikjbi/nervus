"""A simulated car ECU that answers OBD-II requests, so diagnostic tools can be tested without a car.

:class:`SimulatedEcu` holds current PID values and trouble codes and answers OBD services (SAE J1979):
mode 01 (live data, including PID 01: MIL and number of codes), 03/07/0A (stored, pending, permanent codes),
04 (clear codes), 09 PID 02 (VIN). It speaks three ways:

* :meth:`SimulatedEcu.request` for raw service bytes (``b"\\x01\\x0c"`` -> ``b"\\x41\\x0c\\x1a\\xf8"``);
* as an **ELM327 adapter** (AT commands and hex text): it is a :class:`nervus.obd.Transport`, so
  ``Elm327(SimulatedEcu())`` talks to it, and :func:`serve_pty` offers it on a pseudo-terminal (macOS/Linux)
  for any OBD program;
* on a **CAN bus** (ISO 15765-4) with :meth:`SimulatedEcu.serve_can` (see :mod:`nervus.obd_can`).

In a model, the **OBD Responder** block feeds model signals and Diagnostic Monitor statuses into an ECU while
the simulation runs::

    uv run python -m nervus.obd simulate examples/obd_ecu.nervus     # runs in real time, prints the port
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Mapping

from nervus.obd import ALL_BY_NUMBER, BY_NUMBER, PIDS

CONFIRMED, PENDING, WARNING_INDICATOR, NOT_COMPLETED_SINCE_CLEAR = 0x08, 0x04, 0x80, 0x10

_REGISTRY: dict[str, SimulatedEcu] = {}


def ecu(name: str = "ecu") -> SimulatedEcu:
    """The simulated ECU named ``name`` (created on first use); OBD Responder blocks publish into it."""
    if name not in _REGISTRY:
        _REGISTRY[name] = SimulatedEcu()
    return _REGISTRY[name]


def encode_dtc(code: str) -> bytes:
    """``"P0133"`` -> ``b"\\x01\\x33"`` (the inverse of :func:`nervus.obd.decode_dtc`)."""
    letter = "PCBU".index(code[0].upper())
    a = (letter << 6) | (int(code[1]) << 4) | int(code[2], 16)
    return bytes([a, int(code[3:5], 16)])


class SimulatedEcu:
    """An engine ECU as seen through the OBD port. Thread-safe: a simulation can update it while a tool reads."""

    def __init__(
        self,
        values: Mapping[str, float] | None = None,
        dtcs: Mapping[str, int] | None = None,
        vin: str = "NERVUS0SIMULATED0",
    ) -> None:
        self._lock = threading.Lock()
        self.values: dict[str, float] = dict(values or {})
        """Current values by PID name (``rpm``, ``speed``, ...); only these PIDs are reported as supported."""
        self.dtcs: dict[str, int] = dict(dtcs or {})
        """Trouble codes and their UDS status byte (see the Diagnostic Monitor block)."""
        self.vin = vin
        self.clear_requests = 0
        """How many mode 04 requests arrived (a model can react, e.g. clear its monitors)."""
        self.freeze: dict[str, float] = {}
        """The freeze frame's values (mode 02); a value not given here is its current one."""
        self.identifiers: dict[int, bytes | Callable[[dict[str, float]], bytes]] = {}
        """Manufacturer data: mode 22 identifiers (0x1310) and mode 21 local identifiers, with their data bytes (or a
        function of the current values that makes them, for data that changes)."""
        self.header = "7DF"
        """The identifier the adapter sends requests to (set with ATSH)."""
        self.response_id = 0x7E8
        """Where this ECU answers (7E8 the engine; 7E9 the gearbox, …)."""
        self.others: list[SimulatedEcu] = []
        """Further ECUs on the same bus (a gearbox at 7E9, …): they answer requests to every ECU (7DF) and those
        sent to their own address."""
        self.tests: dict[int, list[tuple[int, int, int, int, int]]] = {}
        self.o2_tests: dict[tuple[int, int], int] = {}
        """Mode 05 (oxygen sensor tests of cars before CAN): (test id, sensor) -> the raw byte."""
        """Mode 06 results: monitor id -> [(test id, unit and scaling id, value, minimum, maximum)] (raw)."""
        self.log: list[tuple[bytes, bytes | None]] = []
        """Requests and replies, for tests and debugging (the last 200)."""
        self.stn = ""
        """Answer ST commands as an OBDLink adapter's STN chip does (``STI`` gives this text); "": an ELM327."""
        self.counted = 0
        """How many requests ended with the number of answers to wait for (``010C1``)."""
        self._echo, self._spaces, self._headers = True, True, False
        self._pending = b""

    # ------------------------------------------------------------------ data from the model

    def update(self, values: Mapping[str, float] | None = None, dtcs: Mapping[str, int] | None = None) -> None:
        with self._lock:
            if values:
                self.values.update(values)
            if dtcs:
                self.dtcs.update(dtcs)

    # ------------------------------------------------------------------ OBD services

    def _codes(self, bit: int) -> list[str]:
        return [code for code, status in self.dtcs.items() if status & bit]

    def request(self, service: bytes) -> bytes | None:
        """Answer one OBD request (service bytes without length or headers); ``None``: no answer (NO DATA)."""
        with self._lock:
            reply = self._answer(bytes(service))
            self.log = [*self.log[-199:], (bytes(service), reply)]
            return reply

    def _identifier(self, key: int) -> bytes:
        data = self.identifiers[key]
        return bytes(data(self.values)) if callable(data) else data

    def _pid_data(self, pid: int) -> bytes | None:
        """The data bytes of a mode 01 PID from the values set (each value of a PID of several in its place)."""
        specs = [p for p in ALL_BY_NUMBER.get(pid, []) if p.name in self.values]
        if not specs:
            return None
        out = bytearray(specs[0].n_bytes)
        for spec in specs:
            enc = spec.encode(self.values[spec.name])
            width = spec.width or spec.n_bytes
            out[spec.start : spec.start + width] = enc[spec.start : spec.start + width]
            if spec.start:  # the support byte: this sensor is there
                out[0] |= 1 << spec.bit
        return bytes(out)

    def _answer(self, req: bytes) -> bytes | None:
        if not req:
            return None
        mode = req[0]
        if mode == 0x01 and len(req) >= 2:
            pid = req[1]
            if pid % 0x20 == 0:  # supported PIDs pid+1 .. pid+32
                supported = {PIDS[n].pid for n in self.values if n in PIDS} | {0x01}
                bits = 0
                for k in range(32):
                    n = pid + k + 1
                    if n in supported or (k == 31 and any(x > n for x in supported)):
                        bits |= 1 << (31 - k)
                return bytes([0x41, pid]) + bits.to_bytes(4, "big") if bits or pid == 0 else None
            if pid == 0x01:  # monitor status since codes were cleared: MIL, number of codes, readiness
                confirmed = self._codes(CONFIRMED)
                mil = any(s & WARNING_INDICATOR for s in self.dtcs.values())
                incomplete = any(s & NOT_COMPLETED_SINCE_CLEAR for s in self.dtcs.values())
                a = (0x80 if mil else 0) | min(len(confirmed), 0x7F)
                b = 0x07 | (0x40 if incomplete else 0)  # misfire, fuel system, components; components complete?
                return bytes([0x41, 0x01, a, b, 0x00, 0x00])
            if len(req) > 2:  # several PIDs in one request (CAN): the supported ones, each with its data
                out = bytearray([0x41])
                for q in req[1:7]:
                    data = self._pid_data(q)
                    if data is not None:
                        out += bytes([q]) + data
                return bytes(out) if len(out) > 1 else None
            data = self._pid_data(pid)
            return None if data is None else bytes([0x41, pid]) + data
        if mode in (0x03, 0x07, 0x0A):
            codes = self._codes(CONFIRMED) if mode in (0x03, 0x0A) else self._codes(PENDING)
            return bytes([0x40 + mode, len(codes)]) + b"".join(encode_dtc(c) for c in codes)
        if mode == 0x04:  # clear: the model decides what that means (the responder passes it on)
            self.clear_requests += 1
            for code in self.dtcs:
                self.dtcs[code] = NOT_COMPLETED_SINCE_CLEAR | 0x40
            return bytes([0x44])
        if mode == 0x06 and len(req) >= 2:  # on-board monitoring test results (CAN)
            mid = req[1]
            if mid % 0x20 == 0:  # supported monitor ids mid+1 .. mid+32
                bits = 0
                for k in range(32):
                    n = mid + k + 1
                    if n in self.tests or (k == 31 and any(x > n for x in self.tests)):
                        bits |= 1 << (31 - k)
                return bytes([0x46, mid]) + bits.to_bytes(4, "big") if bits or mid == 0 else None
            if mid not in self.tests:
                return None
            out = bytearray([0x46])
            for tid, uas, value, lo, hi in self.tests[mid]:
                out += bytes([mid, tid, uas]) + value.to_bytes(2, "big") + lo.to_bytes(2, "big") + hi.to_bytes(2, "big")
            return bytes(out)
        if mode == 0x05 and len(req) >= 3:  # oxygen sensor monitoring (cars before CAN)
            tid, sensor = req[1], req[2]
            if tid == 0x00:  # supported test ids 01-20
                bits = 0
                for t, _s in self.o2_tests:
                    if 1 <= t <= 32:
                        bits |= 1 << (32 - t)
                return bytes([0x45, 0x00, sensor]) + bits.to_bytes(4, "big") if bits else None
            o2 = self.o2_tests.get((tid, sensor))
            return None if o2 is None else bytes([0x45, tid, sensor, o2])
        if mode == 0x22 and len(req) >= 3:  # read data by identifier (manufacturer data)
            did = int.from_bytes(req[1:3], "big")
            if did in self.identifiers:
                return bytes([0x62]) + req[1:3] + self._identifier(did)
            return bytes([0x7F, 0x22, 0x31])  # request out of range: not supported
        if mode == 0x21 and len(req) >= 2:
            if req[1] in self.identifiers:
                return bytes([0x61, req[1]]) + self._identifier(req[1])
            return bytes([0x7F, 0x21, 0x31])
        if mode == 0x02 and len(req) >= 3:  # the freeze frame: the values when the first code was confirmed
            confirmed = self._codes(CONFIRMED)
            if not confirmed:
                return None
            pid, frame = req[1], req[2]
            if pid == 0x02:  # which code stored the frame
                return bytes([0x42, 0x02, frame]) + encode_dtc(confirmed[0])
            spec = BY_NUMBER.get(pid)
            if spec is None or spec.name not in self.values:
                return None
            return bytes([0x42, pid, frame]) + spec.encode(self.freeze.get(spec.name, self.values[spec.name]))
        if mode == 0x09 and len(req) >= 2 and req[1] == 0x02:
            return bytes([0x49, 0x02, 0x01]) + self.vin.encode("ascii")[:17].ljust(17, b"0")
        if mode == 0x09 and len(req) >= 2 and req[1] == 0x00:
            return bytes([0x49, 0x00, 0x40, 0x00, 0x00, 0x00])  # PID 02 (VIN) supported
        return None

    # ------------------------------------------------------------------ ELM327 text protocol

    def elm327(self, line: str) -> str:
        """The reply of an ELM327 adapter (without the ``>`` prompt) to one command line."""
        cmd = line.strip().upper().replace(" ", "")
        echo = line.strip() + "\r" if self._echo else ""
        if cmd.startswith("AT"):
            at = cmd[2:]
            if at == "Z":
                self._echo, self._spaces, self._headers = True, True, False
                return echo + "\rELM327 v1.5 (Nervus simulated ECU)"
            if at == "I":
                return echo + "ELM327 v1.5"
            if at in ("E0", "E1"):
                self._echo = at == "E1"
            elif at in ("S0", "S1"):
                self._spaces = at == "S1"
            elif at in ("H0", "H1"):
                self._headers = at == "H1"
            elif at.startswith("SH"):
                self.header = at[2:]
            elif at == "DP":
                return echo + "ISO 15765-4 (CAN 11/500)"
            elif at == "RV":
                return echo + "14.2V"
            return echo + "OK"
        if cmd.startswith("ST"):
            if not self.stn:
                return echo + "?"
            return echo + (self.stn if cmd == "STI" else "OK")
        if len(cmd) % 2 == 1 and cmd[-1].isdigit():  # the number of answers to wait for (ELM327 v1.3, STN)
            cmd = cmd[:-1]
            self.counted += 1
        try:
            req = bytes.fromhex(cmd)
        except ValueError:
            return echo + "?"
        answers = []
        functional = self.header.upper() in ("7DF", "18DB33F1")
        for unit in (self, *self.others):
            if functional or int(self.header, 16) + 8 == unit.response_id:
                reply = unit.request(req) if unit is not self else self.request(req)
                if reply is not None:
                    answers.append((unit.response_id, reply))
        if not answers:
            return echo + "NO DATA"
        return echo + "\r".join(self._format(rid, reply) for rid, reply in answers)

    def _format(self, rid: int, reply: bytes) -> str:
        """One ECU's answer as the adapter prints it: with or without headers, one frame or several."""
        sep = " " if self._spaces else ""

        def hexs(b: bytes) -> str:
            return sep.join(f"{x:02X}" for x in b)

        head = f"{rid:03X}{sep}" if self._headers else ""
        if len(reply) <= 7:
            return head + (hexs(bytes([len(reply)])) + sep if self._headers else "") + hexs(reply)
        if self._headers:  # the CAN frames as they are: first frame, then consecutive frames
            frames = [bytes([0x10 | (len(reply) >> 8), len(reply) & 0xFF]) + reply[:6]]
            frames += [bytes([0x20 | ((k // 7 + 1) & 0xF)]) + reply[k : k + 7] for k in range(6, len(reply), 7)]
            return "\r".join(head + hexs(f) for f in frames)
        # Longer than one CAN frame: the ELM327 shows the byte count, then numbered frames.
        lines = [f"{len(reply):03X}"]
        chunks = [reply[:6]] + [reply[k : k + 7] for k in range(6, len(reply), 7)]
        lines += [f"{k:X}:{sep}" + hexs(c) for k, c in enumerate(chunks)]
        return "\r".join(lines)

    # Transport protocol (nervus.obd.Elm327 talks to this object like to a serial port)

    def write(self, data: bytes) -> int:
        self._pending += bytes(data)
        return len(data)

    def read_until(self, expected: bytes = b">") -> bytes:
        text = self._pending.decode("ascii", errors="replace")
        self._pending = b""
        replies = [self.elm327(line) for line in text.split("\r") if line.strip()]
        return ("\r".join(replies) + "\r\r>").encode("ascii")


def serve_pty(sim: SimulatedEcu) -> tuple[str, threading.Thread]:
    """Offer ``sim`` as an ELM327 on a pseudo-terminal (macOS/Linux). Returns the device path (give it to the
    OBD program as its serial port) and the serving thread (a daemon: it ends with the program)."""
    import pty
    import tty

    master, slave = pty.openpty()
    tty.setraw(slave)
    path = os.ttyname(slave)

    def loop() -> None:
        buf = b""
        while True:
            try:
                chunk = os.read(master, 256)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\r" in buf:
                line, buf = buf.split(b"\r", 1)
                reply = sim.elm327(line.decode("ascii", errors="replace"))
                os.write(master, (reply + "\r\r>").encode("ascii"))

    thread = threading.Thread(target=loop, name="obd-pty", daemon=True)
    thread.start()
    return path, thread


def serve_tcp(sim: SimulatedEcu, port: int = 0, host: str = "127.0.0.1") -> tuple[int, Callable[[], None]]:
    """Offer ``sim`` as a WiFi ELM327 adapter: a TCP server on *port* (0: any free port). Returns the port and a
    function that stops the server. One client at a time, like a real adapter."""
    import socket

    server = socket.create_server((host, port))
    server.settimeout(0.2)
    stopped = threading.Event()

    def serve(conn: socket.socket) -> None:
        conn.settimeout(0.2)
        buf = b""
        with conn:
            while not stopped.is_set():
                try:
                    chunk = conn.recv(256)
                except TimeoutError:
                    continue
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\r" in buf:
                    line, buf = buf.split(b"\r", 1)
                    reply = sim.elm327(line.decode("ascii", errors="replace"))
                    conn.sendall((reply + "\r\r>").encode("ascii"))

    def loop() -> None:
        with server:
            while not stopped.is_set():
                try:
                    conn, _addr = server.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                serve(conn)

    threading.Thread(target=loop, name="obd-tcp", daemon=True).start()
    return server.getsockname()[1], stopped.set
