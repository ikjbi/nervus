# The editor

Start the desktop editor with:

```bash
uv sync --extra gui
uv run nervus                         # empty model
uv run nervus examples/throttle_pi.nervus
```

While it starts, a splash screen shows the version and what is being loaded:

![The splash screen](images/splash.png)

![The Nervus editor with the throttle-control example](images/editor.png)

| Area | What it does |
|---|---|
| **Toolbar** | New / open / save, undo / redo, fit to window, **▶ Run** and **■ Stop**, the stop time, and the simulation settings. |
| **Library** (left) | All blocks by category, with search. Drag a block onto the canvas or double-click it. |
| **Canvas** (centre) | The diagram. Drag from an output port (▸ on the right of a block) to an input port to draw a line. |
| **Properties** (right) | Parameters of the selected block. Fields accept expressions (`2*pi`) and MATLAB-style matrices (`[1 2; 3 4]`). Click in a field, or hover over it, and the line under the fields says what you can write there. |
| **Model Workspace** (bottom, tab) | Named parameters (calibration data) that block parameters can use, and parameter sets. See [Workspace and calibrations](workspace.md). |
| **Test Manager** (bottom, tab) | Test cases saved with the model; run them and see pass/fail. See [Test cases and results](testing.md). |
| **Diagnostics** (bottom) | Problems such as unconnected inputs or algebraic loops. Click one to select the blocks involved; they also get a red outline. |

Dark mode follows the system setting, or choose it under **View → Theme**. Both themes use the same colour tokens
(one accent colour, tinted selections), so the panels, the canvas and the plots always match.

The menus, the toolbar and the library's categories have icons ([Lucide](https://lucide.dev)) in the colour of
what they belong to: **blue** for simulation and the signal blocks, **teal** for the Data Inspector and Scopes,
**orange** for analysis, **dark green** for OBD-II, UDS and CAN, **amber** for calibration, **purple** for the
Simulink import and state charts, **slate** for code generation and **rose** for physical networks (electrical,
rotational, hydraulic, thermal). Green and red stay for Run and Stop. The colours are an accent beside the text,
lighter in dark mode:

![The editor in dark mode](images/editor-dark.png)

**The menus follow what you work in.** Click in a tool (the Data Inspector, Calibration, the CAN Monitor,
Diagnostics), docked or in its own window, and the commands that only act on the model (cut and paste of blocks,
rotating, zooming the canvas, ...) are greyed out; **Undo** and **Redo** undo the tool's changes where it has its
own; and a menu named after the tool appears before **Window**, with its commands (the Data Inspector's are the
groups of its ribbon). Click in the model again and everything is as before. Commands are greyed out, never hidden,
so the menus keep their places.

## Blocks

- **Select**: click, or drag a rectangle on empty canvas. Shift-click adds to the selection.
- **Move**: drag. Blocks snap to a 10-pixel grid.
- **Rename**: edit *Name* in the Properties panel, or right-click → *Rename…*. Names must be unique.
- **Delete**: Delete or Backspace.
- **Copy / cut / paste**: ⌘C / ⌘X / ⌘V (Ctrl on Windows and Linux). Lines between copied blocks are
  copied too.
- **Double-click**: opens a subsystem, the plot window of a Scope, or the Properties panel for other blocks.
- **Flip**: Ctrl+Shift+F swaps the input and output sides (see below).

## Lines (signals)

- Drag from an **output port** (right side, ▸) to an **input port** (left side). You can also start from an
  input and drag backwards to an output.
- An output can feed many inputs (a dot marks the branch). An input has exactly one source. Connecting a
  new line to an input that is already used replaces the old line.
- Click a line to select it; Delete (or right-click → *Delete Wire*) removes it.
- Lines are routed automatically with right angles. When the direct route would pass through a block, the
  line goes **around the blocks** (the shortest route with the fewest bends).
- **Drag a line segment** to place it yourself: the middle segments move sideways; the short segments at the
  ports follow the blocks. Lines from the same output move together at a shared segment, so dragging the
  segment at a branch moves the **branch point**. Manually placed lines keep their corners when blocks move
  (the ends follow the ports) and are saved with the model. Right-click → *Reset Route* returns to automatic
  routing.
- **Hover over a port** to see which input it is, e.g. *input 2: reset (rising)* on a Discrete-Time
  Integrator with an external reset, or *k1*, *f1* on an Interpolation block.

