"""A check of your hardware with Nervus: an OBD-II adapter in a car, or a CAN interface on a bus, step by step,
with a short report to keep or to send with a bug report::

    uv run python -m nervus.hwcheck obd --ble vLinker            # Bluetooth LE (or --port, --wifi)
    uv run python -m nervus.hwcheck obd --port /dev/cu.OBDII --custom my_car.nervpid
    uv run python -m nervus.hwcheck can --interface pcan --channel PCAN_USBBUS1 --bitrate 500000

Each step says what was tried, whether it worked, and what it found (how fast the car answers, how many PIDs it
reports, …). The report leaves out what identifies the car or where it is: the VIN is only said to be read, and
nothing is sent but read requests (OBD) or nothing at all (CAN: it only listens).
"""

from __future__ import annotations

import argparse
import platform
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nervus import __version__


@dataclass
class Step:
    name: str
    ok: bool
    detail: str
    seconds: float = 0.0

    def line(self) -> str:
        mark = "✓" if self.ok else "✗"
        return f"- {mark} **{self.name}**: {self.detail}" + (f" ({self.seconds:.2f} s)" if self.seconds >= 0.01 else "")


def _step(steps: list[Step], name: str, fn: Callable[[], str], say: Callable[[str], None] | None) -> bool:
    t0 = time.monotonic()
    try:
        detail, ok = fn(), True
    except Exception as exc:  # each step reports its own failure, and the next ones still run where they can
        detail, ok = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__, False
    steps.append(Step(name, ok, detail, time.monotonic() - t0))
    if say is not None:
        say(steps[-1].line())
    return ok


def check_obd(elm: Any, custom: Sequence[Any] = (), samples: int = 10,
              say: Callable[[str], None] | None = None) -> list[Step]:  # fmt: skip
    """Check an OBD-II link (an :class:`nervus.obd.Elm327`, or :class:`nervus.obd_can.CanObd`)."""
    from nervus.obd import BY_NUMBER, PIDS

    steps: list[Step] = []
    command = getattr(elm, "command", None)
    found: dict[str, Any] = {}

    def init() -> str:
        found["supported"] = elm.initialize()
        known = sorted(BY_NUMBER[n].name for n in found["supported"] if n in BY_NUMBER)
        return f"the car reports {len(found['supported'])} PIDs, {len(known)} of them decoded by Nervus: {', '.join(known)}"

    if callable(command):
        _step(steps, "Adapter", lambda: command("ATI") or "no answer", say)
    if not _step(steps, "Connect to the car", init, say):
        return steps
    if callable(command):
        _step(steps, "Protocol", lambda: command("ATDP") or "not reported", say)
        _step(steps, "STN chip (OBDLink)", lambda: getattr(elm, "stn", "") or "none: an ELM327 or a clone", say)
        _step(steps, "Battery voltage (at the adapter)", lambda: command("ATRV") or "not reported", say)
    chosen = [p for p in PIDS.values() if p.pid in found["supported"]][:12]

    def latency() -> str:
        pid = PIDS["rpm"] if PIDS["rpm"].pid in found["supported"] else chosen[0]
        times, values = [], []
        for _ in range(samples):
            t0 = time.monotonic()
            values.append(elm.read(pid))
            times.append(time.monotonic() - t0)
        got = sum(v is not None for v in values)
        return (f"{pid.name}: {got} of {samples} answered, median {statistics.median(times) * 1000:.0f} ms, "
                f"slowest {max(times) * 1000:.0f} ms")  # fmt: skip

    if chosen:
        _step(steps, "One PID, again and again", latency, say)

    def sweep() -> str:
        many = getattr(elm, "read_many", None)
        t0 = time.monotonic()
        rounds = 3
        for _ in range(rounds):
            read = many(chosen) if callable(many) else {p.name: elm.read(p) for p in chosen}
        dt = (time.monotonic() - t0) / rounds
        multi = getattr(elm, "_multi", None)
        how = "several PIDs per request" if multi else "one PID per request"
        missing = [k for k, v in read.items() if v is None]
        return (f"{len(chosen)} PIDs in {dt * 1000:.0f} ms per sweep ({1 / dt:.1f} sweeps/s, {how})"
                + (f"; no answer for {', '.join(missing)}" if missing else ""))  # fmt: skip

    if chosen:
        _step(steps, "All PIDs at once", sweep, say)

    def codes() -> str:
        found_codes = {k: elm.trouble_codes(k) for k in ("stored", "pending", "permanent")}
        return ", ".join(f"{k}: {len(v)}" for k, v in found_codes.items()) + " (the codes themselves are not shown)"

    _step(steps, "Trouble codes", codes, say)

    def ecus() -> str:
        found = elm.ecus()
        return ", ".join(f"{name} ({rid:X})" for rid, name in found.items()) or "none (the adapter shows no headers)"

    def readiness() -> str:
        r = elm.readiness()
        if r is None:
            return "not reported"
        ok, why = r.ready_for_inspection()
        return f"{'ready' if ok else 'not ready'}: {why}; {len(r.monitors)} monitors"

    def tests() -> str:
        found = elm.monitor_tests()
        return f"{len(found)} test results, {sum(not t.passed for t in found)} failed" if found else "none reported"

    if callable(getattr(elm, "ecus", None)):
        _step(steps, "ECUs answering", ecus, say)
    if callable(getattr(elm, "readiness", None)):
        _step(steps, "Readiness monitors", readiness, say)
    if callable(getattr(elm, "monitor_tests", None)):
        _step(steps, "On-board tests (mode 06)", tests, say)

    def vin() -> str:
        v = elm.vin()
        return "read (not shown)" if v else "not reported (older cars do not have it)"

    _step(steps, "VIN", vin, say)
    read_custom = getattr(elm, "read_custom", None)
    for c in custom:
        if callable(read_custom):

            def one(c: Any = c) -> str:
                return _value(read_custom(c), c.unit)

            _step(steps, f"Manufacturer PID {c.name} ({c.request}{' @' + c.header if c.header else ''})", one, say)
    return steps


