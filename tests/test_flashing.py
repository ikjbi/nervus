import pytest

from nervus.datasets import MemoryImage
from nervus.flashing import FlashHistory, flash_safely, identification, image_crc
from nervus.uds import DirectTransport, UdsClient, UdsError, UdsServer


def key(seed: bytes) -> bytes:
    return bytes(b ^ 0x5A for b in seed)


def _ecu(version: str = "1.0") -> tuple[UdsServer, MemoryImage]:
    flash = MemoryImage([(0x8000, b"old!" * 2048)])
    srv = UdsServer(flash_memory=flash, seed_key=key,
                    dids={0xF187: b"PART-123", 0xF189: version.encode(), 0xF18C: b"SN42"})  # fmt: skip
    return srv, flash


class _FailOnce(DirectTransport):
    """The link drops during the third block of the first download."""

    def __init__(self, server: UdsServer) -> None:
        super().__init__(server)
        self.failed = False

    def request(self, payload: bytes, timeout: float) -> bytes | None:
        if not self.failed and payload[:2] == bytes([0x36, 3]):
            self.failed = True
            raise OSError("CAN adapter unplugged")
        return super().request(payload, timeout)


def test_a_safe_flash_logs_and_keeps_the_old_software(tmp_path) -> None:  # type: ignore[no-untyped-def]
    srv, flash = _ecu()
    history = FlashHistory(tmp_path / "history")
    new = MemoryImage([(0x8000, b"new!" * 2048)])
    client = UdsClient(DirectTransport(srv))
    assert identification(client) == {"part number": "PART-123", "software version": "1.0", "serial number": "SN42"}
    result = flash_safely(client, new, history, key, name="v2")
    assert result.ok and flash.read(0x8000, 4) == b"new!"
    assert result.backup is not None and MemoryImage.load(result.backup).read(0x8000, 4) == b"old!"
    log = history.entries()
    assert log[-1]["result"] == "ok" and log[-1]["crc"] == image_crc(new) and log[-1]["ecu"] == "SN42"
    assert history.last_good("SN42").name.endswith("-v2.hex")


def test_a_failed_flash_puts_the_old_software_back(tmp_path) -> None:  # type: ignore[no-untyped-def]
    srv, flash = _ecu()
    history = FlashHistory(tmp_path)
    client = UdsClient(_FailOnce(srv))
    result = flash_safely(client, MemoryImage([(0x8000, b"new!" * 2048)]), history, key)
    assert not result.ok and result.restored and "flashed back" in result.message
    assert flash.read(0x8000, 8192) == b"old!" * 2048
    assert history.entries()[-1]["result"] == "restored"


def test_without_a_backup_the_history_says_what_worked(tmp_path) -> None:  # type: ignore[no-untyped-def]
    srv, _flash = _ecu()
    history = FlashHistory(tmp_path)
    assert flash_safely(UdsClient(DirectTransport(srv)), MemoryImage([(0x8000, b"good" * 2048)]), history, key,
                        name="good").ok  # fmt: skip

    class Both(_FailOnce):
        def request(self, payload: bytes, timeout: float) -> bytes | None:
            if payload[0] == 0x23:
                return bytes([0x7F, 0x23, 0x11])
            return super().request(payload, timeout)

    failing = UdsClient(Both(srv))
    result = flash_safely(failing, MemoryImage([(0x8000, b"bad!" * 2048)]), history, key)
    assert not result.ok and not result.restored and result.backup is None
    assert "the last image that worked is" in result.message and "good" in result.message
    fresh, _ = _ecu()
    with pytest.raises(UdsError, match="not supported in active session"):  # reading memory: not by default
        UdsClient(DirectTransport(fresh)).read_memory(0x8000, 4)


def test_flashing_from_the_command_line(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    can = pytest.importorskip("can")
    from nervus.uds import _main, serve_can

    flash = MemoryImage([(0x0, b"\x00" * 2048)])
    ecu_bus = can.Bus(interface="virtual", channel="flash_cli")
    stop = serve_can(UdsServer(flash_memory=flash, dids={0xF18C: b"SN7"}), ecu_bus)
    try:
        MemoryImage([(0x0, b"cli!" * 64)]).save(tmp_path / "app.hex")
        args = ["--interface", "virtual", "--channel", "flash_cli", "flash", str(tmp_path / "app.hex"),
                "--history", str(tmp_path / "history")]  # fmt: skip
        assert _main(args) == 0
    finally:
        stop()
        ecu_bus.shutdown()
    out = capsys.readouterr().out
    assert "flashed (" in out and "the software from before" in out and flash.read(0, 4) == b"cli!"
    assert FlashHistory(tmp_path / "history").entries()[-1]["ecu"] == "SN7"


def test_flashing_a_container_from_the_command_line(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    can = pytest.importorskip("can")
    from nervus.examples import examples_dir
    from nervus.uds import _main, serve_can

    container = str(examples_dir() / "data" / "ecu_tuned.odx-f")
    flash = MemoryImage([(0x80000, b"\x00" * 1024)])
    ecu_bus = can.Bus(interface="virtual", channel="flash_odx")
    stop = serve_can(UdsServer(flash_memory=flash, dids={0xF187: b"NV-0001"}), ecu_bus)
    base = ["--interface", "virtual", "--channel", "flash_odx", "flash", container, "--history", str(tmp_path)]
    try:
        assert _main(base) == 2 and "choose one with --session" in capsys.readouterr().out
        assert _main([*base, "--session", "Application"]) == 1
        assert "compressed or encrypted" in capsys.readouterr().out
        assert _main([*base, "--session", "Calibration"]) == 0
        assert "CRC-32 0x80000-0x803FF: matches" in capsys.readouterr().out
    finally:
        stop()
        ecu_bus.shutdown()
    tuned = MemoryImage.load(examples_dir() / "data" / "ecu_tuned.s19")
    assert flash.read(0x80000, 1024) == tuned.read(0x80000, 1024)
    other = MemoryImage([(0x80000, b"\x00" * 1024)])
    ecu_bus = can.Bus(interface="virtual", channel="flash_odx2")
    stop = serve_can(UdsServer(flash_memory=other, dids={0xF187: b"XX-9"}), ecu_bus)
    try:
        args = ["--interface", "virtual", "--channel", "flash_odx2", "flash", container, "--session", "Calibration",
                "--history", str(tmp_path)]  # fmt: skip
        assert _main(args) == 1 and "which the ECU does not report: not flashed" in capsys.readouterr().out
    finally:
        stop()
        ecu_bus.shutdown()
    assert other.read(0x80000, 4) == b"\x00" * 4
