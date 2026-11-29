"""Data Inspector projects: names, plots and the file (without the GUI)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from nervus.inspector_project import InspectorProject, Plot, RefLine, Source, clashes, replace_names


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
        plots=[Plot(["a", "b"], lines=[RefLine(True, 2.0, "event"), RefLine(False, 5.0)]), Plot(["c"])]
    )
    p.split()
    assert [q.signals for q in p.plots] == [["a"], ["b"], ["c"]]
    assert all(any(line.vertical for line in q.lines) for q in p.plots)  # the time line in every plot
    assert sum(not line.vertical for q in p.plots for line in q.lines) == 1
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
