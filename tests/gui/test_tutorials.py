"""The tutorials, done in the editor the way a user does them: searching the library, double-clicking, dragging
wires, typing into fields and pressing ▶ (see ``user.py``).

``test_first_model_tutorial`` follows *Your first model* step by step and checks the numbers the page shows.
``test_tutorial_model_in_the_editor`` opens every tutorial's finished model with File ▸ Open, runs it, opens its
scopes and runs its test cases from the Test Manager.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QDialog, QTableWidget

from nervus.tutorials import TUTORIALS

from .user import User

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
PAGE = ROOT / "docs" / "tutorials" / "first-model.md"


@pytest.fixture
def user(qtbot, window) -> User:  # type: ignore[no-untyped-def]
    window.resize(1400, 900)
    window.activateWindow()
    qtbot.waitActive(window)
    return User(qtbot, window)


def _speed(result) -> np.ndarray:  # type: ignore[no-untyped-def]
    return np.asarray(result["speed"]).ravel()


def test_first_model_tutorial(user: User, window, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    page = PAGE.read_text(encoding="utf-8")

    # Step 1: add the blocks from the library and name them
    blocks = {}
    for search, label, name, x, y in [
        ("step", "Step", "set_speed", 0, 0),
        ("sum", "Sum", "error", 140, 20),
        ("pid", "PID Controller", "cruise_control", 280, 20),
        ("sum", "Sum", "net_force", 440, 40),
        ("gain", "Gain", "accel", 580, 40),
        ("integrator", "Integrator", "speed", 720, 40),
        ("gain", "Gain", "drag", 580, 180),
        ("scope", "Scope", "scope", 880, 0),
    ]:
        blocks[name] = user.add_block(search, label, name)
        user.move(blocks[name], x, y)
    b = blocks

    # Step 3 first sets scope num_inputs = 2; its second input must exist before it is wired in step 2
    user.set_param(b["scope"], "num_inputs", "2")

    # Step 2: connect them, and flip drag for the feedback path
    user.wire(b["set_speed"], b["error"], 1)
    user.wire(b["set_speed"], b["scope"], 1)
    user.wire(b["error"], b["cruise_control"])
    user.wire(b["cruise_control"], b["net_force"], 1)
    user.wire(b["net_force"], b["accel"])
    user.wire(b["accel"], b["speed"])
    user.wire(b["speed"], b["error"], 2)
    user.wire(b["speed"], b["drag"])
    user.wire(b["speed"], b["scope"], 2)
    user.select(b["drag"])
    assert "Ctrl+Shift+F" in page
    user.key(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert b["drag"].meta.get("flipped"), "Ctrl+Shift+F did not flip the block"
    user.wire(b["drag"], b["net_force"], 2)
    assert len(window.diagram_model.diagram.connections) == 10, "the page says 10 connections"

    # Step 3: the model workspace, the block parameters and the stop time
    for name, value, unit in [("m", "1500", "kg"), ("c_drag", "8", "N/(km/h)"), ("Kp", "300", "N/(km/h)"),
                              ("Ki", "0", "N/(km/h·s)")]:  # fmt: skip
        user.add_variable(name, value, unit)
    ws = window.diagram_model.root.workspace
    assert [(v, ws[v]) for v in ("m", "c_drag", "Kp", "Ki")] == [("m", 1500), ("c_drag", 8), ("Kp", 300),
                                                                      ("Ki", 0)]  # fmt: skip
    for block, name, text in [
        ("set_speed", "time", "1"), ("set_speed", "final", "100"), ("cruise_control", "P", "Kp"), ("cruise_control", "I", "Ki"),
        ("cruise_control", "upper", "4000"), ("cruise_control", "lower", "-6000"), ("accel", "gain", "3.6 / m"),
        ("drag", "gain", "c_drag"),
    ]:  # fmt: skip
        user.set_param(b[block], name, text)
    for block in ("error", "net_force"):  # the second input's + becomes -
        user.click_symbol(b[block], "signs", 2)
        assert b[block].params["signs"] == "+-"
    user.select(b["error"])
    QTest.mouseMove(window.properties._editors["signs"])  # hovering over a field says what can be written there
    assert "+-" in window.properties.field_help.text()
    user.type_into(window.stop_time, "40")
    assert window.diagram_model.root.settings.t_final == 40

    # Step 4: run; P control only settles at 97.4 km/h
    first = user.run()
    user.double_click(b["scope"])
    scope = window.scopes[id(b["scope"])]
    assert scope.isVisible() and len(scope._series) == 2
    assert _speed(first)[-1] == pytest.approx(97.4, abs=0.05)
    assert "97.4 km/h" in page

    # Step 5: Ki = 30 removes the error, but winds up to 138.6 km/h
    user.set_variable("Ki", "30")
    second = user.run()
    assert _speed(second).max() == pytest.approx(138.6, abs=0.1)
    assert _speed(second)[-1] == pytest.approx(104.1, abs=0.1)
    window.act_inspector.trigger()
    insp = window.show_inspector()
    assert insp.runs.count() == 2
    for k in range(2):  # tick both runs and the signal speed
        insp.runs.item(k).setCheckState(Qt.CheckState.Checked)
    found = insp.signals.findItems("speed", Qt.MatchFlag.MatchExactly)
    assert found, "the Data Inspector lists the signal speed"
    found[0].setCheckState(Qt.CheckState.Checked)
    assert len(insp.plot.listDataItems()) == 2, "speed of both runs"

    # Step 6: clamping anti-windup
    user.set_param(b["cruise_control"], "anti_windup", "clamping")
    third = user.run()
    assert _speed(third).max() == pytest.approx(100.0, abs=0.05)
    assert _speed(third)[-1] == pytest.approx(100.0, abs=0.05)
    for value in ("138.6 km/h", "104.1 km/h", "100.0 km/h"):
        assert value in page

    # Step 7: save, and add a test case in the Test Manager
    path = tmp_path / "cruise_control.nervus"
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getSaveFileName", lambda *a, **k: (str(path), ""))
    window.act_save.trigger()
    assert path.is_file() and not window.files.is_modified
    panel = window.test_panel
    window.tests_dock.show()
    new = panel.buttons["new"]
    assert f"**{new.text()}**" in page.split("## Step 7")[1], "the page names the Test Manager's button"

    def fill(dialog: QDialog) -> None:
        dialog.stop.setText("40")  # type: ignore[attr-defined]
        add = next(w for w in dialog.findChildren(type(new)) if w.text() == "Add check")
        assert f"**{add.text()}**" in page
        add.click()
        checks: QTableWidget = dialog.checks  # type: ignore[attr-defined]
        combo = checks.cellWidget(0, 0)
        assert isinstance(combo, QComboBox)
        combo.setCurrentText("bounds")
        checks.item(0, 1).setText("speed")
        checks.item(0, 2).setText("upper=101")
        dialog._accept()  # type: ignore[attr-defined]  # OK

    from nervus.gui.views.test_manager import TestCaseDialog

    user.in_dialog(fill, TestCaseDialog)
    user.click(new)
    assert [c.name for c in window.diagram_model.root.tests] == ["test"]
    user.click(panel.buttons["run_all"])
    user.bot.waitUntil(lambda: panel.buttons["report"].isEnabled(), timeout=60_000)
    assert panel.runner.results["test"].passed
    assert "pass" in panel.tree.topLevelItem(0).text(1)


def _tutorial_models() -> list[tuple[str, str]]:
    """(the first tutorial that uses it, model file) for every model a tutorial opens."""
    first: dict[str, str] = {}
    for t in TUTORIALS:
        for m in t.models:
            if m.endswith(".nervus"):
                first.setdefault(Path(m).name, t.slug)
    return [(slug, m) for m, slug in first.items()]


@pytest.mark.timeout(300)
@pytest.mark.parametrize(("slug", "model"), _tutorial_models(), ids=[m for _s, m in _tutorial_models()])
def test_tutorial_model_in_the_editor(user: User, window, monkeypatch, slug: str, model: str) -> None:  # type: ignore[no-untyped-def]
    path = EXAMPLES / Path(model).name
    assert path.is_file(), f"tutorial {slug} names {model}, which is not in examples/"
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getOpenFileName", lambda *a, **k: (str(path), ""))
    errors: list[str] = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.warning", lambda _p, _t, text, *a: errors.append(text))
    window.act_open.trigger()
    if errors and any(w in errors[0] for w in ("install", "uv sync", "needs", "FMU not found")):
        pytest.skip(f"{model} needs something not here (an optional package, or the FMU its tutorial builds first): "
                    f"{errors[0]}")  # fmt: skip
    assert not errors, errors
    root = window.diagram_model.root
    assert window.diagram_model.file_path is not None and Path(window.diagram_model.file_path) == path
    if not any(b.type_id == "sinks.scope" or getattr(b, "system", None) is not None for b in root.blocks):
        pytest.skip("nothing to run")
    root.settings.pacing = 0.0  # xcp_calibration runs in real time for live calibration; here at full speed
    # The scopes only need something to show: a minute of model time is enough (coolant_fan's 600 s at a 0.01 s
    # sample time took 2 minutes on CI). The Test Manager below still runs each test case to its own stop time.
    t_final = root.settings.t_final
    root.settings.t_final = min(t_final, root.settings.t_start + 60.0)
    user.run(timeout=180_000)
    root.settings.t_final = t_final  # test cases without a stop time of their own run to the model's
    for block in root.blocks:
        if block.type_id == "sinks.scope":
            user.double_click(block)
            scope = window.scopes[id(block)]
            assert scope._series, f"scope {block.name} shows nothing after a run"
            assert all(np.isfinite(y).any() for _n, y in scope._series), f"scope {block.name}: no finite values"
            scope.close()
    if root.tests:
        panel = window.test_panel
        user.click(panel.buttons["run_all"])
        user.bot.waitUntil(lambda: panel.buttons["report"].isEnabled(), timeout=300_000)
        results = panel.runner.results
        failed = [name for name, r in results.items() if not r.passed]
        assert not failed, f"{model}: test cases fail in the Test Manager: {failed}"