## Tracing a signal

In a large model a signal goes through subsystems, Goto and From blocks, buses and data stores, and its line ends
at a port. **Right-click a line ▸ Trace Signal** (or select it and **View ▸ Trace Signal**, ⇧⌘T / Ctrl+Shift+T)
highlights where the signal comes from and where it goes: every line it is on and every block it passes, in
amber, in each subsystem you open.

![Engine speed traced into a bus, the subsystem and a scope](images/trace-signal.png)

![Inside the subsystem: out of the bus by its Bus Selector to the gain](images/trace-signal-inside.png)

- It goes **through the blocks that only pass a signal on**: into a subsystem by its In block and out by its Out
  block, from a Goto to its From blocks, from a Data Store Write to the Reads of the same store.
- An **element of a bus** is followed into the bus and out of the Bus Selectors that take it out (and those that
  take out the bus it is in); the other elements are not highlighted. Tracing the bus line itself highlights every
  element.
- It stops at the blocks that compute something (a Gain, a delay, a Scope): those are its **source** and its
  **destinations**. The status bar names them.
- Right-click a traced line for **Go to Source** and **Go to Destination**: the subsystem opens with that block
  selected.
- The trace follows your edits; **View ▸ Clear Signal Trace** removes it.

From Python: `nervus.trace.trace_signal(line)` gives the sources, the destinations and the lines.

## Sample times, widths and data types on the canvas

The **View** menu can annotate the diagram with what the compiler found out:

| View → | Shows |
|---|---|
| **Show Data Types** | the data type on every wire that is not `double` (`int16`, `fixdt(1,16,8)`, ...) |
| **Show Signal Widths** | `[3]` on vector wires, which are also drawn thicker |
| **Sample Time Colours** | blocks and wires coloured by their sample time, with a legend in the status bar |

![Sample-time colours of an ECU with a 10 ms and a 100 ms task](images/sample-time-colours.png)

The discrete rates get colours from fastest to slowest (orange, green, blue, amber, ...); continuous blocks
keep the normal colour and constant blocks are pink. A subsystem whose blocks all run at one rate takes that
colour. Use it to check that every block of an ECU task really runs in that task, and to find where a
Rate Transition is needed. The annotations update while you edit, once the model compiles.

## Editing parameters

Numeric fields accept:

| You type | Meaning |
|---|---|
| `0.5`, `-1e-3` | numbers |
| `2*pi`, `1/0.05`, `sqrt(2)` | arithmetic; `pi`, `e`, `inf` are known |
| `[1 2 3]` or `[1, 2, 3]` | vectors |
| `[1 2; 3 4]` | matrices (rows separated by `;`, as in MATLAB) |
| `Kp`, `1/tau`, `2*Kp` | workspace variables and expressions of them |
| `Kp * (MODE == 2)`, `A > 1 && B ~= 0` | comparisons and logic give 1 or 0 (MATLAB `~=`, `&&`, `\|\|`, `~` work too) |

Press Enter or leave the field to apply. If a value is invalid the field turns red and the old value is
kept.

## Tidying up

**Edit → Auto Layout** (⇧⌘L / Ctrl+Shift+L) arranges the blocks of the shown diagram from left to right
in signal-flow order. It can be undone like any other edit.

## Undo

Every change, including moves, can be undone with ⌘Z and redone with ⇧⌘Z (Ctrl+Z / Ctrl+Y).

## Autosave and recovery

While a model has unsaved changes, Nervus keeps a copy of them every minute. If Nervus closes without saving them
(a crash, a power cut, a laptop out of battery), it offers them back at the next start: **Restore** opens the model
with the changes, unsaved, and **File ▸ Save** writes it to its own file; **Discard** deletes the copy; **Later**
asks again at the next start. The copy is deleted when you save the model or discard its changes, and when Nervus
closes normally.

The copies are not the model file: your file changes only when you save. **Nervus ▸ Preferences ▸ Autosave every**
sets the minutes between the copies (1 to 30), or turns autosave off. With several Nervus windows open, each keeps
its own copy, and a copy is offered only once its window is gone.

## Zoom and pan

- **Zoom**: ⌘/Ctrl + mouse wheel, trackpad pinch, or ⌘+ / ⌘−. **Fit to window**: ⌘0.
- **Pan**: two-finger scroll on a trackpad, the middle mouse button, or hold **Space** and drag.

