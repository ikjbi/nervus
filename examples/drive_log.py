"""Analysing a drive: a scanner app's log, computed signals, the stretches above a speed, and a Data Inspector
project that shows it all.

``examples/data/obd_scanner_log.csv`` is a two-minute drive logged with a phone app and an OBD-II adapter (the
format of Torque and similar apps). This script does in Python what the Data Inspector does with the mouse:

* reads the log (a value is NaN where the app did not log it, so gaps stay gaps);
* computes new signals from the logged ones: the **gear ratio** (engine speed / vehicle speed, constant within a
  gear) and the **acceleration** (the change of speed per second);
* finds the stretches where the car was faster than 50 km/h;
* writes ``examples/drive_analysis.nervplot``, a Data Inspector project: three plots, a dotted 50 km/h limit,
  the fast stretches highlighted, a band of normal coolant temperatures, and an x-y plot of engine speed
  against vehicle speed (one line per gear).

Run ``uv run python examples/drive_log.py``, then in the editor **Simulation ▸ Data Inspector ▸ Open project…**
and choose ``examples/drive_analysis.nervplot``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from nervus.inspector_project import Derived, InspectorProject, Plot, RefLine, Source, Zone, evaluate, stretches
from nervus.logs import log_channels, read_log

HERE = Path(__file__).parent
LOG = HERE / "data" / "obd_scanner_log.csv"
PROJECT = HERE / "drive_analysis.nervplot"

GEAR_RATIO = "where({Speed (OBD)} > 3, {Engine RPM} / {Speed (OBD)}, nan)"
ACCELERATION = "smooth(ddt({Speed (OBD)}), 2) / 3.6"


def analyse() -> dict[str, object]:
    """The numbers of the drive, and the project file."""
    units = log_channels(LOG)
    drive = read_log(LOG, gaps=True)
    t = drive.t

    def signal(name: str) -> np.ndarray | None:
        return np.asarray(drive[name], dtype=float) if name in units else None

    ratio = evaluate(GEAR_RATIO, t, signal)
    accel = evaluate(ACCELERATION, t, signal)
    fast = stretches(t, evaluate("{Speed (OBD)} > 50", t, signal), min_duration=2.0)

    project = InspectorProject(
        sources=[Source(LOG.name, str(LOG))],
        shown_runs=[LOG.name],
        renames={LOG.name: {"Speed (OBD)": "Vehicle speed", "Engine Coolant Temperature": "Coolant"}},
        plots=[
            Plot(["Vehicle speed"], "Speed", lines=[RefLine(False, 50.0, "limit", style="dot", color="#d62728")]),
            Plot(["Engine RPM", "Gear ratio"], "Engine", normalized=True),
            Plot(["Coolant"], zones=[Zone(False, 80.0, 95.0, "normal", color="#2ca02c")]),
            Plot(["Engine RPM"], "Engine speed against vehicle speed", x_signal="Vehicle speed"),
        ],
        zones=[Zone(True, a, b, "> 50 km/h") for a, b in fast],
        derived=[
            Derived("Gear ratio", GEAR_RATIO.replace("Speed (OBD)", "Vehicle speed"), "rpm/(km/h)"),
            Derived("Acceleration", ACCELERATION.replace("Speed (OBD)", "Vehicle speed"), "m/s²"),
        ],
    )
    project.save(PROJECT)
    return {"duration": float(t[-1] - t[0]), "fast": fast, "top_speed": float(np.nanmax(signal("Speed (OBD)"))),
            "max_acceleration": float(np.nanmax(accel)), "cruise_ratio": float(np.nanmedian(ratio[t > 40]))}  # fmt: skip


if __name__ == "__main__":
    found = analyse()
    print(f"a drive of {found['duration']:.0f} s, top speed {found['top_speed']:.0f} km/h")
    print(f"strongest acceleration {found['max_acceleration']:.2f} m/s²")
    print(f"gear ratio while cruising: {found['cruise_ratio']:.1f} rpm per km/h")
    for a, b in found["fast"]:  # type: ignore[attr-defined]
        print(f"faster than 50 km/h from {a:.1f} s to {b:.1f} s")
    print(f"wrote {PROJECT.relative_to(HERE.parent)}: open it in the Data Inspector (Open project…)")
