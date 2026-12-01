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
