"""Data Inspector: search, select all, rename (search and replace), several plots, lines, labels, cursor, images
and projects."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pyqtgraph as pg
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
    insp.tools["split"].trigger()
    assert len(insp.plot_items) == 3
    assert insp.plot_items[2].getAxis("left").labelText == "°C"
    insp.tools["one"].trigger()
    assert len(insp.plot_items) == 1 and len(insp.plot.listDataItems()) == 3
    _check(insp, "Motor RPM x1000")
    insp.tools["unit"].trigger()
    assert [p.signals for p in insp.project.plots] == [
        ["Motor RPM", "Motor RPM x1000"], ["Fordonshastighet"], ["Kylvätsketemperatur"]]  # fmt: skip
    insp.move_signal("Fordonshastighet", 0)  # its plot is left empty: removed
    assert len(insp.project.plots) == 2 and insp.active == 0
    insp.set_active(1)
    insp.remove_plot()
    assert insp.checked_signals() == ["Fordonshastighet", "Motor RPM", "Motor RPM x1000"]


def test_rename_and_search_replace_do_not_change_the_file(insp, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    warnings: list[object] = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda *a: warnings.append(a))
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
    pdf = Path(insp.save_image(str(tmp_path / "plots.pdf")))
    assert pdf.read_bytes()[:4] == b"%PDF"
    whole = Path(insp.save_image(str(tmp_path / "all.png")))
    one = Path(insp.save_image(str(tmp_path / "one.png"), plot=0))
    from PySide6.QtGui import QImage

    assert QImage(str(one)).height() < QImage(str(whole)).height() or len(insp.plot_items) == 1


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


def test_wheel_scrolls_and_ctrl_wheel_zooms(insp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    _check(insp, "Motor RPM")
    insp.add_plot()
    _check(insp, "Fordonshastighet")
    insp.fit()

    def wheel(mods: Qt.KeyboardModifier, dx: int = 0, dy: int = 120) -> QWheelEvent:
        pos = QPointF(insp.area.width() / 2, 60)
        return QWheelEvent(pos, insp.area.mapToGlobal(pos), QPoint(), QPoint(dx, dy), Qt.MouseButton.NoButton, mods,
                           Qt.ScrollPhase.NoScrollPhase, False)  # fmt: skip

    before = insp.plot_items[0].vb.viewRange()[0]
    ev = wheel(Qt.KeyboardModifier.NoModifier)
    insp.area.wheelEvent(ev)
    assert not ev.isAccepted() and insp.plot_items[0].vb.viewRange()[0] == before  # the page scrolls instead
    insp.area.wheelEvent(wheel(Qt.KeyboardModifier.ControlModifier))
    after = insp.plot_items[0].vb.viewRange()[0]
    assert after[1] - after[0] < before[1] - before[0]  # zoomed in on the time
    assert insp.plot_items[1].vb.viewRange()[0] == pytest.approx(after, abs=0.05)  # every time plot follows
    insp.area.wheelEvent(wheel(Qt.KeyboardModifier.NoModifier, dx=-240, dy=0))  # a sideways swipe pans
    panned = insp.plot_items[0].vb.viewRange()[0]
    assert panned[0] > after[0] and panned[1] - panned[0] == pytest.approx(after[1] - after[0])
    insp.set_wheel_zoom(True)
    assert insp.area.wheel_zooms
    insp.fit()
    assert insp.project.xrange is None and insp.plot_items[0].vb.viewRange()[0][1] >= 1.5


def test_tall_layout_order_and_normalise(insp) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Motor RPM"], ["Fordonshastighet"], ["Kylvätsketemperatur"]])
    insp.set_tall(True)
    insp.plot_height_box.setValue(300)
    assert insp.area.minimumHeight() >= 900
    insp.set_tall(False)
    assert insp.area.minimumHeight() == 0
    assert insp.plot_height_box.isEnabled()  # a height can be chosen any time: it turns scrolling on
    insp.plot_height_box.setValue(200)
    assert insp.tall and insp.tools["tall"].isChecked() and insp.area.minimumHeight() >= 600
    insp.set_tall(False)
    from PySide6.QtWidgets import QMenu

    menu = QMenu()
    insp._fill_height_menu(menu)  # Arrange ▾ ▸ Height of each plot: plain items (a spin box there fails on macOS)
    next(a for a in menu.actions() if a.text() == "300 px").trigger()
    assert insp.tall and insp.plot_height == 300 and insp.area.minimumHeight() >= 900
    insp._fill_height_menu(menu)
    assert next(a for a in menu.actions() if a.text() == "300 px").isChecked()
    insp.set_tall(False)
    insp.set_active(2)
    insp.tools["up"].trigger()
    assert [p.signals for p in insp.project.plots] == [["Motor RPM"], ["Kylvätsketemperatur"], ["Fordonshastighet"]]
    assert insp.active == 1
    insp.plot_signals([["Motor RPM", "Kylvätsketemperatur"]])
    insp.tools["normalize"].trigger()
    ys = [c.yData for c in insp.plot.listDataItems()]
    assert all(np.nanmin(y) == 0 and np.nanmax(y) == 1 for y in ys)
    assert insp.plot.getAxis("left").labelText.startswith("normalised")
    assert insp.cursor_values(0.5)["Motor RPM"] == pytest.approx(1200)  # the cursor shows the real values


def test_lines_and_zones_in_one_or_every_plot(insp) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg
    from PySide6.QtCore import Qt

    insp.plot_signals([["Motor RPM"], ["Fordonshastighet"]])
    ev = insp.add_line(True, 0.5, "shift", style="dot", color="#ff0000")
    insp.add_line(False, 1500, "limit", plot=0)
    zone = insp.add_zone(True, 0.25, 0.75, "3rd gear")
    insp.add_zone(False, 10, 20, "band", plot=1)

    def items(k: int, kind: type) -> list:  # type: ignore[type-arg]
        return [i for i in insp.plot_items[k].items if isinstance(i, kind)]

    assert len(items(0, pg.InfiniteLine)) == 2 and len(items(1, pg.InfiniteLine)) == 1
    assert len(items(0, pg.LinearRegionItem)) == 1 and len(items(1, pg.LinearRegionItem)) == 2
    assert items(1, pg.InfiniteLine)[0].pen.style() == Qt.PenStyle.DotLine
    items(1, pg.InfiniteLine)[0].setValue(1.25)  # dragged in one plot: moves in every plot
    assert ev.value == 1.25
    assert 1.25 in [pytest.approx(i.value()) for i in items(0, pg.InfiniteLine)]
    items(0, pg.LinearRegionItem)[0].setRegion((0.1, 0.2))
    assert (zone.start, zone.end) == (0.1, 0.2)
    assert any(r.getRegion() == pytest.approx((0.1, 0.2)) for r in items(1, pg.LinearRegionItem))
    for _ in range(3):  # rearranging keeps one of each
        insp.tools["split"].trigger()
        insp.tools["one"].trigger()
        insp.tools["unit"].trigger()
    assert len(insp.project.lines) == 1 and len(insp.project.zones) == 1
    assert sum(len(p.lines) + len(p.zones) for p in insp.project.plots) == 2

    dlg = insp.line_dialog(False, 1000.0)
    dlg.label.setText("idle")
    dlg.style_box.setCurrentIndex(dlg.style_box.findData("dashdot"))
    dlg.scope.setCurrentIndex(1)  # every plot
    dlg.accept()
    assert insp.project.lines[-1].label == "idle" and insp.project.lines[-1].style == "dashdot"
    insp.set_cursor_b(True)
    insp._cursors[0].setValue(0.5)
    zd = insp.zone_dialog()  # between the cursors
    assert (zd.start.value(), zd.end.value()) == (0.5, pytest.approx(insp.cursor_b, abs=1e-3))
    zd.label.setText("between")
    zd.accept()
    assert insp.project.zones[-1].label == "between"
    insp.add_note(0.5, 1200, "here", plot=0)
    assert any(isinstance(i, pg.TextItem) and i.toPlainText() == "here" for i in insp.plot_items[0].items)


def test_two_cursors_and_statistics(insp) -> None:  # type: ignore[no-untyped-def]
    _check(insp, "Motor RPM")
    insp.set_cursor_b(True)
    a = next(c for c in insp._cursors if c.cursor == "A")
    b = next(c for c in insp._cursors if c.cursor == "B")
    a.setValue(0.5)
    b.setValue(1.5)
    insp.show_stats(True)
    row = insp.statistics()[0]
    assert (row["A"], row["B"], row["delta"], row["min"], row["max"]) == (1200, 2000, 800, 1200, 2000)
    assert row["mean"] == pytest.approx(1600)
    insp._update_stats()
    assert insp.stats.item(0, 0).text() == "Motor RPM" and insp.stats.item(0, 4).text() == "800"
    assert "Δt = 1.000 s" in insp.summary.text()
    insp.set_cursor(False)
    assert insp.cursor_t is None and insp.cursor_b is None and not insp._cursors


def test_computed_signals_styles_and_xy(insp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert insp.add_derived("ratio", "{Motor RPM} / {Fordonshastighet}", "rpm/(km/h)")
    assert not insp.add_derived("bad", "{nothing} * 2")
    assert "ratio" in insp.visible_signals() and "ratio" in insp.checked_signals()
    y = insp.values(insp.checked_runs()[0], "ratio")
    assert y[1] == pytest.approx(120.0) and np.isinf(y[0])
    dlg = insp.derived_dialog()
    dlg.name.setText("ratio")
    assert not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()  # taken
    dlg.name.setText("rpm x 2")
    dlg.expression.setText("{Motor RPM} * 2")
    dlg.accept()
    assert insp.values(insp.checked_runs()[0], "rpm x 2")[0] == 1600
    assert insp.rename_signal("ratio", "Gear ratio") and insp.project.derived[0].name == "Gear ratio"
    insp.remove_derived("rpm x 2")
    assert "rpm x 2" not in insp.visible_signals()

    sd = insp.style_dialog("Motor RPM")
    sd.color.set_color("#123456")
    sd.width_box.setValue(4)
    sd.markers.setChecked(True)
    sd.accept()
    insp.plot_signals([["Motor RPM"]])
    curve = insp.plot.listDataItems()[0]
    assert curve.opts["pen"].color().name() == "#123456" and curve.opts["symbol"] == "o"

    insp.plot_signals([["Fordonshastighet"]])
    insp.set_x_signal("Motor RPM")
    curve = insp.plot.listDataItems()[0]
    assert list(curve.xData) == [800, 1200, 1600, 2000] and "Motor RPM" in insp.plot.getAxis("bottom").labelText
    saved = insp.save_project(str(tmp_path / "p"))
    back = json.loads(saved.read_text(encoding="utf-8"))
    assert back["derived"][0]["name"] == "Gear ratio" and back["styles"]["Motor RPM"]["color"] == "#123456"
    assert back["plots"][0]["x_signal"] == "Motor RPM"


def test_export_view_and_gaps(insp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Motor RPM", "Fordonshastighet"]])
    insp.plot.setXRange(0.4, 1.1, padding=0)
    text = Path(insp.export_view(str(tmp_path / "view"))).read_text(encoding="utf-8").splitlines()
    assert text[0] == "time [s],Motor RPM [rpm],Fordonshastighet [km/h]" and len(text) == 3  # t = 0.5, 1.0
    log = tmp_path / "gappy.csv"
    log.write_text("time,a,b\n" + "".join(f"{t},{t},{'' if 20 < t < 60 else t}\n" for t in range(100)))
    assert insp.load_file(str(log))
    run = insp.sim.runs[-1]
    b = insp.values(run, "b")
    assert np.isnan(b[40]) and b[10] == 10 and b[80] == 80  # not logged: not drawn as a straight line


def test_same_named_logs_and_projects(insp, window, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    other = tmp_path / "other"
    other.mkdir()
    (other / "drive.csv").write_text(LOG.replace("800", "900"), encoding="utf-8")
    assert insp.load_file(str(other / "drive.csv"))
    assert [r.label for r in window.sim_model.runs] == ["drive.csv", "drive.csv (2)"]
    insp.select(["drive.csv"], ["Motor RPM"])
    saved = insp.save_project(str(tmp_path / "a"))
    # a new session in which another drive.csv was opened first: the project must show its own file
    window.sim_model.clear_runs()
    assert insp.load_file(str(other / "drive.csv"))
    assert insp.open_project(str(saved)) == []
    run = next(r for r in window.sim_model.runs if r.label == "drive.csv")
    assert Path(run.path) == (tmp_path / "drive.csv").resolve() and insp.values(run, "Motor RPM")[0] == 800


def test_settings_dialog_after_the_plots_changed(insp) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Motor RPM"], ["Fordonshastighet"]])
    dlg = insp.plot_settings(1)
    dlg.title.setText("Speed")
    insp.tools["one"].trigger()  # plot 2 is gone meanwhile
    dlg.accept()
    assert [p.title for p in insp.project.plots] == [""]  # nothing written into another plot


def test_undo_redo(insp) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Motor RPM"], ["Fordonshastighet"]])
    insp.add_line(False, 1500, "limit", plot=0)
    insp.tools["unit"].trigger()
    insp.rename_signal("Fordonshastighet", "Speed")
    assert insp.tools["undo"].isEnabled() and not insp.tools["redo"].isEnabled()
    insp.undo()  # the name
    assert "Fordonshastighet" in insp.visible_signals() and "Speed" not in insp.visible_signals()
    insp.undo()  # By unit
    insp.undo()  # the line
    assert not insp.project.plots[0].lines and [p.signals for p in insp.project.plots] == [["Motor RPM"],
                                                                                          ["Fordonshastighet"]]  # fmt: skip
    insp.redo()
    assert insp.project.plots[0].lines[0].label == "limit"
    insp.add_zone(True, 0.2, 0.4)  # a new change: nothing left to redo
    assert not insp.tools["redo"].isEnabled()


def test_find_stretches_and_highlight(insp) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Fordonshastighet"]])
    dlg = insp.find_dialog()
    dlg.condition.setText("{Fordonshastighet} >= 20")
    assert dlg.found == [(1.0, 1.5)] and dlg.table.rowCount() == 1 and "0.5 s" in dlg.note.text()
    dlg.min_duration.setValue(1.0)
    assert dlg.found == []
    dlg.min_duration.setValue(0.0)
    dlg.condition.setText("{nothing} > 1")
    assert "no signal" in dlg.note.text() and not dlg.highlight_button.isEnabled()
    dlg.condition.setText("{Fordonshastighet} > 5")
    dlg.highlight()
    assert [(z.start, z.end, z.label) for z in insp.project.zones] == [(0.5, 1.5, "{Fordonshastighet} > 5")]
    dlg.zoom_to(0)
    assert insp.plot.vb.viewRange()[0] == pytest.approx((-0.5, 2.5))


def test_swatches_copy_and_drop(insp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QApplication

    _check(insp, "Motor RPM")
    rpm = insp.signals.findItems("Motor RPM", Qt.MatchFlag.MatchExactly)[0]
    other = insp.signals.findItems("Fordonshastighet", Qt.MatchFlag.MatchExactly)[0]
    assert not rpm.icon().isNull() and other.icon().isNull()
    insp.set_cursor(True)
    text = insp.copy_stats()
    assert text.splitlines()[0].startswith("Signal\tUnit") and QApplication.clipboard().text() == text
    log = tmp_path / "dropped.csv"
    log.write_text(LOG, encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(log))])
    insp.dropEvent(QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                              Qt.KeyboardModifier.NoModifier))  # fmt: skip
    assert insp.sim.runs[-1].label == "dropped.csv"


def test_the_drive_example_opens_in_the_data_inspector(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    window.sim_model.clear_runs()
    window.open_example_with_tutorial(examples_dir() / "drive_analysis.nervplot", "tutorial_drive_log_analysis")
    insp = window.show_inspector()
    assert [r.label for r in window.sim_model.runs] == ["obd_scanner_log.csv"]
    assert len(insp.plot_items) == 4 and "Gear ratio" in insp.checked_signals()
    assert insp.project.plots[3].x_signal == "Vehicle speed"


def test_histogram_plots(insp) -> None:  # type: ignore[no-untyped-def]
    insp.plot_signals([["Fordonshastighet"], ["Motor RPM"]])
    insp.set_active(1)
    insp.tools["histogram"].trigger()
    assert insp.project.plots[1].histogram == 30 and not insp.project.plots[1].over_time
    curve = insp.plot_items[1].listDataItems()[0]
    assert curve.opts["stepMode"] == "center" and sum(curve.yData) == pytest.approx(2.0)  # 4 samples of 0.5 s
    assert insp.plot_items[1].getAxis("left").labelText == "time (s)"
    assert insp.plot_items[1].getAxis("bottom").labelText == "rpm"
    insp.set_cursor_b(True)
    for c in insp._cursors:
        c.setValue(0.0 if c.cursor == "A" else 0.75)
    insp.refresh()  # between the cursors only: the samples at 0 and 0.5 s
    assert sum(insp.plot_items[1].listDataItems()[0].yData) == pytest.approx(1.0)
    dlg = insp.plot_settings(1)
    assert dlg.histogram.isChecked() and dlg.bins.value() == 30
    dlg.histogram.setChecked(False)
    dlg.accept()
    assert insp.project.plots[1].histogram == 0 and not insp.tools["histogram"].isChecked()


def test_the_wheel_never_zooms_without_cmd_or_ctrl(insp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    class Wheel:
        """A scene wheel event as it reaches a plot's view, whatever way it came."""

        def __init__(self, mods: Qt.KeyboardModifier) -> None:
            self.mods, self.ignored, self.accepted = mods, False, False

        def modifiers(self) -> Qt.KeyboardModifier:
            return self.mods

        def ignore(self) -> None:
            self.ignored = True

        def accept(self) -> None:
            self.accepted = True

        def delta(self) -> int:
            return 120

        def orientation(self) -> Qt.Orientation:
            return Qt.Orientation.Vertical

        def scenePos(self):  # type: ignore[no-untyped-def]  # noqa: N802
            from PySide6.QtCore import QPointF

            return QPointF(200, 100)

    _check(insp, "Motor RPM")
    insp.fit()
    before = insp.plot.vb.viewRange()[0]
    ev = Wheel(Qt.KeyboardModifier.NoModifier)
    insp.plot.vb.wheelEvent(ev)
    assert ev.ignored and insp.plot.vb.viewRange()[0] == before
    assert insp.zooms(Qt.KeyboardModifier.ControlModifier) and insp.zooms(Qt.KeyboardModifier.MetaModifier)
    assert not insp.zooms(Qt.KeyboardModifier.NoModifier)
    assert all(item.getAxis("bottom").style["showValues"] for item in insp.plot_items)  # time on every plot


