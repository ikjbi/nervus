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


def test_a_sensor_value_needs_its_support_bit() -> None:
    from nervus.obd import part_values

    full = bytes([0x01, 0, 0x0D, 0x67, 0x00])  # MAF: only sensor A (bit 0); B's bytes are whatever
    assert part_values(0x66, full) == {"maf_a": 13 / 32, "maf_b": None}
    assert PIDS["maf_b"].value(full) is None
    assert part_values(0x66, bytes([0x00])) == {"maf_a": None, "maf_b": None}  # no sensors at all


def test_a_short_answer_holds_only_the_sensors_that_are_there() -> None:
    from nervus.obd import part_values

    # Kia answers boost with the support byte and the commanded and actual pressure only (5 bytes, not 10)
    assert part_values(0x70, bytes([0x03, 0x0C, 0x80, 0x0D, 0x00])) == {"boost_cmd": 100.0, "boost": 104.0}
    # and the exhaust temperatures with sensor 1 alone; an answer too short for a sensor it has gives None
    egt = part_values(0x78, bytes([0x01, 0x0B, 0x2C]))
    assert egt["egt_b1s1"] == pytest.approx(246.0) and egt["egt_b1s2"] is None
    assert part_values(0x78, bytes([0x01, 0x0B]))["egt_b1s1"] is None


class KiaAdapter:
    """An ELM327 on a car that answers PIDs of sensors shorter than the standard, as a 2016 Kia Ceed diesel does:
    in a request of several PIDs they run into each other."""

    def __init__(self) -> None:
        self.buffer = b""
        self.asked: list[str] = []

    def write(self, data: bytes) -> int:
        cmd = data.decode().strip().upper()
        self.asked.append(cmd)
        alone = {
            "010C": "41 0C 1A F8",
            "010D": "41 0D 32",
            "0166": "41 66 01 00 0D",  # MAF sensor A only
            "0170": "41 70 03 0C 80 0D 00",  # boost: commanded and actual only
            "0178": "00B\r0: 41 78 01 0B 2C 00\r1: 00 00 00 00 00 00 00",  # a full answer, in two frames
        }
        if cmd.startswith("AT") or cmd == "STI":
            reply = "OK" if cmd != "STI" else "?"
        elif cmd in alone:
            reply = alone[cmd]
        elif cmd.startswith("01") and len(cmd) > 4:  # several PIDs: each answered, the sensor PIDs short
            parts = {"0C": "0C 1A F8", "0D": "0D 32", "66": "66 01 00 0D", "70": "70 03", "78": "78 01 90"}
            reply = "41 " + " ".join(parts[cmd[k : k + 2]] for k in range(2, len(cmd), 2) if cmd[k : k + 2] in parts)
        else:
            reply = "NO DATA"
        self.buffer += (reply + "\r\r>").encode()
        return len(data)

    def read_until(self, expected: bytes) -> bytes:
        k = self.buffer.index(expected) + len(expected)
        out, self.buffer = self.buffer[:k], self.buffer[k:]
        return out


def test_a_car_that_answers_sensors_short_is_read_right() -> None:
    adapter = KiaAdapter()
    elm = Elm327(adapter)
    elm.supported = {0x0C, 0x0D, 0x66, 0x70, 0x78}
    names = ["rpm", "speed", "maf_a", "maf_b", "boost_cmd", "boost", "egt_b1s1", "egt_b1s2"]
    got = elm.read_many([PIDS[n] for n in names])
    assert got["rpm"] == 1726.0 and got["speed"] == 50.0
    assert got["maf_a"] == 13 / 32 and got["maf_b"] is None
    assert got["boost_cmd"] == 100.0 and got["boost"] == 104.0
    assert got["egt_b1s1"] == pytest.approx(246.0) and got["egt_b1s2"] is None
    several = [c for c in adapter.asked if c.startswith("01") and len(c) > 4]
    assert several == ["010C0D"]  # the sensor PIDs were asked alone, each once
    assert adapter.asked.count("0170") == 1


def test_the_simulated_car_says_which_sensors_it_has() -> None:
    ecu = SimulatedEcu()
    ecu.values = {"maf_a": 20.0}
    data = ecu._pid_data(0x66)
    assert data is not None and data[0] == 0x01 and PIDS["maf_b"].value(data) is None


# What a 2016 Kia Ceed 1.6 CRDi answers, asked for each PID alone (warm, idling)
KIA_CEED = {
    "0110": "41 10 04 AD", "0166": "41 66 00 01 7D", "0170": "41 70 00", "0171": "41 71 00",
    "0178": "41 78 01 90", "017A": "41 7A 00 00 BE", "017F": "41 7F 00", "0183": "41 83 00",
}  # fmt: skip


class KiaCeed(KiaAdapter):
    def write(self, data: bytes) -> int:
        cmd = data.decode().strip().upper()
        self.asked.append(cmd)
        self.buffer += (KIA_CEED.get(cmd, "OK" if cmd.startswith("AT") else "NO DATA") + "\r\r>").encode()
        return len(data)


def test_a_support_byte_of_0_with_data_holds_the_first_sensors() -> None:
    from nervus.obd import part_values

    assert part_values(0x66, bytes.fromhex("00017D")) == {"maf_a": 0x17D / 32, "maf_b": None}  # = the MAF, 11.9 g/s
    dpf = part_values(0x7A, bytes.fromhex("0000BE"))
    assert dpf["dpf_dp_b1"] == pytest.approx(1.9) and dpf["dpf_inlet_pressure_b1"] is None
    assert set(part_values(0x70, bytes([0])).values()) == {None}  # only the support byte: nothing


def test_the_values_a_car_announces_but_answers_empty_are_found() -> None:
    elm = Elm327(KiaCeed())
    elm.supported = {int(k[2:], 16) for k in KIA_CEED}
    empty = elm._empty_sensors()
    assert {"boost", "boost_cmd", "vgt", "egt_b1s1", "engine_run_time", "nox_b1s1", "maf_b"} <= empty
    assert not {"maf_a", "dpf_dp_b1", "maf"} & empty
    got = elm.read_many([PIDS[n] for n in ("maf", "maf_a", "dpf_dp_b1", "boost", "egt_b1s1")])
    assert got["maf"] == pytest.approx(11.97) and got["dpf_dp_b1"] == pytest.approx(1.9)
    assert got["boost"] is None and got["egt_b1s1"] is None  # 01 90: one byte short of a temperature
