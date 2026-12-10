# Model files

Models are saved as UTF-8 JSON files with the extension `.nervus`:

```json
{
  "format": "nervus-model",
  "schema_version": 4,
  "name": "first_order",
  "meta": {},
  "settings": {"t_start": 0.0, "t_final": 10.0, "solver": "auto", "step": null,
               "max_step": null, "rtol": 1e-06, "atol": 1e-08},
  "workspace": [
    {"name": "Kp", "value": 1.5, "unit": "%/°", "description": "Proportional gain", "min": 0.0}
  ],
  "blocks": [
    {"name": "u", "type": "sources.step",
     "params": {"time": 0.0, "initial": 0.0, "final": 1.0, "sample_time": 0.0}}
  ],
  "connections": [
    {"src": "u", "src_port": 0, "dst": "err", "dst_port": 0}
  ]
}
```

- `type` is the block's stable `type_id` (listed in the [block reference](blocks/index.md)).
- Every parameter is written out, including defaults, so a file keeps its meaning if a default changes.
- Infinite values are written as the strings `"inf"` / `"-inf"`, so the file stays strict JSON.
- A parameter given as an expression of workspace variables is stored as the expression string, e.g.
  `"gain": "Kp"`. See [Workspace and calibrations](workspace.md).
- `meta` holds GUI data (block positions, view state) and is ignored by the simulator.
- Output is deterministic, so a small change to the model gives a small `git diff`.

## Versioning

`schema_version` is increased whenever the format changes, and Nervus upgrades older files automatically when
it loads them. Version 2 added `workspace`; version 3 added subsystems (a block entry may contain a nested
`"system"` with its own `blocks` and `connections`); version 4 added `tests` (test cases with inputs,
parameters and checks, see [Test cases and results](testing.md)). Files from a *newer* version of Nervus are rejected with a message asking you to upgrade.

Every release is tested against the files of all earlier ones: the example models, saved by each release since
0.1.0 with its own code, must open and give the same results, and so must parameter sets, libraries, test
suites, results, dashboards, experiments, custom PIDs and Data Inspector projects. A file that opens in one
version opens in every later one.

!!! warning "Python Function blocks and FMUs run code"
    A model with a Python Function block or an FMU runs that code when it is simulated, with all the rights of
    your user account. Opening or compiling a model never runs it (an FMU's compiled code is loaded only when a
    simulation starts). When the editor opens a model with such blocks from a file, it asks once whether you trust
    it; if you do not, the model can be read and edited, but those blocks do not run. The
    examples that come with Nervus are trusted. From Python, `load()` does not run the code either; `simulate()`
    does, so only simulate models you trust.
