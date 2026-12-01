from nervus.j1939 import (
    BAM,
    CTS,
    DM1,
    J1939,
    RTS,
    TP_CM,
    TP_DT,
    Dm1Code,
    dm1_bytes,
    frames,
    make_id,
    parse_dm1,
    split_id,
)


def test_identifiers() -> None:
    eec1 = split_id(0x0CF00400)  # engine speed from the engine (address 0)
    assert (eec1.priority, eec1.pgn, eec1.source, eec1.destination) == (3, 0xF004, 0x00, 0xFF)
    req = split_id(0x18EA00F9)  # a request from a tester (F9) to the engine
    assert (req.pgn, req.source, req.destination) == (0xEA00, 0xF9, 0x00)
    assert make_id(0xF004, 0, priority=3) == 0x0CF00400 and make_id(0xEA00, 0xF9, 0x00) == 0x18EA00F9


def test_dm1_codes_over_bam() -> None:
    codes = [Dm1Code(110, 0, 3), Dm1Code(520192, 4, 1), Dm1Code(97, 31, 1)]  # a large SPN uses the top bits
    data = dm1_bytes(codes, amber=True)
    sent = frames(DM1, data, source=0x00)
    assert len(sent) == 3 and split_id(sent[0][0]).pgn == TP_CM and sent[0][1][0] == BAM
    j = J1939()
    got = [j.feed(i, d) for i, d in sent]
    assert got[:2] == [None, None] and got[2] is not None and got[2].pgn == DM1
    dm1 = parse_dm1(got[2].data)
    assert dm1.codes == codes and dm1.lamps["amber warning"] and not dm1.lamps["red stop"]
    assert parse_dm1(dm1_bytes([])).codes == []


def test_rts_cts_and_lost_packets() -> None:
    j = J1939()
    rts = bytes([RTS, 20, 0, 3, 3]) + (0xFEEC).to_bytes(3, "little")  # the VIN, 20 bytes, to the tester F9
    assert j.feed(make_id(TP_CM, 0x00, 0xF9), rts) is None
    assert j.feed(make_id(TP_CM, 0xF9, 0x00), bytes([CTS, 3, 1, 0xFF, 0xFF]) + rts[5:]) is None  # the tester's
    vin = b"1FUJGLDR5CLBP8834*\xff\xff"
    dt = make_id(TP_DT, 0x00, 0xF9)
    assert j.feed(dt, b"\x01" + vin[:7]) is None and j.feed(dt, b"\x02" + vin[7:14]) is None
    done = j.feed(dt, b"\x03" + vin[14:21].ljust(7, b"\xff"))
    assert done is not None and done.pgn == 0xFEEC and done.data == vin[:20]
    j.feed(make_id(TP_CM, 0x00, 0xF9), rts)
    j.feed(dt, b"\x01" + vin[:7])
    assert j.feed(dt, b"\x03" + vin[14:21]) is None  # packet 2 lost: nothing joined
    assert j.feed(dt, b"\x02" + vin[7:14]) is None


def test_describing_frames() -> None:
    j = J1939()
    texts = [j.describe(i, d) for i, d in frames(DM1, dm1_bytes([Dm1Code(110, 0, 3), Dm1Code(100, 1, 1)]), 0)]
    assert texts[0].startswith("J1939 transport broadcast: PGN 65226 (DM1 active codes), 10 bytes")
    assert "SPN 110 FMI 0" in texts[-1] and "SPN 100 FMI 1" in texts[-1]
    assert j.describe(0x0CF00400, bytes(8)) == "J1939 PGN 61444 (EEC1 engine speed) from 00"
