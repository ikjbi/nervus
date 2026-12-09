"""The *PID control by example* models (examples/pid_lab.py): each saved model is the one the script builds, passes
its own test case with the saved gains, and every tutorial has its model and its page."""

import importlib.util
import sys
from pathlib import Path

import pytest

from nervus import load, save
from nervus.core.layout import auto_layout
from nervus.testing import run_tests
from nervus.tutorials import TUTORIALS

EXAMPLES = Path(__file__).parent.parent / "examples"


def _lab():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("pid_lab", EXAMPLES / "pid_lab.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pid_lab"] = mod
    spec.loader.exec_module(mod)
    return mod


LAB = _lab()


@pytest.mark.parametrize("name", list(LAB.MODELS))
def test_saved_model_is_the_script_and_passes_its_tests(name: str, tmp_path: Path) -> None:
    d = LAB.MODELS[name].build().d
    auto_layout(d)
    fresh = tmp_path / f"{d.name}.nervus"
    save(d, fresh)
    saved = EXAMPLES / f"{d.name}.nervus"
    assert saved.read_text(encoding="utf-8") == fresh.read_text(encoding="utf-8"), (
        "regenerate with: uv run python examples/pid_lab.py"
    )
    failed = {
        r.case.name: [c.message for c in r.checks if not c.passed] for r in run_tests(load(saved)) if not r.passed
    }
    assert not failed


def test_every_model_has_a_tutorial() -> None:
    tutorials = {t.models[0]: t for t in TUTORIALS if t.slug.startswith("pid-")}
    assert set(tutorials) == {f"pid_{name}.nervus" for name in LAB.MODELS}
    assert len(tutorials) == 24
    for t in tutorials.values():
        page = EXAMPLES.parent / "docs" / "tutorials" / f"{t.slug}.md"
        text = page.read_text(encoding="utf-8")
        assert f"images/blocks/pid_{t.models[0][4:-7]}.png" in text, t.slug
        assert (EXAMPLES.parent / "docs" / "images" / "blocks" / f"pid_{t.models[0][4:-7]}.png").exists()
