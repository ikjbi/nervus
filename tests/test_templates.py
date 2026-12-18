"""Model templates: each builds, runs, and does what it says."""

from pathlib import Path

import pytest

from nervus import simulate
from nervus.core.errors import NervusError
from nervus.io import load, save
from nervus.templates import TEMPLATES, new_from_template, user_templates


@pytest.mark.parametrize("key", [t.key for t in TEMPLATES])
def test_every_template_runs_and_saves(key: str, tmp_path: Path) -> None:
    d = new_from_template(key)
    simulate(d)
    back = load(save(d, tmp_path / f"{key}.nervus"))
    assert len(back.blocks) == len(d.blocks)


def test_the_ecu_template_becomes_c_code() -> None:
    from nervus.codegen import generate_c

    d = new_from_template("ecu_tasks")
    code = generate_c(d.block("ecu"), tasks=True)
    source = "\n".join(code.files.values())
    assert len(code.tasks) == 2 and "Kp" in source


def test_the_test_harness_passes_its_tests() -> None:
    from nervus.testing import run_tests

    d = new_from_template("test_harness")
    results = run_tests(d)
    assert [r.passed for r in results] == [True, True]


def test_closed_loop_settles_and_the_state_machine_switches() -> None:
    r = simulate(new_from_template("closed_loop"))
    assert abs(r["dead_time"][-1] - 1.0) < 0.01
    fan = simulate(new_from_template("state_machine")).signal("fan_control", 0)
    assert set(fan) == {0.0, 1.0}


def test_unknown_template_and_user_templates(tmp_path: Path) -> None:
    with pytest.raises(NervusError, match="no template 'x'; the templates are: ecu_tasks"):
        new_from_template("x")
    save(new_from_template("closed_loop"), tmp_path / "b_mine.nervus")
    save(new_from_template("closed_loop"), tmp_path / "A_other.nervus")
    assert [p.name for p in user_templates(tmp_path)] == ["A_other.nervus", "b_mine.nervus"]
    assert user_templates(tmp_path / "none") == []
