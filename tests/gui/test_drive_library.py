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
