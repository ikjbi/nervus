"""The history of a calibration (nervus.cal_history)."""

import numpy as np

from nervus.cal_history import ChangeHistory


def test_changes_are_kept_in_the_file_and_read_back(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "ecu.calhistory"
    h = ChangeHistory(path)
    h.record("idle_rpm", 800, 850, who="anna", why="idle too low when cold", source="editor")
    h.record("spark_map", [[1.0, 2.0], [3.0, 4.0]], np.array([[1.0, 2.5], [3.0, 4.0]]), who="anna", cell="[0][1]")
    h.record("idle_rpm", 850, 820, who="björn", why="back a bit")
    again = ChangeHistory(path)
    assert [c.name for c in again] == ["idle_rpm", "spark_map", "idle_rpm"]
    assert again.changes[1].new == [[1.0, 2.5], [3.0, 4.0]] and again.changes[1].summary() == "spark_map[0][1]: 2 → 2.5"
    assert str(again.changes[0]).endswith("anna  idle_rpm: 800 → 850  (idle too low when cold)")
    assert [c.who for c in again.of("idle_rpm")] == ["anna", "björn"]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 3  # appended, one line each


def test_going_back_to_before_a_change() -> None:
    h = ChangeHistory()  # in memory only
    a = h.record("idle_rpm", 800, 850)
    h.record("spark", 10.0, 12.0)
    h.record("idle_rpm", 850, 900)
    assert h.state_before(a) == {"idle_rpm": 800, "spark": 10.0}  # everything changed since, as it was
    assert h.state_before(h.changes[1]) == {"spark": 10.0, "idle_rpm": 850}


def test_the_history_in_a_data_set_comment(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.datasets import Value, read_dcm, write_dcm

    h = ChangeHistory()
    h.record("idle_rpm", 800, 850, who="anna", why="cold idle")
    h.record("other", 1, 2, who="anna")
    comment = h.as_comment({"idle_rpm"})
    assert "idle_rpm: 800 → 850" in comment and "other" not in comment
    path = write_dcm({"idle_rpm": Value("VALUE", 850.0)}, tmp_path / "x.dcm", "tuned\n" + comment)
    assert read_dcm(path)["idle_rpm"].values == 850.0 and "cold idle" in path.read_text(encoding="latin-1")
    assert ChangeHistory().as_comment() == ""