def _value(v: float | None, unit: str) -> str:
    if v is None:
        raise ValueError("no answer (not supported by that ECU, or the wrong header)")
    return f"{v:g} {unit}".strip()


def check_can(bus: Any, seconds: float = 5.0, bitrate: int = 500_000,
              say: Callable[[str], None] | None = None) -> list[Step]:  # fmt: skip
    """Listen to a CAN bus for *seconds* (nothing is sent) and say what is on it."""
    from nervus.can_monitor import BusMonitor

    steps: list[Step] = []
    mon = BusMonitor(bitrate=bitrate)

    def listen() -> str:
        end = time.monotonic() + seconds
        t0: float | None = None
        while time.monotonic() < end:
            msg = bus.recv(timeout=0.1)
            if msg is None:
                continue
            t0 = msg.timestamp if t0 is None else t0
            mon.feed(msg.timestamp - t0, msg.arbitration_id, msg.is_extended_id, bytes(msg.data), msg.is_error_frame)
        if mon.total == 0:
            raise ValueError("no frames: is the bus active (ignition on), the bitrate right and the wiring (CAN H, "
                             "CAN L, ground) connected?")  # fmt: skip
        rows = mon.rows()
        ext = sum(r.extended for r in rows)
        return (f"{mon.total} frames in {seconds:g} s from {len(rows)} identifiers ({ext} extended), "
                f"{mon.errors} error frames")  # fmt: skip

    _step(steps, f"Listen for {seconds:g} s", listen, say)
    if mon.rows():
        fastest = sorted((r for r in mon.rows() if r.cycle), key=lambda r: r.cycle or 0)[:5]
        _step(steps, "Fastest messages", lambda: ", ".join(f"{r.label} every {r.cycle * 1000:.0f} ms"
                                                          for r in fastest if r.cycle) or "none repeated", say)  # fmt: skip
        busy = sum(r.count * (47 + 8 * len(r.data)) for r in mon.rows()) / max(seconds, 1e-3) / bitrate
        _step(steps, "Bus load", lambda: f"about {busy:.0%} of {bitrate // 1000} kbit/s (without bit stuffing)", say)
    return steps


