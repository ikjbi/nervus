"""Files saved by each release, for the test that they still open (tests/test_compat.py).

Nervus 1.0 promises that models, experiments and data sets saved by one release open in every later one. This
script checks out each release tag in a temporary git worktree and, *with that release's own code*, saves:

* every example model (``examples/*.py`` with a ``build()``), with its simulation results at 21 points in time;
* one of each of Nervus's other files: a parameter set (.nervcal), a library (.nervlib), a test suite (.nervtest),
  simulation results (.nervres), a dashboard (.nervdash), an experiment (.nervexp), custom PIDs (.nervpid), a
  Data Inspector project (.nervplot) and a car profile (.nervcar), each with as many of the release's features in use as it had.

Identical files from several releases are kept once. Everything goes to ``tests/compat/``, with
``manifest.json`` listing which release saved which file. Run it after every release::

    uv run python scripts/compat_files.py v0.3.9        # add one release
    uv run python scripts/compat_files.py --all         # every v* tag again

Only made-up data goes in: the example models and the synthetic log below.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "compat"
MANIFEST = OUT / "manifest.json"
POINTS = 21
"""Simulation results are kept at this many evenly spaced times."""
DATA_SUFFIXES = (".dbc", ".ldf", ".csv")
LOG = "drive.csv"
"""The made-up log a Data Inspector project points at; it sits next to the projects."""


# --------------------------------------------------------------------------------------------- with the release


def _fields(cls: type, **values: object) -> dict[str, object]:
    """The values *cls* (a dataclass) has fields for: an older release has fewer."""
    names = set(getattr(cls, "__dataclass_fields__", {}))
    return {k: v for k, v in values.items() if k in names}


def _make(cls: type, *args: object, **values: object) -> object:
    return cls(*args, **_fields(cls, **values))


def _reference(res: object) -> dict[str, object]:
    import numpy as np

    t = np.asarray(res.t, dtype=float)  # type: ignore[attr-defined]
    at = np.linspace(t[0], t[-1], POINTS)
    signals: dict[str, object] = {}
    for name in res.names():  # type: ignore[attr-defined]
        try:
            y = np.asarray(res[name], dtype=float)  # type: ignore[index]
        except (TypeError, ValueError):
            continue
        if y.shape[:1] != t.shape or y.ndim > 2:
            continue
        cols = y.reshape(len(t), -1).T
        signals[name] = [[float(f"{v:.10g}") for v in np.interp(at, t, c)] for c in cols]
    return {"t": [float(f"{v:.10g}") for v in at], "signals": signals}


def save_models(src: Path, out: Path) -> dict[str, object]:
    """Every example model of the release in *src*, saved and simulated with that release."""
    import importlib.util

    from nervus import save, simulate

    references: dict[str, object] = {}
    (out / "models").mkdir(parents=True, exist_ok=True)
    data = src / "examples" / "data"  # the files models name relative to themselves (a DBC, a table)
    if data.is_dir():
        (out / "models" / "data").mkdir(exist_ok=True)
        for f in data.iterdir():
            if f.suffix in DATA_SUFFIXES:
                shutil.copy(f, out / "models" / "data" / f.name)
    sys.path.insert(0, str(src / "examples"))
    for py in sorted((src / "examples").glob("*.py")):
        if "\ndef build(" not in py.read_text(encoding="utf-8"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"_example_{py.stem}", py)
            module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
            sys.modules[spec.name] = module  # type: ignore[union-attr]  # a dataclass in it looks its module up
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            if hasattr(module, "MODELS"):  # a script of several models (pid_lab): build(name) each
                models = [(module.build(name), None) for name in module.MODELS]
            else:
                models = [(module.build(), py.stem)]
            for d, stem in models:
                path = save(d, out / "models" / f"{stem or d.name}.nervus")
                references[path.name] = _reference(simulate(d))
        except Exception as exc:
            print(f"  {py.stem}: skipped ({type(exc).__name__}: {exc})", file=sys.stderr)
    return references


def save_others(out: Path) -> None:
    """One file of each other kind, using what the release has."""
    import numpy as np

    out.mkdir(parents=True, exist_ok=True)

    def attempt(what: str, fn: object) -> None:
        try:
            fn()  # type: ignore[operator]
        except Exception as exc:
            print(f"  {what}: skipped ({type(exc).__name__}: {exc})", file=sys.stderr)

    def parameters() -> None:
        from nervus.core.workspace import ParameterSet

        ParameterSet("tuned", {"Kp": 2.5, "Ki": 0.4, "table": [[1.0, 2.0], [3.0, 4.0]], "on": True},
                     "Gains found on the test bench").save(out / "tuned.nervcal")  # fmt: skip

    def library() -> None:
        from nervus import Diagram
        from nervus.blocks import Gain, Inport, Outport, Subsystem
        from nervus.library import save_to_library

        d = Diagram("half")
        d.chain(d.add(Inport(port=1), name="u"), d.add(Gain(gain="k"), name="k"), d.add(Outport(port=1), name="y"))
        sub = Subsystem(system=d)
        sub.name = "half"
        save_to_library(sub, out / "components.nervlib")

    def suite_and_result() -> None:
        from nervus import Diagram, simulate
        from nervus.blocks import Gain, Integrator, Step
        from nervus.core import Check, TestCase
        from nervus.testing import save_suite

        d = Diagram("lag")
        d.settings.t_final = 2.0
        d.chain(d.add(Step(time=0.5), name="u"), d.add(Gain(gain=2.0), name="k"), d.add(Integrator(), name="x"))
        tests = [TestCase("rises", "x reaches 1 within 2 s", checks=[Check("reaches", "x", {"value": 1.0})]),
                 TestCase("faster", "with twice the gain", parameters={"k": 4.0},
                          checks=[Check("max", "x", {"value": 10.0})])]  # fmt: skip
        save_suite(tests, out / "lag.nervtest")
        simulate(d).save(out / "lag.nervres")

    def dashboard_and_experiment() -> None:
        from nervus.dashboard import Dashboard, Instrument
        from nervus.experiment import Experiment

        dash = _make(Dashboard, title="Engine", columns=2, instruments=[
            _make(Instrument, signal="rpm", kind="gauge", unit="1/min", hi=6000.0, warn=5000.0, alarm=5800.0),
            _make(Instrument, signal="mode", kind="state", states={0: "off", 1: "idle", 2: "running"}),
        ])  # fmt: skip
        dash.save(out / "engine.nervdash")  # type: ignore[attr-defined]
        extra: dict[str, object] = {}
        try:
            from nervus.triggers import Trigger

            extra["trigger"] = _make(Trigger, start="rpm > 3000", stop="rpm < 1000", before=1.0, after=5.0)
        except ImportError:
            pass
        _make(Experiment, target="Virtual ECU of this model", subsystem="ECU", measurements=["rpm", "mode"],
              characteristic="Kp", dashboard=dash, rates={"mode": 10}, **extra).save(out / "bench.nervexp")  # type: ignore[attr-defined]  # fmt: skip

    def pids() -> None:
        from nervus.obd_custom import CustomPid, save_pids

        save_pids([_make(CustomPid, "Oil temperature", 0x22, 0x1310, "A - 40", unit="°C", header="7E0", lo=-40.0,
                         hi=160.0, description="A made-up manufacturer PID")], out / "custom.nervpid")  # type: ignore[arg-type]  # fmt: skip

    def plot_project() -> None:
        from nervus import inspector_project as ip

        def some(name: str, *args: object, **values: object) -> list[object]:
            """[one ip.<name>], or [] when the release has no such thing yet."""
            cls = getattr(ip, name, None)
            return [] if cls is None else [_make(cls, *args, **values)]

        t = np.arange(0.0, 60.0, 0.5)
        rows = ["time,rpm,speed"] + [f"{a:g},{800 + 25 * a:g},{a * 1.5:g}" for a in t]
        (out / LOG).write_text("\n".join(rows) + "\n", encoding="utf-8")
        plot = _make(ip.Plot, signals=["rpm"], title="Engine", ylabel="1/min", ymin=0.0, ymax=3000.0,
                     lines=some("RefLine", False, 2000.0, label="limit"), zones=some("Zone", True, 10.0, 20.0, label="pull"),
                     notes=some("Note", 15.0, 1500.0, "here"), right=["speed"], axes="separate", size=1.5)  # fmt: skip
        styles = some("Style", color="#d62728", width=1.5, line="dash")
        values = dict(
            sources=some("Source", "drive", str(out / LOG)), plots=[plot, _make(ip.Plot, signals=["speed"])],
            xlabel="Time", styles={"rpm": styles[0]} if styles else {}, xrange=(5.0, 50.0), offsets={"drive": 0.0},
            derived=some("Derived", "rpm per speed", "{rpm} / {speed}"),
            bookmarks=some("Bookmark", "pull", 10.0, 20.0, note="third gear"),
        )  # fmt: skip
        project = _make(ip.InspectorProject, **values)
        project.save(out / "drive.nervplot")  # type: ignore[attr-defined]

    def car_profile() -> None:
        from nervus.car_file import CarFile
        from nervus.obd_custom import CustomPid

        profile = CarFile("Made-up car 1.6 diesel", make="Madeup", years="2016")
        profile.add_pids([CustomPid("oil_temp", 0x22, 0x0101, "C-45", "°C", "7E0")], source="made up")
        profile.set_dbc('VERSION ""\n\nBO_ 1001 MSG_3E9: 8 CAR\n SG_ brake_switch : 20|1@1+ (1,0) [0|0] "" CAR\n')
        profile.save(out / "made_up.nervcar")

    for what, fn in [("parameter set", parameters), ("library", library), ("suite and results", suite_and_result),
                     ("dashboard and experiment", dashboard_and_experiment), ("custom PIDs", pids),
                     ("Data Inspector project", plot_project), ("car profile", car_profile)]:  # fmt: skip
        attempt(what, fn)


def save_with_this_release(src: Path, out: Path) -> None:
    references = save_models(src, out)
    save_others(out / "other")
    (out / "references.json").write_text(json.dumps(references), encoding="utf-8")


# --------------------------------------------------------------------------------------------- the collection


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10]


def collect(tag: str, saved: Path, manifest: dict[str, dict[str, object]]) -> int:
    """Keep the files *tag* saved in *saved*, once each; returns how many were new."""
    references = json.loads((saved / "references.json").read_text(encoding="utf-8"))
    new = 0
    for f in [*(saved / "models" / "data").glob("*"), saved / "other" / LOG]:  # kept as they are, the latest
        if f.is_file():
            dest = OUT / f.relative_to(saved)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, dest)
    for path in sorted(p for p in saved.rglob("*") if p.is_file() and p.name != "references.json"):
        if path.name == LOG or path.parent.name == "data":
            continue
        kind = "models" if path.parent.name == "models" else "other"
        if path.suffix == ".nervres" and any(  # results carry when they were made: one per release is enough
            n.startswith(f"{kind}/{path.stem}-") and n.endswith(path.suffix) and tag in e["versions"]
            for n, e in manifest.items()
        ):
            continue
        name = f"{kind}/{path.stem}-{_digest(path)}{path.suffix}"
        entry = manifest.setdefault(name, {"versions": []})
        if tag not in entry["versions"]:  # type: ignore[operator]
            entry["versions"].append(tag)  # type: ignore[union-attr]
        if not (OUT / name).exists():
            (OUT / name).parent.mkdir(parents=True, exist_ok=True)
            if path.suffix == ".nervplot":  # the log's absolute path: relative, as a moved project has it
                text = path.read_text(encoding="utf-8").replace(json.dumps(str(saved / "other" / LOG))[1:-1], LOG)
                (OUT / name).write_text(text, encoding="utf-8")
            else:
                shutil.copy(path, OUT / name)
            new += 1
        if path.name in references and "reference" not in entry:
            entry["reference"] = references[path.name]
    return new


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tags", nargs="*", help="release tags (v0.3.8 ...)")
    ap.add_argument("--all", action="store_true", help="every v* tag")
    ap.add_argument("--save-with-this-release", nargs=2, metavar=("SRC", "OUT"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.save_with_this_release:
        save_with_this_release(Path(args.save_with_this_release[0]), Path(args.save_with_this_release[1]))
        return 0
    tags = args.tags
    if args.all:
        listed = subprocess.run(["git", "tag", "--list", "v*", "--sort=v:refname"], cwd=ROOT, capture_output=True,
                                text=True, check=True)  # fmt: skip
        tags = listed.stdout.split()
    if not tags:
        ap.error("name a release tag, or --all")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    with tempfile.TemporaryDirectory() as tmp:
        for tag in tags:
            tree, saved = Path(tmp) / tag, Path(tmp) / f"{tag}-saved"
            subprocess.run(["git", "worktree", "add", "--detach", "--force", str(tree), tag], cwd=ROOT, check=True,
                           capture_output=True)  # fmt: skip
            try:
                print(f"{tag}: saving with its own code", flush=True)
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "--save-with-this-release", str(tree),
                                str(saved)], cwd=tree, check=True,
                               env={**_env(), "PYTHONPATH": str(tree / "src"), "QT_QPA_PLATFORM": "offscreen"})  # fmt: skip
                print(f"{tag}: {collect(tag, saved, manifest)} new files", flush=True)
            finally:
                subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=ROOT, capture_output=True)
    for entry in manifest.values():
        entry["versions"].sort(key=lambda v: [int(x) for x in v.lstrip("v").split(".")])  # type: ignore[union-attr]
    OUT.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), indent=1) + "\n", encoding="utf-8")
    return 0


def _env() -> dict[str, str]:
    import os

    return dict(os.environ)


if __name__ == "__main__":
    sys.exit(main())
