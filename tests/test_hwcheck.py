import threading
import time

import pytest

from nervus.hwcheck import _main, check_can, check_obd, report
from nervus.obd import Elm327
from nervus.obd_custom import CustomPid
from nervus.obd_sim import CONFIRMED, SimulatedEcu


def test_check_an_obd_adapter() -> None:
    car = SimulatedEcu(
        {"rpm": 2000.0, "speed": 50.0, "coolant_temp": 85.0}, {"P0171": CONFIRMED}, vin="WVWZZZ1KZAW123456"
    )
    car.identifiers = {0x1310: bytes([130])}
    lines: list[str] = []
    steps = check_obd(Elm327(car), [CustomPid("oil", 0x22, 0x1310, "A-40", "°C", "7E0"),
                                    CustomPid("none", 0x22, 0x9999, "A")], samples=3, say=lines.append)  # fmt: skip
    names = [s.name for s in steps]
    assert names[:2] == ["Adapter", "Connect to the car"] and "All PIDs at once" in names
    assert all(s.ok for s in steps[:-1]) and not steps[-1].ok  # the unknown manufacturer PID
    text = report("check", "simulated", steps)
    assert "WVWZZZ" not in text and "P0171" not in text  # nothing that identifies the car
    assert "stored: 1" in text and "oil" in text and "90 °C" in text and len(lines) == len(steps)


class _NoCar:
    """An adapter with nothing behind it: every request gets NO DATA."""

    def write(self, data: bytes) -> int:
        return len(data)

    def read_until(self, expected: bytes = b">") -> bytes:
        return b"NO DATA\r\r>"


def test_check_without_a_car() -> None:
    steps = check_obd(Elm327(_NoCar()), samples=2)
    assert [s.ok for s in steps][-1] is False and "no answer from the car" in steps[-1].detail


def test_check_a_can_bus(tmp_path) -> None:  # type: ignore[no-untyped-def]
    can = pytest.importorskip("can")
    stop = threading.Event()

    def traffic() -> None:
        with can.Bus(interface="virtual", channel="hwcheck") as car:
            while not stop.is_set():
                car.send(can.Message(arbitration_id=0x100, data=bytes(8), is_extended_id=False))
                time.sleep(0.01)

    t = threading.Thread(target=traffic, daemon=True)
    with can.Bus(interface="virtual", channel="hwcheck") as bus:
        t.start()
        steps = check_can(bus, seconds=0.5)
    stop.set()
    t.join()
    assert steps[0].ok and "identifiers" in steps[0].detail and "100 every" in steps[1].detail
    out = tmp_path / "r.md"
    assert (
        _main(["can", "--interface", "virtual", "--channel", "hwcheck_empty", "--seconds", "0.2", "--out", str(out)])
        == 1
    )
    assert "no frames" in out.read_text()
