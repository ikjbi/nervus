# Python API

Everything Nervus does in its windows can be done from Python: build and simulate models, run tests, record a
car, read and write ECUs. This page says which part of the code scripts can rely on, and what happens when it
changes. The [Python API reference](api-reference.md) lists every public name.

```python
from nervus import load, simulate
from nervus.testing import run_tests

model = load("cruise_control.nervus")
result = simulate(model, t_final=40.0, params={"Ki": 30.0})
print(result["speed"][-1])
print([r.summary() for r in run_tests(model)])
```

## What is public

The **public modules** are listed below (and in `nervus.api.PUBLIC_MODULES`). In each, the names in its
`__all__`, or else the classes, functions and constants it defines whose names do not start with `_`, are public,
with the methods and attributes of those classes.

Everything else is **internal** and can change in any release: `nervus.gui` (the windows), names that start with
`_`, and modules not in the list. Use them if they help, but expect to adapt.

| Module | For |
|---|---|
| `nervus` | models: `load`, `save`, `simulate`; the main classes |
| `nervus.core` | diagrams, blocks, the workspace, test cases, requirements, the data dictionary |
| `nervus.blocks` | the block library |
| `nervus.io`, `nervus.sim` | model files; simulation and its results |
| `nervus.testing`, `nervus.sweep`, `nervus.coverage` | test cases, suites and reports; sweeps and Monte Carlo; coverage |
| `nervus.analysis` | linearisation, Bode, step response, PID tuning |
| `nervus.library`, `nervus.codegen` | component libraries; C code generation |
| `nervus.trace` | tracing a signal through subsystems, Goto/From, buses and data stores |
| `nervus.templates` | model templates to start from (File ▸ New from Template) |
| `nervus.profiler` | where a run spends its time: per block and subsystem |
| `nervus.interface` | the interface of a component: ports, rates, parameters, as Markdown |
| `nervus.circuit`, `nervus.spice`, `nervus.cycles` | circuits and SPICE netlists; drive cycles |
| `nervus.obd`, `nervus.obd_custom`, `nervus.pid_discovery`, `nervus.car_file`, `nervus.car`, `nervus.obd_link`, `nervus.obd_can`, `nervus.obd_sim` | OBD-II: recording, manufacturer PIDs and finding them, car profiles, adapters, a simulated car |
| `nervus.can`, `nervus.canbus`, `nervus.can_monitor`, `nervus.can_elm`, `nervus.can_reverse`, `nervus.practice_car` | CAN: DBC files, simulated buses, monitoring a real bus, finding a car's messages |
| `nervus.j1939`, `nervus.lin`, `nervus.someip` | trucks' J1939, LIN, SOME/IP |
| `nervus.uds`, `nervus.kwp`, `nervus.doip`, `nervus.kline`, `nervus.flashing` | diagnostics and flashing |
| `nervus.xcp`, `nervus.ccp`, `nervus.a2l`, `nervus.datasets`, `nervus.cal_history`, `nervus.experiment` | measurement and calibration, and its history |
| `nervus.mdf`, `nervus.logs`, `nervus.inspector_project`, `nervus.dashboard`, `nervus.triggers` | measurement files, vehicle logs, Data Inspector projects, dashboards, triggers |
| `nervus.deprecation` | keeping old names working while they are replaced |

## The promise

- **From 1.0, Nervus follows [semantic versioning](https://semver.org/).** A script written for 1.0 keeps working
  in every 1.x release. Only 2.0 may remove something.
- **Before 1.0** (now), the public API can still change in a minor release (0.4, 0.5 …), but never silently: a
  public name is **deprecated first**. It keeps working under its old name for at least one minor release and warns
  (`DeprecationWarning: old_name is deprecated since Nervus 0.4 and goes in 0.6: use new_name`). The changelog
  lists every deprecation under *Deprecated* and every removal under *Removed*.
- **Adding is always allowed**: new modules, functions, optional parameters and attributes come in any release.

To see the warnings in your own scripts (Python hides some of them by default), run them with
`python -W default::DeprecationWarning my_script.py`, or in tests with pytest, which shows them.

## How it is kept

The whole public API, every name with its signature and every method and field of its classes, is recorded in
`tests/api/public_api.txt` (some 2500 lines). A test compares the code with it in every check:

- a **new** name fails the test until it is accepted with `uv run python scripts/api_snapshot.py`, so nothing
  becomes public by accident;
- a **removed or changed** name fails with the rules above: deprecate it first (with `nervus.deprecation`), write
  it in the changelog, then accept the change.

Contributors: see [CONTRIBUTING.md](https://github.com/ikjbi/nervus/blob/main/CONTRIBUTING.md). For example, to
rename a function:

```python
from nervus.deprecation import deprecated

def read_values(...): ...                      # the new name

read_pids = deprecated(read_values, "read_pids", since="0.4", remove_in="0.6")   # the old one still works
```

Files have a promise of their own: models, experiments and data sets from every release open in every later
one (see [Model files](model-files.md#versioning)).
