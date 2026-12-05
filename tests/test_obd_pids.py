"""The complete table of standard OBD-II values (SAE J1979, mode 01)."""

import numpy as np
import pytest

from nervus.obd import ALL_BY_NUMBER, PIDS, STANDARD_PIDS, Elm327, record
from nervus.obd_sim import SimulatedEcu


def test_the_table_covers_the_standard() -> None:
    assert len(PIDS) > 140 and len(ALL_BY_NUMBER) > 100
    assert len({p.name for p in STANDARD_PIDS}) == len(STANDARD_PIDS)  # every name once
    for number, parts in ALL_BY_NUMBER.items():
        assert len({p.n_bytes for p in parts}) == 1, f"{number:02X}: one answer length"
        for p in parts:
            assert p.start + (p.width or p.n_bytes) <= p.n_bytes, p.name


@pytest.mark.parametrize("pid", STANDARD_PIDS, ids=[p.name for p in STANDARD_PIDS])
def test_every_value_decodes_what_was_encoded(pid) -> None:  # type: ignore[no-untyped-def]
    width = pid.width or pid.n_bytes
    raw = (256**width - 1) // 3  # a raw number inside the range (also for signed values)
    value = raw * pid.scale + pid.offset
    assert pid.decode(pid.encode(value)) == pytest.approx(value, abs=abs(pid.scale))


@pytest.mark.parametrize(("name", "data", "value"), [
    ("fuel_rail_pressure", bytes([0x01, 0x2C]), 3000.0),  # 300 · 10 kPa: 30 MPa, a diesel at load
    ("boost", bytes([0x1F, 0, 0, 0x10, 0x00, 0, 0, 0, 0, 0]), 128.0),  # 4096 / 32 kPa absolute
    ("boost_cmd", bytes([0x1F, 0x0F, 0xA0, 0, 0, 0, 0, 0, 0, 0]), 125.0),
    ("egt_b1s1", bytes([0x0F, 0x1F, 0x40, 0, 0, 0, 0, 0, 0]), 760.0),  # 8000 / 10 - 40 °C
    ("torque_actual", bytes([0xAF]), 50.0),  # 175 - 125 %
    ("evap_pressure", bytes([0xFF, 0x9C]), -25.0),  # signed: -100 / 4 Pa
    ("odometer", bytes([0x00, 0x01, 0xE2, 0x40]), 12345.6),
    ("lambda_o2s1_c", bytes([0x80, 0x00, 0x80, 0x00]), 1.0),
    ("o2s1_current", bytes([0x80, 0x00, 0x80, 0x00]), 0.0),
])  # fmt: skip
def test_known_answers(name: str, data: bytes, value: float) -> None:
    assert PIDS[name].decode(data) == pytest.approx(value)


def test_a_diesel_reports_its_air_path_and_exhaust() -> None:
    """A simulated diesel: the recorder reads values that share a PID (the boost target and the actual) from
    one answer, and asks each PID once."""
    car = SimulatedEcu({"rpm": 2000.0, "speed": 80.0, "boost_cmd": 180.0, "boost": 175.0, "egt_b1s1": 420.0,
                        "egt_b1s2": 380.0, "fuel_rail_pressure": 90000.0, "dpf_dp_b1": 4.5, "torque_actual": 60.0})  # fmt: skip
    elm = Elm327(car)
    supported = elm.initialize()
    assert {0x70, 0x78, 0x23, 0x7A, 0x62} <= supported
    names = ["rpm", "boost_cmd", "boost", "egt_b1s1", "egt_b1s2", "fuel_rail_pressure", "dpf_dp_b1", "torque_actual"]
    clock = iter(np.arange(0, 10, 0.5))
    res = record(elm, names, duration=1.0, clock=lambda: next(clock), sleep=lambda s: None)
    got = {n: float(np.ravel(res[n])[0]) for n in names}
    assert got["boost_cmd"] == pytest.approx(180.0) and got["boost"] == pytest.approx(175.0)
    assert got["egt_b1s1"] == pytest.approx(420.0) and got["egt_b1s2"] == pytest.approx(380.0)
    assert got["fuel_rail_pressure"] == pytest.approx(90000.0) and got["dpf_dp_b1"] == pytest.approx(4.5)
    sent = [r for r, _a in car.log if r[:1] == b"\x01" and len(r) > 2]
    assert all(len(set(r[1:])) == len(r) - 1 for r in sent), "a PID asked twice in one request"
