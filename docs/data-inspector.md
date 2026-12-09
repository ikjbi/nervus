# Data Inspector

The Data Inspector plots, measures and compares signals: simulation runs, test results, measurements (MDF4) and
vehicle logs from scanner apps and CAN loggers. Open it with **Simulation → Data Inspector** (⌘I / Ctrl+I), or
open a log with **Tools → Open Vehicle Log…**.

![A drive logged with a scanner app in four plots: a highlighted stretch of time, a band of normal coolant temperatures, a dotted speed limit, an event, two cursors and their statistics](images/data-inspector-plots.png)

## Runs and signals

The **Runs** list keeps the last 20 runs: every simulation, every test result and every file you load. Tick
runs to show them. *Load…* reads a saved result (`.nervres`), an MDF measurement (MDF4 `.mf4`, MDF3 `.mdf` and
`.dat`), a [vehicle log](obd.md#logs-from-scanner-apps-and-can-loggers) (CSV, `.asc`, `.blf`, `.trc`, `.log`),
and more:

| File | From | Notes |
|---|---|---|
| `.gpx` | a phone, a watch, a GPS logger | latitude, longitude, elevation, the GPS speed |
| `.vbo` | Racelogic VBOX | positions in degrees, the clock time from the file |
| `.csv` | RaceChrono (format 3 export) | speeds in km/h; recognised by its first line |
| `.xlsx` | Excel | the first sheet, read like a CSV file (a header, units in it); save old `.xls` as `.xlsx` |
| `.mat` | MATLAB, Simulink | vectors next to a time vector (`t`, `time`, `tout`) and Simulink's *structure with time*; not `timeseries` objects |
| `.parquet` | pandas, Python loggers | with `pip install pyarrow` |
| `.tdms` | NI LabVIEW, DAQ | with `pip install npTDMS` |

**Several files at once**: select them all in the
*Load…* dialog (⇧ or ⌘/Ctrl click, or ⌘A / Ctrl+A for a whole folder of drives). Each becomes a run; when no run
was ticked only the first is, so tick the ones you want to look at. A folder of CAN logs asks for its DBC file
once. Beside each run's name, under the headings *Date*, *Start*, *Length* and *Size*: the date, the time of day it starts, how long it is and the size of its file
(the date and time from the file name, such as Car Scanner's `2026-11-28 17-04-34.csv`, or from the log's own
clock and the day it was saved), so a long drive stands out from a short trip. Right-click a run ▸ *Remove from
the list* takes one away; *Clear* empties the list. Two files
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

## The tools

The tools above the plots are in groups, each named under its buttons; a button with ▾ opens a menu:

| Group | Tools |
|---|---|
| **History** | *Undo*, *Redo* |
| **Plots** | *+ Plot*, *− Plot*, ▲ ▼ (move the active plot), *Arrange ▾*: all in one plot, one plot per signal, one plot per unit, against the distance, *Scroll*, and *Height of each plot* |
| **View** | *Fit*, *Zoom box*, *Select* (its ▾: select in every plot, zoom to the selection, highlight it, export it, clear it), *Bookmarks*, *Show ▾* (*Time of day*, *Samples*, *Timeline*, *Wheel zoom*), *Units ▾* |
| **Plot type** | *X–Y…*, *Histogram*, *Spectrum*, *Normalise*, *Settings…* of the active plot |
| **Annotate** | *Line ▾* (horizontal or vertical), *Zone…*, *Note…* |
| **Analyse** | *Cursor*, *Cursor B*, *Statistics*, *Find ▾* (*Find…*, *Performance…*, *Operating map…*), *Map*, *Dashboard*, *Table*, *Video* |
| **Project** | *Open…*, *Save…*, *Export ▾* (a picture, a PDF report, the visible data or the selection as CSV) |

In a narrow window the groups wrap onto a second line.

## Several plots

Signals you tick go to the **active plot**, the one with the blue frame. Click a plot to make it active.
**Drag** signals from the list onto a plot (several with ⇧ or ⌘/Ctrl held) and a small menu asks where they
go, as in INCA's MDA: *Add to this plot*, *New plot above*, *New plot below* or *Add on this plot's right axis*.
Dropped below the last plot, they get a new plot of their own; a signal already shown elsewhere moves.
**+ Plot** adds an empty plot below and makes it active, **− Plot** removes the active plot, ▲ ▼ move it. Under
**Arrange**: all plotted signals in one plot, one plot per signal, or one plot per unit (rpm in one, km/h in
another, °C in a third). **Normalise** scales the signals of the active plot from 0 (its minimum) to 1 (its
maximum), to compare shapes of different units (the cursor still shows the real values).

Right-click a signal to move it to another plot or to a new one. A plot's own lines, zones and notes move with
it when you split or join plots; nothing is copied or lost. Every plot shows its time values, so you see where
you are also when zoomed in.

**Two units in one plot**: right-click a signal ▸ *On the right axis* draws it against a second y axis on the
right of its plot, with its own range: vehicle speed on the left in km/h, engine speed on the right in rpm.
The legend marks it *(right)*. Use it for two signals whose timing you compare; to compare their values, a
plot each (or **Normalise**) is clearer.

**An axis for each signal** (as in INCA's MDA): right-click a plot ▸ *Y axes* ▸ *One per signal* gives every
signal of the plot a y axis of its own, side by side on the left and in the signal's colour, each with its own
range. *One per unit* shares an axis between signals of the same unit (two temperatures on one °C axis).
*One shared* is the usual single axis (and the right axis). Each axis fits the time you look at; drag an axis up or
down to move its signal, ⌘/Ctrl + wheel over it (or a right-drag on it) to stretch it, and double-click it to fit
it again. Plots with fewer axes get the same room on the left, so the times of all the plots line up.

![The example drive: engine speed, vehicle speed and coolant temperature in one plot, each with an axis of its own; a lower plot under it; the timeline with the time shown as a window](images/data-inspector-axes.png)

**The height of a plot**: right-click it ▸ *Taller* or *Lower* (or *Settings… ▸ Height*, from a quarter to six
times the others). The plots share the window in those proportions; with *Scroll* on, each gets its share of
*Height of each plot*.

**The time axis** shows the time into the run: in seconds for short runs (a simulation), and as m:ss or
h:mm:ss for runs longer than a minute (a drive), with ticks on whole seconds, minutes or hours.
**Time of day** (in *View ▸ Show*) adds the clock time the log was recorded (16:05:12) on an axis of its own above
the first plot, in the accent colour, so both are there and cannot be mixed up. It needs a log with dates or
clock times in its time column (Car Scanner, Torque, CAN loggers). The cursor line shows both.

**Samples** (in *View ▸ Show*) puts a dot wherever a log's value was really measured. A scanner reads one value after
the other, so between the dots the line is filled in. Hover a signal in the list to see how often it was
measured and its longest gap (the coolant temperature may come only every few seconds). Where a value was not
logged for much longer than usual, the line is left open instead of drawn across.

**Units ▾** (in *View*) shows speeds, temperatures, distances, fuel consumption, fuel rates, volumes and
pressures in the units you choose: *Metric*, *US* or *UK* at once, or one quantity at a time (km/h or mph, °C or
°F, L/100 km, mpg or km/L, kPa, bar or psi). The plots, statistics, cursor values, map and trip summary follow,
and the choice is kept for the next time. Units chosen on purpose (m/s, K) stay as they are, and computed
signals are computed from the file's own units, so `{Vehicle speed} / 3.6` is still m/s.

**Scroll** (under *Arrange*): with many plots, each one gets very low; *Scroll* gives every plot its own height
and you scroll down the page to the others. **Height of each plot** in the same menu sets it (120 to 600 px, or
*Other…*) and turns scrolling on. Arranging more plots than fit readably (*One plot per signal* on a log of 40
values) turns scrolling on by itself, 160 px each.

A series keeps its colour when you hide others. Beyond eight series in one view, colours repeat with dashed
lines.

## Zooming and moving around

The plots share the time axis: zoom or move one and the others follow. The plain mouse wheel never zooms (it
scrolls the page), so you do not zoom by accident.

| To | Do |
|---|---|
| scroll down the page | the mouse wheel, or two fingers on a trackpad |
| zoom the time | ⌘ + wheel (Ctrl + wheel), or pinch on a trackpad |
| move along the time | the second (horizontal) wheel of a mouse, also with ⌘/Ctrl held; a sideways swipe on a trackpad; or drag a plot |
| zoom into a rectangle | drag it with the right button (a right-click without dragging opens the menu); on a trackpad ⌥/Alt + drag, a two-finger click-drag, or **Zoom box** and drag |
| show everything again | **Fit**, or F with the mouse over the plots, or right-click ▸ *Fit* |
| show the whole time again | double-click the time axis, or the timeline |
| show all the values of a plot again | double-click its y axis |

A rectangle zooms the time of every plot and the values of the plot it was drawn in.

**The timeline** (*View ▸ Show ▸ Timeline*, on unless you turn it off) is a strip under the plots with the whole
time of the ticked runs and, faintly, the first plotted signal of each. The time the plots show is a shaded window
in it: drag the window to move along the drive, drag its edges to zoom in or out, click beside it to move it there,
and double-click the strip to show everything.

**Wheel zoom** makes the plain wheel zoom (as in most plotting tools). The values axis follows the time you look
at: zoom into a stretch of time and each plot shows the range of its signals in it (unless you gave it a fixed
range).

## Selecting a stretch of time

Turn on **Select** and drag across a plot from one time to another: the stretch is marked in that plot (with
*Select ▾ ▸ Select in every plot*: in every plot). Drag its edges to change it. While something is selected,
the **Statistics** (min, max, mean, std) and the **histograms** use only the selected time, and the line under
the plots says how long it is. From *Select ▾* (or right-click a plot): *Zoom to the selection*, *Highlight the
selection as a zone*, *Selection as CSV…*, and *Clear the selection* (or Esc).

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

### Bookmarks

**Bookmarks** (in *View*, beside the plots like the map) keeps views to come back to. *Bookmark this view* saves
the time shown now under a name, and with *with the plots* ticked also the signals of each plot ("pulling away",
"the misfire at 2:40"). Double-click its time to go back there; double-click its name or note to change it. Below
them, every note of the plots is listed in time order: double-click one to put it in the middle of the view.
Bookmarks are kept in the project (*Save…*).

![Bookmarks beside the plots, and the notes of the plots in a table](images/data-inspector-bookmarks.png)

## Finding where something happens

**Find…** lists the stretches of time in which a condition holds, in a run: `{Vehicle speed} > 50`,
`{Coolant} < 70`, or both, `({Vehicle speed} > 50) * ({Engine RPM} < 2000)` (`*` is *and*, `+` is *or*), at
least a given duration long. Double-click one to zoom to it; *Highlight all as zones* marks them all in every
plot. The conditions are written like [computed signals](#computed-signals).

## Undo

**↶** and **↷** (⌘Z and ⇧⌘Z, Ctrl+Z and Ctrl+Y) undo and redo changes to the plots, lines, zones, notes,
names, styles and computed signals (not zooming: use **Fit**).

## Cursors and statistics

**Hover** a plot against time: a box beside the mouse shows the time (and the time of day) and every line's value
there with its unit, and a dot marks each line, so you need not guess a value from the axis.

- **Cursor** shows a vertical cursor (A). Drag it: under the plots, Nervus lists the value of every plotted
  signal at that time, with its unit.
- **Cursor B** adds a second cursor: Δt between them, and the difference of every signal.
- **Statistics** shows a table of every plotted signal: its value at A and at B, B − A, and its minimum,
  maximum, mean, standard deviation, median and 5th and 95th percentiles (P5, P95: the value it was below 5 % and
  95 % of the time) between the cursors (or, without them, in the time you see). Right-click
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

**A smoother copy of a signal**: right-click it ▸ *Smoothed copy* ▸ an average over 0.5, 1, 2 or 5 s (or
*Average over…* any time), a median over 1 s (removes single misread spikes) or a low-pass filter. The copy is a
computed signal (*Engine RPM (average 1 s)*), drawn in the same plot as the original, so both can be compared;
edit or delete it like any computed signal. A longer time is smoother but follows changes later.

**Compute…** makes a new signal from others, for every ticked run that has them. Write signal names in braces
(`{Engine RPM}`), or plainly when a name has no spaces. *Insert a signal* puts a name in at the cursor: type part
of it to search (`hast` finds *Fordonshastighet* and *Hastighet (GPS)*). *Insert a formula…* fills in a
ready-made one with your log's own engine speed and vehicle speed, whatever the app called them: the gear, the
gear ratio, the distance, the acceleration, hard braking, the time idling. A function written wrongly (`gear()`
without its signals) says how to write it. A scanner app logs each signal at its own moments, so two signals
seldom have a value at the same time stamp: a computed signal uses each one drawn straight between its own
samples (not across a gap of more than 30 s), so `{Engine RPM} / {Vehicle speed}` has a value all along the drive.
Examples for a drive:

| Signal | Expression | Unit |
|---|---|---|
| gear ratio | `{Engine RPM} / {Vehicle speed}` | rpm/(km/h) |
| gear | `gear({Engine RPM}, {Vehicle speed}, 6)` | 1, 2, 3, ... (a car with 6 gears) |
| acceleration | `ddt({Vehicle speed}) / 3.6` | m/s² |
| distance | `integral({Vehicle speed}) / 3600` | km |
| consumption | `where({Vehicle speed} > 5, {Fuel rate} / {Vehicle speed} * 100, nan)` | L/100 km |
| smoothed | `smooth({Engine RPM}, 2)` | rpm |
| over the limit | `{Vehicle speed} > 50` | 1 or 0 |
| time above 50 km/h | `seconds({Vehicle speed} > 50)` | s |
| a look-up table | `interp({Coolant temperature}, [-20, 20, 90], [3, 1.5, 1])` | |
| a table from a file | `lookup({Engine RPM}, "~/tables/torque.csv")` | Nm |

Arithmetic (`+ - * / **`), comparisons (1 or 0), `t` (the time), `pi`, `nan` and the functions `abs`, `sqrt`,
`exp`, `log`, `log10`, `sin`, `cos`, `tan`, `round`, `floor`, `ceil`, `sign`, `min(a, b)`, `max(a, b)`,
`clip(x, lo, hi)` and `where(condition, a, b)` are allowed. Along the time: `smooth(x, seconds)` (a moving
average), `median(x, seconds)` (a moving median: removes single misread spikes), `lowpass(x, tau)` (a first-order
filter), `ddt(x)` (the change per second), `integral(x)` and `count(condition)` (how many times it became true
so far: gear changes, knock events), `seconds(condition)` (how long it has held so far: time above a limit,
idling), `sample(x, period)` (resampled every *period* seconds and held in between), `delay(x, seconds)` (the
value that long ago) and `percentile(x, p)` (the value it was below p % of the time, over the run). Look-up
tables: `interp(x, [breakpoints], [values])`, or `lookup(x, "file.csv")` with the breakpoints in the first column
of a CSV file and the values in the second (a header line is skipped; `;` with decimal commas works too). For the fuel: `fuel_from_maf(maf)` (L/h from the air flow in g/s, petrol)
and `maf_from_map(map, rpm, intake_temp, litres)` (the air flow without a MAF sensor).

`gear(rpm, speed, 6)` estimates the gear from engine speed and vehicle speed alone, for a car that does not
log it: in a gear their ratio is constant, so the ratios the car drives at most are its gears, numbered from the
highest ratio (1st gear). Through a gear change or a moment of clutch slip it keeps the gear before, for up to
5 seconds, so a plot of it is one line; standing still, and a longer stretch with no gear clearly engaged, it is
empty. The last number is how many forward gears the car has. A drive often uses fewer: 1st gear is
hardly ever held above walking pace, so it is not found. Then the gears it did use are numbered by the speed
each was driven at, against the speeds gears are usually driven at (about 10 km/h in 1st to 90 km/h in the top
gear), so 6th gear still shows as 6. If you drive differently, give the speed you usually drive each gear at
(km/h), one per gear: `gear({Engine RPM}, {Vehicle speed}, 6, [10, 20, 37, 55, 68, 90])`. Only the numbering
uses these speeds; which gear is engaged comes from the ratio, so a stretch in 4th at 90 km/h still shows as 4.
Without the number of gears, `gear(rpm, speed)` numbers the gears it found from 1, so a missed 1st gear makes
every gear one too low.

The numbering of one drive is a guess, and a drive in town can come out one gear off. Give `gear()` the car's
ratio in each gear instead, in rpm per km/h from 1st up (0 for one not known), and every drive is numbered the
same: `gear({Engine RPM}, {Vehicle speed}, [0, 68.4, 41.3, 29.1, 23.8, 20.2])`. You need not know them:
*Insert a formula… ▸ Gear, from the car's gear ratios* measures them in all the runs of the list together (so a
gear one drive hardly used is found in another), with the gear each most likely is, its engine speed at 50 km/h,
the speed it is usually driven at and how much of the driving was in it. Check the numbers against a speed you
know (3rd at 50 km/h, say: about 2050 rpm in a car whose 3rd is 41), change one where needed, and OK writes the
formula. A gear you never held long enough (often 1st) is not found and is 0. The
dialog says for which runs the signal can be computed, or why not. A computed signal is listed in the accent
colour; right-click it to edit or delete it. Nothing is executed: the expression is evaluated from its syntax.

**Units.** Leave the unit empty and Nervus works it out from the signals' units: `{Engine RPM} / {Vehicle
speed}` is `rpm/(km/h)`, `ddt({Vehicle speed})` is `km/h/s`, `integral(...)` multiplies by seconds, a comparison
has none. The unit box shows it before you add the signal. When an expression adds, subtracts or compares
values of different units (`{Vehicle speed} + {Engine RPM}`), the dialog says so: usually a mistake.

## Spectrum

**Spectrum** (in *Plot type*) draws the active plot's signals as the amplitude of each frequency (an FFT, of the
selection, between the cursors, or the whole run): a vibration, an oscillating controller, a misfire's
frequency. A log read a few times a second shows only slow frequencies (up to half its sample rate; faster ones
fold back to lower ones), so for vibration use a fast logger or an accelerometer.

**Engine orders.** When the run has an engine speed (in rpm), dashed lines mark its orders at the mean engine
speed of that time: ½ (a four-stroke's camshaft), 1st (the crankshaft), 2nd (a four-cylinder's firing) and
4th (an eight-cylinder's). A peak on one of them comes from the engine; one between them from the wheels, the
road or the driveline. Take a stretch at a steady engine speed for sharp peaks.

**Order analysis over a run-up.** *Analyse ▸ Find ▸ Order analysis…* follows the orders while the engine speed
changes, as a vibration engineer does on a run-up (full throttle in one gear, or a slow sweep). The signal is cut
into short pieces; in each, the amplitude at every order (½, 1, 1½ … up to the order you choose) is read at that
piece's engine speed, and the pieces are averaged in bands of engine speed. The map shows engine speed across and
the order up, the colour the amplitude: a horizontal stripe is an order the engine makes all the way; a bright
spot on it is a **resonance** (a mount, an exhaust hanger, a panel) that the order runs through at that engine
speed. Under it, the orders you follow (1, 2 and 4 to begin with) are drawn against the engine speed. With a
selection in the plots only that stretch is analysed.

It needs a fast signal: an accelerometer or a microphone logged at several hundred samples a second or more.
An OBD-II log, a few samples a second, cannot show orders; the message says above which order the samples are too
slow.

![The order map of a made-up run-up: the 2nd order runs through a mount's resonance near 3500 rpm](images/data-inspector-orders.png)

## Performance

**Find ▾ ▸ Performance…** finds the best runs in each drive from its vehicle speed: 0–100 km/h, 80–120 km/h,
the quarter mile from a standstill (and the speed at its end), 100–0 km/h braking (the distance and the time), and
the strongest acceleration and braking in g, and the **highest power at the wheels**: an estimate from the speed
alone, with the car's mass from the OBD recorder's *Car…* profile (1400 kg if none), and the usual rolling and
air resistance. On a level road without wind it is within some 10 %: compare runs of the same car, not the
brochure (which gives the engine's power, before the gearbox). Double-click one to see it in the plots. As a
computed signal: `wheel_power({Vehicle speed}, 1500)` (kW, for a mass of 1500 kg).

![A made-up track day: the spectrum of a seat vibration (4.2 Hz) under the speed](images/data-inspector-spectrum.png)

![Its performance runs](images/data-inspector-performance.png)

## X-y plots

How does the fuel consumption depend on the speed? Put the consumption in a plot, press **X–Y…** and choose
the speed as *Against (x)*. Then choose how it is drawn:

- **A line**, in time order: engine speed against vehicle speed shows one straight line per gear;
- **Points**, coloured by a third signal (with a colour bar): consumption against speed, coloured by the engine
  speed or the gear ratio, shows why the consumption is high where it is;
- **The mean in ranges** of the x signal: the average consumption at 0–5 km/h, 5–10 km/h, ... as one curve
  (choose the number of ranges).

Right-click a signal ▸ *Use as x axis of the active plot* is the quick way to a line. With the cursor on, a dot
shows where every series is at the cursor's time, so you can follow the car while you drag the cursor through
the drive.

![Engine speed and the computed gear ratio over time, and engine speed against vehicle speed](images/data-inspector-xy.png)

## Map

**Map** draws a run's GPS route on an OpenStreetMap map, in a tab beside the plots (see
[Beside the plots](#beside-the-plots-map-and-dashboard)). The position is found by itself (*Latitude* and
*Longitude*, as Car Scanner's vertical CSV has them); *Details ▸ Position ▸ Change…* chooses other signals, and
only signals that can be latitudes and longitudes are offered. *Run* and *Colour by* are above the map; the rest
is under *Details*, which opens by itself when the map has room (in a window of its own).

- **Colour by** colours the route by any signal: speed, fuel consumption, engine speed, a computed signal, or
  *Gear (estimated)* (offered when the run has engine speed and vehicle speed, as `gear()` in computed signals;
  when you have made a computed signal with `gear(...)`, it is that one, so the number of gears you gave counts).
  A signal of whole numbers, such as a gear, gets one colour per value, with a tick at each.
- **Along the route**: tick signals to draw them against the distance driven, one plot each under the map
  (speed, engine speed, the estimated gear and the fuel consumption are ticked to begin with).
- **Hover** the route, or the plots under it: a box shows when you were there (the time of day, the time into
  the run, the distance) and the ticked signals' values, and a line marks the point in the plots.
- **Click** the route: the Data Inspector's cursor goes there, and a window lists every signal's value at that
  point. Filter it, and colour the route by a signal or show it along the route from there.
- **Shift-click** two points of the route: the stretch between them is selected in the plots, which zoom to it
  (the statistics are then of that stretch: how fast, how much fuel, up that hill). A selection made in the plots
  is drawn on the route, thick and edged in white.

![A stretch Shift-clicked on the map: the plots zoom to it](images/data-inspector-map-stretch.png)

- **Mark where** (under *Details*) marks the places where a condition becomes true. **Choose…** beside it opens
  a small window: pick a signal of the log, *its value* or *its change per second*, a comparison (<, ≤, =, ≥, >,
  ≠) and a number (the box shows the signal's range in the run), and add more conditions joined by *all of
  these* or *any of these*. It says how many places each choice finds. Or write the condition as a computed
  signal: `ddt({Vehicle speed}) < -8` for hard braking (more than 8 km/h per second), `{Engine RPM} > 5000`,
  `{Gear (estimated)} == 6`. The status line says how many there are.
- **Other runs** draws the routes of the other ticked runs in grey under this one: the same commute on several
  days, or two laps.
- **Terrain** (the box next to *Map background*) shows height lines and hills (OpenTopoMap) instead of the
  streets. A run with an elevation (from a GPS or a GPX file) can show it *along the route*, against the
  distance.

**GPX and KML.** *Details ▸ Export the route…* writes the route as GPX, with its clock times, for a map service or
a sports app, or as KML for Google Earth, with the marks as placemarks. A GPX file from a phone, a watch or a GPS
logger opens as a run (*Load…*): latitude, longitude, elevation and the speed from the GPS.

A dot shows where the car is at the Data Inspector's cursor. Next to the map, the **trip**: duration, distance
(from the GPS), average and top speed, time standing still, and with a fuel rate in L/h the fuel used and the
average consumption (over the time the fuel rate was logged).

![A drive on the map, coloured by speed, with the signals along the route and the values where the mouse is](images/data-inspector-map.png)

The map tiles are downloaded from openstreetmap.org (or opentopomap.org for *Terrain*) as they are needed and
kept in a cache (map data © OpenStreetMap contributors). Turn *Map background* off to draw the route without them, for example without a
network, or if the route should not leave your computer: the tile requests show the area you look at.

## Beside the plots: map and dashboard

**Map** and **Dashboard** (in *Analyse*) open as tabs beside the plots, so the route, the instruments and the
plots are seen together and follow the same cursor. Drag the line between them to share the width. **⧉** (at
the right of the tabs) gives a tab a window of its own, for a second screen; closing that window puts it back
beside the plots. Close a tab with its ×. What is open, and how wide, is kept for the next time.

![The map beside the plots: the dot and the line under the map are where the cursor is](images/data-inspector-docked.png)

The **dashboard** shows the values at the cursor as gauges, bars and numbers, like the dashboards of the
[OBD recorder and the Calibration window](dashboard.md): move the cursor, or click the route on the map, to replay
the drive. It starts with an instrument for each plotted signal; *+ Instrument*, *Suggest* (the plotted
signals again), the columns, and *Open…*/*Save…* (`.nervdash` files) work as there. It shows the first ticked run.

![The dashboard at the cursor, 1:10 into the drive](images/data-inspector-dashboard.png)

## Video

**Video** (beside the plots, like the map) plays a video of the drive, a dashcam's or a phone's on the
dashboard, in step with the log: playing it moves the cursor through the plots, the map and the table, and
moving the cursor shows the frame of that moment. Put them in step once: find a moment you can see in both
(pulling away, a brake light, a gear change), put the video there (the slider, or play and pause) and the cursor
there, and press **In step here**. The offset (*log time at the start*) can also be typed, and is saved with the
project. The sound is off to begin with. MP4 and MOV play everywhere; other formats as the computer's own
player can.

**Values on the video** (on to begin with) draws the plotted signals' values of the moment on the frame, each
name in its signal's colour, and the log time in the corner, as RaceRender and the track-day apps do. At most
eight values are drawn; a value that was not logged at that moment shows as –.

**Export…** writes the video of the time the plots show (or of the selection, if there is one) as a new MP4 with
the values on it, to share or to put in a report: up to 30 frames a second and 1280 pixels wide, with H.264 where
the computer has it. A minute of video takes a minute or two; *Stop* ends it early and keeps what was written. The
original video is not changed, and no other program is needed.

![A made-up dashcam clip beside the example drive, with the vehicle speed and engine speed of the moment drawn on the frame](images/data-inspector-video-values.png)

## Sample by sample

**Table** (in *Analyse*) lists the plotted signals of a run sample by sample, beside the plots. The row at the
cursor is selected and follows it; selecting a row (or moving with the arrow keys in the table) puts the cursor
there. Grey values were filled in between measured samples (see *Samples*). Select rows and press ⌘C / Ctrl+C
to copy them, with a header, into a spreadsheet.

With the plots focused, **←** and **→** move the cursor one sample of the first ticked run, **Shift+←** and
**Shift+→** ten; the view follows when the cursor leaves it.

![The table beside the plots: the row at the cursor is selected](images/data-inspector-table.png)

## The operating map

**Operating map…** (in *Analyse*) shows a run as a table over two signals, like a calibration map: engine speed
down the side, load across the top, each sample counted in the cell of its nearest breakpoints. In each cell:
the mean of a third signal (lambda, the knock retard, the fuel rate, the throttle), the time spent there, its
share of the drive, the number of samples, or the lowest or highest value. Cells the drive did not reach stay
empty; *at least* leaves out cells with too little time to trust. Hover a cell for the seconds spent there,
and **Copy** it with its breakpoints for a spreadsheet.

![Engine speed × load of the example drive, each cell the mean throttle position](images/data-inspector-opmap.png)

With a map shown in the [Calibration window](calibration.md), **Axes from the Calibration map** takes its
breakpoints, and **Write into the Calibration map…** writes the cells the drive reached into it (the others keep
their values), with the window's checks and its *Undo*. That is how a map is filled from measurements: the
mean lambda where it ran rich, the time spent to see which cells matter.

## A report of the drive

*Export ▾ ▸ Report (PDF)…* writes a printable report of what you see: the runs and when the drive started;
the trip summary, the map and the signals along the route, if the **Map** is open; the plots as they are now; and the statistics table (of
the selection, between the cursors, or of the visible time, like **Statistics**), with your notes and their
times. Arrange the plots, select the stretch you care about and colour the map first: the report shows it so.

![A report: the trip and its map, then the plots and their statistics](images/data-inspector-report.png)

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

- **Picture…** saves the plots as a PNG picture, or SVG or PDF for documents and reports (they stay sharp);
  right-click a plot ▸ *Save this plot as a picture…* for that plot alone.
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

## Many drives

**Tools ▸ Drive Library…** sums up every log in a folder (CSV logs, MDF files, results and GPX routes; by default
the recordings in *Documents/Nervus/recordings*): its date, duration, distance, average and top speed, fuel used and
consumption, and the mean and highest value of any signals named under **Also** (by their standard names, so logs
from different apps line up). Click a column to sort by it, double-click a drive to open it here, and **Save CSV…**
for a spreadsheet. Files that are not logs are listed in grey, with the reason as a tooltip.

![The drive library](images/drive-library.png)

- **Search** filters the drives by file name or date (`2026-09` for September).
- **Computed signals** works out the Data Inspector's [computed signals](#computed-signals) for every drive, so
  their mean and highest value can be columns too (name them under **Also**): the time over a limit, the fuel
  cost, a knock count.
- **Trend…** draws a column against the date: a dot for every drive and a line through each month's mean (the
  consumption and the speeds weighted by the distance): is the car using more fuel this winter?
- **Reports…** writes the Data Inspector's [report](#a-report-of-the-drive) of every drive shown, as it is set up
  now (its plots, computed signals and statistics, and the map), as PDF files in a folder: one analysis over many
  logs.

In Python, `nervus.drives.scan(folder, extra=[...], computed=[(name, expression, unit)])` gives the same rows, and
`nervus.drives.monthly(drives, column)` the means per month.

## Large logs

A long drive with many values stays quick: every curve is drawn with at most a few points per pixel (the peaks
are kept, so no spike disappears), only the part you see is drawn, and long curves are drawn without
antialiasing. An hour of 80 values logged 16 times a second (4.8 million values) loads in about 2 s.

An MDF file of 100 MB or more (several GB from a logger or a test bench) is opened **lazily**: only its list of
channels and its time base are read, and a channel is read the first time it is plotted, so it opens in seconds
and memory holds only what you look at. A file of 50 MB or more shows a busy bar while it opens.

## Comparing runs

Load two measurements (two `.mf4` files from INCA or CANape, a log before and after a change) and tick both:
every plotted signal is drawn once for each run, the legend names the run, and the cursor, statistics and table
show both. Signals of the same name line up in the same plot; *Rename… ▸ Standard names* or a rename brings
different names together.

With two runs ticked, Nervus shows the largest difference of every plotted signal under the plots.
*Difference to first run* plots every run minus the first ticked run. This is how a test result is checked
against a baseline, or a model against a measurement.

**Lining runs up.** Two drives rarely start at the same moment. Right-click a run ▸ **Shift in time…** shows it
some seconds later (or earlier); **Align the ticked runs on…** shifts them so that a condition, such as
`{Speed (OBD)} > 5` (driving off), first holds at the same time as in the first ticked run. A shifted run is in
italics, its tooltip says by how much, and the shift is saved with the project. Its plots, cursor values,
statistics, differences, table and map follow; its clock time stays its own.

**Trips.** A whole day's log (a logger that runs all day, a phone app left on) holds several drives. Right-click
the run ▸ **Split into trips**: it is cut at gaps of more than a minute (the ignition was off) and in the middle of
standstills longer than five minutes, and each trip becomes a run of its own, with its own clock time.

**Laps.** On a track, or any route driven round several times: click the start and finish line on the
[map](#map) ▸ **Laps from here**. Every time the car passes within 25 m of that point a lap ends; each lap
becomes a run of its own, and the lap times are listed with the best marked. Tick two laps and use *Arrange ▸
Against the distance* to see where one was faster (the stretches before the first pass and after the last are
left out).

**Standard names.** Every app and language names the values differently. *Rename… ▸ Standard names* shows them
under one name: *Fordonshastighet*, *Speed (OBD)* and *Geschwindigkeit* become *Vehicle speed*, *Motor RPM* and
*Engine RPM* *Engine speed*, and so on for the temperatures, load, throttle, air flow, fuel rate and voltage (only
where the unit fits, and the GPS speed stays apart). Projects and computed signals then work on logs from any app.

**By distance.** *Arrange ▸ Against the distance* draws every plot against the distance driven (a computed
*Distance* from the vehicle speed), so two drives of the same road line up place by place even when one was
slower, as MoTeC and AiM compare laps.

