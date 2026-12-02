"""Two CAN interfaces joined as a gateway: every frame from one side is sent on to the other, except where a rule
blocks it or changes it on the way. A man-in-the-middle for tests: put Nervus between an ECU and the rest of the
car (or a bench), and see what happens when a message is missing or says something else::

    gw = Gateway(can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000),
                 can.Bus(interface="pcan", channel="PCAN_USBBUS2", bitrate=500000),
                 [parse_rule("block 0x3E9 a>b"), parse_rule("change 0x100 XX XX 10")])
    ...
    gw.stop()
    gw.save_log("both_sides.asc")          # both buses on one time base: channel 1 is side A, 2 is side B

The rules, one per line (``#`` starts a comment); each may end with the direction ``a>b`` or ``b>a`` (both if
not given), and identifiers are written as in the CAN Monitor's filter (``0x100``, ``0x700-0x7FF``, ``7E*``,
``0x100,0x200``; ``all`` for every one):

- ``block 0x3E9``: not sent on;
- ``change 0x100 XX XX 10``: bytes replaced (``XX`` keeps a byte; a shorter pattern leaves the rest);
- ``id 0x100 0x101``: sent on with another identifier.

The first rule that matches a frame decides. From the command line::

    python -m nervus.can_gateway pcan:PCAN_USBBUS1 pcan:PCAN_USBBUS2 --bitrate 500000 \\
        --rule "block 0x3E9 a>b" --log both_sides.asc
"""

from __future__ import annotations

import argparse
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nervus.can_monitor import parse_filter
from nervus.core.errors import NervusError

ACTIONS = ("block", "change", "id")


class GatewayError(NervusError):
    pass


@dataclass
class Rule:
    action: str
    """``block``, ``change`` or ``id``."""
    ids: str
    """Which identifiers, as in the CAN Monitor's filter."""
    pattern: list[int | None] = field(default_factory=list)
    """``change``: the new bytes (None keeps a byte)."""
    new_id: int | None = None
    """``id``: the identifier it is sent on with."""
    direction: str = "both"
    """``a>b``, ``b>a`` or ``both``."""
    text: str = ""

    def __post_init__(self) -> None:
        self.matches = parse_filter(self.ids)

    def applies(self, side: str, can_id: int) -> bool:
        return self.direction in ("both", side) and self.matches(can_id)


def parse_rule(text: str) -> Rule:
    """A rule from its text (see the module docs)."""
    words = text.split("#", 1)[0].split()
    if not words:
        raise GatewayError("an empty rule")
    direction = "both"
    if words[-1].lower() in ("a>b", "b>a"):
        direction = words.pop().lower()
    action = words[0].lower()
    if action not in ACTIONS or len(words) < 2:
        raise GatewayError(f"{text!r}: a rule is 'block <ids>', 'change <ids> <bytes>' or 'id <id> <new id>'")
    ids = "" if words[1].lower() in ("*", "all") else words[1]
    try:
        parse_filter(ids)
    except ValueError as exc:
        raise GatewayError(f"{text!r}: {exc}") from exc
    rule = Rule(action, ids, direction=direction, text=text.strip())
    if action == "change":
        if len(words) < 3:
            raise GatewayError(f"{text!r}: which bytes? e.g. 'change 0x100 XX XX 10'")
        try:
            rule.pattern = [None if w.upper() in ("XX", "--", "..") else int(w, 16) & 0xFF for w in words[2:10]]
        except ValueError as exc:
            raise GatewayError(f"{text!r}: bytes are hex, or XX to keep one") from exc
    elif action == "id":
        if len(words) < 3:
            raise GatewayError(f"{text!r}: which new identifier? e.g. 'id 0x100 0x101'")
        try:
            rule.new_id = int(words[2], 16)
        except ValueError as exc:
            raise GatewayError(f"{text!r}: the new identifier is hex") from exc
    return rule


def parse_rules(text: str) -> list[Rule]:
    """Rules, one per line; empty lines and ``#`` comments are skipped."""
    return [parse_rule(line) for line in text.splitlines() if line.split("#", 1)[0].strip()]


def apply(rules: Sequence[Rule], side: str, can_id: int, data: bytes) -> tuple[str, int, bytes]:
    """What becomes of a frame from *side* (``a>b`` or ``b>a``): (``pass``/``block``/``change``/``id``, the
    identifier and the data it is sent on with)."""
    for rule in rules:
        if not rule.applies(side, can_id):
            continue
        if rule.action == "block":
            return "block", can_id, data
        if rule.action == "change":
            out = bytearray(data)
            for k, b in enumerate(rule.pattern):
                if b is not None and k < len(out):
                    out[k] = b
            return "change", can_id, bytes(out)
        if rule.action == "id" and rule.new_id is not None:
            return "id", rule.new_id, data
    return "pass", can_id, data


@dataclass
class Logged:
    t: float
    """Seconds since the gateway started (one clock for both sides)."""
    side: str
    """Where it came from: ``a`` or ``b``."""
    can_id: int
    extended: bool
    data: bytes
    action: str
    sent_id: int
    sent: bytes


