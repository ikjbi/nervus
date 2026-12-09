"""Data Inspector: several logs at once, and the splash screen's shortest time."""

from __future__ import annotations

import itertools

import pytest
from PySide6.QtWidgets import QFileDialog


def _csv(path, rpm: int) -> str:  # type: ignore[no-untyped-def]
    path.write_text(f"Device Time,Engine RPM(rpm)\n18-Nov-2020 14:32:01.000,{rpm}\n"
                    f"18-Nov-2020 14:32:02.000,{rpm + 100}\n", encoding="utf-8")  # fmt: skip
    return str(path)


def test_load_several_logs_and_tick_the_ones_to_see(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    paths = [_csv(tmp_path / f"drive{k}.csv", 800 + k) for k in range(3)]
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: (paths, ""))
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    insp._load()
    assert [r.label for r in window.sim_model.runs] == ["drive0.csv", "drive1.csv", "drive2.csv"]
    assert insp.checked_run_labels() == ["drive0.csv"]  # the others wait in Runs to be ticked
    insp.open_log()  # the File menu's Open vehicle log: the same, and the ticked run stays
    assert len(window.sim_model.runs) == 6 and insp.checked_run_labels() == ["drive0.csv"]


def test_runs_show_date_start_length_and_size(window, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import datetime as dt

    from nervus.gui.views.inspector_runs import FACTS_ROLE, duration, file_size, run_facts

    path = _csv(tmp_path / "2026-11-28 17-04-34.csv", 800)
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_files([path]) == 1
    date, start, length, size = insp.runs.item(0).data(FACTS_ROLE)
    # the date from the file name; the start from the log's own clock (14:32), before the name's 17:04
    assert (date, start, length) == ("28 Nov", "14:32", "1 s") and size.endswith(" B")
    assert insp.runs.item(0).text() == "2026-11-28 17-04-34.csv"  # the name itself is unchanged
    insp.runs.resize(520, 200)
    insp.runs.grab()  # drawn without errors, the columns beside the name
    # headings over the columns: all four in a wide list, fewer (from the right) in a narrow one
    insp.runs_header.resize(520, insp.runs_header.height())
    wide = insp.runs_header.columns()
    assert [h for h, _x, _w in wide] == ["Run", "Date", "Start", "Length", "Size"]
    assert all(a[1] + a[2] <= b[1] for a, b in itertools.pairwise(wide[1:]))  # side by side
    insp.runs.resize(300, 200)
    assert [h for h, _x, _w in insp.runs_header.columns()] == ["Run", "Date", "Start"]
    insp.runs_header.grab()
    # no clock in the log: the time from the file name; another year shows the year
    assert run_facts(path, [0.0, 3900.0], None, dt.date(2027, 1, 2))[:3] == ("28 Nov 2026", "17:04", "1 h 05 min")
    assert run_facts(None, [0.0], None) == ("", "", "", "")
    assert [file_size(n) for n in (512, 1234, 12_345_678, 345_000_000)] == ["512 B", "1.2 kB", "12 MB", "345 MB"]
    assert [duration(s) for s in (45, 1380, 3600)] == ["45 s", "23 min", "1 h 00 min"]


def test_several_can_logs_ask_for_the_dbc_once(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    pytest.importorskip("can")
    paths = []
    for k in range(2):
        (tmp_path / f"obd{k}.log").write_text("(1.0) can0 7E8#04410C0C80AAAAAA\n(1.1) can0 7E8#04410C1900AAAAAA\n")
        paths.append(str(tmp_path / f"obd{k}.log"))
    asked: list[str] = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda _p, title, *a: (asked.append(title), ("", ""))[1])
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_files(paths) == 2
    assert len(asked) == 1  # no DBC for the first: none for the second either, without asking again
    assert window.sim_model.runs[-1].result["rpm"][-1] == 1600.0


def test_the_splash_stays_a_moment_on_a_fast_computer(qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QWidget

    from nervus.gui.views import splash as splash_module

    splash = splash_module.Splash()
    splash.show()
    window = QWidget()
    window.show()
    splash.finish(window)  # at once: it stays up the shortest time
    assert splash.isVisible()
    qtbot.waitUntil(lambda: not splash.isVisible(), timeout=3000)
    late = splash_module.Splash()
    late.show()
    late.shown_at -= splash_module.SHORTEST  # it has been up long enough: closes with the window
    late.finish(window)
    assert not late.isVisible()
    window.close()


def test_more_logs_than_the_runs_list_holds(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.models.simulation_model import MAX_RUNS

    paths = [_csv(tmp_path / f"d{k}.csv", 800) for k in range(MAX_RUNS + 2)]
    told: list[str] = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.information", lambda _p, _t, text, *a: told.append(text))
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_files(paths) == MAX_RUNS and told
    assert window.sim_model.runs[0].label == "d0.csv"  # the first ones, not pushed out by the last
    insp.remove_run("d0.csv")
    assert len(window.sim_model.runs) == MAX_RUNS - 1 and window.sim_model.runs[0].label == "d1.csv"