def test_ctrl_and_the_second_wheel_moves_along_the_time(insp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    _check(insp, "Motor RPM")
    insp.show_time(0.0, 0.5)
    pos = QPointF(100, 60)
    ev = QWheelEvent(pos, pos, QPoint(), QPoint(-240, 0), Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                     Qt.ScrollPhase.NoScrollPhase, False)  # fmt: skip
    insp.area.wheelEvent(ev)
    lo, hi = insp.plot.vb.viewRange()[0]
    assert lo > 0.0 and hi - lo == pytest.approx(0.5)


def test_selecting_a_stretch_of_time(insp, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg

    insp.plot_signals([["Motor RPM"], ["Fordonshastighet"]])
    insp.tools["select"].trigger()
    assert insp.selecting()
    insp.set_selection(1.2, 0.4, plot=1)  # dragged right to left
    assert insp.selection == (0.4, 1.2)
    regions = [[i for i in p.items if isinstance(i, pg.LinearRegionItem)] for p in insp.plot_items]
    assert [len(r) for r in regions] == [0, 1]  # only the plot it was made in
    insp.tools["select_all"].trigger()
    regions = [[i for i in p.items if isinstance(i, pg.LinearRegionItem)] for p in insp.plot_items]
    assert [len(r) for r in regions] == [1, 1]
    insp.show_stats(True)
    row = insp.statistics()[0]
    assert (row["min"], row["max"]) == (1200, 1600) and row["range"] == (0.4, 1.2)
    text = Path(insp.export_view(str(tmp_path / "sel"), selection=True)).read_text().splitlines()
    assert len(text) == 3  # t = 0.5 and 1.0
    insp.zoom_to_selection()
    assert insp.plot.vb.viewRange()[0] == pytest.approx((0.36, 1.24))
    insp.refresh()  # the plots drawn again: still one selection region each
    insp.clear_selection()
    assert insp.selection is None
    assert not any(getattr(i, "is_selection", False) for p in insp.plot_items for i in p.items)
    # the selection as a zone: then it is a zone, no longer selected
    insp.set_selection(0.4, 1.2, plot=1)
    zone = insp.selection_as_zone("fast")
    assert zone is not None and (zone.start, zone.end) == (0.4, 1.2) and zone in insp.project.zones
    assert insp.selection is None and "zone now" in insp.summary.text()
    insp.clear_selection()
    assert "double-click it" in insp.summary.text()
    insp.tools["zoombox"].trigger()  # the zoom box and selecting exclude each other
    assert not insp.selecting()


def test_xy_options_points_coloured_and_binned_mean(insp) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg

    insp.plot_signals([["Motor RPM"]])
    dlg = insp.xy_dialog()
    dlg.x_signal.setCurrentIndex(dlg.x_signal.findData("Fordonshastighet"))
    dlg.mode.setCurrentIndex(dlg.mode.findData("points"))
    dlg.color_by.setCurrentIndex(dlg.color_by.findData("Kylvätsketemperatur"))
    dlg.accept()
    p = insp.project.plots[0]
    assert (p.x_signal, p.xy_mode, p.color_by) == ("Fordonshastighet", "points", "Kylvätsketemperatur")
    assert any(isinstance(i, pg.ScatterPlotItem) for i in insp.plot.items) and len(insp._colorbars) == 1
    p.xy_mode, p.xy_bins = "binned", 2
    insp.changed()
    assert not insp._colorbars  # the colour bar went with the points
    curve = insp.plot.listDataItems()[0]
    assert list(curve.xData) == [7.5, 22.5] and list(curve.yData) == [1000, 1800]  # the mean in each range


def test_the_map_of_a_trip(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    tiles: list[tuple[int, int, int]] = []
    m = insp.map_window()
    m.fetch = lambda z, x, y: tiles.append((z, x, y)) or None  # no network in tests: a missing tile
    m.reload()
    assert (m.lat.currentText(), m.lon.currentText()) == ("Latitude", "Longitude")
    assert m.color_by.currentText() == "Speed (OBD)" and m.colorbar is not None
    assert len(m.route_x) > 100 and "Distance (GPS)" in m.summary.text() and "Top speed: 90 km/h" in m.summary.text()
    qtbot.waitUntil(lambda: bool(tiles), timeout=5000)
    qtbot.waitUntil(lambda: "could not be loaded" in m.status.text(), timeout=5000)
    # only signals that can be positions are offered for the position
    assert [m.lat.itemText(i) for i in range(m.lat.count())] == ["Latitude"]
    assert "Speed (OBD)" not in [m.lon.itemText(i) for i in range(m.lon.count())]
    assert "Latitude" not in m.signal_names() and "Gear (estimated)" in m.signal_names()
    # signals along the route: suggested, drawn against the distance under the map
    assert m.along() == ["Speed (OBD)", "Engine RPM", "Gear (estimated)"]
    assert len(m.profile_plots) == 3 and m.route_km[-1] > 1
    m.set_along("Engine Load", True)
    assert m.along()[-1] == "Engine Load" and len(m.profile_plots) == 4
    # hovering the route: when the car was there and the chosen values
    k = len(m.route_t) // 2
    m.hover_at(k)
    text = m.hover_text_of(k)
    assert text.startswith("<b>16:") and "into the run" in text and "Engine Load: <b>" in text
    assert m.hover_marker.data["x"][0] == pytest.approx(m.route_x[k]) and m._profile_lines[0][0].isVisible()
    assert m.nearest(m.route_x[k], m.route_y[k]) == k
    m.hover_at(None)
    assert not m.hover_text.isVisible()
    # clicking it: the cursor goes there, and every value at that point
    pop = m.click_point(k)
    assert insp.cursor_t == pytest.approx(m.route_t[k])
    assert m.marker.data["x"][0] == pytest.approx(m.route_x[k])
    assert pop.table.rowCount() == len(m.signal_names())
    pop.select("Engine Coolant Temperature")
    pop._along()
    assert "Engine Coolant Temperature" in m.along()
    pop.filter.setText("rpm")
    assert sum(not pop.table.isRowHidden(i) for i in range(pop.table.rowCount())) == 1
    pop.select("Engine RPM")
    pop._colour()
    assert m.color_by.currentText() == "Engine RPM" and m.colorbar is not None
    m.background.setChecked(False)
    m.close()


def test_time_of_day_right_axis_gears_and_a_report(window, qtbot, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.data_inspector import clock

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    # the time of day: the log starts at 16:05:12
    assert insp.start_of_day() is None
    insp.tools["clock"].setChecked(True)
    assert insp.start_of_day() == pytest.approx(16 * 3600 + 5 * 60 + 12)
    insp.plot_signals([["Speed (OBD)"], ["Engine RPM"]])
    first, second = insp.plot_items
    # above the first plot the time of day; below every plot the time into the run (a 2-minute log: m:ss)
    top = first.getAxis("top")
    assert top.isVisible() and top.labelText == "time of day" and not second.getAxis("top").isVisible()
    assert top.tickStrings([0.0, 60.0], 1.0, 10.0) == ["16:05:12", "16:06:12"]
    assert top.tickSpacing(0.0, 120.0, 400)[0] == (30, (-top.start) % 30)  # on whole half minutes of the clock
    bottom = second.getAxis("bottom")
    assert bottom.mode == "elapsed" and bottom.labelText == "time (m:ss)"
    assert bottom.tickStrings([0.0, 90.0], 1.0, 30.0) == ["0:00", "1:30"]
    assert bottom.tickStrings([12.5], 1.0, 0.5) == ["0:12.5"]
    assert clock(3600 * 25 + 1.25, True) == "01:00:01.2"
    insp.tools["clock"].setChecked(False)
    assert not insp.plot_items[0].getAxis("top").isVisible()
    # the estimated gear, and engine speed on the right axis of the speed plot
    insp.add_derived("Gear", "gear({Engine RPM}, {Speed (OBD)})", "", plot=False)
    insp.plot_signals([["Speed (OBD)", "Engine RPM"], ["Gear"]])
    insp.set_right_axis("Engine RPM", True)
    assert insp.project.plots[0].right == ["Engine RPM"]
    top, bottom = insp.plot_items
    assert top.getAxis("right").isVisible() and top.getAxis("right").labelText == "rpm"
    assert len(insp._right_views[id(top)].addedItems) == 1 and len(top.listDataItems()) == 1
    assert bottom.getAxis("right").isVisible()  # an empty margin, so the times line up
    insp.undo()
    assert insp.project.plots[0].right == []
    insp.redo()
    # the map coloured by the gear, and a report of it all
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    m.color_by.setCurrentText("Gear")
    # whole gears get one colour each, with a tick at each gear (not 1.5, 2.5)
    from nervus.gui.views.inspector_map import GEAR, whole_steps

    gears = m.values("Gear")
    assert whole_steps(gears) == np.nanmax(gears) - np.nanmin(gears) + 1 and m.colorbar is not None
    ticks = [label for _v, label in m.colorbar.axis._tickLevels[0]]
    assert ticks == [f"{g:g}" for g in np.arange(np.nanmin(gears), np.nanmax(gears) + 1)]
    assert whole_steps(np.array([0.5, 1.0])) == 0 and whole_steps(np.arange(30.0)) == 0
    # the map's own estimate is the user's gear(...), which knows the number of gears; it follows an edit at once
    assert np.array_equal(m.values(GEAR), gears, equal_nan=True)
    d = insp.project.derived_named("Gear")
    d.expression = "gear({Engine RPM}, {Speed (OBD)}, 8)"
    insp.invalidate()
    assert np.nanmax(m.values(GEAR)) > np.nanmax(gears)
    d.expression = "gear({Engine RPM}, {Speed (OBD)})"
    insp.invalidate()
    path = insp.save_report(str(tmp_path / "trip"))
    assert path.endswith("trip.pdf") and (tmp_path / "trip.pdf").read_bytes().startswith(b"%PDF")
    from nervus.gui.views.inspector_report import report_html

    text, images = report_html(insp, "My drive", m)
    assert "started 16:05:12" in text and "Distance (GPS)" in text and "coloured by Gear" in text
    assert set(images) == {"map", "route", "plots"} and "<td>Engine RPM</td>" in text
    m.close()


def test_elapsed_time_labels() -> None:
    from nervus.gui.views.data_inspector import elapsed

    assert elapsed(0) == "0:00" and elapsed(75) == "1:15" and elapsed(3725) == "1:02:05"
    assert elapsed(-5) == "-0:05" and elapsed(59.96, 1) == "1:00.0" and elapsed(3.25, 2) == "0:03.25"


def test_difference_between_runs_skips_gaps_and_other_times() -> None:
    from nervus.gui.views.data_inspector import on_times

    t = np.array([0.0, 1.0, 2.0, 3.0, 4.0])
    tr = np.array([1.0, 2.0, 3.0])
    out = on_times(t, tr, np.array([10.0, np.nan, 30.0]))  # a gap in the reference is bridged
    assert np.isnan(out[0]) and np.isnan(out[4])  # outside the reference's time: nothing made up
    assert list(out[1:4]) == [10.0, 20.0, 30.0]
    assert np.isnan(on_times(t, tr, np.full(3, np.nan))).all()


def test_units_and_measured_samples(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg

    from nervus.examples import examples_dir
    from nervus.units import METRIC, US

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    run = insp.checked_runs()[0]
    # a log's values keep the times they were measured; they show in the signal's tooltip
    times = insp.measured_times(run, "Speed (OBD)")
    assert times is not None and len(times) > 100
    item = next(
        insp.signals.item(i) for i in range(insp.signals.count()) if insp.signals.item(i).text() == "Speed (OBD)"
    )
    assert "per second; longest gap" in item.toolTip()
    insp.plot_signals([["Speed (OBD)"]])
    insp.tools["samples"].setChecked(True)
    assert any(isinstance(i, pg.ScatterPlotItem) for i in insp.plot_items[0].items)
    # saved and opened again, the measured times stay
    run.result.save(tmp_path / "run.nervres")
    from nervus.sim import SimResult

    assert len(SimResult.load(tmp_path / "run.nervres").measured_times("Speed (OBD)")) == len(times)
    # units: the same log in mph and °F; computed signals still use the file's units
    top = float(np.nanmax(insp.values(run, "Speed (OBD)")))
    insp.add_derived("Speed m/s", "{Speed (OBD)} / 3.6", "m/s", plot=False)
    ms = float(np.nanmax(insp.values(run, "Speed m/s")))
    insp.set_units(US)
    assert insp.unit(run, "Speed (OBD)") == "mph" and insp.unit(run, "Speed (OBD)", raw=True) == "km/h"
    assert float(np.nanmax(insp.values(run, "Speed (OBD)"))) == pytest.approx(top / 1.609344)
    assert float(np.nanmax(insp.values(run, "Speed m/s"))) == pytest.approx(ms)  # m/s was chosen: it stays
    assert insp.unit(run, "Engine Coolant Temperature") == "°F"
    assert (
        "[mph]" in insp.plot_items[0].legend.items[0][1].text or insp.plot_items[0].getAxis("left").labelText == "mph"
    )
    assert window.qsettings.value("inspector/units/speed") == "mph"
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    assert "Top speed: 56 mph" in m.summary.text() and " mi" in m.summary.text()
    m.close()
    insp.set_unit("speed", "km/h")
    assert insp.unit(run, "Speed (OBD)") == "km/h"
    insp.set_units(METRIC)


def test_map_and_dashboard_beside_the_plots(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.data_inspector import DataInspector

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"], ["Engine RPM"]])
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    # docked: a tab beside the plots
    assert insp.side.isVisible() and insp.side.indexOf(m) >= 0 and insp.side_open("map")
    # the dashboard: the values at the cursor (the cursor goes on)
    dash = insp.dashboard_panel()
    assert insp.cursor_t is not None and insp.side.count() == 2
    assert [i.signal for i in dash.dashboard.instruments] == ["Speed (OBD)", "Engine RPM"]  # the plotted ones
    insp._cursors[0].setValue(60.0)
    run = insp.checked_runs()[0]
    speed = float(np.interp(60.0, run.result.t, insp.values(run, "Speed (OBD)")))
    assert dash.widgets[0].value == pytest.approx(speed)
    assert insp.time_text(60.0) == "1:00.0" and "t = 1:00.0" in insp.summary.text()
    # in a window of its own, and docked again when that window closes
    win = insp.float_side("map")
    assert win is not None and win.isVisible() and insp.side.indexOf(m) < 0 and insp.side_open("map")
    win.close()
    assert insp.side.indexOf(m) >= 0 and "map" not in insp._floating
    # the layout is remembered: the next Data Inspector has both tabs again
    insp.float_side("dashboard")
    other = DataInspector(window.sim_model, window)
    assert other.side_open("map") and "dashboard" in other._floating
    other.close_side("dashboard")
    other.close_side("map")
    assert not other.side.isVisible()
    other.deleteLater()
    insp.close_side("dashboard")
    insp.close_side("map")
    assert not insp.side.isVisible() and not insp.side_open("map")


def test_sample_table_and_stepping_the_cursor(window) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"], ["Engine RPM"]])
    table = insp.table_panel()
    run = insp.checked_runs()[0]
    t = run.result.t
    assert insp.cursor_t is not None and table.model.columnCount() == 3
    assert table.model.headerData(1, Qt.Orientation.Horizontal) == "Speed (OBD) [km/h]"
    # ← → step the cursor one sample; the table follows
    insp.move_cursor_to(float(t[10]))
    assert insp.step_cursor(1) == pytest.approx(t[11]) and table.view.currentIndex().row() == 11
    assert insp.step_cursor(-10) == pytest.approx(t[1])
    assert insp.step_cursor(-100) == pytest.approx(t[0])  # not before the start
    # selecting a row moves the cursor
    table.view.selectRow(40)
    assert insp.cursor_t == pytest.approx(t[40])
    text = table.copy()
    assert text.splitlines()[0].startswith("time\tSpeed (OBD) [km/h]") and len(text.splitlines()) == 2
    # a signal added to the plots appears in the table
    insp.plot_signals([["Speed (OBD)", "Engine Load"]])
    assert table.model.columnCount() == 3 and "Engine Load" in table.model.names
    insp.close_side("table")


def test_aligning_runs_and_comparing_by_distance(window) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt

    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    path = str(examples_dir() / "data" / "obd_scanner_log.csv")
    assert insp.load_file(path) and insp.load_file(path)
    for k in range(insp.runs.count()):
        insp.runs.item(k).setCheckState(Qt.CheckState.Checked)
    first, second = insp.checked_runs()
    insp.plot_signals([["Speed (OBD)"]])
    # one run shown 5 s later: its curve, cursor values and the difference follow
    insp.shift_run(second.label, 5.0)
    assert insp.run_t(second)[0] == pytest.approx(first.result.t[0] + 5.0)
    assert insp.project.offsets == {second.label: 5.0}
    assert "later" in insp.runs.item(1).toolTip() and insp.runs.item(1).font().italic()
    xs = [c.xData[0] for c in insp.plot.listDataItems()]
    assert xs[1] - xs[0] == pytest.approx(5.0)
    # aligned again on an event: the speed first above 5 km/h
    shifts = insp.align_runs("{Speed (OBD)} > 5")
    assert shifts[second.label] == pytest.approx(0.0, abs=1e-9) and not insp.project.offsets
    insp.shift_run(second.label, -3.0)
    data = insp.project.to_dict()
    from nervus.inspector_project import InspectorProject

    assert InspectorProject.from_dict(data).offsets == {second.label: -3.0}  # saved with the project
    with pytest.raises(ValueError, match="never holds"):
        insp.align_runs("{Speed (OBD)} > 500")
    # against the distance: a computed Distance as every time plot's x
    assert insp.against_distance() == "Distance"
    assert insp.project.plots[0].x_signal == "Distance" and insp.project.derived_named("Distance").unit == "km"
    curve = insp.plot.listDataItems()[0]
    assert curve.xData[-1] == pytest.approx(1.4, abs=0.2)  # about 1.4 km


def test_spectrum_and_performance(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.sim import SimResult

    t = np.arange(0, 40, 0.05)
    v = np.where(t < 2, 0.0, np.minimum(110.0, 12.5 * (t - 2)))
    v = np.where(t > 20, np.maximum(0.0, 110 - 30 * (t - 20)), v)
    shake = 0.2 * np.sin(2 * np.pi * 4.0 * t)
    res = SimResult(t, {"Vehicle speed:0": v.reshape(-1, 1), "Accel:0": shake.reshape(-1, 1)},
                    units={"Vehicle speed:0": "km/h", "Accel:0": "g"})  # fmt: skip
    window.sim_model.clear_runs()
    window.sim_model.add_run(res, "track")
    insp = window.show_inspector()
    insp.plot_signals([["Accel"]])
    insp.tools["spectrum"].setChecked(True)
    assert insp.project.plots[0].spectrum and not insp.project.plots[0].over_time
    curve = insp.plot.listDataItems()[0]
    assert curve.xData[int(np.argmax(curve.yData))] == pytest.approx(4.0, abs=0.1)
    assert insp.plot.getAxis("bottom").labelText == "frequency"
    insp.tools["histogram"].setChecked(True)
    assert not insp.project.plots[0].spectrum  # one or the other
    dlg = insp.performance_dialog()
    whats = [p.what for _r, p in dlg.rows]
    assert "0–100 km/h" in whats and any(w.startswith("100–0 km/h braking") for w in whats)
    zero_to_100 = next(p for _r, p in dlg.rows if p.what == "0–100 km/h")
    assert zero_to_100.value == pytest.approx(8.0, abs=0.1)
    dlg.zoom_to(0)
    assert insp.cursor_t == pytest.approx(dlg.rows[0][1].start)
    dlg.close()


def test_standard_signal_names(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    changes = insp.standard_names()
    run = insp.checked_runs()[0]
    assert changes[run.label]["Speed (OBD)"] == "Vehicle speed" and changes[run.label]["Engine RPM"] == "Engine speed"
    assert "Vehicle speed" in insp.shown_names(run) and "Speed (OBD)" not in insp.shown_names(run)
    assert insp.standard_names() == {}  # nothing left to rename


def test_route_as_gpx(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gpx import read_gpx

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    path = m.export_gpx(str(tmp_path / "route"))
    channels, start = read_gpx(path)
    assert len(channels["Latitude"][0]) == len(m.route_t) and start == pytest.approx(16 * 3600 + 5 * 60 + 12, abs=1)
    insp.close_side("map")


def test_map_marks_other_runs_and_kml(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    log = str(examples_dir() / "data" / "obd_scanner_log.csv")
    assert insp.load_file(log) and insp.load_file(log)  # the same drive twice: "obd_scanner_log.csv (2)"
    from PySide6.QtCore import Qt

    for i in range(insp.runs.count()):
        insp.runs.item(i).setCheckState(Qt.CheckState.Checked)
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    m.reload()
    m.mark.setText("{Speed (OBD)} > 80")
    m.draw()
    assert m.marks and "places where {Speed (OBD)} > 80" in m.status.text()
    m.mark.setText("{No such signal} > 1")
    m.draw()
    assert not m.marks and "no signal named" in m.status.text()
    m.mark.setText("{Speed (OBD)} > 80")
    m.others.setChecked(True)
    assert m._draw_other_runs(m._run()) == 1
    m.draw()
    out = m.export_kml(str(tmp_path / "drive"))
    text = Path(out).read_text(encoding="utf-8")
    assert out.endswith(".kml") and "<LineString>" in text and text.count("<Point>") == len(m.marks)
    m.map_style.setCurrentText("Terrain")
    assert "OpenTopoMap" in m.attribution_text()


def test_value_at_the_cursor_in_a_sparse_log() -> None:
    from nervus.gui.views.data_inspector import value_at

    t = np.array([0.0, 1.0, 2.0, 3.0, 100.0, 101.0])
    y = np.array([10.0, np.nan, 30.0, np.nan, 50.0, np.nan])  # each signal logged at its own times
    assert value_at(t, y, 1.0) == 20.0  # between its own samples
    assert np.isnan(value_at(t, y, 50.0))  # a gap of 98 s: nothing made up
    assert np.isnan(value_at(t, y, -1.0)) and value_at(t, y, 100.0) == 50.0
    assert np.isnan(value_at(t, np.full(6, np.nan), 1.0))


def test_video_in_step_with_the_log(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.inspector_project import InspectorProject

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    video = insp.video_panel()
    assert insp.side_open("video")
    if video.player is None:
        pytest.skip("no Qt Multimedia")
    clip = tmp_path / "dashcam.mp4"
    clip.write_bytes(b"\0" * 64)
    # not decoded: the media backend's thread, still busy with a broken file at teardown, once hung the test run
    monkeypatch.setattr(video.player, "setSource", lambda *_a: None)
    assert video.open_video(str(clip))
    insp.move_cursor_to(42.0)
    assert video.sync_here() == pytest.approx(42.0 - video.position())
    assert video.log_time(10.0) == pytest.approx(video.offset.value() + 10.0)
    data = insp.project.to_dict(tmp_path)
    assert data["video"] == {"path": "dashcam.mp4", "offset": pytest.approx(video.offset.value())}
    back = InspectorProject.from_dict(data, tmp_path)
    assert back.video["path"] == str(clip.resolve())
    insp.close_side("video")


def test_engine_orders_in_a_spectrum(window) -> None:  # type: ignore[no-untyped-def]
    import pyqtgraph as pg

    from nervus.sim import SimResult

    t = np.arange(0, 20, 0.002)
    rpm = np.full(len(t), 3000.0)  # 50 revolutions a second: 2nd order 100 Hz
    shake = 0.3 * np.sin(2 * np.pi * 100.0 * t)
    res = SimResult(t, {"Engine RPM:0": rpm.reshape(-1, 1), "Accel:0": shake.reshape(-1, 1)},
                    units={"Engine RPM:0": "rpm", "Accel:0": "g"})  # fmt: skip
    window.sim_model.clear_runs()
    window.sim_model.add_run(res, "bench")
    insp = window.show_inspector()
    insp.plot_signals([["Accel"]])
    insp.tools["spectrum"].setChecked(True)
    orders = insp.engine_orders(window.sim_model.runs[0], t)
    assert dict(orders) == {0.5: 25.0, 1.0: 50.0, 2.0: 100.0, 4.0: 200.0}
    lines = [i for i in insp.plot.items if isinstance(i, pg.InfiniteLine) and i.label is not None]
    assert sorted(round(line.value()) for line in lines) == [25, 50, 100, 200]
    curve = insp.plot.listDataItems()[0]
    assert curve.xData[int(np.argmax(curve.yData))] == pytest.approx(100.0, abs=0.5)  # the peak is the 2nd order


def test_the_unit_of_a_computed_signal_is_worked_out(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.inspector_dialogs import DerivedDialog

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    dlg = DerivedDialog(insp)
    dlg.name.setText("ratio")
    dlg.expression.setText("{Engine RPM} / {Speed (OBD)}")
    assert "rpm/(km/h)" in dlg.unit.placeholderText()
    dlg.expression.setText("{Engine RPM} + {Speed (OBD)}")
    assert "adds rpm and km/h" in dlg.note.text()
    dlg.expression.setText("{Engine RPM} / {Speed (OBD)}")
    dlg.accept()
    assert insp.project.derived_named("ratio").unit == "rpm/(km/h)"


def test_bookmarks_and_the_notes_table(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.inspector_project import InspectorProject

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)"], ["Engine RPM"]])
    panel = insp.bookmark_panel()
    assert insp.side_open("bookmarks")
    insp.show_time(20, 50)
    mark = panel.add("Pulling away")
    assert mark is not None and (round(mark.start), round(mark.end)) == (20, 50)
    assert mark.plots == [["Speed (OBD)"], ["Engine RPM"]] and panel.marks.item(0, 1).text() == "0:20.0"
    panel.marks.item(0, 3).setText("second gear late")  # edited in the table
    assert insp.project.bookmarks[0].note == "second gear late"
    insp.plot_signals([["Engine Load"]])
    insp.fit()
    assert panel.go_to(0)
    assert [p.signals for p in insp.project.plots] == [["Speed (OBD)"], ["Engine RPM"]]
    assert [round(v) for v in insp.visible_range()] == [20, 50]
    insp.add_note(80, 60, "braking", plot=0)
    assert panel.note_rows() == [(80.0, 1, "braking")] and panel.notes.item(0, 2).text() == "braking"
    assert panel.go_to_note(0) and abs(sum(insp.visible_range()) / 2 - 80) < 1e-6  # centred, the same width
    insp.plot_signals([["Engine Load"], ["Engine RPM"], ["Speed (OBD)"]])
    insp.add_note(80, 60, "braking", plot=0)
    assert panel.go_to(0) and len(insp.project.plots) == 2  # the third plot had nothing of its own
    assert [n.text for n in insp.project.plots[0].notes] == ["braking"]  # going back keeps the notes
    path = insp.project.save(tmp_path / "with_bookmarks")
    back = InspectorProject.load(path).bookmarks
    assert [(b.name, b.note, b.plots) for b in back] == [("Pulling away", "second gear late",
                                                          [["Speed (OBD)"], ["Engine RPM"]])]  # fmt: skip
    panel.marks.selectRow(0)
    panel.remove_selected()
    assert insp.project.bookmarks == [] and panel.marks.rowCount() == 0


def test_many_plots_scroll_by_themselves(insp) -> None:  # type: ignore[no-untyped-def]
    insp.resize(1000, 600)
    insp.set_tall(False)
    insp.plot_signals([[n] for n in ["Motor RPM", "Fordonshastighet", "Kylvätsketemperatur"]])
    names = [insp.signals.item(i).text() for i in range(insp.signals.count())]
    insp.project.plots = [__import__("nervus.inspector_project", fromlist=["Plot"]).Plot([n]) for n in names * 10]
    insp._relayout(lambda: None)  # as Arrange ▾ ▸ One plot per signal does, with 30 plots
    assert insp.tall and insp.plot_height >= 160 and "scroll" in insp.summary.text()


def test_a_stretch_selected_on_the_map_and_in_the_plots(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Engine RPM"]])
    m = insp.map_window()
    m.fetch = lambda z, x, y: None  # no network in tests
    m.reload()
    a, b = len(m.route_t) // 4, len(m.route_t) // 2
    m.shift_click(b)  # the end first: the stretch is the same
    assert "where the stretch ends" in m.status.text()
    m.shift_click(a)
    t0, t1 = float(m.route_t[a]), float(m.route_t[b])
    assert insp.selection == pytest.approx((t0, t1)) and "Selected" in m.status.text()
    x0, x1 = insp.visible_range()  # type: ignore[misc]
    assert x0 <= t0 and x1 >= t1 and x1 - x0 < 1.2 * (t1 - t0)  # the plots show the stretch
    assert len(m.selection_line.xData) == b - a + 1
    insp.set_selection(float(m.route_t[0]), float(m.route_t[9]))  # selected in the plots: drawn on the route
    assert len(m.selection_line.xData) == 10
    insp.clear_selection()
    assert m.selection_line.xData is None or len(m.selection_line.xData) == 0
    assert m.select_between(a, a) is None
    insp.close()


def test_laps_from_a_point_on_the_map(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.sim import SimResult

    t = np.arange(0, 200, 0.5)  # three laps of a 60 s circuit, starting 10 s before the line
    angle = 2 * np.pi * (t - 10) / 60
    lat = 59.33 + 0.0018 * np.sin(angle)
    lon = 18.06 + 0.0035 * (1 - np.cos(angle))
    speed = 60 + 5 * np.sin(angle)
    result = SimResult.from_channels({"Latitude": (t, lat), "Longitude": (t, lon), "Speed": (t, speed)})
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    window.sim_model.add_run(result, "circuit")
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.reload()
    k = int(np.argmin(np.hypot(m.route_lat - 59.33, m.route_lon - 18.06) + (m.route_t > 30)))  # the line, lap 1
    pop = m.click_point(k)
    assert pop.laps_btn.isEnabled()
    pop._laps()
    labels = [r.label for r in window.sim_model.runs]
    assert labels == ["circuit", "circuit lap 1", "circuit lap 2", "circuit lap 3"]
    assert "3 laps" in m.status.text() and "1:00.0" in m.status.text() and "(best)" in m.status.text()
    lap = window.sim_model.runs[1].result
    assert lap.t[-1] - lap.t[0] == pytest.approx(60.0, abs=1.0)
    assert insp.split_laps("circuit", "Latitude", "Longitude", 50.0, 10.0) == []
    assert "no whole lap" in insp.summary.text()
    insp.close()


def test_mda_style_axes_heights_zoom_and_timeline(insp) -> None:  # type: ignore[no-untyped-def]
    """An axis per signal or per unit beside each other, a plot taller than the others, a rectangle zoom, a
    double-click on an axis to show all again, and the timeline under the plots."""
    from PySide6.QtCore import QRectF

    _check(insp, "Motor RPM")
    _check(insp, "Fordonshastighet")
    _check(insp, "Kylvätsketemperatur")
    item = insp.plot_items[0]
    assert len(item.vb.addedItems) >= 3 and insp._axis_boxes.get(id(item), (None, []))[1] == []
    insp.set_axes("signal", 0)
    extras = insp._axis_boxes[id(item)][1]
    assert len(extras) == 2  # the first signal on the plot's own axis, the other two beside it
    assert item.getAxis("left").labelText == "Motor RPM [rpm]"
    assert [ax.labelText for _v, ax, _f in extras] == ["Fordonshastighet [km/h]", "Kylvätsketemperatur [°C]"]
    assert all(len(v.addedItems) == 1 for v, _a, _f in extras)
    insp.set_axes("unit", 0)
    assert len(insp._axis_boxes[id(item)][1]) == 2  # rpm, km/h, °C: three units
    insp.add_plot()
    _check(insp, "Motor RPM x1000")  # a plot with one axis gets the same room on the left: the times line up
    assert insp.plot_items[1].getAxis("left").fixedWidth > insp.plot_items[0].getAxis("left").fixedWidth
    insp.set_axes("shared", 0)
    assert insp._axis_boxes[id(item)][1] == [] and item.getAxis("left").parentItem() is item

    insp.resize_plot(0, 2.0)
    assert insp.project.plots[0].size == 2.0
    assert insp.area.ci.layout.rowStretchFactor(0) == 2 * insp.area.ci.layout.rowStretchFactor(1)
    for _ in range(10):
        insp.resize_plot(1, 0.5)
    assert insp.project.plots[1].size == 0.25  # not below a quarter
    data = insp.project.to_dict()
    assert data["plots"][0]["size"] == 2.0 and data["plots"][0]["axes"] == "shared"

    insp.zoom_rect(item.vb, QRectF(0.5, 900, 0.5, 400))
    assert insp.project.xrange == (0.5, 1.0)
    x0, x1 = insp.timeline.region.getRegion()
    assert (round(x0, 3), round(x1, 3)) == (0.5, 1.0)  # the timeline's window follows
    insp.fit_values(0)
    assert item.vb.autoRangeEnabled()[1]
    insp.fit_time()
    assert insp.project.xrange is None and item.vb.autoRangeEnabled()[0]
    insp.timeline.region.setRegion((0.25, 0.75))  # dragging the window moves the plots
    assert tuple(round(v, 3) for v in item.vb.viewRange()[0]) == (0.25, 0.75)
    insp.tools["timeline"].setChecked(False)
    assert insp.timeline.isHidden()
    insp.tools["timeline"].setChecked(True)


def test_a_right_drag_or_alt_drag_zooms_into_a_rectangle(insp) -> None:  # type: ignore[no-untyped-def]
    from types import SimpleNamespace

    from PySide6.QtCore import QPointF, Qt

    _check(insp, "Motor RPM")
    vb = insp.plot_items[0].vb

    def drag(button, a, b, finish, mods=Qt.KeyboardModifier.NoModifier):  # type: ignore[no-untyped-def]
        """A drag event as pyqtgraph gives it to a view."""
        return SimpleNamespace(button=lambda: button, modifiers=lambda: mods, pos=lambda: b, accept=lambda: None,
                               **{"buttonDownPos": lambda _b=None: a, "isFinish": lambda: finish})  # fmt: skip

    r = vb.boundingRect()
    a = QPointF(r.left() + r.width() * 0.25, r.top() + r.height() * 0.2)
    b = QPointF(r.left() + r.width() * 0.75, r.top() + r.height() * 0.8)
    before = vb.viewRange()[0]
    vb.mouseDragEvent(drag(Qt.MouseButton.RightButton, a, b, False))  # the rectangle shows while dragging
    assert vb.rbScaleBox.isVisible()
    vb.mouseDragEvent(drag(Qt.MouseButton.RightButton, a, b, True))
    assert not vb.rbScaleBox.isVisible()
    x0, x1 = vb.viewRange()[0]
    assert before[0] < x0 < x1 < before[1] and insp.project.xrange is not None
    insp.fit_time()
    vb.mouseDragEvent(drag(Qt.MouseButton.RightButton, a, a + QPointF(2, 1), True))  # a slip: no zoom
    assert insp.project.xrange is None
    vb.mouseDragEvent(drag(Qt.MouseButton.LeftButton, a, b, True, Qt.KeyboardModifier.AltModifier))  # a trackpad
    assert insp.project.xrange is not None


def test_axes_and_height_in_the_plot_settings(insp) -> None:  # type: ignore[no-untyped-def]
    _check(insp, "Motor RPM")
    _check(insp, "Fordonshastighet")
    dlg = insp.plot_settings(0)
    dlg.axes.setCurrentIndex(dlg.axes.findData("unit"))
    dlg.plot_size.setValue(1.5)
    dlg.accept()
    assert insp.project.plots[0].axes == "unit" and insp.project.plots[0].size == 1.5
    assert len(insp._axis_boxes[id(insp.plot_items[0])][1]) == 1


def test_a_smoothed_copy_of_a_signal(insp) -> None:  # type: ignore[no-untyped-def]
    _check(insp, "Motor RPM")
    insp.add_plot()
    _check(insp, "Fordonshastighet")
    new = insp.smoothed_copy("Motor RPM", "average", 1.0)
    assert new == "Motor RPM (average 1 s)"
    assert insp.project.plot_of(new) == insp.project.plot_of("Motor RPM") == 0  # beside the original
    d = insp.project.derived_named(new)
    assert d is not None and d.expression == "smooth({Motor RPM}, 1)" and d.unit == "rpm"
    run = insp.checked_runs()[0]
    y = insp.values(run, new)
    assert y is not None and abs(float(y[-1]) - 1800.0) < 1.0  # the mean of the last second's samples
    assert insp.smoothed_copy("Motor RPM", "average", 1.0) == new and len(insp.project.derived) == 1  # once
    assert insp.smoothed_copy("Motor RPM", "median", 1.0) == "Motor RPM (median 1 s)"
    assert insp.smoothed_copy("Motor RPM", "lowpass", 2.0) == "Motor RPM (low-pass 2 s)"
    assert insp.smoothed_copy("No such signal", "average", 1.0) is None


def test_dragging_signals_onto_a_plot(insp, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Drag signals from the list onto a plot: a menu asks where (this plot, a new plot above or below, the right
    axis), as INCA's MDA does; dropped below the plots they get a new plot of their own."""
    from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
    from PySide6.QtGui import QDropEvent

    from nervus.gui.views.inspector_widgets import dropped_signals

    _check(insp, "Motor RPM")
    items = insp.signals.findItems("Fordonshastighet", Qt.MatchFlag.MatchExactly)
    mime = insp.signals.mimeData(items)
    assert dropped_signals(mime) == ["Fordonshastighet"]

    insp.drop_signals(["Fordonshastighet"], 0, "same")
    assert [p.signals for p in insp.project.plots] == [["Motor RPM", "Fordonshastighet"]]
    ticked = insp.signals.findItems("Fordonshastighet", Qt.MatchFlag.MatchExactly)[0]  # the list is new
    assert ticked.checkState() == Qt.CheckState.Checked
    insp.drop_signals(["Kylvätsketemperatur"], 0, "above")
    assert [p.signals for p in insp.project.plots] == [["Kylvätsketemperatur"], ["Motor RPM", "Fordonshastighet"]]
    insp.drop_signals(["Fordonshastighet"], 1, "below")  # moved out of plot 1 into a new plot under it
    assert [p.signals for p in insp.project.plots] == [["Kylvätsketemperatur"], ["Motor RPM"], ["Fordonshastighet"]]
    insp.drop_signals(["Kylvätsketemperatur"], 1, "right")  # plot 0 is left empty: it goes
    assert [p.signals for p in insp.project.plots] == [["Motor RPM", "Kylvätsketemperatur"], ["Fordonshastighet"]]
    assert insp.project.plots[0].right == ["Kylvätsketemperatur"]

    # a real drop on the first plot opens the menu; its "New plot below" puts the signal there
    insp.refresh()
    qtbot.wait(50)
    rect = insp.plot_items[0].sceneBoundingRect()
    pos = insp.area.mapFromScene(rect.center())
    data = QMimeData()
    data.setData("application/x-nervus-signals", b"Motor RPM x1000")
    event = QDropEvent(QPointF(pos), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)  # fmt: skip
    insp.area.dropEvent(event)
    menu = insp._drop_menu
    labels = [a.text() for a in menu.actions() if a.text()]
    assert labels[-4:] == ["Add to this plot", "New plot above", "New plot below", "Add on this plot's right axis"]
    next(a for a in menu.actions() if a.text() == "New plot below").trigger()
    menu.close()
    assert insp.project.plots[1].signals == ["Motor RPM x1000"]
    assert insp.signals_dropped(["Fordonshastighet"], QPointF(-10, 1e6), QPoint()) is None  # under every plot
    assert insp.project.plots[-1].signals == ["Fordonshastighet"]


def test_map_marks_chosen_from_the_signals(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir
    from nervus.gui.views.inspector_mark import Condition, mark_expression, parse_number

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    m = insp.map_window()
    m.fetch = lambda z, x, y: None
    m.background.setChecked(False)
    m.reload()
    dlg = m.choose_marks()
    assert "Speed (OBD)" in dlg.names and "Gear (estimated)" in dlg.names and "Latitude" not in dlg.names
    assert not dlg.buttons.button(dlg.buttons.StandardButton.Ok).isEnabled()  # no number yet
    row = dlg.rows[0]
    row.signal.setCurrentText("Speed (OBD)")
    assert row.unit.text() == "km/h" and " to 90" in row.value.placeholderText()  # the range in this run
    row.op.setCurrentText(">")
    row.value.setText("80")
    assert dlg.expression() == "{Speed (OBD)} > 80" and "in this run" in dlg.preview.text()
    second = dlg.add_row()
    second.signal.setCurrentText("Engine RPM")
    second.op.setCurrentText("≥")
    second.value.setText("2500,5")  # a decimal comma
    assert dlg.expression() == "({Speed (OBD)} > 80) and ({Engine RPM} >= 2500.5)"
    dlg.join.setCurrentIndex(1)
    assert " or " in dlg.expression()
    dlg.remove_row(second)
    dlg.accept()
    assert m.mark.text() == "{Speed (OBD)} > 80" and m.marks
    again = m.choose_marks()  # opens as it was left
    assert again.expression() == "{Speed (OBD)} > 80"
    again.reject()
    m.mark.setText("{Gear (estimated)} == 2")  # the estimated gear works in a mark too
    m.draw()
    assert "places where" in m.status.text()
    assert mark_expression([Condition("Speed", "<", -8, change=True)]) == "ddt({Speed}) < -8"
    assert parse_number("−8") == -8 and parse_number("abc") is None


def test_changing_the_map_background_reloads_every_tile(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage

    from nervus.examples import examples_dir

    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    png = bytes(data.data())
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    m = insp.map_window()
    asked: list[tuple[int, int, int]] = []
    m.fetch = lambda z, x, y: asked.append((z, x, y)) or png
    m.reload()
    m.load_tiles()
    qtbot.waitUntil(lambda: len(m._tiles) > 0, timeout=5000)
    before = len(asked)
    m.map_style.setCurrentText("Terrain")
    assert not m._tiles  # the streets went, every tile of the view loads again
    qtbot.waitUntil(lambda: len(m._tiles) > 0 and len(m._tiles) == len(asked) - before, timeout=5000)
    assert set(m._tiles) == set(asked[before:])
    z, x, y = next(iter(m._tiles))
    m._tiles.pop((z, x, y))
    m._place_tile("Streets", z, x, y, png)  # a late tile of the old background: not drawn
    assert (z, x, y) not in m._tiles


def test_computed_signal_formulas_and_signal_search(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.inspector_dialogs import DerivedDialog

    # a Swedish app's log: the engine speed and the speeds named in Swedish, the GPS speed beside the car's
    (tmp_path / "tur.csv").write_text(
        "Device Time,Motor RPM(rpm),Hastighet (GPS)(km/h),Fordonshastighet(km/h)\n"
        + "".join(
            f"18-Nov-2026 14:{k // 60:02d}:{k % 60:02d}.000,{1500 + k},{20 + k / 10},{21 + k / 10}\n" for k in range(60)
        ),
        encoding="utf-8",
    )
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(tmp_path / "tur.csv"))
    dlg = DerivedDialog(insp)
    labels = [dlg.formulas.itemText(i) for i in range(dlg.formulas.count())]
    dlg._use_formula(next(i for i, label in enumerate(labels) if label.startswith("Gear (")))
    assert dlg.name.text() == "Gear" and dlg.expression.text() == "gear({Motor RPM}, {Fordonshastighet}, 6)"
    assert dlg.check()
    dlg._use_formula(next(i for i, label in enumerate(labels) if label.startswith("Distance")))
    assert dlg.name.text() == "Distance" and dlg.unit.text() == "km"  # the name follows the formula
    # the signal list: type to search, pick one, and it goes in the expression at the cursor
    completer = dlg.names.completer()
    completer.setCompletionPrefix("hast")
    found = [completer.completionModel().index(i, 0).data() for i in range(completer.completionCount())]
    assert found == ["Fordonshastighet", "Hastighet (GPS)"]
    dlg.expression.setText("2 * ")
    dlg._insert("Hastighet (GPS)")
    assert dlg.expression.text() == "2 * {Hastighet (GPS)}" and dlg.names.currentText() == ""
    dlg.expression.setText("gear()")  # without its signals: says how to write it
    assert (
        not dlg.check()
        and "write it as gear({engine speed}, {vehicle speed}, number of gears or the car" in dlg.note.text()
    )


def test_hovering_a_plot_shows_the_values_there(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(examples_dir() / "data" / "obd_scanner_log.csv"))
    insp.plot_signals([["Speed (OBD)", "Engine RPM"]])
    insp.resize(1200, 800)
    qtbot.wait(50)
    item = insp.plot_items[0]
    rows = insp.hover_values(0, 60.0)
    assert [r[0] for r in rows] == ["Speed (OBD)", "Engine RPM"] and all(np.isfinite(r[1]) for r in rows)
    insp._hover_moved(item.vb.mapViewToScene(pg.Point(60.0, 10.0)))
    _item, text, dots = insp._hover
    shown = text.textItem.toPlainText()
    assert "Speed (OBD)" in shown and "km/h" in shown and "1:00" in shown
    assert len(dots.data) == 2 and dots.data["x"][0] == pytest.approx(60.0)
    insp._hover_moved(pg.Point(-50.0, -50.0))  # off the plots: gone
    assert insp._hover is None and text.scene() is None


def test_measure_the_gear_ratios_from_all_runs(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QDialog

    from nervus.gui.views.inspector_dialogs import DerivedDialog
    from nervus.gui.views.inspector_gears import GearRatiosDialog

    ratios = [125.0, 68.0, 41.0, 29.0, 24.0, 20.0]

    def drive(name: str, gears: list[int], speeds: list[float]) -> str:
        rows, k = [], 0
        for gear, v in zip(gears, speeds, strict=True):
            for j in range(120):
                speed = v + (j % 7) - 3
                rows.append(f"18-Nov-2026 {14 + k // 3600:02d}:{k // 60 % 60:02d}:{k % 60:02d}.000,"
                            f"{speed * ratios[gear - 1]:.0f},{speed:.1f}\n")  # fmt: skip
                k += 1
        (tmp_path / name).write_text("Device Time,Motor RPM(rpm),Fordonshastighet(km/h)\n" + "".join(rows))
        return str(tmp_path / name)

    insp = window.show_inspector()
    window.sim_model.clear_runs()
    # one drive in town (1st and 2nd), one on the motorway (2nd to 6th): neither has every gear
    assert insp.load_files([drive("town.csv", [1, 2], [12, 20]), drive("away.csv", [2, 3, 4, 5, 6],
                                                                         [20, 35, 50, 65, 90])]) == 2  # fmt: skip
    gears = GearRatiosDialog(insp)
    assert len(gears.drives) == 2 and [g.gear for g in gears.found] == [1, 2, 3, 4, 5, 6]
    assert gears.ratios() == pytest.approx(ratios, rel=0.03) and gears.check()
    gears.table.cellWidget(2, 0).setCurrentIndex(3)  # two rows as 4th: not allowed
    assert not gears.check() and "same gear" in gears.note.text()
    gears.table.cellWidget(2, 0).setCurrentIndex(2)
    gears.gears.setValue(5)  # fewer gears than found: the five most driven
    assert len(gears.found) == 5
    # from the Compute dialog: the formula with the measured ratios
    monkeypatch.setattr(GearRatiosDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    dlg = DerivedDialog(insp)
    dlg._use_formula(1)
    text = dlg.expression.text()
    assert text.startswith("gear({Motor RPM}, {Fordonshastighet}, [12") and text.count(",") == 7
    assert dlg.name.text() == "Gear" and dlg.check()
