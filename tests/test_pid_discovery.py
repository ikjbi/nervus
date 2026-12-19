"""Finding manufacturer PIDs with only an OBD adapter (nervus.pid_discovery) and keeping them in a car profile."""

import numpy as np
import pytest

from nervus.car_file import CarFile
from nervus.obd import PIDS, Elm327
from nervus.obd_sim import SimulatedEcu
from nervus.pid_discovery import changes, match, record_drive, scan


def _made_up_car() -> SimulatedEcu:
    """An engine ECU with manufacturer identifiers in made-up layouts (no real car's)."""
    car = SimulatedEcu({"rpm": 800.0, "speed": 0.0, "coolant_temp": 20.0, "boost": 101.0, "gear": 1.0})
    car.identifiers[0x0101] = lambda v: bytes([0x5A, round(v["coolant_temp"]) + 40, round(v["coolant_temp"]) + 45, 7])
    car.identifiers[0x1310] = lambda v: round(v["rpm"] * 4).to_bytes(2, "big") + bytes([int(v["gear"])])
    car.identifiers[0x2005] = lambda v: round(v["boost"] * 10).to_bytes(2, "little") + bytes(2)
    car.identifiers[0x2010] = bytes([1, 2, 3, 4])  # a constant (a part number): answers, follows nothing
    return car


def test_scan_finds_what_answers_and_sends_only_reads() -> None:
    car = _made_up_car()
    elm = Elm327(car)
    elm.initialize()
    seen = []
    found = scan(elm, "7E0", 0x22, [(0x0100, 0x0102), (0x1310, 0x1310), (0x2000, 0x2012)],
                 progress=lambda f, n: seen.append((f, n)))  # fmt: skip
    assert [f.identifier for f in found] == [0x0101, 0x1310, 0x2005, 0x2010]
    assert found[0].label == "22 0101 @7E0" and found[0].data[0] == 0x5A
    assert seen[-1] == (1.0, 4)
    sent = {r[0] for r, _a in car.log}
    assert sent <= {0x01, 0x09, 0x22}, "nothing but reads"
    with pytest.raises(ValueError, match="only the read services"):
        scan(elm, "7E0", 0x2E)


def test_a_drive_tells_what_the_bytes_are_and_a_change_finds_the_gear() -> None:
    car = _made_up_car()
    elm = Elm327(car)
    elm.initialize()
    found = scan(elm, "7E0", 0x22, [(0x0101, 0x0101), (0x1310, 0x1310), (0x2005, 0x2005), (0x2010, 0x2010)])
    t = {"now": 0.0}

    def clock() -> float:
        return t["now"]

    def sweep(at: float) -> None:  # the car warms up (until 9 s), revs and builds boost; the gear changes at 20 s
        t["now"] += 0.5
        k = t["now"]
        car.values.update(coolant_temp=20.0 + 1.5 * min(k, 9.0), rpm=800.0 + 600.0 * (1 + np.sin(k / 3)),
                          boost=101.0 + 40.0 * (1 + np.cos(k / 4)), gear=1.0 if k < 20 else 2.0)  # fmt: skip

    standard = [PIDS["rpm"], PIDS["coolant_temp"], PIDS["boost"]]
    drive = record_drive(elm, found, standard, duration=30.0, clock=clock, on_sweep=sweep)
    best = {(s.found.identifier, s.reference): s for s in match(drive)}
    coolant = best[(0x0101, "coolant_temp")]
    assert coolant.formula in ("B-40", "C-45") and coolant.fit.r2 > 0.99
    rpm = best[(0x1310, "rpm")]
    assert rpm.formula == "(A*256+B)*0.25" and rpm.unit == "rpm"
    boost = best[(0x2005, "boost")]
    assert boost.formula == "(B*256+A)*0.1"
    assert not any(s.found.identifier == 0x2010 for s in match(drive)), "a constant follows nothing"
    pid = rpm.custom_pid("kia_rpm_check")
    assert (pid.request, pid.header) == ("221310", "7E0")
    assert pid.decode((2000 * 4).to_bytes(2, "big") + b"\x03") == pytest.approx(2000.0)

    gear = changes(drive, quiet=(10.0, 19.5), action=(19.5, 25.0))
    assert gear and gear[0][0].identifier == 0x1310 and gear[0][1].bit // 8 == 2, [(f.label, c.label) for f, c in gear]


