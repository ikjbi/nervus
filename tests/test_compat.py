"""Files saved by earlier releases open in this one, and models simulate as they did.

``tests/compat/`` holds what every release saved with its own code (``scripts/compat_files.py`` makes it; run it
after each release): the example models with their simulation results, and one file of each other kind. A change
that stops an old file from opening, or changes what an old model computes, fails here. When a change of results
is intended (a solver fixed, say), say so in the changelog and update the references with ``--all``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

COMPAT = Path(__file__).parent / "compat"
MANIFEST: dict[str, dict[str, Any]] = json.loads((COMPAT / "manifest.json").read_text(encoding="utf-8"))
KINDS = (
    ".nervus",
    ".nervlib",
    ".nervcal",
    ".nervtest",
    ".nervres",
    ".nervdash",
    ".nervexp",
    ".nervpid",
    ".nervplot",
    ".nervcar",
)
"""Nervus's own file formats: each needs files from the releases that wrote it."""


def _files(suffix: str) -> list[str]:
    return [name for name in MANIFEST if name.endswith(suffix)]


def _ids(names: list[str]) -> list[str]:
    return [f"{Path(n).stem.rsplit('-', 1)[0]}@{MANIFEST[n]['versions'][0]}" for n in names]


def _open(name: str, tmp_path: Path) -> Path:
    """A copy to work on (with what it refers to), so nothing in tests/compat is changed."""
    src = COMPAT / name
    folder = tmp_path / src.parent.name
    shutil.copytree(src.parent, folder, ignore=shutil.ignore_patterns("*.nerv*"), dirs_exist_ok=True)
    return Path(shutil.copy(src, folder / src.name))


def test_every_kind_of_file_is_kept() -> None:
    assert {Path(n).suffix for n in MANIFEST} >= set(KINDS)
    assert all(e["versions"] for e in MANIFEST.values())
    assert all("reference" in e for n, e in MANIFEST.items() if n.endswith(".nervus")), "a model without results"


def test_every_release_is_in_the_collection() -> None:
    """After a release, run ``uv run python scripts/compat_files.py v<version>``."""
    if shutil.which("git") is None or not (COMPAT.parents[1] / ".git").exists():
        pytest.skip("not a git checkout")
    tags = subprocess.run(["git", "tag", "--list", "v*"], cwd=COMPAT, capture_output=True, text=True).stdout.split()
    from nervus import __version__

    saved = {v for e in MANIFEST.values() for v in e["versions"]} | {f"v{__version__}"}  # saved after its release
    assert set(tags) <= saved, f"files of {sorted(set(tags) - saved)} are missing: run scripts/compat_files.py"


@pytest.mark.timeout(300)
@pytest.mark.parametrize("name", _files(".nervus"), ids=_ids(_files(".nervus")))
def test_old_model_opens_and_computes_the_same(name: str, tmp_path: Path) -> None:
    from nervus import simulate
    from nervus.io import dumps, load, save

    path = _open(name, tmp_path)
    d = load(path)
    again = save(d, path.with_name("again.nervus"))  # next to it: relative paths (a DBC) still resolve
    assert dumps(load(again)) == dumps(d), "saving and opening again changes the model"
    reference = MANIFEST[name]["reference"]
    res = simulate(d)
    t = np.asarray(res.t, dtype=float)
    at = np.asarray(reference["t"])
    eps = 1e-9 * max(float(t[-1] - t[0]), 1.0)  # at an event the result has two points at one time: either side
    differ = []
    for signal, columns in reference["signals"].items():
        y = np.asarray(res[signal], dtype=float).reshape(len(t), -1)
        assert y.shape[1] == len(columns), f"{signal} has {y.shape[1]} elements, it had {len(columns)}"
        for j, old in enumerate(columns):
            old = np.asarray(old)
            scale = max(float(np.ptp(old)), float(np.max(np.abs(old))), 1e-9)
            close = np.zeros(len(at), dtype=bool)
            for shift in (0.0, -eps, eps):
                close |= np.isclose(
                    np.interp(at + shift, t, y[:, j]), old, rtol=2e-3, atol=2e-3 * scale, equal_nan=True
                )
            # On a jump (a discrete signal's new sample) the value at that time is anything between its two sides.
            before, after = np.interp(at - eps, t, y[:, j]), np.interp(at + eps, t, y[:, j])
            tol = 2e-3 * scale
            close |= (old >= np.minimum(before, after) - tol) & (old <= np.maximum(before, after) + tol)
            if not close.all():
                new = np.interp(at, t, y[:, j])
                worst = int(np.flatnonzero(~close)[np.argmax(np.abs(new - old)[~close])])
                differ.append(f"{signal}[{j}] at t = {at[worst]:g}: {new[worst]:.6g}, was {old[worst]:.6g}")
    assert not differ, f"{name} computes differently from {MANIFEST[name]['versions']}:\n" + "\n".join(differ[:10])


def _load_other(path: Path) -> object:
    suffix = path.suffix
    if suffix == ".nervlib":
        from nervus.library import load_library

        return load_library(path)
    if suffix == ".nervcal":
        from nervus.core.workspace import ParameterSet

        return ParameterSet.load(path)
    if suffix == ".nervtest":
        from nervus.testing import load_suite

        return load_suite(path)
    if suffix == ".nervres":
        from nervus.sim.result import SimResult

        return SimResult.load(path)
    if suffix == ".nervdash":
        from nervus.dashboard import Dashboard

        return Dashboard.load(path)
    if suffix == ".nervexp":
        from nervus.experiment import Experiment

        return Experiment.load(path)
    if suffix == ".nervpid":
        from nervus.obd_custom import load_pids

        return load_pids(path)
    if suffix == ".nervplot":
        from nervus.inspector_project import InspectorProject

        return InspectorProject.load(path)
    if suffix == ".nervcar":
        from nervus.car_file import CarFile

        return CarFile.load(path)
    raise AssertionError(f"no loader for {suffix}")


NEWER_KINDS: tuple[str, ...] = ()
"""Kinds that no release has saved yet: tested from the first release that does (then they go into KINDS)."""
OTHERS = [n for n in MANIFEST if Path(n).suffix in KINDS + NEWER_KINDS and not n.endswith(".nervus")]


@pytest.mark.parametrize("name", OTHERS, ids=_ids(OTHERS))
def test_old_file_opens(name: str, tmp_path: Path) -> None:
    path = _open(name, tmp_path)
    loaded = _load_other(path)
    if path.suffix == ".nervcal":
        assert loaded.values["Kp"] == 2.5  # type: ignore[attr-defined]
    elif path.suffix == ".nervlib":
        assert [b.name for b in loaded.blocks] == ["half"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervtest":
        assert [c.name for c in loaded] == ["rises", "faster"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervres":
        assert np.ravel(loaded["x"])[-1] == pytest.approx(3.0, rel=1e-3)  # type: ignore[index]
    elif path.suffix == ".nervdash":
        assert [i.signal for i in loaded.instruments] == ["rpm", "mode"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervexp":
        assert loaded.measurements == ["rpm", "mode"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervpid":
        assert [p.name for p in loaded] == ["Oil temperature"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervcar":
        assert [p.name for p in loaded.pids] == ["oil_temp"] and loaded.signals() == ["brake_switch"]  # type: ignore[attr-defined]
    elif path.suffix == ".nervplot":
        project = loaded
        assert project.plots[0].signals == ["rpm"]  # type: ignore[attr-defined]
        assert Path(project.sources[0].path).resolve() == (path.parent / "drive.csv").resolve()  # type: ignore[attr-defined]
