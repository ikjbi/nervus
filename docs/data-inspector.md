# Data Inspector

The Data Inspector plots and compares signals: simulation runs, test results, measurements (MDF4) and vehicle
logs from scanner apps and CAN loggers. Open it with **Simulation → Data Inspector** (⌘I / Ctrl+I), or open a
log with **Tools → Open Vehicle Log…**.

![A drive logged with a scanner app in three plots, with a renamed signal, a speed limit, an event and the cursor](images/data-inspector-plots.png)

## Runs and signals

The **Runs** list keeps the last 20 runs: every simulation, every test result and every file you load. Tick
runs to show them. *Load…* reads a saved result (`.nervres`), an MDF4 measurement (`.mf4`) or a
[vehicle log](obd.md#logs-from-scanner-apps-and-can-loggers) (CSV, `.asc`, `.blf`, `.trc`, `.log`). *Save run…*
writes the last ticked run as `.nervres` (a baseline for test cases); *Export…* writes it as CSV, MATLAB
`.mat` or MDF4.

The **Signals** list shows the signals of the ticked runs. Tick a signal to plot it.

- **Search**: type in *Search signals…* (⌘F / Ctrl+F) to show only the signals whose name or unit contains
  every word you type, for example `temp` or `km/h`.
- **All** and **None** plot or hide every signal the search shows, so `motor` then *All* plots every signal
  with *motor* in its name.
- The tooltip of a signal shows its unit, and its name in the file if you renamed it.

## Several plots

Signals you tick go to the **active plot**, the one with the blue frame. Click a plot to make it active.

| Button | What it does |
|---|---|
| **+ Plot** | adds an empty plot below and makes it active: the next signals you tick go there |
| **− Plot** | removes the active plot (its signals are hidden) |
| **One plot** | every plotted signal in one plot |
| **Split** | one plot per signal |
| **By unit** | one plot per unit: rpm in one, km/h in another, °C in a third |

Right-click a signal to move it to another plot or to a new one. The plots share the time axis: zoom or pan one
(drag, scroll, or right-click ▸ *View All*) and the others follow.

A series keeps its colour when you hide others. Beyond eight series in one view, colours repeat with dashed
lines.

## Lines, labels and the cursor

- **— Line** adds a horizontal line to the active plot: a limit, a target or a threshold. **| Line** adds a
  vertical line at a time to every plot: an event, such as a gear change. Without a click first, the line goes in
  the middle; click in a plot first to put it there. Drag a line to move it; its value is shown next to it.
- **Labels…** sets the active plot's title, its y-axis label and range (automatic, or fixed from–to), the time
  axis label, and edits its lines: their position, a label (`limit`, `shift to 3rd`), or remove them.
- **Cursor** shows a vertical cursor. Drag it: under the plots, Nervus lists the value of every plotted signal at
  that time, with its unit.
- **Image…** saves the plots as a PNG picture, or SVG for documents and reports.

## Renaming signals

Logs often have long or foreign names (`Kylvätsketemperatur`, `Engine Coolant Temperature(°C)`). Give them the
names you want; **the files are never changed**: the new names are part of the project (below).

- **Double-click** a signal (or select it and press F2) to rename it.
- **Rename…** searches and replaces in the names of the ticked runs (or all runs), with a preview of every
  change: *Find* `Motor`, *Replace with* `Engine` turns *Motor RPM* into *Engine RPM*. With *Regular
  expression*, `\1` in the replacement is a group of the expression: `(.*) \(GPS\)` → `GPS \1`. A change that
  would give two signals of one run the same name, or an empty name, is not applied. *Original names* shows the
  names of the files again.

Renaming is also how you compare a log with a simulation: give the log's signal the name the model uses (say
`speed`) and tick both runs. The difference is shown under the plots, and *Difference to first run* plots it.

![Search and replace in signal names, with a preview](images/data-inspector-rename.png)

## Projects

**Save project…** saves how you look at the data as a Data Inspector project (`.nervplot`): the files that
were loaded (by their path, relative to the project when they are in its folder), the new names, the plots and
which signals each one shows, the lines, titles and labels. **Open project…** loads the files again and shows
them the same way. The data stays in the files, so a project is small; runs that are not files (simulations)
are saved as `.nervres` files in a folder next to the project.

The project is a JSON file that can also be read in Python:

```python
from nervus.inspector_project import InspectorProject, replace_names

project = InspectorProject.load("drive.nervplot")
project.renames  # {'drive.csv': {'Motor RPM': 'Engine speed'}}
[p.signals for p in project.plots]
replace_names(["Motor RPM", "Motor RPM x1000"], "Motor", "Engine")
```

## Comparing runs

With two runs ticked, Nervus shows the largest difference of every plotted signal under the plots.
*Difference to first run* plots every run minus the first ticked run. This is how a test result is checked
against a baseline, or a model against a measurement.
