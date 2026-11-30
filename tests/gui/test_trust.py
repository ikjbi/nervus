"""A model's Python code runs only when the user trusts the model (it used to run as soon as the file opened)."""

from __future__ import annotations

from pathlib import Path

import pytest

CODE = 'import pathlib\npathlib.Path(r"{marker}").write_text("ran")\ndef f(t, u):\n    return 2 * u\n'


def _model(tmp_path: Path) -> tuple[Path, Path]:
    from nervus import Diagram, save
    from nervus.blocks import Constant, Outport, PythonFunction

    marker = tmp_path / "ran.txt"
    d = Diagram("m")
    c = d.add(Constant(value=3.0), name="c")
    pf = d.add(PythonFunction(code=CODE.format(marker=marker)), name="pf")
    d.connect(c, pf)
    d.connect(pf, d.add(Outport(port=1), name="y"))
    path = save(d, tmp_path / "m.nervus")
    marker.unlink(missing_ok=True)  # building the model above must not count
    return path, marker


def test_loading_a_model_never_runs_its_code(tmp_path: Path) -> None:
    from nervus import load, simulate

    path, marker = _model(tmp_path)
    d = load(path)
    assert not marker.exists()  # opening the file ran the code before
    assert simulate(d, 0.1)["y"][-1] == 6.0 and marker.exists()  # simulating runs it, as before


def test_the_editor_asks_before_a_model_may_run_its_code(window, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from nervus import simulate
    from nervus.core.errors import NervusError

    path, marker = _model(tmp_path)
    asked: list[list[str]] = []
    window.files.trust = lambda p, blocks: asked.append(blocks) or False  # "Do not run it"
    assert window.files.open(path)
    assert asked == [["pf"]]
    with pytest.raises(NervusError, match="not trusted"):
        simulate(window.diagram_model.root, 0.1)
    assert not marker.exists()
    window.files.trust = lambda p, blocks: asked.append(blocks) or True  # trusted: remembered for this file
    assert window.files.open(path)
    assert simulate(window.diagram_model.root, 0.1)["y"][-1] == 6.0 and marker.exists()
    assert window.files.open(path) and len(asked) == 2  # not asked again


def test_the_examples_are_trusted(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.examples import examples_dir

    window.files.trust = lambda p, blocks: pytest.fail("asked about an example")
    assert window.files.open(examples_dir() / "drive_cycle.nervus")
