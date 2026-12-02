"""A log of LIN frames in the Data Inspector: it asks for the LDF file and plots the signals."""

from __future__ import annotations


def test_a_lin_log_asks_for_its_ldf(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QFileDialog

    from nervus.examples import examples_dir
    from nervus.lin import load_ldf, simulate, write_frames

    ldf_path = examples_dir() / "data" / "body.ldf"
    log = write_frames(simulate(load_ldf(ldf_path), 1.0, {"WindowPos": lambda t: 50 * t}), tmp_path / "door.csv")
    asked: list[str] = []

    def answer(_parent, title, *_args):  # type: ignore[no-untyped-def]
        asked.append(title)
        return (str(ldf_path) if len(asked) == 1 else "", "")

    monkeypatch.setattr(QFileDialog, "getOpenFileName", answer)
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(log))
    assert asked == ["LDF file to decode the LIN log"]
    run = window.sim_model.runs[-1]
    assert "WindowPos" in run.result.names() and run.dbc == str(ldf_path)
    assert not insp.load_file(str(log))  # cancelled: nothing is opened
    insp.close()
