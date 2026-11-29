"""Data Inspector: search, select all, rename (search and replace), several plots, lines, labels, cursor, images
and projects."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

LOG = """\
time,"Motor RPM (rpm)","Motor RPM x1000 (rpm)","Fordonshastighet (km/h)","Kylvätsketemperatur (℃)"
0.0,800,0.8,0,63
0.5,1200,1.2,10,64
1.0,1600,1.6,20,65
1.5,2000,2.0,30,66
"""


@pytest.fixture
def insp(window, tmp_path):  # type: ignore[no-untyped-def]
    (tmp_path / "drive.csv").write_text(LOG, encoding="utf-8")
    i = window.show_inspector()
    window.sim_model.clear_runs()
    assert i.load_file(str(tmp_path / "drive.csv"))
    return i


def _check(insp, name: str) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    insp.signals.findItems(name, Qt.MatchFlag.MatchExactly)[0].setCheckState(Qt.CheckState.Checked)


def test_search_and_select_all(insp) -> None:  # type: ignore[no-untyped-def]
    assert insp.checked_run_labels() == ["drive.csv"]
    insp.filter.setText("rpm")
    assert insp.visible_signals() == ["Motor RPM", "Motor RPM x1000"]
    insp.filter.setText("°c")  # the unit is searched too
    assert insp.visible_signals() == ["Kylvätsketemperatur"]
    insp.filter.setText("motor")
    insp.check_all(True)
    assert insp.checked_signals() == ["Motor RPM", "Motor RPM x1000"]
    assert len(insp.plot.listDataItems()) == 2
    insp.check_all(False)
    assert insp.checked_signals() == []


def test_several_plots(insp) -> None:  # type: ignore[no-untyped-def]
    _check(insp, "Motor RPM")
    insp.add_plot()  # active: the new plot
    _check(insp, "Fordonshastighet")
    _check(insp, "Kylvätsketemperatur")
    assert [p.signals for p in insp.project.plots] == [["Motor RPM"], ["Fordonshastighet", "Kylvätsketemperatur"]]
    assert len(insp.plot_items) == 2 and len(insp.plot_items[1].listDataItems()) == 2
    insp.tool_buttons["split"].click()
    assert len(insp.plot_items) == 3
    assert insp.plot_items[2].getAxis("left").labelText == "°C"
    insp.tool_buttons["one"].click()
    assert len(insp.plot_items) == 1 and len(insp.plot.listDataItems()) == 3
    _check(insp, "Motor RPM x1000")
    insp.tool_buttons["unit"].click()
    assert [p.signals for p in insp.project.plots] == [
        ["Motor RPM", "Motor RPM x1000"], ["Fordonshastighet"], ["Kylvätsketemperatur"]]  # fmt: skip
    insp.move_signal("Fordonshastighet", 0)  # its plot is left empty: removed
    assert len(insp.project.plots) == 2 and insp.active == 0
    insp.set_active(1)
    insp.remove_plot()
    assert insp.checked_signals() == ["Fordonshastighet", "Motor RPM", "Motor RPM x1000"]


def test_rename_and_search_replace_do_not_change_the_file(insp, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    warnings: list[object] = []
    monkeypatch.setattr("nervus.gui.views.data_inspector.QMessageBox.warning", lambda *a: warnings.append(a))
    _check(insp, "Motor RPM")
    dlg = insp.rename_dialog()
    dlg.find_edit.setText("Motor")
    dlg.replace_edit.setText("Engine")
    assert dlg.preview.rowCount() == 2 and dlg.apply_button.isEnabled()
    dlg.apply()
    assert "Engine RPM" in insp.visible_signals() and "Motor RPM" not in insp.visible_signals()
    assert insp.checked_signals() == ["Engine RPM"]  # the plot follows the new name
    assert insp.plot.listDataItems()[0].name() == "Engine RPM [rpm]"
    dlg.find_edit.setText(r"Engine RPM( x1000)?")
    dlg.regex.setChecked(True)
    dlg.replace_edit.setText("n")
    assert not dlg.apply_button.isEnabled() and "two signals" in dlg.note.text()  # both would be 'n'
    dlg.find_edit.setText("([")
    assert "regular expression" in dlg.note.text()
    dlg.close()
    assert insp.rename_signal("Kylvätsketemperatur", "Coolant")
    assert not insp.rename_signal("Coolant", "Engine RPM") and warnings  # taken
    assert "Motor RPM" in (tmp_path / "drive.csv").read_text(encoding="utf-8")
    assert insp.project.renames["drive.csv"] == {"Motor RPM": "Engine RPM", "Motor RPM x1000": "Engine RPM x1000",
                                                 "Kylvätsketemperatur": "Coolant"}  # fmt: skip
    insp.project.reset_names()
    insp._names_changed()
    assert insp.checked_signals() == ["Motor RPM"]


def test_lines_labels_cursor_and_image(insp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg

    _check(insp, "Motor RPM")
    insp.add_line(vertical=False, value=1500, label="limit")
    insp.add_line(vertical=True, value=0.75, label="shift")
    lines = [i for i in insp.plot.items if isinstance(i, pg.InfiniteLine)]
    assert sorted(line.value() for line in lines) == [0.75, 1500]
    dlg = insp.plot_settings()
    dlg.title.setText("Engine")
    dlg.ylabel.setText("speed")
    dlg.auto.setChecked(False)
    dlg.ymin.setValue(0)
    dlg.ymax.setValue(3000)
    assert dlg.lines.rowCount() == 2
    dlg.lines.removeRow(1)
    dlg.accept()
    p = insp.project.plots[0]
    assert (p.title, p.ylabel, p.ymin, p.ymax, len(p.lines)) == ("Engine", "speed", 0, 3000, 1)
    assert insp.plot.getAxis("left").labelText == "speed"
    insp.set_cursor(True)
    insp._cursors[0].setValue(0.25)
    assert insp.cursor_values() == {"Motor RPM": pytest.approx(1000.0)}
    assert "t = 0.250 s" in insp.summary.text() and "1000 rpm" in insp.summary.text()
    insp.set_cursor(False)
    assert not insp._cursors
    assert Path(insp.save_image(str(tmp_path / "plots"))).stat().st_size > 1000
    assert "<svg" in Path(insp.save_image(str(tmp_path / "plots.svg"))).read_text()[:400]


def test_project_save_and_open(insp, window, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from nervus.sim import SimResult

    window.sim_model.add_run(SimResult(t=np.array([0.0, 1.0]), signals={"Motor RPM:0": np.array([[700.0], [900.0]])}),
                             "Run 1")  # a simulation: no file  # fmt: skip
    insp.select(["drive.csv", "Run 1"], ["Motor RPM"])
    insp.add_plot()
    _check(insp, "Fordonshastighet")
    insp.add_line(vertical=False, value=25, label="limit")
    insp.rename_signal("Fordonshastighet", "Speed")
    saved = insp.save_project(str(tmp_path / "analysis"))
    assert saved.name == "analysis.nervplot" and (tmp_path / "analysis_runs" / "Run 1.nervres").exists()
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["sources"][0]["path"] == "drive.csv"  # relative to the project
    assert [p["signals"] for p in data["plots"]] == [["Motor RPM"], ["Speed"]]

    window.sim_model.clear_runs()
    insp.project.plots = []
    assert insp.open_project(str(saved)) == []
    assert [r.label for r in window.sim_model.runs] == ["drive.csv", "Run 1"]
    assert insp.checked_run_labels() == ["drive.csv", "Run 1"]
    assert len(insp.plot_items) == 2 and len(insp.plot_items[0].listDataItems()) == 2
    assert insp.project.plots[1].lines[0].label == "limit" and "Speed" in insp.checked_signals()
