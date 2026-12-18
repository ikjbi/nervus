"""Model Reference: another model file used as a block."""

from pathlib import Path

import numpy as np
import pytest

from nervus import Diagram, simulate
from nervus.blocks import Gain, Inport, ModelReference, Outport, Scope, Sine, Sum, UnitDelay
from nervus.core import Variable
from nervus.core.errors import ModelError, ParameterError
from nervus.io import load, save


def component(folder: Path, gain: float = 3.0, name: str = "controller") -> Path:
    """y = K * u (K = gain, a workspace variable) and a delayed copy: a component model of its own."""
    d = Diagram(name)
    d.workspace.add(Variable("K", gain))
    u = d.add(Inport(port=1, sample_time=0.01), name="u")
    d.chain(u, d.add(Gain(gain="K"), name="k"), d.add(Outport(port=1), name="y"))
    d.chain(u, d.add(UnitDelay(), name="z"), d.add(Outport(port=2), name="y_old"))
    path = folder / f"{name}.nervus"
    save(d, path)
    return path


def top(folder: Path, **params: object) -> Diagram:
    d = Diagram("top")
    ref = d.add(ModelReference(**params), name="ctrl")
    d.source_path = str(folder / "top.nervus")
    ref.set_param("model_file", "controller.nervus")
    d.connect(d.add(Sine(), name="s"), ref)
    d.connect((ref, 0), d.add(Scope()))
    d.connect((ref, 1), d.add(Scope()))
    return d


def test_runs_the_referenced_model(tmp_path: Path) -> None:
    component(tmp_path)
    d = top(tmp_path)
    ref = d.block("ctrl")
    assert ref.num_inputs() == 1 and ref.num_outputs() == 2
    r = simulate(d, 1.0)
    assert np.allclose(r["ctrl/k"], 3 * r["ctrl/u"])


def test_each_instance_has_its_own_parameter_values(tmp_path: Path) -> None:
    component(tmp_path)
    d = top(tmp_path)
    ref = d.block("ctrl")
    assert list(ref.mask) == ["K"]
    ref.mask["K"] = 5.0
    r = simulate(d, 0.1)
    assert np.allclose(r["ctrl/k"], 5 * r["ctrl/u"])
    component(tmp_path, gain=7.0)  # the model changes: its structure is read again, the value set here is kept
    ref.reload()
    assert ref.mask["K"] == 5.0


def test_saved_opened_and_read_again(tmp_path: Path) -> None:
    component(tmp_path)
    d = top(tmp_path)
    save(d, tmp_path / "top.nervus")
    inner = Diagram("controller")  # the component changes: y = u + u, two inputs now
    a = inner.add(Inport(port=1, sample_time=0.01), name="a")
    b = inner.add(Inport(port=2), name="b")
    plus = inner.add(Sum(signs="++"), name="plus")
    inner.connect(a, (plus, 0))
    inner.connect(b, (plus, 1))
    inner.connect(plus, inner.add(Outport(port=1), name="y"))
    save(inner, tmp_path / "controller.nervus")
    back = load(tmp_path / "top.nervus")
    assert back.block("ctrl").num_inputs() == 2
    assert back.link_warnings == []


def test_a_missing_model_keeps_the_saved_copy(tmp_path: Path) -> None:
    component(tmp_path)
    save(top(tmp_path), tmp_path / "top.nervus")
    (tmp_path / "controller.nervus").unlink()
    back = load(tmp_path / "top.nervus")
    assert "does not exist; using the copy saved in the model" in back.link_warnings[0]
    assert simulate(back, 0.1)["ctrl/k"][-1] == pytest.approx(3 * np.sin(0.1))


def test_mistakes(tmp_path: Path) -> None:
    d = Diagram("top")
    d.source_path = str(tmp_path / "top.nervus")
    ref = d.add(ModelReference(), name="ctrl")
    with pytest.raises(ParameterError, match="does not exist"):
        ref.set_param("model_file", "nope.nervus")
    assert ref.params["model_file"] == ""
    loop = Diagram("loop")  # a model that refers to itself
    me = loop.add(ModelReference(), name="me")
    me.params["model_file"] = "loop.nervus"
    save(loop, tmp_path / "loop.nervus")
    with pytest.raises(ParameterError, match="refers to itself"):
        ref.set_param("model_file", "loop.nervus")


def test_c_code_matches_the_simulation(tmp_path: Path) -> None:
    from nervus.codegen.sil import back_to_back, find_compiler

    if find_compiler() is None:
        pytest.skip("no C compiler")
    component(tmp_path)
    d = Diagram("with_ref")
    d.source_path = str(tmp_path / "with_ref.nervus")
    ref = d.add(ModelReference(), name="ctrl")
    ref.set_param("model_file", "controller")
    d.connect(d.add(Inport(port=1, sample_time=0.01), name="u"), ref)
    d.connect((ref, 0), d.add(Outport(port=1), name="y"))
    d.connect((ref, 1), d.add(Outport(port=2), name="y_old"))
    k = np.arange(30)
    res = back_to_back(d, {"u": np.sin(0.1 * k)}, 30, tolerance=1e-12, folder=tmp_path)
    assert res.passed, res.summary()
    assert np.allclose(res.c["y"][:, 0], 3 * np.sin(0.1 * k))


def test_the_inside_cannot_be_edited_here(tmp_path: Path) -> None:
    from nervus.library import locked_by

    component(tmp_path)
    d = top(tmp_path)
    assert locked_by(d.block("ctrl").system) is d.block("ctrl")
    with pytest.raises(ModelError):
        ModelReference(model_file="x").reload(tmp_path)