## Right-click menus

Right-click a block, a wire or the empty canvas for the actions that fit it:

![The right-click menu of a subsystem](images/context-menu.png)

| On | Actions |
|---|---|
| a block | Rename, help, cut / copy / delete, create a subsystem from the selection; *Open Scope* for scopes |
| a subsystem | also *Open Subsystem*, *Edit Mask…*, *Variants…*, *Save Subsystem to Library…*, *Generate C Code…* (or *Break Library Link* when it is linked) |
| a wire | *Trace Signal* (and *Go to Source* / *Go to Destination* on a traced line), *Name Signal…*, *Delete Wire*, *Reset Route* |
| the canvas | paste, select all, auto layout, fit to window, up to the parent system |

Right-clicking a block that is part of a selection keeps the selection, so *Delete* or *Create Subsystem*
act on all selected blocks.

## Flipping blocks for feedback paths

Feedback paths, such as a sensor signal going back to the controller, are easier to read when they run from
right to left. Select blocks and press **Ctrl+Shift+F** (**Edit → Flip Block**, or right-click → *Flip Block*):
their inputs move to the right side and their outputs to the left. Flipping only changes the drawing, and
it is saved with the model.

![The lambda sensor path drawn right to left with flipped blocks](images/lambda-model.png)

In Python, set `block.meta["flipped"] = True`.

## Rotating, resizing and nudging blocks

**Ctrl+Shift+R** (**Edit → Rotate Block**, or right-click → *Rotate Block*) turns the selected blocks a
quarter turn clockwise: the signal then flows down (inputs on top, outputs at the bottom), then to the left,
then up, then right again. Use it for signal chains drawn top to bottom, like a sensor path. Flipping a
rotated block swaps top and bottom.

![A sensor chain drawn top to bottom with rotated blocks](images/rotated-blocks.png)

To make a block bigger, select it and drag the grip in its lower right corner; blocks never get smaller than
their natural size. **Edit → Reset Block Size** undoes it. The **arrow keys** move the selected blocks by one
grid step, **Shift+arrow** by five. All of these can be undone and are saved with the model.

In Python: `block.meta["vertical"] = True` (with `flipped` for upwards), `block.meta["size"] = [140, 80]`.

## Running a simulation

Press **▶ Run** (⌘R / Ctrl+R / F5). The simulation runs in the background, so the window stays responsive,
and **■ Stop** ends it early. Every Scope opens when the first run starts and plots live while the simulation
runs. Hover over a plot to read the values at that time:

![A scope window showing the throttle-control response](images/scope.png)

Solver, step size and tolerances are under **Simulation → Simulation Settings…** (⌘E):

![The simulation settings dialog](images/settings.png)

**Pacing** runs the simulation no faster than a multiple of real time (1 = real time), so live scopes of a
fast model can be watched; leave it empty to run as fast as possible.

