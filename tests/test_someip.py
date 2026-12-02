"""SOME/IP in a network capture: messages, service discovery, values by a layout."""

from __future__ import annotations

import struct

import pytest

from nervus.someip import SomeIpError, _main, decode, message_bytes, read_capture, sd_entries, summary, write_pcap

ECU, HEAD = "10.0.0.2:30509", "10.0.0.5:30501"


def _offer() -> bytes:
    """An SD message: OfferService 0x1234 instance 1 v1 at 10.0.0.2:30509/udp."""
    entry = struct.pack(">BBBBHHB", 0x01, 0, 0, 0x10, 0x1234, 0x0001, 1) + (3).to_bytes(3, "big") + struct.pack(">I", 0)
    option = struct.pack(">HBB", 9, 0x04, 0) + bytes([10, 0, 0, 2]) + struct.pack(">BBH", 0, 17, 30509)
    payload = bytes([0xC0, 0, 0, 0]) + struct.pack(">I", len(entry)) + entry + struct.pack(">I", len(option)) + option
    return message_bytes(0xFFFF, 0x8100, payload)


def _subscribe() -> bytes:
    entry = (
        struct.pack(">BBBBHHB", 0x06, 0, 0, 0, 0x1234, 0x0001, 1)
        + (3).to_bytes(3, "big")
        + struct.pack(">BBH", 0, 0, 0x0001)
    )
    payload = bytes([0xC0, 0, 0, 0]) + struct.pack(">I", len(entry)) + entry + struct.pack(">I", 0)
    return message_bytes(0xFFFF, 0x8100, payload)


def _capture(tmp_path):  # type: ignore[no-untyped-def]
    datagrams = [(100.0, ECU, "224.244.224.245:30490", _offer()), (100.01, HEAD, ECU, _subscribe())]
    for k in range(50):  # a speed event every 20 ms, two in one datagram at the end
        speed = message_bytes(0x1234, 0x8001, struct.pack(">Hh", 5000 + 10 * k, -40), session=k + 1)
        datagrams.append((100.02 + 0.02 * k, ECU, HEAD, speed))
    request = message_bytes(0x1234, 0x0003, b"", message_type=0x00, client=0x10)
    error = message_bytes(0x1234, 0x0003, b"", message_type=0x81, client=0x10, return_code=0x03)
    datagrams.append((101.5, HEAD, ECU, request))
    datagrams.append((101.51, ECU, HEAD, error + message_bytes(0x1234, 0x8002, b"\x01")))
    return write_pcap(tmp_path / "car.pcap", datagrams)


def test_messages_and_discovery(tmp_path) -> None:  # type: ignore[no-untyped-def]
    messages = read_capture(_capture(tmp_path))
    assert len(messages) == 55 and messages[0].t == 0.0  # two messages in the last datagram
    speed = [m for m in messages if m.key == "0x1234.0x8001"]
    assert len(speed) == 50 and speed[0].is_event and speed[1].t == pytest.approx(0.04)
    assert "error, unknown method" in str(messages[-2])
    entries = sd_entries(messages)
    assert [e.kind for e in entries] == ["offer service", "subscribe event group"]
    assert entries[0].endpoints == ["10.0.0.2:30509/udp"] and entries[0].sender == "10.0.0.2"
    assert entries[1].eventgroup == 1 and "event group 0x0001" in str(entries[1])
    table = summary(messages)
    assert "0x1234.0x8001  event         50    50.0      4   10.0.0.2" in table
    assert "0x1234.0x0003  method         2" in table and "1 errors" in table


def test_values_by_a_layout(tmp_path) -> None:  # type: ignore[no-untyped-def]
    messages = read_capture(_capture(tmp_path))
    channels = decode(messages, {"0x1234.0x8001": [("Speed", 0, "u16", 0.01, "km/h"), ("Temp", 2, "s16", 1, "°C")]})
    t, v, unit = channels["Speed"]
    assert unit == "km/h" and v[0] == pytest.approx(50.0) and v[-1] == pytest.approx(54.9) and len(t) == 50
    assert set(channels["Temp"][1]) == {-40.0}
    with pytest.raises(SomeIpError, match="the type is one of"):
        decode(messages, {"0x1234.0x8001": [("x", 0, "u24", 1, "")]})


def test_pcapng_and_errors(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    pcap = _capture(tmp_path).read_bytes()
    frames, pos = [], 24
    while pos < len(pcap):  # the same packets as pcapng: a section, an interface (ns resolution), enhanced packets
        sec, usec, n, _ = struct.unpack("<IIII", pcap[pos : pos + 16])
        frames.append((sec * 10**9 + usec * 1000, pcap[pos + 16 : pos + 16 + n]))
        pos += 16 + n

    def block(kind: int, body: bytes) -> bytes:
        body += b"\0" * (-len(body) % 4)
        return struct.pack("<II", kind, len(body) + 12) + body + struct.pack("<I", len(body) + 12)

    ng = block(0x0A0D0D0A, struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1))
    ng += block(1, struct.pack("<HHI", 1, 0, 65535) + struct.pack("<HHB", 9, 1, 9) + b"\0\0\0" + b"\0\0\0\0")
    for ns, frame in frames:
        ng += block(6, struct.pack("<IIIII", 0, ns >> 32, ns & 0xFFFFFFFF, len(frame), len(frame)) + frame)
    (tmp_path / "car.pcapng").write_bytes(ng)
    messages = read_capture(tmp_path / "car.pcapng")
    assert len(messages) == 55 and messages[3].t == pytest.approx(0.04)
    assert _main([str(tmp_path / "car.pcapng")]) == 0 and "offer service 0x1234" in capsys.readouterr().out
    (tmp_path / "x.pcap").write_bytes(b"\0" * 40)
    with pytest.raises(SomeIpError, match="not a pcap"):
        read_capture(tmp_path / "x.pcap")
    write_pcap(tmp_path / "empty.pcap", [(0.0, ECU, HEAD, b"hello, not SOME/IP")])
    assert _main([str(tmp_path / "empty.pcap")]) == 2 and "no SOME/IP messages" in capsys.readouterr().out
