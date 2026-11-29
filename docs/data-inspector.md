# Data Inspector

The Data Inspector plots, measures and compares signals: simulation runs, test results, measurements (MDF4) and
vehicle logs from scanner apps and CAN loggers. Open it with **Simulation → Data Inspector** (⌘I / Ctrl+I), or
open a log with **Tools → Open Vehicle Log…**.

![A drive logged with a scanner app in four plots: a highlighted stretch of time, a band of normal coolant temperatures, a dotted speed limit, an event, two cursors and their statistics](images/data-inspector-plots.png)

## Runs and signals

The **Runs** list keeps the last 20 runs: every simulation, every test result and every file you load. Tick
runs to show them. *Load…* reads a saved result (`.nervres`), an MDF4 measurement (`.mf4`) or a
[vehicle log](obd.md#logs-from-scanner-apps-and-can-loggers) (CSV, `.asc`, `.blf`, `.trc`, `.log`). Two files
with the same name get the labels `drive.csv` and `drive.csv (2)`. *Save run…* writes the last ticked run as
`.nervres` (a baseline for test cases); *Export…* writes it as CSV, MATLAB `.mat` or MDF4. You can also drop
logs, results and projects on the window.

The **Signals** list shows the signals of the ticked runs. Tick a signal to plot it.

- **Search**: type in *Search signals…* (⌘F / Ctrl+F) to show only the signals whose name or unit contains
  every word you type, for example `temp` or `km/h`.
- **All** and **None** plot or hide every signal the search shows, so `motor` then *All* plots every signal
  with *motor* in its name.
- **Right-click** a signal to move it to another plot, hide it, rename it, change its style, or draw the active
  plot against it (an x-y plot).
- A plotted signal has a square of its colour next to it. The tooltip of a signal shows its unit, and its name
  in the file if you renamed it.

A log shows what was logged, and nothing else. Scanner apps read the values one after the other, and some only
now and then: a value is drawn where it was logged, and a gap is left where it was not (before its first and
after its last sample, and where it was missing for much longer than usual), instead of a straight line drawn
across. The cursor then reads *not logged*.

Car Scanner's vertical CSV (CSV#1) also has the position with every value: it becomes the signals *Latitude* and
*Longitude* (°), so the route can be drawn (see [x-y plots](#x-y-plots)).

## Several plots

Signals you tick go to the **active plot**, the one with the blue frame. Click a plot to make it active.

| Button | What it does |
|---|---|
| **+ Plot** | adds an empty plot below and makes it active: the next signals you tick go there |
| **− Plot** | removes the active plot (its signals are hidden) |
| **▲ ▼** | moves the active plot up or down |
| **One plot** | every plotted signal in one plot |
| **Split** | one plot per signal |
| **By unit** | one plot per unit: rpm in one, km/h in another, °C in a third |
| **Normalise** | scales every signal of the active plot from 0 (its minimum) to 1 (its maximum), to compare the shapes of signals with different units; the cursor still shows the real values |
| **Histogram** | draws the active plot as a histogram: how many seconds each signal spent at each value (between the cursors, if both are shown); the number of bins is in **Settings…** |

Right-click a signal to move it to another plot or to a new one. A plot's own lines, zones and notes move with
it when you split or join plots; nothing is copied or lost.

**Scroll**: with many plots, each one gets very low. *Scroll* gives every plot its own height (220 px; change
it in the box next to the button) and you scroll down the page to the others.

A series keeps its colour when you hide others. Beyond eight series in one view, colours repeat with dashed
lines.

## Zooming and moving around

The plots share the time axis: zoom or move one and the others follow.

| To | Do |
|---|---|
| scroll down the page | the mouse wheel, or two fingers on a trackpad |
| zoom the time | ⌘ + wheel (Ctrl + wheel), or pinch on a trackpad |
| zoom the values | ⌘ + Shift + wheel (Ctrl + Shift + wheel) |
| move along the time | swipe sideways on a trackpad, or drag a plot |
| zoom into a rectangle | **Zoom box**, then drag a rectangle |
| show everything again | **Fit**, or F with the mouse over the plots, or right-click ▸ *Fit* |

**Wheel zoom** makes the plain wheel zoom (as in most plotting tools); without it the wheel scrolls the page,
so you do not zoom by accident. The values axis follows the time you look at: zoom into a stretch of time and
each plot shows the range of its signals in it (unless you gave it a fixed range).

## Lines, zones and notes

![A line: where, its text, style, colour and width, and which plots show it](images/data-inspector-line.png)

- **— Line…** adds a horizontal line at a value (a limit, a target); **| Line…** a vertical line at a time (an
  event, such as a gear change). Choose its text, its style (solid, dashed, dotted, dash-dot), colour and width,
  and whether it is in the active plot only or in every plot. Without a click first, it goes in the middle;
  click in a plot first, or right-click ▸ *Horizontal line here…*, to put it there.
- **Zone…** highlights a stretch of time (a test phase, a gear, a stop) or a band of values (the normal range
  of a temperature), in one plot or in every plot, with a text, a colour and an opacity. With both cursors
  shown, a new zone of time goes from A to B.
- **Note…** writes a text in the active plot, where you last clicked (or right-click ▸ *Note here…*).

Drag a line or the edges of a zone to move it; one shown in every plot moves in every plot. Double-click it to
change it. **Settings…** lists the lines, zones and notes of the active plot (and those of every plot) in a
table, to edit their positions, texts and looks, or remove them.

![A zone: of time or of values, from–to, text, colour, opacity, which plots](images/data-inspector-zone.png)

## Finding where something happens

**Find…** lists the stretches of time in which a condition holds, in a run: `{Vehicle speed} > 50`,
`{Coolant} < 70`, or both, `({Vehicle speed} > 50) * ({Engine RPM} < 2000)` (`*` is *and*, `+` is *or*), at
least a given duration long. Double-click one to zoom to it; *Highlight all as zones* marks them all in every
plot. The conditions are written like [computed signals](#computed-signals).

## Undo

**↶** and **↷** (⌘Z and ⇧⌘Z, Ctrl+Z and Ctrl+Y) undo and redo changes to the plots, lines, zones, notes,
names, styles and computed signals (not zooming: use **Fit**).

## Cursors and statistics

- **Cursor** shows a vertical cursor (A). Drag it: under the plots, Nervus lists the value of every plotted
  signal at that time, with its unit.
- **Cursor B** adds a second cursor: Δt between them, and the difference of every signal.
- **Statistics** shows a table of every plotted signal: its value at A and at B, B − A, and its minimum,
  maximum, mean and standard deviation between the cursors (or, without them, in the time you see). Right-click
  it ▸ *Copy* (or ⌘C / Ctrl+C) to paste it into a spreadsheet.

## Histograms

How long was the engine at each speed, the car at each speed, the coolant at each temperature? **Histogram**
turns the active plot into one: the values are divided into ranges (bins), and each bar is the time spent in
its range, in seconds. Every sample counts for the time until the next one, so values logged now and then still
get the right time, and gaps where nothing was logged count for nothing. With both cursors shown, only the time
between them counts: the histogram of one stretch of the drive.

![The example drive: time at each engine speed and at each vehicle speed](images/data-inspector-histogram.png)

## Plot settings

**Settings…** (or right-click a plot ▸ *Plot settings…*) sets the active plot's title, its y-axis label and
range (automatic, or fixed from–to), *normalised*, a *logarithmic* y axis, a *histogram* and its bins, the time axis label, what the x axis
is (time, or a signal), and its lines, zones and notes.

## Styles

Right-click a signal ▸ **Style…** to give it a colour, a width, a line style (solid, dashed, dotted, dash-dot,
or none) and a dot at every sample, which shows how often a value was logged. The style is saved with the
project.

## Computed signals

**Compute…** makes a new signal from others, for every ticked run that has them. Write signal names in braces
(`{Engine RPM}`), or plainly when a name has no spaces. Examples for a drive:

| Signal | Expression | Unit |
|---|---|---|
| gear ratio | `{Engine RPM} / {Vehicle speed}` | rpm/(km/h) |
| acceleration | `ddt({Vehicle speed}) / 3.6` | m/s² |
| distance | `integral({Vehicle speed}) / 3600` | km |
| consumption | `where({Vehicle speed} > 5, {Fuel rate} / {Vehicle speed} * 100, nan)` | L/100 km |
| smoothed | `smooth({Engine RPM}, 2)` | rpm |
| over the limit | `{Vehicle speed} > 50` | 1 or 0 |

Arithmetic (`+ - * / **`), comparisons (1 or 0), `t` (the time), `pi`, `nan` and the functions `abs`, `sqrt`,
`exp`, `log`, `log10`, `sin`, `cos`, `tan`, `round`, `floor`, `ceil`, `sign`, `min(a, b)`, `max(a, b)`,
`clip(x, lo, hi)` and `where(condition, a, b)` are allowed. Along the time: `smooth(x, seconds)` (a moving
average), `lowpass(x, tau)` (a first-order filter), `ddt(x)` (the change per second) and `integral(x)`. The
dialog says for which runs the signal can be computed, or why not. A computed signal is listed in the accent
colour; right-click it to edit or delete it. Nothing is executed: the expression is evaluated from its syntax.

## X-y plots

Draw a plot against a signal instead of time: right-click a signal ▸ *Use as x axis of the active plot*, or
choose the *X axis* in **Settings…**. Engine speed against vehicle speed shows one line per gear; Latitude
against Longitude draws the route. With the cursor on, a dot shows where every series is at the cursor's time,
so you can follow the car along the route while you drag the cursor through the drive.

![Engine speed and the computed gear ratio over time, and engine speed against vehicle speed](images/data-inspector-xy.png)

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

## Pictures and data

- **Image…** saves the plots as a PNG picture, or SVG for documents and reports.
- **Export view…** saves the plotted signals in the time you see as CSV (every run on the time stamps of the
  first), for a spreadsheet or a report.

## Projects

**Save project…** saves how you look at the data as a Data Inspector project (`.nervplot`): the files that
were loaded (by their path, relative to the project when they are in its folder), the new names, the computed
signals, the styles, the plots and which signals each one shows, the lines, zones, notes, titles and labels,
and the time range you zoomed to. **Open project…** loads the files again and shows them the same way (a file
that is already open is used; a different run with the same name is renamed out of the way). The data stays in
the files, so a project is small; runs that are not files (simulations) are saved as `.nervres` files in a
folder next to the project.

The project is a JSON file that can also be read in Python:

```python
from nervus.inspector_project import InspectorProject, evaluate, replace_names

project = InspectorProject.load("drive.nervplot")
project.renames  # {'drive.csv': {'Motor RPM': 'Engine speed'}}
[p.signals for p in project.plots]
project.lines, project.plots[0].zones  # in every plot; in the first plot only
replace_names(["Motor RPM", "Motor RPM x1000"], "Motor", "Engine")
```

## Large logs

A long drive with many values stays quick: every curve is drawn with at most a few points per pixel (the peaks
are kept, so no spike disappears), only the part you see is drawn, and long curves are drawn without
antialiasing. An hour of 80 values logged 16 times a second (4.8 million values) loads in about 2 s.

## Comparing runs

With two runs ticked, Nervus shows the largest difference of every plotted signal under the plots.
*Difference to first run* plots every run minus the first ticked run. This is how a test result is checked
against a baseline, or a model against a measurement.
