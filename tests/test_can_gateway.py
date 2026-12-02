"""Two CAN buses joined, with rules that block or change frames on the way."""

from __future__ import annotations

import time

import pytest

can = pytest.importorskip("can")

from nervus.can_gateway import Gateway, GatewayError, apply, parse_rule, parse_rules  # noqa: E402


def test_rules() -> None:
    rules = parse_rules("""
        block 0x3E9 a>b      # the brake message does not reach side B
        change 0x100 XX XX 10
        id 0x7E0 0x7E1 b>a
    """)
    assert [r.action for r in rules] == ["block", "change", "id"] and rules[0].direction == "a>b"
    assert apply(rules, "a>b", 0x3E9, b"\x01") == ("block", 0x3E9, b"\x01")
    assert apply(rules, "b>a", 0x3E9, b"\x01") == ("pass", 0x3E9, b"\x01")  # the other way it passes
    assert apply(rules, "a>b", 0x100, b"\x01\x02\x03\x04") == ("change", 0x100, b"\x01\x02\x10\x04")
    assert apply(rules, "b>a", 0x7E0, b"\x02") == ("id", 0x7E1, b"\x02")
    assert apply([parse_rule("block all")], "a>b", 0x123, b"")[0] == "block"
    with pytest.raises(GatewayError):
        parse_rule("drop 0x100")
    with pytest.raises(GatewayError):
        parse_rule("change 0x100 GG")


def test_a_gateway_between_two_buses(tmp_path) -> None:  # type: ignore[no-untyped-def]
    ecu = can.Bus(interface="virtual", channel="gw_a")
    car = can.Bus(interface="virtual", channel="gw_b")
    side_a = can.Bus(interface="virtual", channel="gw_a")
    side_b = can.Bus(interface="virtual", channel="gw_b")
    gw = Gateway(side_a, side_b, [parse_rule("block 0x3E9 a>b"), parse_rule("change 0x100 XX FF")])
    try:
        for can_id in (0x100, 0x3E9, 0x200):
            ecu.send(can.Message(arbitration_id=can_id, data=b"\x01\x02\x03", is_extended_id=False))
        car.send(can.Message(arbitration_id=0x3E9, data=b"\x09", is_extended_id=False))
        got = [car.recv(1.0), car.recv(1.0)]
        assert [(m.arbitration_id, bytes(m.data)) for m in got] == [(0x100, b"\x01\xff\x03"), (0x200, b"\x01\x02\x03")]
        assert car.recv(0.2) is None  # 0x3E9 was blocked
        back = ecu.recv(1.0)
        assert back is not None and back.arbitration_id == 0x3E9  # from B to A it passes
        deadline = time.monotonic() + 2
        while len(gw.log) < 4 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert gw.counts["block"] == 1 and gw.counts["change"] == 1 and gw.counts["pass"] == 2
        out = gw.save_log(tmp_path / "both.asc")
        frames = list(can.LogReader(str(out)))
        assert len(frames) == 4 and {f.channel for f in frames} == {1, 2}  # both sides, one clock
        assert [f.timestamp for f in frames] == sorted(f.timestamp for f in frames)
    finally:
        gw.stop()
        for bus in (ecu, car, side_a, side_b):
            bus.shutdown()