class Gateway:
    """Two python-can buses joined (see the module docs). *on_frame* is called (from the gateway's threads) with
    each :class:`Logged` frame."""

    def __init__(self, bus_a: Any, bus_b: Any, rules: Sequence[Rule] = (),
                 on_frame: Callable[[Logged], None] | None = None, keep: int = 200_000) -> None:  # fmt: skip
        self.buses = {"a": bus_a, "b": bus_b}
        self.rules = list(rules)
        self.on_frame = on_frame
        self.log: deque[Logged] = deque(maxlen=keep)
        self.counts = {"pass": 0, "block": 0, "change": 0, "id": 0, "error": 0}
        self.t0 = time.monotonic()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads = [threading.Thread(target=self._run, args=(side,), name=f"gateway-{side}", daemon=True)
                         for side in ("a", "b")]  # fmt: skip
        for th in self._threads:
            th.start()

    def _run(self, side: str) -> None:
        import can

        src, dst = self.buses[side], self.buses["b" if side == "a" else "a"]
        direction = f"{side}>{'b' if side == 'a' else 'a'}"
        while not self._stop.is_set():
            try:
                msg = src.recv(0.05)
            except Exception:  # the interface went away: this side ends
                return
            if msg is None or msg.is_error_frame or getattr(msg, "is_remote_frame", False):
                continue
            data = bytes(msg.data)
            with self._lock:
                rules = list(self.rules)
            action, new_id, sent = apply(rules, direction, msg.arbitration_id, data)
            if action != "block":
                out = can.Message(arbitration_id=new_id, data=sent, is_extended_id=msg.is_extended_id,
                                  is_fd=getattr(msg, "is_fd", False))  # fmt: skip
                try:
                    dst.send(out)
                except Exception:  # a full queue or a bus-off on the other side: counted, the gateway goes on
                    action = "error"
            entry = Logged(time.monotonic() - self.t0, side, msg.arbitration_id, msg.is_extended_id, data, action,
                           new_id, sent)  # fmt: skip
            self.counts[action] += 1
            self.log.append(entry)
            if self.on_frame is not None:
                self.on_frame(entry)

    def set_rules(self, rules: Sequence[Rule]) -> None:
        """Change the rules while the gateway runs."""
        with self._lock:
            self.rules = list(rules)

    def stop(self) -> None:
        self._stop.set()
        for th in self._threads:
            th.join(1.0)

    def save_log(self, path: str | Path) -> Path:
        """Both sides as one log (ASC, BLF or anything python-can writes), on the gateway's clock: channel 1 is
        what came from side A, channel 2 what came from side B (as received, before any change)."""
        import can

        p = Path(path)
        writer = can.Logger(str(p))
        try:
            start = time.time() - (time.monotonic() - self.t0)
            for e in sorted(self.log, key=lambda e: e.t):  # the two sides' threads append in turn
                writer.on_message_received(can.Message(timestamp=start + e.t, arbitration_id=e.can_id, data=e.data,
                                                       is_extended_id=e.extended,
                                                       channel=1 if e.side == "a" else 2))  # fmt: skip
        finally:
            writer.stop()
        return p


def _bus(spec: str, bitrate: int) -> Any:
    import can

    interface, _, channel = spec.partition(":")
    kwargs: dict[str, Any] = {"interface": interface, "channel": channel or None}
    if interface not in ("virtual", "socketcan"):
        kwargs["bitrate"] = bitrate
    return can.Bus(**kwargs)


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.can_gateway",
                                 description="Join two CAN interfaces, with rules that block or change frames")  # fmt: skip
    ap.add_argument("a", help="side A, interface:channel (pcan:PCAN_USBBUS1, socketcan:can0, virtual:x)")
    ap.add_argument("b", help="side B, interface:channel")
    ap.add_argument("--bitrate", type=int, default=500_000)
    ap.add_argument("--rule", action="append", default=[], help="a rule (see the module docs); may be repeated")
    ap.add_argument("--rules", help="a file of rules, one per line")
    ap.add_argument("--log", help="write both sides to this log when stopped (.asc, .blf)")
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after this long (0: Ctrl+C)")
    args = ap.parse_args(argv)
    try:
        rules = [parse_rule(r) for r in args.rule]
        if args.rules:
            rules += parse_rules(Path(args.rules).read_text(encoding="utf-8"))
    except (GatewayError, OSError) as exc:
        print(f"error: {exc}")
        return 2
    gw = Gateway(_bus(args.a, args.bitrate), _bus(args.b, args.bitrate), rules)
    print(f"Gateway {args.a} <-> {args.b}, {len(rules)} rules. Ctrl+C stops.")
    try:
        end = time.monotonic() + args.seconds if args.seconds else None
        while end is None or time.monotonic() < end:
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    gw.stop()
    print(", ".join(f"{k}: {v}" for k, v in gw.counts.items()))
    if args.log:
        print(f"Wrote {gw.save_log(args.log)}")
    for bus in gw.buses.values():
        bus.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
