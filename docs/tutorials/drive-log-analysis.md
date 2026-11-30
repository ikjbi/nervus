# Tutorial: Analysing a drive in the Data Inspector

| | |
|---|---|
| **You will learn** | a scanner app's log of a real drive: several plots, renamed signals, a limit line, highlighted stretches of time, two cursors with statistics, computed signals (gear ratio, acceleration), an x-y plot of the gears, finding where the car was fast, and saving it all as a project |
| **Before this** | [Your first model: a cruise control](first-model.md); read [Data Inspector](../data-inspector.md) first |
| **Level and time** | beginner, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), open the **Data Inspector** (⌘I / Ctrl+I) and **Open project…** `examples/drive_analysis.nervplot`; the figures below come from the same project |
| **Topic** | ECU software, communication and diagnostics ▸ Diagnostics ([all tutorials](index.md)) |

A phone app with an OBD-II adapter logs what the engine ECU reports while you drive: engine speed, vehicle speed,
coolant temperature, load. This tutorial turns such a log into answers: when was the car above 50 km/h, how hard
did it accelerate, which gear was it in, was the engine warm. `examples/data/obd_scanner_log.csv` is a
two-minute drive in the format of Torque and similar apps; Car Scanner's exports work the same way (see
[OBD-II live data](../obd.md#logs-from-scanner-apps-and-can-loggers)).

## 1. Load the log

Start the editor (`uv run nervus`), open the **Data Inspector** (**Simulation ▸ Data Inspector**, ⌘I / Ctrl+I) and
press **Load…**; choose `examples/data/obd_scanner_log.csv` (or drop the file on the window). The log appears in
**Runs**, and its values under **Signals**: *Engine RPM*, *Speed (OBD)*, *Engine Coolant Temperature*, *Engine
Load*, *Throttle Position(Manifold)*, *Latitude* and *Longitude*.

A scanner app reads the values one after the other, and some only now and then. Nervus draws each value where it
was logged, and leaves a gap where it was not, instead of a straight line across: what you see was measured.

## 2. Plots, names and a limit

- Tick *Speed (OBD)*: it is plotted in the active plot (the one with the blue frame).
- Press **+ Plot** and tick *Engine RPM*; **+ Plot** again and tick *Engine Coolant Temperature*. The three plots
  share the time axis: zoom one and the others follow.
- The names are long. Double-click *Speed (OBD)* and type `Vehicle speed`; do the same for the coolant
  (`Coolant`). The log file does not change: the new names are part of the project.
- Click the speed plot, press **— Line…**, set *At* to 50, the text to `limit`, the style to *Dotted* and the
  colour to *Red*. Click the coolant plot, press **Zone…**, choose *Values*, from 80 to 95, text `normal`,
  colour *Green*: the band where a warm engine's coolant should be.

To zoom the time, hold ⌘ (Ctrl) and scroll, or pinch on a trackpad; the plain wheel scrolls the page. **Fit** (or
F) shows everything again.

## 3. Where was the car fast?

Press **Find…** and write `{Vehicle speed} > 50`, at least 2 s. Nervus lists one stretch: from 25.5 s to 93 s.
Double-click it to zoom to it, or **Highlight all as zones** to mark it in every plot.

![Find: the stretches where a condition holds](../images/drive-log-find.png)

Conditions can be combined: `({Vehicle speed} > 50) * ({Engine RPM} < 1800)` is *fast and at low engine speed*
(`*` means *and*, `+` *or*).

## 4. Computed signals: acceleration and gear

The log has no acceleration and no gear, but both follow from what it has. Press **Compute…**:

- name `Acceleration`, expression `smooth(ddt({Vehicle speed}), 2) / 3.6`, unit `m/s²`: the change of speed per
  second (`ddt`), smoothed over 2 s, from km/h to m/s;
- name `Gear ratio`, expression `where({Vehicle speed} > 3, {Engine RPM} / {Vehicle speed}, nan)`, unit
  `rpm/(km/h)`: engine speed per km/h is constant within a gear, so each gear is a flat step (left out below
  3 km/h, where the clutch slips).

![A computed signal](../images/drive-log-compute.png)

Computed signals are listed in the accent colour; right-click one to change or delete it.

## 5. Measure with two cursors

Press **Cursor B**: two cursors, A and B. Drag A to where the car passes 50 km/h (about 26 s) and B to where it
starts to accelerate again (70 s). Under the plots, Nervus shows Δt and every value at both cursors; press
**Statistics** for a table with A, B, B − A and the minimum, maximum, mean and standard deviation between the
cursors. Right-click the table ▸ *Copy* to paste it into a spreadsheet.

![Two cursors and the statistics between them](../images/drive-log-stats.png)

Between 26 s and 70 s the car averaged 67 km/h; the strongest acceleration of the drive, 0.83 m/s², was before
it, from standstill.

## 6. The gears, and consumption against speed

Press **+ Plot**, tick *Engine RPM*, then **X–Y…**: choose *Vehicle speed* as *Against (x)* and *A line*.
Engine speed against vehicle speed is a set of straight lines through zero, one per gear; the jumps between them
are the gear changes. With the cursor on, a dot shows where the car is at the cursor's time: drag the cursor
through the drive and watch it move from gear to gear.

With a fuel consumption signal (your own log has one), the same dialog answers *at which speed does the car use
least fuel?*: put the consumption in a plot, **X–Y…** against the speed, and draw it as *The mean in ranges*.

## 7. The trip on a map

Press **Map…**: the route of the drive on a map, coloured by the speed. Choose *Colour by* the engine speed or
the computed gear ratio to see where the car was in which gear. Click the route to move the cursor there; the
trip summary next to the map has the distance and the average speed.

![The drive on the map, coloured by engine speed](../images/data-inspector-map.png)

## 8. Select a stretch and save it all as a project

Turn on **Select** and drag across the speed plot over the fast stretch: **Statistics** now shows the minimum,
maximum and mean of every signal in it, and *Select ▾ ▸ Highlight the selection as a zone* marks it for good.


**Save project…** writes a `.nervplot` file: the log (by its path), the names, the computed signals, the plots,
lines, zones and the zoomed range. **Open project…** shows it all again tomorrow, or on a colleague's computer,
with the log untouched. The finished project of this tutorial is `examples/drive_analysis.nervplot`.

![The finished project: speed with its limit and the fast stretch, engine speed and gear ratio (normalised), coolant in its band, and the gears](../images/drive-log-project.png)

The same analysis as a script, without the window, is `examples/drive_log.py` (it writes that project):

```bash
uv run python examples/drive_log.py
```

```text
a drive of 120 s, top speed 90 km/h
strongest acceleration 0.83 m/s²
gear ratio while cruising: 26.1 rpm per km/h
faster than 50 km/h from 25.5 s to 93.0 s
```

## Experiments

1. **Your own drive**: log one with a phone app (Car Scanner: export *CSV#1*) or record one with
   **Tools ▸ Record from OBD-II**, load it, and **Open project…** this tutorial's project next to it: the names
   differ, so rename the signals of your log (**Rename…**, search and replace) to the project's names.
2. **Fuel**: if your log has the fuel rate (L/h), compute the consumption in L/100 km:
   `where({Vehicle speed} > 5, {Fuel rate} / {Vehicle speed} * 100, nan)`.
3. **Undo**: press **By unit**, then ↶ (⌘Z / Ctrl+Z): every change of the plots, lines and names can be undone.
4. **Histogram**: put engine speed in a plot of its own and press **Histogram**: the time the engine spent at
   each speed. The cruise at 70 km/h shows as one high bar near 1 800 rpm.
5. **Normalise**: put engine speed and coolant in one plot and press **Normalise**: both from 0 to 1, to compare
   their shapes.

## Next

Next in this topic: [Sensor fault diagnosis and substitute values](sensor-diagnostics.md). Or pick another one from the [tutorial overview](index.md).
