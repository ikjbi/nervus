import pytest

can = pytest.importorskip("can")

from nervus.ccp import CcpError, CcpMaster, CcpSlave  # noqa: E402
from nervus.datasets import MemoryImage  # noqa: E402


def key(seed: bytes) -> bytes:
    return bytes(b ^ 0xA5 for b in seed)


@pytest.fixture
def ecu():  # type: ignore[no-untyped-def]
    ecu_bus = can.Bus(interface="virtual", channel="ccp_test")
    tool_bus = can.Bus(interface="virtual", channel="ccp_test")
    memory = MemoryImage([(0x4000, bytes(range(32)))])
    slave = CcpSlave(ecu_bus, memory, station=0x0002, seed_key=key)
    yield tool_bus, memory
    slave.close()
    ecu_bus.shutdown()
    tool_bus.shutdown()


def test_read_and_write_over_ccp(ecu) -> None:  # type: ignore[no-untyped-def]
    bus, memory = ecu
    master = CcpMaster(bus, station=0x0002)
    info = master.connect()
    assert info["version"] == 21
    assert master.upload(0x4000, 12) == bytes(range(12))
    with pytest.raises(CcpError, match="access denied"):
        master.download(0x4004, b"\x99")
    master.unlock(key)
    master.download(0x4004, bytes([0xAA] * 7))
    assert memory.read(0x4004, 7) == bytes([0xAA] * 7) and master.upload(0x4003, 3) == b"\x03\xaa\xaa"
    with pytest.raises(CcpError, match="out of range"):
        master.upload(0x9000, 2)
    master.disconnect()


def test_other_stations_stay_silent(ecu) -> None:  # type: ignore[no-untyped-def]
    bus, _memory = ecu
    with pytest.raises(CcpError, match="no answer"):
        CcpMaster(bus, station=0x0001, timeout=0.2).connect()


def test_daq_lists_over_ccp(ecu) -> None:  # type: ignore[no-untyped-def]
    import struct
    import time

    from nervus.xcp import DaqSignal

    bus, memory = ecu
    master = CcpMaster(bus, station=0x0002)
    master.connect()
    master.unlock(key)

    def u16(raw: bytes) -> float:
        return float(struct.unpack(">H", raw)[0])

    def u32(raw: bytes) -> float:
        return float(struct.unpack(">I", raw)[0])

    fast = [DaqSignal("a", 0x4000, 2, u16), DaqSignal("b", 0x4002, 4, u32), DaqSignal("c", 0x4006, 2, u16)]
    slow = [DaqSignal("d", 0x4010, 1, lambda r: float(r[0]))]
    master.start_daq_lists([(fast, 0, 1), (slow, 0, 5)])  # a and b fill one packet, c the next; d every 5th
    time.sleep(0.3)
    memory.write(0x4000, b"\x12\x34")  # the ECU's value changes while it is measured
    time.sleep(0.2)
    got = master.read_daq(0.05)
    assert set(got) == {"a", "b", "c", "d"}
    assert got["b"][0][1] == float(0x02030405) and got["c"][0][1] == float(0x0607)
    assert got["a"][0][1] == float(0x0001) and got["a"][-1][1] == float(0x1234)
    assert 3 * len(got["d"]) < len(got["a"])  # the slow list is sent less often
    assert master.upload(0x4010, 1) == b"\x10"  # commands still work while DAQ runs
    assert master.read_daq(0.05)  # and the DAQ packets meanwhile were kept
    master.stop_daq()
    time.sleep(0.05)
    master.read_daq(0.05)
    assert master.read_daq(0.1) == {}
    with pytest.raises(ValueError, match="do not fit"):
        master.start_daq_lists([([DaqSignal("x", 0x4000, 8, u32)], 0, 1)])
    many = [DaqSignal(f"v{k}", 0x4000 + k, 4, u32) for k in range(10)]  # 10 packets: the ECU offers 8
    with pytest.raises(ValueError, match="the ECU offers 8"):
        master.start_daq_lists([(many, 0, 1)])
