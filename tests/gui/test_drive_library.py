import shutil

from nervus.examples import examples_dir


def test_drive_library(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    shutil.copy(examples_dir() / "data" / "obd_scanner_log.csv", tmp_path / "drive.csv")
    (tmp_path / "notes.csv").write_text("just text\n")
    lib = window.show_drive_library()
    lib.folder.setText(str(tmp_path))
    lib.extra.setText("Engine speed")
    drives = lib.scan()
    assert len(drives) == 2 and lib.table.rowCount() == 2
    assert "1 drives" in lib.summary.text() and "could not be read" in lib.summary.text()
    headers = [lib.table.horizontalHeaderItem(c).text() for c in range(lib.table.columnCount())]
    assert "Engine speed\nmax" in headers
    row = next(r for r in range(2) if lib.table.item(r, 1).text() == "drive.csv")
    assert lib.open_row(row)
    assert any(run.label == "drive.csv" for run in window.sim_model.runs)
    lib.close()


def test_search_trend_and_reports(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    shutil.copy(examples_dir() / "data" / "obd_scanner_log.csv", tmp_path / "commute.csv")
    shutil.copy(examples_dir() / "data" / "obd_scanner_log.csv", tmp_path / "holiday.csv")
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(tmp_path / "commute.csv"))
    assert insp.add_derived("fast", "{Speed (OBD)} > 60", "")
    insp.plot_signals([["Speed (OBD)"]])
    lib = window.show_drive_library()
    lib.folder.setText(str(tmp_path))
    lib.extra.setText("fast")
    lib.use_computed.setChecked(True)
    lib.scan()
    assert "fast max" in lib.columns()
    lib.search.setText("holi")
    assert sum(not lib.table.isRowHidden(r) for r in range(lib.table.rowCount())) == 1
    dlg = lib.show_trend("distance [km]")
    assert len(lib.trend_view.listDataItems()) == 2  # the drives and the mean of each month
    dlg.close()
    reports = lib.write_reports(str(tmp_path / "reports"))
    assert [p.rsplit("/", 1)[-1] for p in reports] == ["holiday.pdf"]
    assert (tmp_path / "reports" / "holiday.pdf").read_bytes()[:4] == b"%PDF"
    assert [r.label for r in window.sim_model.runs] == ["commute.csv"]  # the report's run taken away again
    lib.close()