def test_a_car_profile_keeps_both_halves(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.car import CarProfile
    from nervus.obd_custom import CustomPid

    profile = CarFile(
        "Made-up car 1.6 diesel",
        make="Madeup",
        years="2016",
        car=CarProfile("Made-up car", "diesel", displacement=1.6, mass=1400.0),
    )
    profile.add_pids([CustomPid("oil_temp", 0x22, 0x0101, "C-45", "°C", "7E0")], source="found by the PID finder")
    profile.set_dbc('VERSION ""\n\nBO_ 1001 MSG_3E9: 8 CAR\n SG_ brake_switch : 20|1@1+ (1,0) [0|0] "" Vector__XXX\n',
                    source="CAN Monitor")  # fmt: skip
    path = profile.save(tmp_path / "madeup")
    assert path.suffix == ".nervcar"
    again = CarFile.load(path)
    assert again.summary() == "Made-up car 1.6 diesel: 1 manufacturer PIDs, 1 CAN signals"
    assert again.sources == {"oil_temp": "found by the PID finder", "brake_switch": "CAN Monitor"}
    assert again.pids[0].decode(bytes([0, 0, 135])) == 90.0
    assert again.car.fuel == "diesel" and again.car.displacement == 1.6
    dbc = again.dbc_file()
    assert dbc is not None and "brake_switch" in dbc.read_text()
    other = CarFile("Another", pids=[CustomPid("gear", 0x22, 0x1310, "C", "", "7E1")])
    again.merge(other)
    assert [p.name for p in again.pids] == ["oil_temp", "gear"] and again.sources["gear"] == "from Another"
    with pytest.raises(ValueError, match="not a Nervus car profile"):
        CarFile.from_dict({"format": "something else"})


def test_bytes_past_z_are_named_like_torque_and_saved(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """Service 21 answers are long: byte 27 is AB (it was '\\', which no formula reads), byte 52 is BA."""
    from nervus.can_reverse import Fit
    from nervus.obd_custom import _byte_index, byte_name, compile_formula
    from nervus.pid_discovery import Found, Suggestion

    assert [byte_name(k) for k in (0, 25, 26, 27, 51, 52, 72)] == ["A", "Z", "AA", "AB", "AZ", "BA", "BU"]
    assert all(_byte_index(byte_name(k)) == k for k in range(702))
    data = bytes(range(73))
    found = Found(0x21, 0x04, "7E0", data)
    s = Suggestion(found, "coolant_temp", "°C", Fit(0, False, 27, 8, False, False, 1.0, -53.0, 0.9991))
    assert s.formula == "AB-53" and compile_formula(s.formula)(data) == 27 - 53
    wide = Suggestion(found, "speed", "km/h", Fit(0, False, 60, 16, False, False, 0.01, 0.0, 0.999))
    assert wide.formula == "(BI*256+BJ)*0.01" and compile_formula(wide.formula)(data) == (60 * 256 + 61) * 0.01
    car = CarFile("A car")
    car.add_pids([s.custom_pid("coolant_temp_4"), wide.custom_pid()], source="found")
    path = car.save(tmp_path / "car.nervcar")
    assert [p.formula for p in CarFile.load(path).pids] == ["AB-53", "(BI*256+BJ)*0.01"]


def test_a_drive_is_kept_and_opened_again(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.pid_discovery import Drive, Found, load_drive, save_drive

    found = Found(0x21, 0x01, "7E0", bytes(range(40)))
    t = np.linspace(0.0, 10.0, 21)
    drive = Drive(frames=[(float(k), found.key, False, bytes([k % 256]) * 40) for k in range(20)],
                  references={"coolant_temp": (t, 20.0 + t, "°C")}, found={found.key: found})  # fmt: skip
    path = save_drive(drive, tmp_path / "drive", {"quiet": (1.0, 6.0), "action": (6.0, 11.0)})
    assert path.suffix == ".nervdrive"
    again, marks = load_drive(path)
    assert again.frames == drive.frames and again.found == drive.found
    assert np.allclose(again.references["coolant_temp"][1], 20.0 + t) and again.references["coolant_temp"][2] == "°C"
    assert marks == {"quiet": (1.0, 6.0), "action": (6.0, 11.0)}
    (tmp_path / "not.nervdrive").write_text("{}")
    with pytest.raises(ValueError, match="not a discovery drive"):
        load_drive(tmp_path / "not.nervdrive")


def test_answers_that_never_change_are_read_less_often() -> None:
    """A part number is read every tenth sweep after the first five; one that starts to change is read every sweep
    again, so the answers with live values are read more often."""
    from nervus.pid_discovery import Found

    sweeps = {"n": 0}

    class Client:
        def read_identifier(self, service: int, identifier: int, header: str) -> bytes:
            if identifier == 1:
                return bytes([sweeps["n"] % 256])  # a live value
            if identifier == 2:
                return b"PART"
            return bytes([sweeps["n"] >= 20])  # waits for something, then changes

    found = [Found(0x21, k, "7E0", b"") for k in (1, 2, 3)]
    t = {"now": 0.0}

    def sweep(_at: float) -> None:
        sweeps["n"] += 1
        t["now"] += 1.0

    drive = record_drive(Client(), found, [], duration=40.0, clock=lambda: t["now"], on_sweep=sweep)
    reads = {k: sum(1 for f in drive.frames if f[1] == found[k - 1].key) for k in (1, 2, 3)}
    assert reads[1] == 40
    assert reads[2] == 5 + 3, "the first five sweeps, then every tenth (10, 20, 30)"
    assert reads[3] > 25, "read every sweep again once it changed"


def test_a_fast_value_is_matched_at_its_steady_moments() -> None:
    """Engine speed read every 4 s beside an answer read 2 s later: while it changes quickly the two disagree, so
    only the moments it holds still tell the formula."""
    from nervus.pid_discovery import Drive, Found

    found = Found(0x21, 0x02, "7E0", bytes(4))
    rng = np.random.default_rng(1)
    levels = np.round(rng.uniform(800.0, 2500.0, 40) * 4) / 4

    def rpm(t: float) -> float:
        segment = int(t // 40)
        busy = segment % 2 == 1  # every other 40 s: on the move
        return float(levels[segment] + (600.0 * np.sin(2 * np.pi * t / 2.7) if busy else 0.0))

    ref_t = np.arange(0.0, 1600.0, 4.0)
    frames = [(t + 2.0, found.key, False, round(rpm(t + 2.0) * 4).to_bytes(2, "big") + bytes(2)) for t in ref_t]
    drive = Drive(frames=frames, references={"rpm": (ref_t, np.array([rpm(t) for t in ref_t]), "rpm")},
                  found={found.key: found})  # fmt: skip
    from nervus.can_reverse import fit_signal

    assert fit_signal(drive.frames, found.key, *drive.references["rpm"][:2], top=1)[0].r2 < 0.98
    (s,) = match(drive)
    assert s.steady and s.formula == "(A*256+B)*0.25" and s.fit.r2 > 0.999
    assert "when steady" in s.describe()


def test_a_small_factor_keeps_its_digits() -> None:
    from nervus.can_reverse import Fit
    from nervus.pid_discovery import Found, Suggestion

    found = Found(0x21, 0x01, "7E0", bytes(8))
    pedal = Suggestion(found, "pedal_d", "%", Fit(0, False, 4, 16, False, False, 100 / 65535, 0.0, 0.999))
    assert pedal.formula == "(E*256+F)*0.001526"
    temp = Suggestion(found, "coolant_temp", "°C", Fit(0, False, 2, 16, True, False, 1 / 256, -52.0, 0.999))
    assert temp.formula == "(D*256+C)*0.003906-52"
