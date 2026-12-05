"""Nervus ▸ Preferences, and the welcome window's car and ECU buttons."""

from pathlib import Path

from nervus.examples import examples_dir
from nervus.gui.theme import ThemeManager, ThemeMode


def test_preferences(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"]])
    assert insp.plot_items[0].getAxis("bottom").mode == "elapsed"
    dlg = window.show_preferences()
    dlg.theme.setCurrentIndex(dlg.theme.findData(ThemeMode.DARK.value))
    dlg.system.setCurrentIndex(dlg.system.findData("us"))
    dlg.time.setCurrentIndex(dlg.time.findData("seconds"))
    dlg.decimal.setCurrentIndex(dlg.decimal.findData(","))
    dlg.apply()
    try:
        assert ThemeManager.instance().mode is ThemeMode.DARK
        run = insp.checked_runs()[0]
        assert insp.unit(run, "Speed (OBD)") == "mph"
        assert insp.plot_items[0].getAxis("bottom").mode == "seconds"  # always seconds now
        path = insp.export_view(str(tmp_path / "view"))
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        assert ";" in lines[0] and any("," in line for line in lines[1:])  # 0,5;12,3
        again = window.show_preferences()
        assert again.system.currentData() == "us" and again.time.currentData() == "seconds"
        again.reject()
    finally:
        window.set_theme(ThemeMode.LIGHT)
        from nervus.units import METRIC

        insp.set_units(METRIC)


def test_welcome_car_and_ecu(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    dlg = window.show_welcome()
    dlg.drive_button.click()
    assert not dlg.isVisible()
    obd = next(w for w in window.findChildren(type(window.show_obd())) if w.isVisible())
    obd.close()
    dlg = window.show_welcome()
    dlg.can_button.click()
    assert window._can_monitor.isVisible()
    window._can_monitor.close()
    dlg = window.show_welcome()
    dlg.ecu_button.click()
    assert window._calibration.isVisible()
    window._calibration.close()


def test_command_palette_updates_and_crash_log(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus import __version__
    from nervus.gui import support

    palette = window.show_palette()
    palette.query.setText("can mon")
    assert palette.list.count() == 2 and "CAN Monitor" in palette.list.item(0).text()  # and: search the help
    assert palette.run().endswith("CAN Monitor…") and window._can_monitor.isVisible()
    window._can_monitor.close()
    newer = window.check_updates(fetch=lambda: {"info": {"version": "99.0.0"}})
    assert "99.0.0 is out" in newer
    same = window.check_updates(fetch=lambda: {"info": {"version": __version__}})
    assert "is the newest version" in same
    assert "Could not ask" in window.check_updates(fetch=lambda: {}.__getitem__("info"))
    monkeypatch.setattr(support, "log_folder", lambda: tmp_path)
    try:
        raise ValueError("a test error")
    except ValueError as exc:
        path = support.write_crash(type(exc), exc, exc.__traceback__)
    text = path.read_text()
    assert "ValueError: a test error" in text and f"Nervus {__version__}" in text


def test_trips_and_label_lists(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from nervus.experiment import read_lab, write_lab
    from nervus.sim import SimResult

    t = np.concatenate((np.arange(0, 60.0), np.arange(400, 460.0)))
    res = SimResult(t, {"speed:0": np.full((len(t), 1), 40.0)}, units={"speed:0": "km/h"})
    window.sim_model.clear_runs()
    window.sim_model.add_run(res, "day")
    insp = window.show_inspector()
    labels = insp.split_run("day")
    assert labels == ["day trip 1", "day trip 2"]
    trip2 = next(r for r in window.sim_model.runs if r.label == "day trip 2")
    assert trip2.result.t[0] == 0.0 and len(trip2.result.t) == 60
    path = write_lab(tmp_path / "labels", ["ECU_B.rpm", "ECU_B.load_pct"], ["ECU_P.advance_map"])
    assert path.suffix == ".lab" and read_lab(path) == (["ECU_B.rpm", "ECU_B.load_pct"], ["ECU_P.advance_map"])
