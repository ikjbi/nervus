"""Data Inspector projects: names, plots and the file (without the GUI)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from nervus.inspector_project import (
    InspectorProject,
    Plot,
    RefLine,
    Source,
    Zone,
    clashes,
    evaluate,
    expression_names,
    replace_names,
)


def test_replace_names() -> None:
    names = ["Motor RPM", "Motor RPM x1000", "Hastighet (GPS)"]
    assert replace_names(names, "motor", "Engine") == {"Motor RPM": "Engine RPM", "Motor RPM x1000": "Engine RPM x1000"}
    assert replace_names(names, "motor", "Engine", match_case=True) == {}
    assert replace_names(names, r"(.*) \(GPS\)", r"GPS \1", regex=True) == {"Hastighet (GPS)": "GPS Hastighet"}
    assert replace_names(names, "(GPS)", r"[\1]") == {"Hastighet (GPS)": r"Hastighet [\1]"}  # plain text
    assert replace_names(names, "", "x") == {}
    with pytest.raises(re.error):
        replace_names(names, "([", "", regex=True)
    assert clashes(names, {"Motor RPM": "n", "Motor RPM x1000": "n"}) == ["n"]


def test_renames_follow_into_the_plots() -> None:
    p = InspectorProject(plots=[Plot(["Motor RPM"]), Plot(["Speed"])])
    p.rename("log.csv", "Motor RPM", "Engine speed")
    assert p.plots[0].signals == ["Engine speed"] and p.shown_name("log.csv", "Motor RPM") == "Engine speed"
    assert p.original_name("log.csv", "Engine speed") == "Motor RPM"
    p.rename("log.csv", "Motor RPM", "n")  # renamed again: from the file's name
    assert p.renames == {"log.csv": {"Motor RPM": "n"}} and p.plots[0].signals == ["n"]
    p.reset_names()
    assert p.renames == {} and p.plots[0].signals == ["Motor RPM"]


def test_layouts() -> None:
    p = InspectorProject(
        plots=[Plot(["a", "b"], lines=[RefLine(True, 2.0, "event"), RefLine(False, 5.0)]), Plot(["c"])],
        lines=[RefLine(True, 9.0, "everywhere")],
    )
    p.split()
    assert [q.signals for q in p.plots] == [["a"], ["b"], ["c"]]
    assert [len(q.lines) for q in p.plots] == [2, 0, 0]  # a plot's own lines go with its first signal
    assert len(p.lines) == 1  # a line of every plot is kept once
    p.group({"a": "rpm", "b": "km/h", "c": "rpm"})
    assert [(q.signals, q.ylabel) for q in p.plots] == [(["a", "c"], "rpm"), (["b"], "km/h")]
    p.one_plot()
    assert [q.signals for q in p.plots] == [["a", "c", "b"]]
    p.add_signal("d", 1)  # a new plot
    p.add_signal("a", 1)  # moved
    assert [q.signals for q in p.plots] == [["c", "b"], ["d", "a"]]
    p.remove_signal("d")
    p.remove_signal("a")  # its plot is left empty: removed
    assert [q.signals for q in p.plots] == [["c", "b"]]


def test_rearranging_never_copies_or_drops_lines() -> None:
    """Split, One plot and By unit used to copy a time line into every plot again and again, and By unit dropped
    the horizontal lines, the titles and the y ranges."""
    p = InspectorProject(plots=[Plot(["a"], "Engine", ymin=0, ymax=7000, lines=[RefLine(False, 5000, "limit")],
                                     zones=[Zone(False, 80, 95, "normal")]), Plot(["b"])],
                         lines=[RefLine(True, 1.0, "event")])  # fmt: skip
    for _ in range(3):
        p.split()
        p.one_plot()
        p.split()
        p.group({"a": "rpm", "b": "km/h"})
    assert len(p.lines) == 1
    assert sum(len(q.lines) for q in p.plots) == 1 and sum(len(q.zones) for q in p.plots) == 1
    engine = p.plots[p.plot_of("a")]
    assert (engine.title, engine.ymin, engine.ymax, engine.lines[0].label) == ("Engine", 0, 7000, "limit")


def test_move_plot_and_remove_items() -> None:
    p = InspectorProject(plots=[Plot(["a"]), Plot(["b"]), Plot(["c"])])
    assert p.move_plot(2, 0) == 0 and [q.signals for q in p.plots] == [["c"], ["a"], ["b"]]
    assert p.move_plot(0, 9) == 2 and [q.signals for q in p.plots] == [["a"], ["b"], ["c"]]
    line = p.add_line(RefLine(True, 3.0))
    zone = p.add_zone(Zone(True, 5.0, 2.0), 1)
    assert (zone.start, zone.end) == (2.0, 5.0) and p.plots[1].zones == [zone]
    assert p.remove_item(line) and p.remove_item(zone) and not p.lines and not p.plots[1].zones
    assert not p.remove_item(line)


def test_version_1_files_keep_time_lines_once(tmp_path: Path) -> None:
    old = {"version": 1, "plots": [
        {"signals": ["a"], "lines": [{"vertical": True, "value": 2.0, "label": "ev"},
                                     {"vertical": False, "value": 5.0, "label": "lim"}]},
        {"signals": ["b"], "lines": [{"vertical": True, "value": 2.0, "label": "ev"}]}]}  # fmt: skip
    f = tmp_path / "old.nervplot"
    f.write_text(json.dumps(old))
    p = InspectorProject.load(f)
    assert [(x.value, x.label) for x in p.lines] == [(2.0, "ev")]
    assert [[x.label for x in q.lines] for q in p.plots] == [["lim"], []]
    f.write_text("{not json")
    with pytest.raises(ValueError, match="not a Data Inspector project"):
        InspectorProject.load(f)


def test_computed_signals() -> None:
    t = np.linspace(0, 10, 101)
    sig = {"Engine RPM": 1000 + 100 * t, "speed": 10 * t}

    def get(n: str) -> np.ndarray | None:
        return sig.get(n)

    assert evaluate("{Engine RPM} / 1000", t, get) == pytest.approx(1 + t / 10)
    assert evaluate("ddt(speed) / 3.6", t, get) == pytest.approx(np.full_like(t, 10 / 3.6))
    assert evaluate("integral(speed)", t, get)[-1] == pytest.approx(500.0)
    assert evaluate("where(speed > 50, 1, 0)", t, get).sum() == 50
    assert evaluate("smooth(speed, 2)", t, get)[50] == pytest.approx(50.0)
    assert evaluate("2 * pi", t, get) == pytest.approx(np.full_like(t, 2 * np.pi))
    assert evaluate("lowpass(speed, 0.001)", t, get)[-1] == pytest.approx(100.0, rel=1e-3)
    assert expression_names("{Engine RPM} / speed + t * pi") == ["Engine RPM", "speed"]
    for bad, msg in (("__import__('os')", "unknown function"), ("speed.real", "not allowed"),
                     ("nothing * 2", "no signal"), ("1 +", "not an expression")):  # fmt: skip
        with pytest.raises(ValueError, match=msg):
            evaluate(bad, t, get)


def test_file_with_relative_paths(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    log = tmp_path / "logs" / "drive.csv"
    log.write_text("t,x\n0,1\n")
    p = InspectorProject([Source("drive.csv", str(log)), Source("other", "/elsewhere/run.nervres")], ["drive.csv"],
                         {"drive.csv": {"x": "Speed"}}, [Plot(["Speed"], "Drive", "km/h", 0, 100, [RefLine(False, 50, "limit")])],
                         "time of day", True)  # fmt: skip
    saved = p.save(tmp_path / "a")
    assert saved.name == "a.nervplot" and '"path": "logs/drive.csv"' in saved.read_text()
    back = InspectorProject.load(saved)
    assert back.sources[0].path == str(log.resolve()) and back.sources[1].path == str(
        Path("/elsewhere/run.nervres").resolve()
    )
    assert back.plots == p.plots and back.renames == p.renames and back.xlabel == "time of day" and back.difference


def test_time_histogram() -> None:
    from nervus.inspector_project import time_histogram

    t = np.array([0.0, 1.0, 2.0, 3.0, 13.0, 14.0])  # the 4th sample is held for 10 s
    y = np.array([1.0, 1.0, 2.0, 3.0, 3.0, np.nan])
    edges, seconds = time_histogram(t, y, bins=3, lo=0.5, hi=3.5)
    assert list(edges) == [0.5, 1.5, 2.5, 3.5] and list(seconds) == [2.0, 1.0, 11.0]
    edges, seconds = time_histogram(np.array([0.0]), np.array([1.0]))
    assert seconds.sum() == 0


def test_binned_mean_and_the_map_math() -> None:
    from nervus.gui.views.inspector_map import haversine_km, mercator, tile_box, tiles_for_view
    from nervus.inspector_project import binned_mean

    centres, means, count = binned_mean(np.array([0, 1, 2, 3, np.nan]), np.array([1, 3, 10, 20, 5]), bins=2)
    assert list(centres) == [0.75, 2.25] and list(means) == [2.0, 15.0] and list(count) == [2, 2]
    x, y = mercator(np.array([0.0, 59.3293]), np.array([0.0, 18.0686]))
    assert (x[0], y[0]) == pytest.approx((0.0, 0.0), abs=1e-6) and x[1] == pytest.approx(2011384, rel=1e-4)
    z, tiles = tiles_for_view(x[1] - 2000, x[1] + 2000, y[1] - 1500, y[1] + 1500, 800)
    assert 13 <= z <= 16 and 1 <= len(tiles) <= 48
    left, top, size = tile_box(z, *tiles[0])
    assert left <= x[1] + 2000 and top >= y[1] - 1500 and size > 0
    assert haversine_km(np.array([59.0, 59.1]), np.array([18.0, 18.0])) == pytest.approx(11.12, abs=0.01)


def test_estimated_gears() -> None:
    from nervus.inspector_project import estimate_gears

    ratios = [120.0, 70.0, 48.0, 36.0, 29.0]  # rpm per km/h in gears 1..5
    speed = np.concatenate([np.linspace(10, 40, 200) * (k + 1) / 2 for k in range(5)] + [np.zeros(50)])
    gear = np.concatenate([np.full(200, k + 1.0) for k in range(5)] + [np.full(50, np.nan)])
    rpm = np.where(np.isnan(gear), 800.0, speed * np.array([*ratios, 0])[np.nan_to_num(gear).astype(int) - 1])
    found = estimate_gears(rpm, speed)
    assert np.isnan(found[-50:]).all()  # standing still: no gear
    ok = ~np.isnan(gear) & (rpm > 600)
    assert np.array_equal(found[ok], gear[ok])
    assert np.isnan(estimate_gears(np.full(5, 900.0), np.full(5, 30.0))).all()  # too little to tell


def test_estimated_gears_when_the_drive_skipped_a_gear() -> None:
    from nervus.inspector_project import estimate_gears, evaluate

    # a 6-speed car that never held 1st gear: 2nd to 6th at the speeds they are usually driven at
    ratios, speeds = [68.0, 41.0, 29.0, 24.0, 20.0], [18.0, 31.0, 48.0, 65.0, 76.0]
    speed = np.concatenate([np.full(200, s) + np.linspace(-3, 3, 200) for s in speeds])
    gear = np.repeat(np.arange(2.0, 7.0), 200)
    rpm = speed * np.repeat(ratios, 200)
    assert np.array_equal(estimate_gears(rpm, speed), gear - 1)  # without the count: numbered from 1
    assert np.array_equal(estimate_gears(rpm, speed, 6), gear)
    assert np.array_equal(estimate_gears(rpm, speed, 6, [10, 20, 37, 55, 68, 90]), gear)  # your own speeds
    assert np.array_equal(estimate_gears(rpm, speed, 5), gear - 1)  # as many as it has: no guessing
    t = np.arange(len(rpm), dtype=float)
    found = evaluate("gear(rpm, v, 6)", t, {"rpm": rpm, "v": speed}.get)
    assert np.array_equal(found, gear)
    with pytest.raises(ValueError, match="one speed per gear"):
        evaluate("gear(rpm, v, 6, [10, 20])", t, {"rpm": rpm, "v": speed}.get)


def test_the_gear_is_held_through_a_gear_change() -> None:
    from nervus.inspector_project import evaluate, hold_gear

    t = np.arange(10.0)
    gear = np.array([3, 3, np.nan, np.nan, 4, np.nan, np.nan, np.nan, np.nan, np.nan])
    speed = np.array([30.0] * 7 + [0.0] * 3)
    # unclear for 2 s while moving: the gear before; standing still or unclear for longer: none
    assert np.array_equal(hold_gear(t, gear, speed, seconds=2), [3, 3, 3, 3, 4, 4, 4, np.nan, np.nan, np.nan],
                          equal_nan=True)  # fmt: skip
    # gear() in a computed signal does the same: one line in a plot, not dashes
    ratios = np.repeat([68.0, 41.0], 100)
    v = np.concatenate([np.full(100, 20.0), np.full(100, 35.0)])
    rpm = v * ratios
    rpm[95:105] = np.linspace(1360, 900, 10)  # the clutch down while changing gear: the revs fall, no gear
    found = evaluate("gear(rpm, v)", np.arange(200.0) * 0.1, {"rpm": rpm, "v": v}.get)
    assert np.isfinite(found).all() and set(found) == {1.0, 2.0}


def test_operating_map() -> None:
    from nervus.inspector_project import nice_breakpoints, operating_map

    t = np.arange(8.0)
    rpm = np.array([1000, 1000, 2000, 2000, 2000, 3100, 3000, 3000.0])
    load = np.array([20, 20, 50, 50, 80, 80, 80, 80.0])
    lam = np.array([1.0, 1.0, 0.9, 0.9, 0.8, 0.85, 0.85, 0.85])
    values, seconds = operating_map(t, rpm, load, lam, [1000, 2000, 3000], [20, 50, 80], "mean")
    assert values[0, 0] == 1.0 and values[1, 1] == 0.9 and values[2, 2] == pytest.approx(0.85)
    assert np.isnan(values[0, 2]) and seconds[2, 2] == 3.0 and seconds.sum() == 8.0
    share, _ = operating_map(t, rpm, load, None, [1000, 2000, 3000], [20, 50, 80], "share")
    assert share[2, 2] == pytest.approx(37.5)
    hi, _ = operating_map(t, rpm, load, lam, [1000, 2000, 3000], [20, 50, 80], "max")
    assert hi[1, 2] == 0.8
    with pytest.raises(ValueError):
        operating_map(t, rpm, load, None, [1000], [20], "mean")
    assert nice_breakpoints(np.array([780.0, 6300.0]), 8)[:3] == [0.0, 1000.0, 2000.0]


def test_spectrum_and_performance() -> None:
    from nervus.inspector_project import amplitude_spectrum, performance

    t = np.arange(0, 10, 0.01)
    f, a = amplitude_spectrum(t, 2.0 + 0.5 * np.sin(2 * np.pi * 7.0 * t))
    assert f[np.argmax(a)] == pytest.approx(7.0, abs=0.1) and a.max() == pytest.approx(0.5, rel=0.05)
    # standstill, 0-100 in 8 s (12.5 km/h per s), hold, brake at 1 g from 100
    t = np.arange(0, 40, 0.05)
    v = np.where(t < 2, 0.0, np.minimum(100.0, 12.5 * (t - 2)))
    v = np.where(t > 20, np.maximum(0.0, 100 - 9.81 * 3.6 * (t - 20)), v)
    found = {p.what.split(" (")[0]: p for p in performance(t, v)}
    assert found["0–100 km/h"].value == pytest.approx(8.0, abs=0.1) and found["0–100 km/h"].start == pytest.approx(
        2.0, abs=0.1
    )
    assert found["100–0 km/h braking"].value == pytest.approx(39.3, abs=1.5)  # v²/(2a) = 27.8² / 19.6
    assert found["Strongest braking"].value == pytest.approx(1.0, abs=0.05)
    assert "¼ mile" in found


def test_median_and_count() -> None:
    from nervus.inspector_project import evaluate

    t = np.arange(10.0)
    x = np.array([1, 1, 1, 50, 1, 1, 0, 0, 1, 1.0])
    out = evaluate("median({x}, 3)", t, lambda n: x)
    assert out[3] == 1.0  # the spike is gone
    on = evaluate("count({x} > 0.5)", t, lambda n: x)
    assert list(on) == [1, 1, 1, 1, 1, 1, 1, 1, 2, 2]


def test_splitting_into_trips() -> None:
    from nervus.inspector_project import split_trips

    t = np.concatenate((np.arange(0, 100.0), np.arange(500, 600.0), np.arange(600, 1500.0)))
    speed = np.where((t > 700) & (t < 1200), 0.0, 50.0)  # a long stop in the third part
    trips = split_trips(t, speed)
    assert len(trips) == 3 and trips[0] == (0, 100)
    assert split_trips(t[:100], speed[:100]) == [(0, 100)]


def test_more_signal_maths(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.inspector_project import evaluate

    t = np.arange(0.0, 10.0, 0.5)
    speed = t * 10  # 0 … 95
    sig = {"speed": speed}.get

    assert evaluate("seconds(speed > 50)", t, sig)[-1] == pytest.approx(4.0)  # from 55 to 95: 8 intervals of 0.5 s
    held = evaluate("sample(speed, 2)", t, sig)
    assert list(held[:5]) == [0, 0, 0, 0, 20]
    assert np.isnan(evaluate("delay(speed, 1)", t, sig)[0]) and evaluate("delay(speed, 1)", t, sig)[4] == 10
    assert evaluate("percentile(speed, 50)", t, sig)[0] == pytest.approx(47.5)
    assert list(evaluate("interp(speed, [0, 50, 100], [0, 1, 1])", t, sig)[[0, 5, 19]]) == [0, 0.5, 1]
    table = tmp_path / "gear.csv"
    table.write_text("speed;ratio\n0;3,5\n100;0,5\n")
    assert evaluate(f'lookup(speed, "{table}")', t, sig)[10] == pytest.approx(2.0)
    with pytest.raises(ValueError, match="no file"):
        evaluate('lookup(speed, "missing.csv")', t, sig)
    with pytest.raises(ValueError, match="not allowed"):
        evaluate('speed + "text"', t, sig)  # text only as lookup's file name


def test_power_at_the_wheels() -> None:
    from nervus.inspector_project import performance, wheel_power

    t = np.arange(0, 20.0, 0.1)
    speed = np.minimum(t * 10.0, 150.0)  # 10 km/h per second up to 150
    p = wheel_power(t, speed, mass=1500, cda=0.0, rolling=0.0, smooth=0.0)
    # mass * a * v at 100 km/h: 1500 kg * 2.78 m/s² * 27.8 m/s
    assert p[100] == pytest.approx(1500 * (10 / 3.6) * (100 / 3.6) / 1000, rel=0.02)
    drag = wheel_power(t, np.full(len(t), 100.0), mass=1500, smooth=0.0)
    assert drag[50] == pytest.approx((1500 * 9.81 * 0.012 + 0.5 * 1.2 * 0.65 * (100 / 3.6) ** 2) * 100 / 3.6 / 1000,
                                     rel=1e-6)  # fmt: skip
    best = [x for x in performance(t, speed, mass=1500) if x.unit == "kW"]
    assert len(best) == 1 and 100 < best[0].value < 200
    assert not [x for x in performance(t, speed) if x.unit == "kW"]


def test_units_of_expressions() -> None:
    from nervus.inspector_project import expression_unit

    units = {"Engine RPM": "rpm", "Vehicle speed": "km/h", "Fuel rate": "L/h", "x": "m"}.get

    def unit(expr: str) -> tuple[str, list[str]]:
        return expression_unit(expr, lambda n: units(n, ""))

    assert unit("{Engine RPM} / {Vehicle speed}") == ("rpm/(km/h)", [])
    assert unit("ddt({Vehicle speed})") == ("km/h/s", [])
    assert unit("x * x") == ("m^2", []) and unit("sqrt(x ** 2)") == ("m", [])
    assert unit("{Vehicle speed} > 50") == ("", []) and unit("count({Engine RPM} > 5000)") == ("", [])
    assert unit("where({Vehicle speed} > 5, {Fuel rate}, nan)") == ("L/h", [])
    assert unit("{Vehicle speed} + {Engine RPM}") == ("", ["adds km/h and rpm"])
    assert unit("{Vehicle speed} > {Engine RPM}")[1] == ["compares km/h and rpm"]
    assert unit("x / x") == ("", []) and unit("wheel_power({Vehicle speed}, 1500)") == ("kW", [])


def test_lap_passes_on_a_circuit() -> None:
    from nervus.inspector_project import lap_passes

    t = np.arange(0, 300, 0.5)  # three laps of a 60 s circle of about 200 m radius, starting 10 s before the line
    angle = 2 * np.pi * (t - 10) / 60
    lat = 59.33 + 0.0018 * np.sin(angle)
    lon = 18.06 + 0.0035 * (1 - np.cos(angle))
    lat = lat + np.random.default_rng(1).normal(0, 0.00002, len(t))  # a couple of metres of GPS noise
    passes = lap_passes(t, lat, lon, 59.33, 18.06)
    assert [round(float(t[k])) for k in passes] == [10, 70, 130, 190, 250]
    assert lap_passes(t, lat, lon, 50.0, 10.0) == []  # never near the point


def test_order_map_of_a_run_up() -> None:
    from nervus.inspector_project import order_map

    fs = 2000.0
    t = np.arange(0, 20, 1 / fs)
    rpm = 1000 + 250 * t  # 1000 to 6000 rpm in 20 s
    revs = np.cumsum(rpm / 60) / fs  # crankshaft revolutions
    y = 1.0 * np.sin(2 * np.pi * 2 * revs) + 0.3 * np.sin(2 * np.pi * 4 * revs)  # a four-cylinder's 2nd and 4th
    y += np.random.default_rng(0).normal(0, 0.05, len(t))
    speeds, orders, amp = order_map(t, y, rpm, max_order=6, window=0.25, rpm_step=500)
    assert speeds[0] == pytest.approx(1250) and speeds[-1] == pytest.approx(5750) and len(orders) == 12
    second, fourth, first = (int(np.flatnonzero(orders == k)[0]) for k in (2.0, 4.0, 1.0))
    assert np.nanmean(amp[:, second]) == pytest.approx(1.0, rel=0.1)
    assert np.nanmean(amp[:, fourth]) == pytest.approx(0.3, rel=0.15)
    assert np.nanmax(amp[:, first]) < 0.1
    slow = order_map(t[::40], y[::40], rpm[::40], max_order=6)[2]  # 50 Hz: the high orders are above 25 Hz
    assert np.isnan(slow[-1, -1])


def test_a_signal_between_its_own_samples() -> None:
    from nervus.inspector_project import between_samples, evaluate

    t = np.array([0.0, 0.5, 1.0, 1.5, 2.0, 100.0, 100.5, 101.0])
    rpm = np.array([1000, np.nan, 2000, np.nan, 3000, np.nan, 1000, np.nan])  # each logged at its own times
    speed = np.array([np.nan, 10, np.nan, 20, np.nan, 30, np.nan, 40])
    filled = between_samples(t, rpm, gap=30)
    assert list(filled[:5]) == [1000, 1500, 2000, 2500, 3000]  # straight between its samples
    assert np.isnan(filled[5])  # a gap of 98 s: nothing made up
    assert np.isnan(between_samples(t, speed, gap=30)[0])  # before its first sample
    ratio = evaluate("rpm / v", t, {"rpm": between_samples(t, rpm), "v": between_samples(t, speed)}.get)
    assert ratio[1] == 150 and ratio[2] == 2000 / 15  # never on the same row in the file, but computed


def test_the_cars_gear_ratios_number_every_drive_the_same() -> None:
    from nervus.inspector_project import estimate_gears, evaluate, find_gear_ratios

    ratios = [125.0, 68.0, 41.0, 29.0, 24.0, 20.0]  # rpm per km/h in 1st to 6th
    # one drive in 3rd, 4th and 5th only, at speeds that look like 4th to 6th: numbered wrongly from its speeds
    speed_a = np.concatenate([np.full(200, s) + np.linspace(-3, 3, 200) for s in (40.0, 70.0, 85.0)])
    gear_a = np.repeat([3.0, 4.0, 5.0], 200)
    rpm_a = speed_a * np.array(ratios)[gear_a.astype(int) - 1]
    assert not np.array_equal(estimate_gears(rpm_a, speed_a, 6), gear_a)  # guessed from this drive alone
    # with the car's ratios every drive is numbered right; 0: a gear whose ratio is not known
    assert np.array_equal(estimate_gears(rpm_a, speed_a, ratios), gear_a)
    assert np.array_equal(estimate_gears(rpm_a, speed_a, [0, 68, 41, 29, 24, 20]), gear_a)
    t = np.arange(len(rpm_a), dtype=float)
    found = evaluate("gear(rpm, v, [125, 68, 41, 29, 24, 20])", t, {"rpm": rpm_a, "v": speed_a}.get)
    assert np.array_equal(found, gear_a)
    with pytest.raises(ValueError, match="ratio in each gear"):
        estimate_gears(rpm_a, speed_a, [0, 0])
    # the ratios from several drives together: one that used 1st and 2nd, one in 2nd to 6th
    speed_b = np.concatenate([np.full(150, s) + np.linspace(-2, 2, 150) for s in (12.0, 20.0)])
    rpm_b = speed_b * np.repeat([125.0, 68.0], 150)
    speed_c = np.concatenate([np.full(200, s) + np.linspace(-3, 3, 200) for s in (20.0, 35.0, 50.0, 65.0, 90.0)])
    rpm_c = speed_c * np.repeat(ratios[1:], 200)
    gears = find_gear_ratios([(rpm_b, speed_b), (rpm_c, speed_c)], 6)
    assert [g.gear for g in gears] == [1, 2, 3, 4, 5, 6]
    assert [g.ratio for g in gears] == pytest.approx(ratios, rel=0.03)
    assert sum(g.share for g in gears) == pytest.approx(1.0, abs=0.05) and gears[-1].speed == pytest.approx(90, abs=3)
    assert find_gear_ratios([], 6) == []


def test_review_fixes_of_evaluate_and_median() -> None:
    """F-0043: a signal in a list raised TypeError (the dialogs expect ValueError); F-0044: median() looped in
    Python over every sample (now in chunks with numpy, same values)."""
    import time

    import numpy as np

    from nervus.inspector_project import _median, evaluate

    t = np.arange(0.0, 10.0, 0.05)
    x = np.sin(t)
    with pytest.raises(ValueError, match="numbers, not signals"):
        evaluate("interp({x}, [{x}, 2], [1, 2])", t, lambda _n: x)
    rng = np.random.default_rng(1)
    t = np.cumsum(rng.uniform(0.02, 0.08, 2000))
    x = rng.normal(size=2000)
    x[rng.random(2000) < 0.2] = np.nan
    x[100:160] = np.nan
    lo = np.searchsorted(t, t - 0.5, side="left")
    hi = np.searchsorted(t, t + 0.5, side="right")
    expected = []
    for k in range(len(x)):
        w = x[lo[k] : hi[k]]
        w = w[np.isfinite(w)]
        expected.append(np.median(w) if w.size else np.nan)
    np.testing.assert_allclose(_median(t, x, 1.0), expected, equal_nan=True)
    long_t = np.arange(144_000) / 20.0  # two hours at 20 Hz
    start = time.perf_counter()
    _median(long_t, rng.normal(size=long_t.size), 1.0)
    assert time.perf_counter() - start < 2.0
