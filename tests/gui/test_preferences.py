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