def report(title: str, setup: str, steps: Sequence[Step]) -> str:
    """The steps as a Markdown report."""
    ok = sum(s.ok for s in steps)
    lines = [f"# {title}", "", f"- Nervus {__version__}, Python {platform.python_version()}, "
             f"{platform.system()} {platform.release()} ({platform.machine()})",
             f"- {setup}", f"- {time.strftime('%Y-%m-%d %H:%M')}", "", f"{ok} of {len(steps)} steps worked.", ""]  # fmt: skip
    lines += [s.line() for s in steps]
    return "\n".join(lines) + "\n"


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.hwcheck", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    op = sub.add_parser("obd", help="an OBD-II adapter in a car (ignition on)")
    op.add_argument("--port", help="serial port (USB, or classic Bluetooth after pairing)")
    op.add_argument("--ble", metavar="NAME_OR_ADDRESS", help="a Bluetooth LE adapter")
    op.add_argument("--wifi", metavar="HOST[:PORT]", nargs="?", const="", help="a WiFi adapter")
    op.add_argument("--custom", metavar="FILE", help="manufacturer PIDs to try (.nervpid or a Torque .csv)")
    cp = sub.add_parser("can", help="a CAN interface on a bus (only listens)")
    cp.add_argument("--interface", required=True, help="socketcan, pcan, kvaser, vector, slcan, gs_usb, … or elm327 "
                    "(an OBD adapter as a listener)")  # fmt: skip
    cp.add_argument("--channel", help="can0, PCAN_USBBUS1, …; for elm327: ble:NAME, wifi:HOST:PORT or a serial port")
    cp.add_argument("--bitrate", type=int, default=500_000)
    cp.add_argument("--seconds", type=float, default=5.0)
    for p in (op, cp):
        p.add_argument("--out", help="where to write the report (default: hwcheck-<date>.md here)")
    args = ap.parse_args(argv)
    out = Path(args.out or f"hwcheck-{time.strftime('%Y%m%d-%H%M')}.md")
    if args.cmd == "obd":
        from nervus.obd import Elm327
        from nervus.obd_link import open_transport

        where = f"--port {args.port}" if args.port else f"--ble {args.ble}" if args.ble is not None else "--wifi"
        print(f"Checking the OBD-II adapter ({where}); the ignition must be on.")
        custom = []
        if args.custom:
            from nervus.obd_custom import load_pids

            custom = load_pids(args.custom)
        try:
            elm = Elm327(open_transport(args.port, args.ble, args.wifi))
        except Exception as exc:  # no such port, Bluetooth off, not on the adapter's WiFi
            steps = [Step("Open the link", False, str(exc) or type(exc).__name__)]
            print(steps[0].line())
        else:
            steps = [Step("Open the link", True, where)]
            print(steps[0].line())
            try:
                steps += check_obd(elm, custom, say=print)
            finally:
                elm.close()
        text = report("Nervus hardware check: OBD-II", f"adapter: {where}", steps)
    else:
        import can

        setup = f"{args.interface} {args.channel or ''} at {args.bitrate // 1000} kbit/s".replace("  ", " ")
        print(f"Listening on {setup} for {args.seconds:g} s (nothing is sent).")
        try:
            if args.interface == "elm327":  # an OBD adapter as a listener: --channel ble:NAME, wifi:HOST, a port
                from nervus.can_elm import ElmBus
                from nervus.obd_link import open_transport

                ch = args.channel or ""
                transport = (open_transport(ble=ch[4:]) if ch.lower().startswith("ble:") else
                             open_transport(wifi=ch.partition(":")[2]) if ch.lower().startswith("wifi") else
                             open_transport(port=ch))  # fmt: skip
                bus: Any = ElmBus(transport, args.bitrate)
            else:
                kwargs: dict[str, Any] = {"interface": args.interface, "channel": args.channel}
                if args.interface != "virtual":
                    kwargs["bitrate"] = args.bitrate
                bus = can.Bus(**kwargs)
        except Exception as exc:  # no driver, no device
            steps = [Step("Open the interface", False, str(exc) or type(exc).__name__)]
            print(steps[0].line())
        else:
            steps = [Step("Open the interface", True, setup)]
            print(steps[0].line())
            try:
                steps += check_can(bus, args.seconds, args.bitrate, say=print)
            finally:
                bus.shutdown()
        text = report("Nervus hardware check: CAN", setup, steps)
    out.write_text(text, encoding="utf-8")
    print(f"\nReport: {out}")
    return 0 if all(s.ok for s in steps) else 1


if __name__ == "__main__":
    raise SystemExit(_main())