**Simulation mode → Accelerated** runs the whole model as compiled C, 30 to 700 times faster for large models
(it needs a C compiler). Models with blocks that have no C code (physical networks, FMUs, CAN) run normally, and
Diagnostics says why. See [Concepts: accelerated simulation](concepts.md#accelerated-simulation).

## Scope windows

A Scope window plots the signals going into its block, live while the model runs. Over the plot:

- **Hover** over the plot for the time and each signal's value there, with a dot on each line.
- **Zoom** with the mouse wheel or by dragging (right-drag zooms each axis); **Fit**, **F** (⌘0 / Ctrl+0) or a
  **double-click** shows all of the data again and follows the run as it goes on.
- **Earlier runs** draws the three runs before the latest one in the same colours, fainter the older they are.
  Runs stopped early are not kept.
- **Pin run** keeps the latest run in every Scope as a dashed line, to compare all the next runs with, until
  **Unpin**.
- **Cursors** gives two lines, C1 and C2, to drag: the time between them (and 1/Δt, the frequency of an
  oscillation) and each signal's value at both, with the difference.
- **Target band** marks where the response should go after the step (dashed) and the band it should settle in
  (±2 %, ±5 % or ±10 % of the step).
- **Step response** lists, for the latest run, the earlier ones and the pinned one: the **overshoot** (how far
  past the target, in % of the step), the **rise time** (10 to 90 % of the way), the **settling time** (until it
  stays in the band), the **peak** and the **error** left at the end. *Response* and *Setpoint* choose the signals;
  automatically, the setpoint is the signal that looks like a step and the response the first other one. The
  step is the setpoint's largest jump. *Changed* says what the Tune panel changed for that run.

**Simulation ▸ All Scopes in One Window** (or **All Scopes** in a Scope) shows every Scope of the model in one
window, in rows, side by side or in a grid. They share one time axis: zoom one and all follow. Hovering shows the
values in all of them at the same time, and the cursors stand at the same times in each.

## Tuning while you watch

**Simulation ▸ Tune Parameters**, or right-click a block and choose **Tune**, opens the **Tune** panel with a slider
for each parameter: a PID Controller gives P, I and D. Drag a slider and the value beside it follows; **let go**
and the value is set and the model runs again. Each change is one step to undo. A gain written as a workspace
variable (`P = Kp`) tunes the variable, so the value stays in the workspace. **+ Add** tunes another parameter of
the selected block, or a workspace variable.

The ends of a slider start at 0 and a round number about three times the value: type other ends to zoom in, or
type a value into the field at the right (Enter runs). Letting go while a run is still going stops it and runs
with the new value.

While you tune, every Scope also draws the three runs before the latest one in the same colours, fainter the
older they are (**Earlier runs** in the Scope, or in the panel, turns this off), and the Step response table
says what each change did. Raise P and the response gets
faster but overshoots; add I and the last error goes away; add D and the overshoot is damped.

## Scripting console

**View ▸ Console** (a tab next to the Model Workspace) runs Python with the open model and its results in
scope:

| Name | What it is |
|---|---|
| `model` | the open model (a `Diagram`): `model.block("pid").params`, `model.workspace["Kp"]` |
| `res`, `runs` | the last result and all runs in the Data Inspector: `res["speed"].max()` |
| `simulate`, `load`, `save` | run, open and save models |
| block classes, `blocks` | `model.add(Gain(gain=2), name="k")` |
| `np`, `plt` | NumPy and Matplotlib |
| `window` | the main window, for scripting the app itself |

Statements over several lines work as in the Python prompt (finish with an empty line); ↑ and ↓ recall
earlier lines. Errors are printed in the console. Changes a statement makes to the model appear in the
editor at once and are **one undo step** (*Edit ▸ Undo* reverts them). Assigning another model to `model`
(e.g. `model = load("examples/drive_cycle.nervus")`) opens it.

![The console: reading results, changing a gain and simulating again](images/console.png)

## Windows

The **Window** menu lists every open Nervus window (the editor, the help, the welcome window, the Data
Inspector, ...): pick one to bring it to the front, back on a screen and un-minimised. *Bring All to Front* does
that for all of them; use it when a window went behind another, was tiled away by macOS or dragged off the screen.

## Built-in help

**Help → Nervus Help** opens the guide and the full block reference inside the app. The list on the left has the
guide pages, then **Tutorials** and **Block reference**: click one to fold it open (the tutorials by topic, the blocks
by category). Links between pages open in the Help window. **Search** with the field above the list (⌘F /
Ctrl+F, or *Help → Search Help…*): every section with all your words is listed, the best first, with a snippet;
click one to go to that section, with the word marked.

![Searching the help for CAN](images/help-search.png)

Select a block and press
**F1** (or **?** in the Properties panel) to jump straight to its page. Equations are typeset, and many blocks
have explanatory figures:

![Block help for the Gain block](images/help-gain.png)

The in-app guide pages are also available here:
[Getting started](app-help/getting_started.md) ·
[Using the editor](app-help/editor.md) ·
[Running simulations](app-help/simulation.md) ·
[Workspace and calibrations](app-help/workspace.md) ·
[Keyboard shortcuts](app-help/shortcuts.md)


**Help ▸ About Nervus** shows the version and the versions of Python, Qt, NumPy and SciPy (**Copy for a bug
report** puts them on the clipboard for an issue on GitHub), the links to the documentation and the source, the
**contributors** with what each of them contributed, and the licence.

![Help ▸ About Nervus, the Contributors tab](images/about-contributors.png)
## Troubleshooting

**"Could not find the Qt platform plugin"** on macOS: some tools mark every file inside `.venv` as *hidden*,
and Qt skips hidden plugin files. Nervus clears that flag automatically when it starts. If you start Qt some
other way, run `chflags -R nohidden .venv`.
