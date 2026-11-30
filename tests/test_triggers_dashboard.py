"""Recording triggers and dashboards (the parts without a GUI)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from nervus.dashboard import ALARM, NORMAL, WARNING, Dashboard, Instrument, suggest, suggest_dashboard
from nervus.inspector_project import evaluate
from nervus.obd import Elm327, record
from nervus.obd_sim import SimulatedEcu
from nervus.triggers import Trigger, TriggerGate, holds


def test_and_or_not_in_expressions() -> None:
    t = np.arange(4.0)
    x = {"a": np.array([0.0, 1.0, 2.0, np.nan]), "b": np.array([1.0, 1.0, 0.0, 1.0])}
    assert evaluate("a > 0 and b > 0", t, x.get).tolist() == [0, 1, 0, 0]
    assert evaluate("a > 1 or b > 0", t, x.get).tolist() == [1, 1, 1, 1]
    assert evaluate("not b", t, x.get).tolist() == [0, 0, 1, 0]


def test_a_gate_keeps_the_lead_up_and_stops_after() -> None:
    gate = TriggerGate(Trigger(start="rpm > 3000", stop="rpm < 1000", before=1.0, after=0.5))
    kept = []
    for k in range(60):
        t = k * 0.1
        rpm = 2000 + 500 * t if t < 3 else 2000 - 1000 * (t - 3)  # over 3000 from t = 2, under 1000 from t = 4
        kept += gate.feed(t, {"rpm": rpm})
        if gate.done:
            break
    times = [round(t, 1) for t, _v in kept]
    assert times[0] == 1.1 and gate.started == pytest.approx(2.1)  # the second before the start
    assert gate.stopped == pytest.approx(4.1) and times[-1] == 4.6  # and half a second after the stop
    assert times == sorted(times) and len(times) == len(set(times))
    assert gate.feed(9.0, {"rpm": 5000}) == []


def test_trigger_checks_its_names_and_describes_itself() -> None:
    Trigger("rpm > 3000 and {speed} > 5").check(["rpm", "speed"])
    with pytest.raises(ValueError, match=r"start condition.*rpm2"):
        Trigger("rpm2 > 1").check(["rpm"])
    with pytest.raises(ValueError, match="stop condition"):
        Trigger(stop="rpm >").check(["rpm"])
    assert not Trigger().active and TriggerGate().state == "recording"
    assert Trigger("rpm > 1", "rpm < 1", 2, 0).describe() == "starts when rpm > 1 (with 2 s before), stops when rpm < 1"
    assert Trigger.from_dict(Trigger("a > 1", "", 1.5).to_dict()) == Trigger("a > 1", "", 1.5)
    assert not holds("rpm > 1", 0, {}) and holds("rpm > 1", 0, {"rpm": 2})


def test_record_from_a_car_with_a_trigger() -> None:
    car = SimulatedEcu({"rpm": 800.0, "speed": 0.0})
    clock = [0.0]

    def sleep(dt: float) -> None:
        clock[0] += 0.1
        x = clock[0]
        car.update({"rpm": 800 + 1000 * x if x < 4 else 800, "speed": 10 * x})

    seen = []
    res = record(Elm327(car), ["rpm", "speed"], 0, 0.1, clock=lambda: clock[0], sleep=sleep,
                 on_sample=lambda t, v: seen.append(t), trigger=Trigger("rpm > 3000", "rpm < 1000", before=0.5))  # fmt: skip
    assert res.t[0] == 0.0 and res["rpm"][0] < 3000 and res["rpm"].max() > 3000 and res["rpm"][-1] < 1000
    assert len(seen) > len(res.t)  # the live view saw the samples before the lead-up too
    assert res.start_of_day is not None
    with pytest.raises(ValueError, match="oil"):
        record(Elm327(car), ["rpm"], 0.2, 0.1, clock=lambda: clock[0], sleep=sleep, trigger=Trigger("oil > 1"))


def test_instruments_and_dashboards(tmp_path: Path) -> None:
    rpm = suggest("rpm", "rpm")
    assert (rpm.kind, rpm.hi, rpm.level(5000), rpm.level(6000), rpm.level(7000)) == (
        "gauge",
        7000,
        NORMAL,
        WARNING,
        ALARM,
    )
    volts = suggest("module_voltage", "V")
    assert (volts.level(14.0), volts.level(11.5), volts.level(10.5)) == (NORMAL, WARNING, ALARM)  # downward
    assert suggest("coolant_temp", "°C").kind == "bar" and suggest("stft_b1", "%").lo == -25
    assert suggest("ECU_B.x", "", lo=-5, hi=5).lo == -5 and suggest("x").kind == "number"
    state = Instrument("mode", "state", states={0: "off", 1: "idle"})
    assert (state.text(1), state.text(7), state.text(float("nan"))) == ("idle", "7", "–")
    assert Instrument("lamp", "lamp").text(1) == "on" and rpm.fraction(3500) == 0.5 and rpm.fraction(9999) == 1
    dash = suggest_dashboard([("rpm", "rpm"), ("speed", "km/h")], "Drive")
    dash.instruments.append(state)
    path = dash.save(tmp_path / "drive")
    assert path.suffix == ".nervdash" and Dashboard.load(path) == dash
    assert dash.signals() == ["rpm", "speed", "mode"]
    (tmp_path / "bad.nervdash").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="not a Nervus dashboard"):
        Dashboard.load(tmp_path / "bad.nervdash")


def test_an_experiment_file_keeps_paths_relative(tmp_path: Path) -> None:
    from nervus.experiment import Experiment

    (tmp_path / "ecu").mkdir()
    a2l = tmp_path / "ecu" / "engine.a2l"
    exp = Experiment("XCP on UDP", "", "10.0.0.2:5555", str(a2l), str(tmp_path / "key.py"), ["nEng"], "Kp",
                     suggest_dashboard([("nEng", "rpm")]), Trigger("nEng > 3000", before=1.0))  # fmt: skip
    path = exp.save(tmp_path / "bench")
    text = path.read_text(encoding="utf-8")
    assert path.suffix == ".nervexp" and '"a2l": "ecu/engine.a2l"' in text and '"seed_key": "key.py"' in text
    moved = tmp_path / "moved"
    moved.mkdir()
    (moved / "bench.nervexp").write_text(text, encoding="utf-8")
    again = Experiment.load(moved / "bench.nervexp")
    assert again.a2l == str((moved / "ecu" / "engine.a2l").resolve()) and again.measurements == ["nEng"]
    assert again.dashboard == exp.dashboard and again.trigger == exp.trigger and again.characteristic == "Kp"
    with pytest.raises(ValueError, match="not a Nervus experiment"):
        Experiment.from_dict({"format": "other"})
