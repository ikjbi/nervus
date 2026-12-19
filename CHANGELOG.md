# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.1] - 2026-12-19

The PID finder, after a first real drive: it finds fast values (engine speed, the pedal) and keeps the digits of
small factors.

### Changed

- **PID finder: fast values are found too.** A discovery drive reads an answer that never changed (a part number, a
  date) only every tenth round, so the live ones are read more often. **Match** compares a value that changes
  faster than the answers are read (engine speed, the pedal, the throttle) at only the moments it held still, and
  says *when steady* beside its R². On a real 20-minute drive of 39 identifiers, this found engine speed, the
  pedal and the throttle, which matching at every moment had missed.

### Fixed

- **PID finder: small factors kept only one digit** (`0.0015` for `0.0015259`, `0.004` for 1/256), which made a
  value a few per cent wrong. Formulas saved before this are worth matching again.

## [0.5.0] - 2026-12-18

Structure for large ECU models (Goto/From, buses, data stores, If/Switch Case with Merge, Model Reference), the
everyday blocks that were missing, and tools for working on big models: autosave, signal tracing, templates, a
profiler and a component's interface. The release notes are now in the app (Help ▸ What's New).

### Added

- **Goto and From blocks** (Signal Routing): a signal by its *tag* instead of a line across the model, *local* to a
  subsystem or *global* to the whole model. A From's tag field lists the tags it can see; two Gotos with one tag,
  or a From without a Goto, is an error naming the blocks. They are joined into one signal when the model runs,
  in the simulation and in the generated C code. The Simulink import translates them (scoped tags become global).
- **Buses: Bus Creator and Bus Selector** (Signal Routing): many named signals on one line. The selector takes
  elements out by name (**Choose…** lists the names on the bus), also from a bus inside a bus (`engine.rpm`). A bus
  goes through subsystems, Goto/From, delays, Rate Transition and Switch blocks; in the simulation and the C code
  it is the vector of its elements. The Simulink import names the elements after the lines into the Bus Creator.
  For your own blocks: `Block.output_buses`, `BUS_THROUGH` and `Param(pick_many=True)`.
- **Data Store Memory, Read and Write** (Signal Routing): a named variable that blocks share, like a global variable
  in ECU code, seen in its subsystem and the ones inside it. A Read gives the value at the start of the step and a
  Write stores at the end, so read, add and write back counts without an algebraic loop; a Write in a subsystem that
  is off writes nothing. The same in the simulation, accelerated mode and the C code. The Simulink import translates
  them. For your own blocks: `Block.inherited_sample_time`.
- **If, Switch Case, Action Subsystem and Merge** (Ports & Subsystems): one branch of the logic runs, an
  `if`/`else if`/`else` or a `switch` in the C code. Conditions on `u1`, `u2` … (`u1 > 0.5 && u2 ~= 0`, `abs`,
  `min`, `max`) are written by the If's ports; an Action Subsystem runs only when its branch is taken; the Merge
  passes on the output of the one that ran (and holds it when none ran). The Simulink import translates them,
  action subsystems included.
- **Model Reference** (Ports & Subsystems): another `.nervus` model file as a block. Its In and Out blocks are the
  ports, its workspace variables the block's parameters (each instance its own values), and it runs at its In
  blocks' rate. It is read again when the model opens, when the file is chosen and with File ▸ Update Library
  Links; its inside is edited in its own model. The Simulink import turns Model blocks into Model References.
- **Autosave and recovery**: while a model has unsaved changes, Nervus keeps a copy every minute, and offers it
  back at the next start if Nervus closed without saving (a crash, a power cut). Restore, discard, or decide later;
  the copy goes when the model is saved or its changes discarded. The minutes (or off) are in Preferences.
- **Trace Signal** (right-click a line, or View ▸ Trace Signal): highlights where a signal comes from and where it
  goes, through subsystems, Goto/From, data stores and buses (an element of a bus only where it is taken out), in
  every subsystem you open; Go to Source and Go to Destination jump there. From Python: `nervus.trace`.
- **Everyday blocks**: **Transport Delay** (a delay in seconds: interpolated in a continuous model, whole samples
  with a sample time and in C code), **Backlash**, **Coulomb & Viscous Friction**, **Bitwise Operator** (AND, OR,
  XOR, NOT on unsigned integers, with a mask), **Shift Arithmetic**, **Random Number** (normal or uniform, the same
  numbers in the simulation and the C code for a seed), **Chirp** (a frequency sweep), **PWM** (the duty cycle as
  its input) and **Display** (the value on the block, live while the simulation runs). **Math Function** gained
  `fix` and the two-input `atan2`, `hypot`, `pow`, `mod` and `rem`. All have C code (MISRA-checked), and the
  Simulink import translates them, Trigonometric and Rounding Function and Sign included.
- **What's New** (Help menu): the release notes of this version; after an update Nervus shows them once by itself,
  for every release since the version used before. The release history is also on the documentation site.
- **Templates** (File ▸ New from Template): start from ECU software with two tasks, a closed loop of controller and
  plant, a test harness with test cases, or a state machine; **Save as Template…** keeps your own models as
  templates. From Python: `nervus.templates`.
- **Profile Run** (Simulation menu): the time each block and subsystem takes in a run, the slowest first, and the
  share of the solver; double-click to show the block. From Python: `nervus.profiler.profile(model)`.
- **Interface…** (Code menu, or right-click a subsystem or Model Reference): a component's inputs and outputs
  with their widths, types, rates and data dictionary signals, its parameters, rates and tasks; copied or saved
  as Markdown, to agree on before it is built. From Python: `nervus.interface`.
- **Choosing a file** in the Properties panel (*model_file*, a DBC file …) stores it relative to the model's folder
  when it is there or below, so a model and its files can move together.

### Fixed

- **Accelerated mode**: the In blocks of a switched-off enabled or triggered subsystem showed their live input in
  the results instead of the held value (the normal simulation and the generated code held it).

### Changed

- **Sum's signs and Product's operations, without typing**: the Properties panel shows the number of inputs and a
  button per input; click it to switch between + and − (× and ÷ for a Product). Signs with `|` (spacing between the
  ports) stay a text field. For blocks of your own, `Param(symbols=("+", "-"))` gives a text parameter this editor.

## [0.4.3] - 2026-12-11

From the first sessions in a real car: the PID finder saves what it finds, keeps its drives, and guides the
quiet and action stretches with a countdown.

### Added

- **Mark an action…, guided** (PID finder, CAN Monitor's Reverse tab): one button instead of two. It counts down a
  quiet stretch (*Don't touch anything … 5*) and then an action stretch (*Listening: switch it now … 5*), large in
  the window; the two times (5 and 5 seconds) are in Preferences.
- **Discovery drives are kept**: the PID finder keeps the last drive by itself, and **Save drive…** / **Open
  drive…** keep and open drives (`.nervdrive`), to Match and Find changes again without the car.

### Fixed

- **PID finder: Save to a car profile and Add the kept ones did nothing** when a match was in byte 26 or later of a
  long answer (service 21 answers are up to 73 bytes): its formula named the byte `[`, `\` … instead of `AA`, `AB` …
  Bytes are now named like Torque's (`A`–`Z`, `AA`–`AZ`) and on (`BA` …), and an error is shown instead of nothing.

## [0.4.2] - 2026-12-11

A fix for a rare freeze or crash after background tasks, and faster simulation (up to 2.4×), start-up and plots.

### Fixed

- **A rare freeze or crash after a simulation, a test run or another background task** (a sweep, OBD, UDS, the CAN
  Monitor): the finished task was cleaned up in a way that could deadlock Python's lock against Qt's. It is now
  cleaned up from the GUI thread.

### Changed

- **Faster simulation** (up to 2.4× on the examples, the results the same): the variable-step solver keeps its step
  from one sample hit to the next instead of starting again with tiny steps; between major steps only the blocks
  the continuous states (and the zero crossings) depend on are computed; less overhead per block.
- **Faster start and smoother plots**: Nervus starts quicker (scipy's signal and integration modules load when first
  needed); in the Data Inspector a curve is drawn once and reused while the cursor moves (about twice as smooth with
  long logs); Scopes draw long runs thinned to what the screen shows, every peak kept.
- **Faster tests**: they run in parallel (`pytest -n auto`); CI runs the GUI tests and the rest side by side.

## [0.4.1] - 2026-12-10

A more polished editor: icons coloured by what they belong to, menus that follow the tool you work in, and
visible handles between the panels.

### Added

- **Icons in the menus, the toolbar and the block library** ([Lucide](https://lucide.dev)), coloured by what they
  belong to: simulation blue, Data Inspector teal, analysis orange, OBD/CAN dark green, calibration amber, Simulink
  purple, code generation slate, physical networks rose. They follow the light and dark theme; on macOS the menus
  show them too.
- **Menus that follow what you work in**: while a tool (Data Inspector, Calibration, CAN Monitor, Diagnostics) is
  active, the commands that only act on the model are greyed out, Undo and Redo act on the tool, and a menu named
  after the tool offers its commands. Copy, paste and undo keys in a docked tool no longer change the model.
- **Visible drag handles** between panels: the edges you drag to resize the library, the canvas, the bottom panels
  and the Data Inspector's parts have a small grip in the middle, highlighted under the mouse.
- **Animations in the README**: building and running a model, tuning a PID with the Tune panel, the Data
  Inspector's cursor, and a drive on the map coloured by speed, engine speed and gear. `scripts/animations.py`
  makes them again from the examples.

## [0.4.0] - 2026-12-10

Fixes and security hardening from a code review of the whole package. Changes you may notice: a model with an FMU
asks whether you trust it (like Python code), and the FMU's code runs only when a simulation starts; DoIP over TLS
needs the maker's CA certificate (or checking turned off); raw binary images (`.bin`) start at the image's first
address; compiling a model no longer touches the CAN buses (that happens when a simulation starts:
`Block.start`).

### Fixed

- **Calibration, paste:** a blank cell (from a spreadsheet, or copied between selected cells) moved the values
  after it into the wrong cells, and they were written to the ECU. Blank cells are now left as they are, and Copy
  gives the whole rectangle, so a paste puts every value back in its own cell.
- **Calibration, multi-cell edits and paste** start from the values in the ECU now, so a change made since the map
  was shown (by a script, remote control or automatic calibration) is not written back to its old value.
- **Calibration, Program the flash** needs Allow writes like every other write to a real ECU, and a link error
  during programming no longer leaves the window stuck with measuring stopped.
- **Calibration, another variant or A2L file** forgets the undo list and the change marks, which were for the
  other addresses.
- **Diagnostics, flashing:** nothing else talks to the ECU during a flash any more (the keep-alive and the
  window's other requests waited for nothing and could go in between the flash's), and closing the window or
  Disconnect is refused until the flash has finished.
- **Diagnostics:** a refused or failed trouble-code read keeps the table and says why.
- **OBD:** Record and the PID test wait while Copy answers is asking the car.
- **Data Inspector, map:** tiles are fetched by one background thread, each only once (panning asked
  OpenStreetMap for the same tiles again and again), and only real PNG images are cached (a Wi-Fi login page
  could stay as a blank tile).
- **Editor:** a parameter change (or a workspace edit, such as a Tune slider) reroutes only the changed block's
  wires instead of every wire, and painting a wire no longer counts all the others: large models stay smooth.
- **Editor:** arrowheads point into flipped and rotated blocks the right way.
- **Quitting Nervus** closes the Diagnostics, Calibration, CAN Monitor and OBD windows first, so each disconnects
  and closes its recording, and Nervus stays open while a flash is running instead of cutting it off.
- **CAN Monitor:** ticking or unticking *Listen only* while connected now makes the interface itself passive (no
  acknowledgements) or active again, as it does when ticked before connecting.
- **Automatic calibration** puts the values from before the sweep back on the ECU also after a wide sweep (the
  way back was refused as a large step, leaving the ECU at the last sweep point).
- **OBD:** the adapter is used by one thing at a time (the recording, the PID finder, Copy answers, the diagnosis,
  the PID test); the others wait and say why, instead of talking to the car at once and mixing up the answers.
- Showing a block inside a subsystem (from Diagnostics, Find Usages, ...) scrolls the view to it.
- **Drive library:** two drives whose files differ only in their suffix (trip.csv and trip.mf4) get a report each
  instead of one replacing the other.
- **A hang** in the OBD window (and one waiting in the PID finder): when the link dropped during a drive, the
  recording's thread changed the status line while the window did too, and the window could freeze. Messages from
  the recording and the PID finder now reach the window in its own thread. This was also the test suite's
  occasional hang.
- **Test Manager:** a Stop button, while tests run (Run and the Tune panel wait for the tests).
- **Renaming a workspace variable** renames its uses too (block parameters and other variables written with it), in
  one undo step; before, the blocks kept the old name and the model no longer compiled.
- **Properties:** a refused change from a checkbox, a list or a number box (while a simulation runs, say) goes
  back to the block's value and says why, instead of staying shown.
- **Parameter Sweep:** while a sweep runs, Run, the Tune panel and the Test Manager wait (and a sweep waits for
  them), instead of simulating the same blocks at once. A large Monte Carlo sweep stays responsive (each run is
  drawn once; the plot shows the first 300 runs), and an unexpected error ends the sweep with a message instead of
  leaving editing switched off.
- **Signal Builder editor:** a double-click adds one point (it added one more for every earlier edit).
- **Chart editor:** a chart written in the Text tab under the "not valid yet" note is read, not dropped.
- **DBC editor:** after removing a message or opening a file the signal table shows the right message, and leaving
  a message with an invalid field keeps it selected (with its edits) so it can be fixed.
- **CAN Monitor, Reverse tab:** opening a log reads it in the background, keeps at most 2 million frames, and says
  why a file could not be read.
- **Linear Analysis, PID Tuning:** *Apply to Block* only gives the gains to the controller and form they were tuned
  for.
- **C code dialog:** saving to a folder that cannot be written says so.
- **A hang** in the OBD window's live map: when map tiles could not be loaded (no internet in the car), the tile
  thread changed the status line (as in the OBD recorder before). Tiles the car left behind are now let go.
- **Operating map:** only the mean of a value can be written into a calibration map (not the time spent or the
  number of samples), and nothing is written after a failed computation.
- **Board project:** building and flashing run in the background, so Nervus does not freeze for the minutes a
  first build takes; a missing flasher is reported.
- **Data Inspector:** dropping a signal no longer deletes empty plots that were empty before or hold lines, zones
  or notes; the dashboard shows the cursor's values also when the run is shifted.
- **Video export:** a video cannot be exported onto itself (that destroyed the original).
- **Theme:** its small images are kept in the user's own cache folder, not in the shared temporary folder.
- **Examples:** the electronic throttle's feed-forward includes the return spring's preload; the traction control
  tutorial gives this tyre's peak correctly (about 18 % slip); the injector model's fuel integrator is named for
  grams (``injected_g``).
- **CAN models:** compiling a model (for the data type annotations, the Model Advisor, Linear Analysis or code
  generation) no longer resets the simulated CAN buses or opens and closes a real CAN interface; that happens when
  a simulation starts. Blocks get a ``start()`` hook for such setup.
- **Data Inspector, computed signals:** a signal inside a list (``interp({x}, [{a}, 2], …)``) gives a clear error
  instead of an unexpected one, and ``median(x, s)`` is much faster on long logs.
- **Security: FMUs**: a model with an FMU block no longer runs the FMU's compiled code when it is opened or
  compiled (for data type labels, the Model Advisor, analysis); the code is loaded when a simulation starts, and a
  model from a file asks first whether you trust it, as for Python Function blocks.
- **Security: accelerated simulation** keeps its compiled models in your own cache folder (not the shared temp
  folder, where another user of the computer could have put a library), and refuses a folder others can write to.
- **Security: charts** accept only numbers as constants, computed as floats like the generated C: a chart in a
  model file can no longer hang Nervus with a huge power such as `9 ** 9 ** 9`.
- **Semiconductors**: a transistor with its base tied to its collector (every current mirror) or a MOSFET with its
  gate tied to its drain now converges.
- **Code generation**: board projects' XCP slave refuses addresses that wrap past the end of memory and frames
  shorter than their data; two reusable subsystems that would get the same C names are a clear error; C code
  coverage works with inputs wider than 64 values; in accelerated mode `a or b` and `a and b` give one of the
  values, as in Python.
- **Security: DoIP over TLS** checks the vehicle's certificate against the maker's CA only, never the public CAs of
  the computer; without a CA certificate, checking must be turned off explicitly (a test bench).
- **XCP programming** checks every standard checksum type of the ECU (the ADD types, CRC-16, CRC-16 CCITT), not only
  CRC-32; a checksum it cannot compute is an error instead of a silent "checked".
- **Raw binary images** (`.bin`) start at the image's first address instead of address 0 (a TriCore image no longer
  becomes a 2 GB file), and are opened at the start of the A2L file's flash.
- **Car profiles**: adding signals from the CAN Monitor's Reverse tab keeps the DBC's comments, value tables and
  attributes.
- **GPS**: the speed of receivers that send RMC and then GGA (most USB GPS sticks) is no longer lost.
- **Calibration**: a change history cut short when the computer died no longer stops the A2L file from loading.
- **Flashing**: after a failed flash, an ECU that gives no serial or part number is never offered another ECU's
  "last image that worked".
- **Drive Cycle and From Workspace** find a CSV file next to the model file, and a Drive Cycle reads its CSV once
  instead of at every step.
- **Linear Analysis** on a model that does not compile no longer leaves its In blocks stuck at old values.
- **Model Advisor** no longer calls a State Chart's calibration parameters unused.
- **OBD**: freeze frame values are asked from every ECU, not the last manufacturer PID's; a formula with a huge
  `<<` shift is refused.
- **Sweeps** go on after a run fails with an empty error message; **automatic calibration** writes back every
  characteristic it can after a sweep, then names the ones it could not.
- **Readiness** text no longer says "complete" and "not complete" at once; found PID formulas keep an offset such
  as 0.4 instead of rounding it away; `nervus --mac-app` no longer replaces a Nervus.app it did not make.
- **Model checks**: a link to a subsystem's Connection Port that was renamed or deleted is now a clear error instead of a
  crash; the check before every run is much faster on large models; automatic layout handles chains of thousands of
  blocks.

## [0.3.21] - 2026-12-09

Fixes from a code review: copy and paste of subsystems, Stop in the Test Manager, and no runs while tests run.

### Fixed

- **Copy and paste of a subsystem** pasted an empty subsystem; it now keeps its contents, mask, variants and
  library link, and the wires between the copied blocks.
- **Paste** respected none of the editor's checks: nothing can be pasted into a linked library subsystem now, and
  a clipboard entry that cannot be built is reported instead of half pasted.
- **Run while the Test Manager runs** compiled the same blocks its tests were simulating. Run, F5 and the Tune
  panel are disabled while tests run, and say why.
- A Tune slider value the editor refused stayed on the slider; it goes back, and the panel says why. Whole-number
  parameters are tuned in whole numbers.
- After a workspace edit, blocks inside a masked subsystem showed the model's variable instead of the mask's when
  both had the same name.
- Scopes redraw only the running simulation's curves while it runs (the earlier and pinned runs stay), so long
  runs stay smooth.
- The SIL check, the MISRA check, C coverage and FMU export no longer freeze the window while the compiler runs.
- Finished simulation and test threads are released instead of kept for the life of the window.
- **Stop in the Test Manager** now stops the test case that is running (it waited for the case to end); the case
  fails with *stopped at t = …*. `run_test` takes a `should_stop`.

## [0.3.20] - 2026-12-09

24 PID tutorials across engineering fields, and a Fit button in the Scopes.

### Added

- **PID control by example**: 24 new tutorials, each with its own model, from an oven and a shower with dead time
  to magnetic levitation, a buck converter, a ship's autopilot and wind turbine pitch control. Thermal, motion,
  process, electrical and vehicle plants; intermediate and advanced. Every model starts tuned and passes its test
  case; each tutorial takes the gains back to a P controller and builds them up again with the Tune panel, with
  the numbers of every step and a figure. `uv run python examples/pid_lab.py oven` prints them.

### Changed

- **Fit** in a Scope (and in All Scopes) replaces *Autoscale*: it shows all of the data again after zooming, also
  with **F**, ⌘0 / Ctrl+0 or a double-click on the plot.

## [0.3.19] - 2026-12-09

Tune a controller with sliders and watch each run against the last: Scopes that measure, pin and compare, and
all of them in one window.

### Added

- **Tune panel** (Simulation ▸ Tune Parameters, or right-click a block ▸ Tune): a slider for each of a PID's P, I
  and D, any other number of a block, or a workspace variable. Letting go of a slider sets the value and runs the
  model again; a run still going is stopped first.
- **Earlier runs in the Scope:** the three runs before the latest, faded, to see what a change did.
- **Scopes that measure:** the values under the mouse; **Pin run** to keep a run dashed in every Scope; two
  **cursors** with the time and the values between them; a **target band**; and the **step response** of each run:
  overshoot, rise time, settling time, peak and the error left, with what the Tune panel changed for it.
- **All Scopes in One Window** (Simulation menu): every Scope in rows, side by side or in a grid, on one time axis,
  with one hover line through them all.
- `nervus.step_response.step_info` for the same numbers from Python.

## [0.3.18] - 2026-12-09

The car's own gear ratios, values under the mouse, headings in the Runs list, and windows that cannot get lost.

### Added
- A **Window** menu: every open Nervus window, to bring one back to the front (on a screen, un-minimised), and
  *Bring All to Front*.
- Data Inspector: hover a plot to see the time and every line's value there, with a dot on each line.
- Data Inspector: `gear()` takes the car's gear ratios (rpm per km/h, 1st gear first), so every drive is numbered
  the same; before, each drive's numbering was guessed from its speeds and could come out one gear off.
  *Compute… ▸ Insert a formula… ▸ Gear, from the car's gear ratios* measures them in all the runs together and
  lets you check the gear numbers.

### Changed
- The welcome window is a window of its own, so macOS moves and tiles it on its own (moving or tiling the help
  window could hide it), and **Help ▸ Welcome** brings back the one already open instead of opening another.
- Data Inspector: the Runs list has headings over its columns (Run, Date, Start, Length, Size) and keeps its names
  readable in a narrow panel (the columns no longer make it scroll sideways).

## [0.3.17] - 2026-12-08

The gear as one line and right on the map, and a Runs list you can choose from at a glance.

### Added
- Data Inspector: the Runs list shows each run's date, start time, length and file size beside its name, so a
  folder of drives can be told apart at a glance.

### Fixed
- Data Inspector: `gear()` keeps the gear before through a gear change or a moment of clutch slip (up to 5 s), so a
  plot of it is one line instead of dashes. The map's *Gear (estimated)* is your own `gear(..., 6)` computed signal
  when you have one (it showed 5 as the top gear of a 6-speed car), and the map takes a computed signal again as
  soon as you edit it. Colouring by a signal of whole numbers, such as a gear, gives one colour per value with a
  tick at each (not 1.5, 2.5, ...).

## [0.3.16] - 2026-12-08

A fix for the Test Manager.

### Fixed
- Test Manager: a check that cannot be evaluated (a *bounds* check whose time window has no samples, or one missing
  its value) fails its test case with a message. Before, the run stopped there and the Test Manager waited for good.

## [0.3.15] - 2026-12-07

For looking at many drives: several logs at once, the gear numbered right, computed signals that hold all along a
scanner app's log, and map marks picked from the signals.

### Added
- Data Inspector: **Load…** (and *Open vehicle log*) takes several files at once, for example a folder of drives.
  Each becomes a run; only the first is ticked when none was, so you tick the ones to look at. CAN logs ask for
  their DBC file once. Right-click a run ▸ *Remove from the list*.
- Map: **Choose…** beside *Mark where* opens a small window to pick a signal, its value or change per second,
  a comparison and a number (with the signal's range as a hint), and more conditions with *all* or *any*; it
  shows how many places each choice finds. No expression to write.
- Computed signals: *Insert a formula…* fills in the gear, gear ratio, distance, acceleration, hard braking or
  idle time with the log's own engine and vehicle speed (found by their units, in any language). *Insert a
  signal* can be searched by typing part of a name.
- Computed signals: `gear(rpm, speed, 6)` uses the number of gears the car has. When a drive used fewer (1st
  gear is rarely held above walking pace), the gears it used are numbered by the speed each was driven at, so
  6th gear shows as 6, not 5. `gear(rpm, speed, 6, [10, 20, 37, 55, 68, 90])` gives your own speeds per gear.

### Fixed
- Computed signals: `gear(rpm, speed, 6)` failed with *slice indices must be integers*.
- Computed signals of a scanner app's log came out in scattered bits: each signal is logged at its own moments,
  so two seldom had a value at the same time stamp. Each is now taken straight between its own samples (not across
  a gap of more than 30 s), so a gear or a ratio has a value all along the drive.
- Computed signals: a function without its signals (`gear()`) said *missing 2 required positional arguments*;
  it now says how to write it.
- Map: switching *Streets* to *Terrain* left the street tiles where they were and loaded only the tiles not yet
  shown (a strip at the edge); a street tile arriving late could land on the terrain. One tile the server did not
  give stopped the rest from loading.

### Changed
- The splash screen stays at least 1 s, so a fast computer no longer just flashes it.
- Python API: `estimate_gears(rpm, speed, gears=None, speeds=None)`; the third argument was `max_gears`.

## [0.3.14] - 2026-12-06

GPS from a phone that is easy to get right: a Test button, errors that say what to check, and a recording that
starts without waiting for the phone.

### Added
- OBD recorder: **Test** beside the GPS field: connects for up to 10 s and shows the position, or what to check.

### Fixed
- OBD recorder: a GPS that failed when **Record** was pressed left the button on *Stop* without recording, so the
  window had to be closed and the car connected again. The GPS is now opened before anything changes, and a phone
  is connected in the background without freezing the window.

### Changed
- GPS: a phone that does not answer no longer stops a recording from starting: it records, says why there is no
  GPS, and keeps trying. Each failure says what to check (*nothing listens on the port*: the app is off; *no route
  to host*: another network, or on a Mac the Local Network permission).

## [0.3.13] - 2026-12-06

From a real Kia's answers: only the values a car really gives are listed, and the DPF pressure is read; Tick all;
GPS from an iPhone on its hotspot.

### Added
- GPS from an iPhone: write `hotspot` under **GPS** when the laptop is on the iPhone's Personal Hotspot and
  GPS2IP runs on it (`tcp:172.20.10.1:11123`); `udp:11123` for an app that sends to the laptop. A TCP link that
  drops (the phone locked) is opened again by itself, and the status line says when the GPS has no position or no
  link. Help: a step-by-step for the iPhone.
- OBD recorder: **Tick all** and **Untick all** beside the search: every value the list shows (all the car
  reports, or those the search finds).

### Fixed
- OBD recorder: values a car announces but answers empty (a support byte of 0, `41 70 00`) are hidden after
  **Connect**, and the status line counts them. A short answer with a support byte of 0 that holds data anyway is
  read in order: on a 2016 Kia Ceed diesel the MAF sensor A and the DPF differential pressure (both were dropped in
  0.3.12).

## [0.3.12] - 2026-12-06

Cars that answer sensor PIDs shorter than the standard (Kia, Hyundai) read right; the car's raw answers can be
copied.

### Fixed
- OBD recorder: values of a PID of several sensors (boost, exhaust and intake temperatures, EGR, VGT, MAF B …)
  were wrong on cars that answer them shorter than the standard says (a 2016 Kia Ceed diesel: a constant boost of
  912 kPa, exhaust temperatures of 3658 °C). In a request of several PIDs the next PID's number was read as data.
  These PIDs are now asked one at a time and read with their support byte: a sensor the car does not have stays
  empty, and a short answer holds only the sensors that are there. The same for OBD over CAN, CAN logs and the CAN
  Monitor. A long answer (9 bytes, two CAN frames) is read whole.

### Added
- OBD recorder: **Car profile ▾ ▸ Copy the car's answers**: asks for every value the car reports, each alone, and
  copies the adapter's replies as text, to check a value that looks wrong. Only live values, no VIN.
- A new car profile is named after its file when the car has no name of its own.

## [0.3.11] - 2026-12-06

More values out of a car: every standard OBD-II value, the PID finder and car profiles, with a guide for building
your car's profile; the public Python API made stable; the history of calibration changes.

### Added
- The OBD recorder knows **every standard OBD-II value** (SAE J1979 mode 01): some 150 instead of 21, among them
  fuel rail pressure, boost target and actual, EGR, turbo and VGT, exhaust, catalyst and DPF temperatures, DPF
  pressure, torque, NOx and the odometer. A PID that holds several values is asked once and recorded as each. After
  **Connect** only the values the car reports are listed, with a search field.
- Help: **Your car's profile**: the three ways to get values out of a car, and a plan in four sessions for
  building a car's profile with the PID finder and the CAN Monitor.
- **PID finder** (OBD recorder ▸ *Car profile ▾ ▸ Find manufacturer PIDs…*): finds a car's own values with only an
  OBD adapter. It asks an ECU for the identifiers in some ranges (read services 22 and 21 only), reads those that
  answer on a discovery drive beside the standard values, and matches every byte to them, with a formula in the
  scales ECUs use; *Find changes* finds switches and the gear (`nervus.pid_discovery`).
- **Car profiles** (`.nervcar`): a car's manufacturer PIDs, its CAN messages (a DBC) and the car (fuel, engine
  size, mass) in one file, with where each value came from. The OBD recorder opens and saves them, the PID finder
  and the CAN Monitor's Reverse tab add to them, and the CAN Monitor decodes with them (`nervus.car_file`).
- **Calibration history**: every write to the ECU is kept with who, when, old and new values, why (a *Why*
  field) and from where, in a file per A2L file; **History…** lists it, filters it and goes back to before a
  change; a saved data set carries the history of its characteristics in its comment (`nervus.cal_history`).
- **The public Python API**: the modules scripts may rely on (`nervus.api`), recorded with their signatures and
  checked in every test run, old names kept working with a warning before they go (`nervus.deprecation`); a
  *Python API* guide and a reference made from the docstrings, in the help and on the website.
- Help: **Where the values come from: asking and listening** (OBD-II page, also in Swedish and German): standard
  values, the maker's own values and sniffing, and what a car profile is; glossary entries for them.

### Fixed
- `o2_b1s1` encoded (for the simulated car) on another scale than it decoded.

## [0.3.10] - 2026-12-05

0.3.9 and more: a glossary first in the help search, drag-and-drop in the Data Inspector, and the CAN Monitor
for sniffing a car with an OBD adapter, with a practice car and a tutorial.

### Added
- Tutorial **Sniffing a car's CAN bus**: every part of the CAN Monitor on a **practice car** (interface
  `practice`: a made-up car with an accelerator, brake, cruise control, seat heating and lights), finding the
  brake switch, the gear, the cruise control and engine speed, saving them as a DBC file; then the same on your
  own car with an OBD adapter.
- CAN Monitor: **Find…** lists the adapters (Bluetooth LE OBD adapters, serial ports, the Wi-Fi adapter; the
  channels python-can finds for other interfaces), so `ble:vLinker` need not be typed. Bit rates are written
  with their unit (*500 kbit/s*), and an OBD adapter's **Auto** asks the car which bus it is on. **Ask the car**
  asks for engine speed and speed once a second while listening, so the Reverse tab can fit messages with only
  one adapter. One identifier in the filter before Connect makes the adapter pass only that one (none lost);
  *buffer full* shows in the status line.
- Reverse tab: a bit found by *Find an action* can be kept as an on/off signal in the DBC file.
- Data Inspector: **drag signals onto a plot**; a small menu asks where (this plot, a new plot above or below,
  the right axis), as in INCA's MDA. Dropped under the plots, they get a new plot.
- A **Glossary** in the help: what the words mean (DBC file, J1939, DLC, listen only, cycle time, bit rate,
  ELM327, PID …: every word in the CAN Monitor and the common ones elsewhere). A search for a word shows its
  explanation first, then where it is used; other names (*bitrate*, *baud rate*) and plurals find it too.
- Help search: each hit is a card with its page and section in bold and a line between hits.

### Fixed
- An OBD adapter listening at 250 kbit/s, or to 29-bit identifiers at 500 kbit/s, was set to the wrong ELM327
  protocol (7 and 8 were swapped).
- The Reverse tab's fit to OBD answers (once a second) compared each frame with a line drawn between answers,
  which a gear change bent; it now compares each answer with the frame nearest to it. An action at the very
  start of its stretch was missed.

## [0.3.9] - 2026-12-05 (not published)

*Its release stopped on a test; everything in it is in 0.3.10.*

Search the help from the editor's toolbar; smoothed copies of signals in the Data Inspector; a macOS app for
Bluetooth from a checkout; files of every earlier release and the tutorials tested in the editor, and the
crash, CAN bit rate and example bugs that this found.

### Added
- **Search the help from the editor's toolbar**: the box at the top right (type *PID*, *trigger*, *seed key*,
  Enter) opens the Help window on what it found, and **Find a Command (⌘K)** ends with "Search the help for …".
  A block's own page now comes first (*PID* → PID Controller).
- Data Inspector: right-click a signal ▸ **Smoothed copy**: a moving average over 0.5 to 5 s (or any time), a
  moving median or a low-pass filter, as a computed signal beside the original.
- macOS: **`nervus --mac-app`** makes `~/Applications/Nervus.app`, which starts Nervus from your checkout and
  may use Bluetooth (OBD adapters): Terminal, Warp and most editors cannot ask macOS for Bluetooth, so Nervus
  started from them could not scan.
- Tests that files saved by **every earlier release** (0.1.0 to 0.3.8) still open and that the models compute
  the same, and tests that do the **tutorials in the editor** as a user does: typing, double-clicking, dragging
  wires and pressing ▶.

### Fixed
- The editor crashed when a value was picked from a list in the Properties panel (the PID's *anti_windup* in
  step 6 of the first tutorial): the panel deleted the list while it was still handling the click. The same
  could happen after Enter in any field.
- A CAN bus's bit rate stayed as the last simulated model had set it: after the *can_network* example (body bus
  at 125 kbit/s), another model's body bus without a CAN Bus Setup block ran at 125 instead of 500 kbit/s. Every
  simulation now starts from the default bit rates.
- The *ev_range* example's test cases were those of the drive-cycle example and all failed; it has its own now.
- The first tutorial named the Test Manager's buttons wrongly (**New**, not *Add*; **Add check**, **Run all**).
- The Bluetooth message and help no longer say to start Nervus from Terminal, which cannot have Bluetooth either.

### Changed
- The Data Inspector's code is split into parts, each in a module of its own (the window; widgets; runs and
  signals; plots; lines, zones and cursors; drawing; side panels; files), from one file of 3500 lines; it works
  as before.

## [0.3.8] - 2026-12-04

Plots as in INCA's MDA, the log's values on the video, more of XCP, DoIP over TLS and the K-line; six engine
tutorials (boost, charge air cooler, exhaust brake, two-point lambda, catalyst, diesel smoke limiter); RomRaider
definitions, LIN, flash containers, SOME/IP, image checksums, ODX services, CCP DAQ, laps, order analysis and the
help in Swedish and German.

### Added
- Tutorials, with their models in `examples/`: **boost pressure control with a wastegate**, **the charge air
  cooler** (intake air temperature, heat soak, derating, a P026A-like monitor), **the exhaust brake valve**,
  **two-point lambda control** with a switching sensor, **the catalyst's oxygen storage** and the second lambda
  sensor, and **the diesel smoke limiter**; a new topic, *Air path and diesel*.
- Help: the hardware guide (*Hardware: what to buy*) is in the app's help too, and a test makes sure every guide
  is.
- Diagnostics: **KWP2000 over the K-line** through a KKL / VAG-COM USB cable (*K-line (KKL cable)* as the
  source): the fast and the slow (5 baud) init, the echo checked, ISO 14230 messages (`nervus.kline`); a simulated
  cable with an ECU on it for trying without a car.
- Diagnostics: **DoIP over TLS** (ISO 13400-2:2019, port 3496): the car's certificate checked against the
  maker's CA, the tester's own certificate when the car asks (*TLS* and *Certificates…* on the DoIP page,
  `TlsOptions` in Python); the simulated DoIP gateway can require TLS.
- Calibration: **XCP programming** (*Experiment ▾ ▸ Program the ECU's flash… (XCP)*, `XcpMaster.program()`):
  clear, program and CRC-check each segment of a HEX or S-record image, then restart the ECU; **STIM**
  (`start_daq_lists(..., stim=...)`, `stim()`): values sent to the ECU and written at its event, for bypassing;
  **resume** (`store_resume()`, `resume()`): DAQ lists the ECU starts by itself after a restart. The simulated
  slave has all three.
- Data Inspector: **values on the video**: the plotted signals' values of the moment drawn on the dashcam's frame,
  and **Export…** writes the stretch under the plots (or the selection) as a new MP4 with them, with Qt's own
  video encoder.
- Data Inspector, **as in INCA's MDA**: a y axis for each signal (or each unit) side by side in one plot, each
  in its signal's colour with its own range; plots of different heights (*Taller*, *Lower*); a rectangle dragged
  with the right button (⌥/Alt + drag on a trackpad) zooms into it; a double-click on an axis shows all of it
  again; and a **timeline** under the plots with the time shown as a window to drag.
- Calibration: **CCP's DAQ lists**: the ECU sends the measured values by itself (every cycle or every n-th), as
  with XCP; values that do not fit a CCP packet are polled, and the status says why.
- Diagnostics: **services of the ODX description with parameters** (*Services…*): routines with options and
  values to write, given by name, the request shown, the answer decoded; services that change the ECU ask first.
- Calibration: **checksums of an image** corrected when it is saved offline, from a `.nervsum` description
  (sums, XOR, CRC-16, CRC-32; plain, inverted or negated), checked when it opens (`nervus.image_checksums`,
  `python -m nervus.image_checksums`); the made-up `demo_ecu.bin` has one.
- Data Inspector: **order analysis of a run-up** (*Analyse ▸ Find ▸ Order analysis…*): a map of engine speed ×
  order and the chosen orders against the engine speed, to find resonances (`order_map()` in Python).
- Data Inspector: **laps**: click the start and finish line on the map ▸ *Laps from here*; each lap becomes a
  run of its own, with the lap times and the best marked.
- Data Inspector: **Shift-click two points of the route** on the map to select that stretch in the plots, which
  zoom to it; a selection in the plots is drawn on the route.
- OBD: the **power at the wheels** (`wheel_power_est`, kW) is added to every recording with the speed, from
  the car's mass and its new drag area and rolling resistance in *Car…*.
- **SOME/IP** in network captures (`.pcap`, `.pcapng`): every message over UDP and TCP, a summary of the
  services, methods and events, the service discovery, and values by a layout of your own (`nervus.someip`,
  `python -m nervus.someip`).
- Diagnostics: **flash containers** (ODX-F `.odx-f`, PDX `.pdx`): choose a session, see its blocks, the
  identifiers it expects and its CRC-32 checks, and flash it; a warning (on the command line: a refusal) when the
  ECU is not the one the session expects; compressed or encrypted blocks are listed, not flashed (`nervus.odx_flash`).
- **LIN**: LDF files (frames, signals, encodings, schedule tables), frames with their protected identifier
  and checksum, a simulated master schedule, schedule checks, and logs of LIN frames decoded in the Data Inspector
  (`nervus.lin`, `python -m nervus.lin`); a made-up door cluster in `examples/data/body.ldf`.
- **Swedish and German** messages (the common message boxes, and Qt's own buttons and file dialogs) and help
  pages: Getting started, OBD-II and Keyboard shortcuts, each with a link to its English original.
- Docs: **what hardware to buy** for a Mac in three budgets (under 1000, 1000–3000 and 3000–5000 kr): OBD
  adapters, CAN interfaces, a bench ECU, power for flashing, and how fast each path is (*Hardware*).
- Calibration: **RomRaider definitions** (`ecu_defs.xml`) in the place of an A2L file: the ROM is found by
  the ID in the image, with the tables it inherits from its base (`nervus.romraider`).
- **Swedish and German** menus, buttons, tabs and window titles (*Preferences… ▸ Language*, from the next
  start); help pages and messages stay English for now.
- Calibration: **automatic calibration** (*Experiment ▾ ▸ Automatic calibration…*): sweep up to three values
  while measuring, fit a polynomial model, find and write the best setting; curves and maps from the model in
  Python (`nervus.autocal`).
- CAN: **two interfaces joined as a gateway** (`python -m nervus.can_gateway`), with rules that block,
  change or rename frames on the way, and both sides logged on one clock.
- Calibration: **TunerPro definitions** (`.xdf`) in the place of an A2L file, and raw **`.bin` images**, to
  read and edit images of cars that have no A2L file (`nervus.xdf`); a made-up example in `examples/data`.
- Calibration: **remote control** over HTTP and JSON (*Experiment ▾ ▸ Remote control…*), so test automation
  reads and writes characteristics, chooses measurements and records; local only, with a token, under the
  window's write rules.
- **Large MDF files** (100 MB and more) open lazily: a channel is read when it is first plotted
  (`open_mdf`); a busy bar shows while a large file opens.
- Data Inspector: **bookmarks**, saved views (the time range and the plots) to come back to, and every note of
  the plots in a table; kept in the project.
- **One window with tabs:** *View ▸ Tools in This Window* docks the Data Inspector, Diagnostics, Calibration and
  the CAN Monitor as tabs in the main window; *View ▸ Layouts* saves and restores named layouts.
- OBD: **OBDLink adapters** are recognised (`STI`): requests wait for just the one answering ECU, and the CAN
  listener uses the STN monitor (`STMA`); every adapter gets adaptive timing (`AT AT2`). `hwcheck` reports the chip.
- OBD: the **oxygen sensor tests** (mode 05) of cars before CAN, in the codes and readiness report.
- Computed signals: the **unit is worked out** from the signals' units, and adding or comparing different units
  is pointed out.
- Spectrum: the **engine orders** (½, 1st, 2nd, 4th) marked at the run's engine speed.
- Performance: the **power at the wheels**, estimated from the speed and the car's mass (`wheel_power()` in
  computed signals).
- Diagnostics: a **library of routines** per ECU (start, stop, result; from the ODX description; saved as JSON).
- A2L: **VIRTUAL** measurements (computed from others) and **variant coding** (*Variant…* in the Calibration
  window, read from the ECU where the A2L file says how).
- Drive library: **search**, the Data Inspector's **computed signals** for every drive, **trend** plots against
  the date with monthly means, and **batch reports** (the Data Inspector's report of every drive as PDFs).
- Diagnostics: **All ECUs…**, every ECU on the bus with its identification and codes, in one PDF report
  (`nervus.flashing.scan_ecus`).
- Diagnostics: the ECU's **ODX / PDX description**: data by name and decoded, trouble code texts, *Read all
  described* (`nervus.odx`; `examples/data/engine_ecu.odx`).
- **Seed and key from the supplier's library** (DLL, `.so`, `.dylib`): Vector KeyGen (`GenerateKeyEx`,
  `GenerateKeyExOpt`) and the ASAM XCP and CCP interfaces, in the Calibration and Diagnostics windows, asked
  before loading (`nervus.seedkey`).
- Data Inspector: a **video** of the drive beside the plots, in step with the cursor (*In step here*; saved in the
  project). The installers keep Qt Multimedia for it.
- More **log formats**: MATLAB `.mat`, Excel `.xlsx`, VBOX `.vbo`, RaceChrono CSV, MDF3 (`.mdf`, `.dat`), Parquet
  and NI TDMS (`nervus.log_formats`); pictures of the plots, or of one plot, as **PDF** too.
- **Search in the help** (⌘F in the Help window, *Help ▸ Search Help…*): every section of every page, the best
  first, with a snippet; opening a hit goes to the section and marks the word. The CAN page starts with which CAN
  window is for what.
- The Data Inspector's map: **Mark where** (the places a condition becomes true), the **other runs** in grey, a
  **terrain** background, and the route as **KML** for Google Earth.
- Data Inspector: **median, P5 and P95** in the statistics; computed signals get `seconds(condition)`,
  `sample(x, period)`, `delay(x, s)`, `percentile(x, p)` and look-up tables (`interp(x, [..], [..])`,
  `lookup(x, "file.csv")`).
- A2L: **FORM** conversions (formulas, evaluated from their syntax) and verbal tables with **ranges**
  (`COMPU_VTAB_RANGE`) and a default text.
- Diagnostics: **DoIP** (UDS over Ethernet, ISO 13400): finding cars on the network, routing activation, the
  Diagnostics window's *Ethernet (DoIP)* source and a DoIP server for a simulated ECU (`nervus.doip`).
- CAN Monitor: **J1939** in the trace (parameter groups, BAM and RTS/CTS transport, DM1 trouble codes;
  `nervus.j1939`).
- OBD recorder: a live **Map** tab (the route as you drive, following the car); dashboards **full screen** (a
  HUD) with a **sound on alarms**.
- Diagnostics: **input/output control** (UDS 0x2F: set, hold, reset or give back an actuator), in the window
  (*Control…*), in Python (`UdsClient.io_control`) and in the simulated ECU; *Unlock* takes a security level.
- CAN Monitor: the controller's **error state** (warning, passive, bus off) and **error counters** in the status
  line, and error frames in the trace.
- Calibration: **CCP on CAN** for older ECUs (reading, calibrating, seed and key; measured by polling;
  `nervus.ccp` with a simulated CCP ECU).

### Fixed
- Data Inspector: a map closed before its tiles failed to load no longer raises an error afterwards.
- The OBD help page said that Nervus never clears trouble codes and recommended `uv sync --extra obd` (which
  removes the window's packages); it now describes *Clear codes…* and `uv sync --all-extras`.
- Data Inspector: the **height of the plots** can be chosen on macOS (*Arrange ▾ ▸ Height of each plot*: the
  box inside the menu closed the menu instead of taking the click); arranging more plots than fit readably turns
  scrolling on by itself.
- The advice when an optional package is missing (Bluetooth LE needs bleak): `uv sync --all-extras` in a source
  checkout (`uv sync --extra obd` alone took the GUI packages away), else pip of the very Python that runs Nervus.
  `pip install "nervus[gui]"` now brings the OBD packages (pyserial, bleak) too, since the OBD recorder is in the
  GUI.

## [0.3.7] - 2026-12-01

Car logs and buses: the route map, codes and readiness, manufacturer PIDs, GPS while recording, a CAN Monitor with
reverse engineering and a DBC editor, KWP2000, safer flashing, the drive library and preferences.

### Added
- The Data Inspector's **map**: signals **along the route** (ticked in a list; drawn against the distance under
  the map, and in the report); **hovering** the route shows when you were there (the time of day) and their
  values; **clicking** it lists every value at that point, to colour the route by one or show it along the route;
  *Gear (estimated)* to colour by.
- Data Inspector: the time axis in **m:ss or h:mm:ss** for runs longer than a minute (ticks on whole seconds,
  minutes or hours; no more "time (ks)"), and *Time of day* on an **axis of its own above the plots**, so both
  show.
- **Samples** (Data Inspector): dots where a log's values were really measured; each signal's tooltip says how
  often it was measured and its longest gap. Logs and MDF files keep these times, also in saved runs.
- **Units ▾** (Data Inspector): metric, US or UK units, or per quantity (km/h or mph, °C or °F, L/100 km or mpg,
  kPa, bar or psi), in the plots, statistics, map and trip summary; computed signals use the file's units
  (`nervus.units`).
- Data Inspector: the **map and a dashboard beside the plots**, as tabs that follow the cursor; **⧉** gives a tab
  a window of its own (closing it docks it again), and what is open is kept for the next time. The **dashboard**
  shows the values at the cursor as gauges, bars and numbers, to replay a drive. The map has *Run* and *Colour
  by* above it and the rest under *Details*.
- Data Inspector: *Time of day*, *Samples* and *Wheel zoom* are under *Show ▾*, so the tools fit in two rows;
  the cursor and selection times are in m:ss for long runs.
- Calibration window: the **operating point** where the ECU reads a curve or map now (a ring around the cell,
  a point with a trail on the 3-D view, the interpolated value), from the measurements its axes are read at;
  generated A2L files name them (`INPUT_QUANTITY`).
- Calibration window: **edit several cells** at once (set, add, multiply, interpolate between the corners,
  smooth, copy and paste with a spreadsheet), **Undo** for every write, and changed values in bold.
- **Manufacturer PIDs** (mode 22 and 21) in the OBD recorder: the request, the ECU (header) and a Torque-style
  formula (`(A*256+B)/10`, `signed(A)`, `{A:7}`), imported from Torque's custom PID files or written by hand,
  tested against the car, and recorded like the standard PIDs; `record --custom`, `nervus.obd_custom`.
- **CAN Monitor** (Tools): a real CAN bus live through python-can: one row per identifier with its data (changed
  bytes highlighted), count and cycle time; a trace; DBC signals decoded, plotted and on a dashboard; frames sent
  once or periodically (also from DBC messages); a log replayed onto the bus; recording to BLF, ASC, candump, CSV
  or MF4; ID filters, bus load and error frames. *Listen only* until you untick it (`nervus.can_monitor`).
- **Hardware check**: `python -m nervus.hwcheck obd …` checks an OBD-II adapter in a car step by step (the
  adapter, the protocol, which PIDs, how fast, several PIDs per request, codes, VIN, manufacturer PIDs) and
  `… can …` listens to a CAN bus; each writes a report without the VIN or the codes, to send with a bug report.
- Data Inspector: a **Table** of the plotted signals sample by sample that follows the cursor (filled-in values
  grey, copy to a spreadsheet), and **← →** to step the cursor sample by sample.
- Data Inspector: **runs shifted in time** or **aligned on a condition** (`{Speed} > 5`), saved with the project,
  and *Arrange ▸ Against the distance* to compare drives place by place.
- Data Inspector: the **operating map** (engine speed × load, each cell the mean of a signal, the time spent or
  how often), copied for a spreadsheet or written into a map of the Calibration window.
- OBD recorder: **Codes & readiness**: ready for an emissions inspection (the lamp and every monitor), the
  trouble codes with their meanings (`nervus.dtc`, the generic SAE J2012 codes and their families), the freeze
  frame and the code that stored it, the VIN; saved as a PDF report.
- OBD recorder: **slow values less often** (temperatures, fuel level, voltage every tenth sweep), how often each
  value was read, every drive **written to a CSV file as it records**, and the link **opened again** by itself
  when it drops during a drive (`record(..., every=, stream=, reconnect=)`).
- **Flashing with a way back**: before flashing, the ECU's identification is shown and the memory about to be
  overwritten is backed up (read memory by address); a failed flash puts it back; every flash is logged, and
  *The last software that worked…* flashes it again (`nervus.flashing`, also from the command line).
- **Snapshots** (freeze frames) of UDS trouble codes, and **KWP2000** (ISO 14230) diagnostics: codes,
  identification, local identifiers, sessions (`nervus.kwp`), with a simulated KWP2000 ECU.
- **Preferences…** (View; ⌘, / Ctrl+,): the theme, the units, the time axis and the CSV number format (`1,5`
  with semicolons for European spreadsheets) in one place.
- The welcome window's **Your car and ECU**: record a drive, open a drive log, look at a CAN bus, connect to an
  ECU.
- CAN Monitor **Reverse** tab: capture, bit activity, find the bits an action changes (press the brake), fit fields
  to a known value (engine speed from OBD-II) with their scale, and save what was found as a DBC file
  (`nervus.can_reverse`).
- OBD: **every ECU** that answers (engine, gearbox, …) with its own codes, **mode 06** test results (pass or fail,
  misfire counts per cylinder), and a **car profile** (*Car…*) for the fuel used from the air flow when the car
  gives no fuel rate, and its cost on the map (`nervus.car`; `fuel_from_maf()`, `maf_from_map()` in computed
  signals). The hardware check reports the ECUs, readiness and mode 06 too.
- Data Inspector: a **Spectrum** plot type (FFT), **Performance…** (0–100 km/h, 80–120 km/h, the quarter mile,
  100–0 km/h braking, the strongest acceleration), and `median()` and `count()` in computed signals.
- **Find a Command…** (⌘K): any menu command by a few letters; a **crash log** (Help ▸ Show the Crash Log) and
  **Check for Updates…** (asked for, never automatic).
- Data Inspector: **Split into trips** (at gaps and long standstills). Calibration window: **label lists**
  (`.lab`, INCA and CANape). Diagnostics: a **tester present** keeps a session open, and an **ECU report** (PDF).
- Calibration window: **offline calibration** of a memory image (HEX, S19) with its A2L file, saved back as an image.
- CAN Monitor: an **ELM327 or OBDLink adapter as a listener** (interface *elm327*, its monitor mode;
  `nervus.can_elm`, also in the hardware check), and **diagnostic frames named** in the trace (OBD-II, UDS,
  KWP2000; multi-frame messages joined).
- OBD: **Clear codes…** (mode 04, after a warning about the readiness monitors), **Record when connected** and
  open it in the Data Inspector when it stops. Data Inspector: **standard signal names** (Swedish, German and app
  names to one), and **GPX** routes in and out (`nervus.gpx`, `nervus.signal_names`).
- Calibration: the A2L file's **EPK** is compared with the ECU's on connecting (writes stay off if they differ); XCP
  **BUILD_CHECKSUM** (`XcpMaster.checksum`).
- OBD recorder: **GPS** from a USB receiver or a phone app (NMEA over TCP), recorded with the PIDs for the map
  (`nervus.gps`; `record(..., extra=)`).
- CAN Monitor: a **DBC editor** (messages and signals in tables, saved as a DBC file or used at once);
  `nervus.can.write_dbc` writes DBC files that read back the same.
- CAN Monitor **scripts** from the console (`can_monitor().on_message(id, fn)`, `send`, `values`).
- **Drive library** (Tools menu): every log in a folder summed up (distance, speeds, fuel, any signal), sortable,
  opened in the Data Inspector or saved as CSV (`nervus.drives`).

### Changed
- The map finds the position by itself; *Position ▸ Change…* offers only signals that can be latitudes and
  longitudes (choosing fuel consumption as the longitude drew nothing).

### Documentation
- The roadmap has a **Roadmap to 0.4.0**: what is missing or should change, compared with other log analysis, OBD,
  CAN and ECU tools, by category and priority.

### Fixed
- Data Inspector: the value at the cursor of a log that samples each signal at its own times is the value between
  its samples (it said *not logged* for nearly every signal), not made up across a gap of over 30 s; the
  signals without a value there are counted, not listed.
- Axes show values in their own unit: no more *(x0.001)* or *mkm*; many small plots keep the time only under
  the last one and fewer value ticks, so the numbers no longer overlap.
- Data Inspector: the plot height (*Arrange ▸ px per plot*) can always be changed; it turns scrolling on (it was
  greyed out until *Scroll* was ticked).
- A GPX file of a run whose name has `&` or `<` is valid XML.
- The GUI tests clear the macOS hidden flag of the Qt plugins right before Qt starts (it aborted now and then).
- *Stop* during a long variable-step simulation without breakpoints is seen after every solver step (it used to
  wait for the whole time span).
- A rare crash (or hang) when Python freed Qt objects while a simulation or test ran in a background thread:
  garbage is now collected in the GUI thread only.
- XCP: DAQ packets that arrive for the lists before they were set up again are skipped (the measurement no
  longer reports "list index out of range" when a measurement is added).
- Data Inspector: *Highlight the selection as a zone* turns the selection into the zone (the selection no longer
  stays on top of it, so *Clear the selection* seemed to do nothing); clearing removes any selection shading.
- *Difference to first run* with logs of different lengths or with gaps: no difference is made up outside the
  first run's time, and the largest difference no longer shows as `nan`.

## [0.3.6] - 2026-11-30

Measurement and calibration: dashboards, recording triggers, 3-D maps, experiments, several measurement rates
and locked writes.

### Added
- **Dashboards** in the OBD recorder and the Calibration window: the live values as gauges, bars, numbers, lamps
  and state texts, with warning and alarm limits (counting up or down), peak marks, suggested instruments with
  the usual OBD ranges or the A2L limits, saved as `.nervdash` files (`nervus.dashboard`).
- **Recording triggers**: start and stop conditions (`throttle > 90`, `speed >= 100`), the seconds kept from
  before the start and recorded after the stop; `record(..., trigger=)` in Python (`nervus.triggers`).
- `and`, `or` and `not` in computed signals and trigger conditions.
- **3-D map view** in the Calibration window: a map as a turnable surface coloured by value, with the table's
  current cell marked (click a point to select its cell); painted without OpenGL.
- Generated A2L files describe Lookup Table blocks as **CURVE** and **MAP** characteristics over **AXIS_PTS**
  (shared by tables with the same breakpoints), so calibration tools and DCM data sets show them as curves and
  maps; the virtual ECU serves the axis points.
- **Experiments**: *Experiment ▸ Save/Open* keeps a Calibration window session (target, A2L and seed-and-key
  files, measurements, open characteristic, dashboard, trigger) as a `.nervexp` file with relative paths; a seed
  and key file is only run after asking (`nervus.experiment`).
- **Several measurement rates**: the Calibration window's *Every* column measures a value every cycle or every
  2nd, 5th, 10th or 100th; `XcpMaster.start_daq_lists()` sets up one DAQ list per rate. Experiments keep the rates.
- Scripting the Calibration window from the console: `calibration().read(name)`, `.write(name, value, row,
  column)`, `.value(measurement)`.
- **Allow writes** in the Calibration window: off when connecting to a real ECU (on for a model's virtual ECU),
  for edits and data sets alike; a step of more than a quarter of the allowed range is asked about first
  (`write(..., force=True)` in scripts).

### Fixed
- Units made only of signs (`%`, `°`) shared one COMPU_METHOD name in generated A2L files, so one of them got the
  other's unit; they are now `CM_percent`, `CM_deg`, `CM_km_per_h`, ...
- The Calibration window failed when connecting to another ECU while measurements of the previous one were ticked.
- OBD recordings carry the clock time they started (`start_of_day`), and a Calibration window recording starts at
  t = 0 with its clock time.

## [0.3.5] - 2026-11-30

The Data Inspector: a second y axis, the time of day, the estimated gear and a PDF report of a drive.

### Added
- Data Inspector **report**: *Export ▸ Report (PDF)…*, a printable report with the trip summary and its map, the
  plots and the statistics, and the notes with their times.
- **Second y axis**: right-click a signal ▸ *On the right axis*, for two units in one plot (speed and engine
  speed); plots without one keep a margin so the times still line up.
- **Time of day**: the time axis in clock time (16:05:12) for logs that record it; results keep the start time
  (`SimResult.start_of_day`, saved in `.nervres` files).
- `gear(rpm, speed)` for computed signals: the gear estimated from engine and vehicle speed, to plot it or to
  colour the map by it.

## [0.3.4] - 2026-11-30

The Data Inspector: the trip on a map, selections, x-y plots of one signal against another, grouped tools.

### Added
- Data Inspector **map**: a run's GPS route on OpenStreetMap, coloured by any signal (speed, fuel consumption,
  engine speed, a computed gear ratio) with a colour bar, a dot at the cursor (click the route to move the
  cursor), and a trip summary (distance, speeds, time standing still, fuel used and consumption).
- Data Inspector **selection**: *Select* and drag across a plot (or every plot) to select a stretch of time;
  statistics, histograms and *Selection as CSV* use it; zoom to it or highlight it as a zone.
- **X–Y…** dialog: a plot against another signal as a line, as points coloured by a third signal (with a colour
  bar), or as the mean in ranges of the x signal (fuel consumption at each speed).

### Changed
- The Data Inspector's tools are in named groups (History, Plots, View, Plot type, Annotate, Analyse, Project)
  that wrap onto a second line in a narrow window; rarer tools are in menus.
- The plain mouse wheel never zooms the Data Inspector (it was checked only on one of the ways a wheel event
  reaches a plot); ⌘/Ctrl + wheel zooms, a horizontal wheel moves along the time (also with ⌘/Ctrl held).
- Every Data Inspector plot shows its time values (only the bottom one did), so the time stays visible when
  zoomed in.
- The example log `examples/data/obd_scanner_log.csv` has a GPS route along Sveavägen in Stockholm.

## [0.3.3] - 2026-11-30

A security fix: opening a model no longer runs its Python code.

### Security
- Opening a model no longer runs the code of its Python Function blocks (it ran as soon as the file was
  loaded, before any simulation). The code runs when the model is simulated, and the editor first asks whether
  a model with Python code from a file is trusted (once per file; the examples are trusted). An untrusted model
  opens and can be edited, but its Python Function blocks do not run.

## [0.3.2] - 2026-11-30

A Data Inspector for analysing drives, calibration data sets (HEX, S-records, DCM, CDF), diagnostics and
flashing over UDS, faster OBD-II logging, and the fixes of a code review.

### Added
- Data Inspector **histograms**: a plot shows how many seconds each signal spent at each value (time-weighted,
  so unevenly logged values count right; between the cursors if both are shown); `time_histogram()` in
  `nervus.inspector_project`.
- **CDF 2.0 data sets** (`.cdfx`, ASAM, XML) besides DCM: read and written by `nervus.datasets`
  (`read_cdf`, `write_cdf`, or `read_data_file`/`write_data_file` by the suffix), by every
  `python -m nervus.datasets` command, and by the Calibration window's *Save* and *Load data set*.
- **Flashing over UDS**: `UdsClient.flash(image)` programs an Intel HEX or S-record image through the ECU's
  bootloader (programming session, security access, erase, download in blocks, CRC-32 check, dependency check,
  reset), `python -m nervus.uds flash image.s19`; the simulated UDS ECU has a bootloader and flash memory.
- **Tools ▸ Diagnostics (UDS)…**: a tester window for an ECU on CAN or a model's simulated ECU: trouble codes
  with their status, clearing, identification and any data identifier, sessions, seed and key, writing data,
  flashing with progress, and a log.
- **Tutorials** *Analysing a drive in the Data Inspector* (a logged drive: plots, limits, zones, Find, two cursors
  and statistics, computed gear ratio and acceleration, the gears as an x-y plot, a project) and *Calibrating an
  ECU and keeping its data sets* (the Calibration window against a virtual ECU, DCM data sets, HEX and
  S-record images); the OBD diagnostics tutorial reads the same codes with UDS. New examples `drive_log.py`
  (with the project `drive_analysis.nervplot`), `data_sets.py` (with `data/ecu_calibration.a2l`) and
  `uds_diagnostics.py`. **File ▸ Open Example** opens a Data Inspector project in the Data Inspector. The
  in-app *Getting started* lists every area of Nervus with its help page.
- **Diagnostics over UDS** (ISO 14229, `nervus.uds`): a tester for any ECU on CAN through python-can: diagnostic
  sessions, security access (seed and key), read and write data by identifier (VIN, part and software numbers,
  the OBD-II PIDs as F4xx), trouble codes with their status, clearing them, routines, ECU reset; ISO-TP in both
  directions (long requests and answers, flow control, block size, separation time) and *response pending*.
  A simulated UDS ECU serves a model's OBD Responder, so its Diagnostic Monitors' codes can be read with UDS
  too. `python -m nervus.uds info|dtc|clear|read|simulate`. New page: Diagnostics over UDS.
- **Calibration data sets** (`nervus.datasets`): memory images in **Intel HEX** and **Motorola S-records**
  (read, write, convert, compare), **DCM** files (DAMOS: values, blocks, curves, maps, axis points, texts),
  the data set in an image read and written by its A2L file (values outside the A2L limits are not written),
  compare and merge two data sets; `python -m nervus.datasets info|convert|read|write|compare|merge`. The
  Calibration window saves the ECU's calibration as a DCM file and loads one into the ECU (it lists what differs
  first, and logs every write).
- **Data Inspector** for looking into drives: **reference lines** with a text, a style (solid, dashed, dotted,
  dash-dot), colour and width, in one plot or in every plot; **highlighted zones** of time or of values; **notes**
  in a plot; a **second cursor** with Δt and the difference of every signal; a **statistics** table (at the
  cursors, and min, max, mean and std between them or in the visible time); **Fit**, a **zoom box**, ⌘/Ctrl +
  wheel or a pinch to zoom (the plain wheel scrolls the page, or zooms with *Wheel zoom*), a sideways swipe to
  move along the time; **Scroll**: every plot its own height, scrolling down to the others; plots moved up and
  down; **normalised** plots (0 to 1) and logarithmic y axes; **x-y plots** (a signal against another: the gears,
  or the route with a dot at the cursor's time); **computed signals** (`{Engine RPM} / {Speed}`, `ddt`,
  `integral`, `smooth`, `lowpass`, `where`, …); a **style** per signal (colour, width, line, a dot at every
  sample); **Export view** (the visible data as CSV); the zoomed time range is kept in the project; **undo and
  redo**; **Find…**: the stretches where a condition holds (`{Speed} > 50`), to zoom to or to highlight as
  zones; a square of its colour next to every plotted signal; the statistics copied for a spreadsheet; logs
  and projects dropped on the window are opened.
- Car Scanner's vertical CSV: the position columns become the signals *Latitude* and *Longitude*.
- `read_log(..., gaps=True)` and `SimResult.from_channels(..., gaps=True)`: a value is NaN where it was not
  logged; the Data Inspector reads logs this way, so gaps are shown as gaps.

### Changed
- OBD-II recording asks CAN cars for up to six PIDs per request (the way scanner apps do): a sweep over many
  values is several times faster; older cars are asked one PID at a time. The simulated ECU answers such requests.
- The Data Inspector draws large logs much faster: an hour of 80 values at 16 Hz plots in about a second (it
  could take minutes), and loading a wide CSV is about a third faster. The plots are reused rather than built
  again on every change.
- A line or a zone shown in every plot is kept once (Data Inspector projects of version 1 are converted).

### Fixed
- OBD-II recording: a drive is no longer lost when the adapter goes away before *Stop* (engine off, out of
  range): what was recorded is kept, to save or open in the Data Inspector. A Bluetooth LE error no longer leaves
  the recorder stuck in *Recording*.
- OBD-II: a failed *Connect* (ignition off) closes the link, so the next attempt can reach the adapter; a new
  connection closes the old one; connecting no longer freezes the window.
- ELM327: a reply that comes after its time-out no longer shifts every later answer by one (all values read
  as missing for the rest of the drive).
- Bluetooth LE: no thread is left behind when the adapter is not found, and closing the link stops its thread.
- Data Inspector: *Split*, *One plot* and *By unit* no longer copy time lines again and again, and *By unit*
  keeps horizontal lines, titles and y ranges; two logs with the same file name are told apart, and opening a
  project uses its own files; the *Settings* dialog no longer writes into another plot when the plots changed
  meanwhile.
- Car Scanner's vertical CSV: a drive past midnight keeps counting on (the time no longer jumps back).
- A2L files: record layouts with items Nervus does not use (IDENTIFICATION, SRC_ADDR, RIP_ADDR, OFFSET,
  RESERVED, AXIS_RESCALE) are laid out right; before, the axis points and values of such a curve or map were
  read from the wrong bytes, and a calibration write changed the wrong ones.
- XCP: DAQ time stamps keep counting after 71.6 minutes (the 32-bit microsecond counter wraps) and follow the
  ECU's byte order; an event or service packet from the ECU is no longer taken as the answer to a command; a
  slave asked for more than 252 DAQ packets answers with an error instead of failing.
- CAN: extended (29-bit, J1939) identifiers are sent as extended frames to real interfaces and marked so in ASC
  and BLF logs, and their frames take their real time on the simulated bus; models with a CAN Gateway or an XCP
  Slave block no longer get slower the longer they run.
- Stateflow import: in charts written in C action language, `%` is the remainder again (it was cut off as a
  MATLAB comment); a C `^` (bitwise XOR) is reported.
- Simulink import: a masked subsystem's parameter no longer hides a workspace variable of the same name used
  outside it (the variable was not created, and the model did not run).
- macOS: a Bluetooth LE scan or connection from a program without Bluetooth permission (a terminal that may
  not use Bluetooth) no longer kills Nervus: the permission is checked in a separate process first, and the
  message says what to do. The `python -m nervus.obd` commands print link errors without a traceback.
- ELM327: the first request after connecting waits up to four time-outs while the adapter searches the car's
  protocol (`SEARCHING...` can take 10 s), instead of reporting that the car does not answer.
- Closing the OBD-II window while it records no longer freezes it for 30 s (the recording thread could not
  finish while the window waited for it).
- OBD-II over CAN: a late answer is no longer read as the answer to the next request (an engine-speed byte shown
  as vehicle speed).

## [0.3.1] - 2026-11-29

Stateflow import, OBD-II adapters over Bluetooth LE and WiFi, a Data Inspector for vehicle logs.

### Added
- **OBD-II adapters over Bluetooth LE and WiFi** (`nervus.obd_link`): Bluetooth LE adapters made for iPhones
  (such as the vLinker MC+ for iOS) are found by a scan (**Scan** in Tools → Record from OBD-II, or
  `python -m nervus.obd scan`) and used by name or address (`--ble vLinker`); WiFi adapters by their address
  (`--wifi 192.168.0.10:35000`). Classic Bluetooth adapters keep working as serial ports. The simulated ECU also
  answers over TCP (`simulate --tcp 35000`), like a WiFi adapter. The `obd` extra now installs bleak too.
- **Data Inspector**: a search box and *All*/*None* for the signals; **renaming** signals (double-click) and
  **search and replace** in their names with a preview (also regular expressions), kept in the project while the
  log files stay unchanged; **several plots** (*+ Plot*, *Split*, *By unit*, *One plot*, move a signal to
  another plot), sharing the time axis; horizontal and vertical **reference lines** (dragged to move them),
  titles, axis labels and fixed y ranges; a **cursor** that lists every plotted value at a time; the plots as
  **PNG or SVG**; and **Data Inspector projects** (`.nervplot`, `nervus.inspector_project`) that keep the files,
  names, plots, lines and labels.
- A **splash screen** while Nervus starts.
- Simulink import of **Stateflow charts** as State Chart blocks (`nervus.stateflow`): exclusive and parallel states
  at any depth, entry/during/exit actions, transitions with their execution order, paths through junctions,
  default transitions with actions, history, `after`/`before` in seconds and ticks, local events, input, output,
  local and parameter data, MATLAB and C action language, and the states' positions. Two models made in MATLAB
  R2025b (`scripts/matlab/stateflow_samples`) compute exactly what Simulink computed, sample for sample. The import
  report lists what is not imported.
- `.mdl` files of R2019b and later (the XML parts of an `.slx` as text) are read; the Simulink import also takes the
  stop time, the solver and the fixed step, and the parameters of library blocks.
- **Repeating Sequence** block (Sources), also imported from Simulink.
- Chart language: `transition A -> B within S` (the transition belongs to S and leaves and enters every state below
  it, as a Stateflow transition drawn in S) and `first_sample: enter` (Stateflow's start: the first sample only
  enters the chart). The chart editor shows the scope of a transition.

### Fixed
- Car Scanner logs (tested with a real drive): the vertical CSV export counts from its first sample instead of the
  time of day, and in the horizontal exports `(℃)`, `()` and currencies such as `(SEK )` are read as units, so
  all three CSV exports give the same names, units and times. Car Scanner's own `.brc` format is not read.
- The standalone applications could not talk to a USB or Bluetooth OBD-II adapter: pyserial was not included.
  They now include pyserial and bleak, and on macOS ask for permission to use Bluetooth.
- A transition guard with a division (`x / 2 > 1`) was cut at its `/` as if the rest were the action.
- The MATLAB script for the Stateflow samples gives the chart outputs a value before they are read, and keeps the
  `.slx` next to the `.mdl`.

## [0.3.0] - 2026-11-25

Measurement and calibration of real ECUs, development boards, accelerated simulation.

### Added
- Development boards (**Code → Board Project…**, `nervus.codegen.boards`): the generated code as a project for an
  STM32 Nucleo-G474RE (FDCAN, STM32Cube HAL) or an ESP32 (TWAI, ESP-IDF), with a main loop, a hardware layer, a
  portable XCP-on-CAN slave in C and an A2L file with the board's CAN identifiers; built and flashed from Nervus,
  the A2L addresses filled in from the built program. A host build tests a project without hardware. (Not yet
  tested on a real board.)
- Measurement and calibration (**Tools → Calibration…**), like INCA or CANape: connect over XCP on CAN, UDP or TCP
  (or to a virtual ECU), measure with DAQ lists (or polling), record to MDF4 and the Data Inspector, edit values,
  curves and maps with the limits of the A2L file, switch between the working and the reference page, seed and
  key, and a log of every write.
- A2L files of any ECU (`nervus.a2l`): measurements, VALUE/VAL_BLK/CURVE/MAP characteristics with their axes
  (STD_AXIS, FIX_AXIS, COM_AXIS), conversion methods, record layouts, memory segments and the XCP connection.
- XCP: DAQ lists with time stamps, seed and key, working and reference pages, CAN FD packet sizes, XCP on UDP and
  TCP (`UdpTransport`, `TcpTransport`, `serve_udp`, `serve_can`).
- Virtual ECU (`python -m nervus.vecu`, `nervus.vecu.VirtualEcu`): the generated C code running in real time with
  an XCP slave on its real memory and an A2L file with real addresses.
- Accelerated simulation (**Simulation Settings → Simulation mode**, or `settings.mode = "accelerated"`): the whole
  model runs as compiled C, 30 to 700 times faster, with the same results as a fixed-step run. C code for the
  continuous blocks (Integrator with limits, resets and external initial value; Transfer Fcn; State-Space;
  Derivative; PID), the time sources, top-level In blocks driven by test signals, and Python Function blocks
  (translated from a numeric subset of Python). Models that cannot be compiled run normally and say why.
- Vehicle logs in the Data Inspector (**Tools → Open Vehicle Log…**): CSV files from OBD-II scanner apps (Torque,
  Car Scanner, OBD Fusion, OBDLink, FORScan, ...) and loggers, with their units, and CAN logs (`.asc`, `.blf`,
  `.trc`, candump `.log`) decoded with a DBC file (J1939 messages from any source address) or, without one, as
  OBD-II answers. In Python: `nervus.logs.read_log`. Results keep the units of measured signals (also from MDF4).

### Changed
- Faster simulation: a physical network is solved once per time point instead of twice (the charging system
  example runs in half the time), and 1-D and 2-D lookup tables with one input value skip numpy (the gear-shift
  example is 40 % faster).
- Help window: the tutorials (by topic) and the block reference (by category) are folding sections in the list;
  links between help pages work in the window (they were plain text), the examples in *Getting started* link to
  their tutorials, and every mention of another page links to it.
- A more modern look in light and dark mode: flat panel tabs with an accent underline, slim scrollbars, tinted
  selections, new check boxes, radio buttons and drop-down arrows, rounded menus and tooltips, clear hover, pressed,
  disabled and keyboard-focus states.

### Fixed
- Generated C of a Discrete PID without a D term: its derivative filter ran anyway and, with N·T ≥ 2, became
  NaN and drove the output to its lower limit; it now stays still, as in the simulation.
- Generated C of a fixed-point Discrete Filter (PT1) stored the rounded output as its state; the simulation keeps
  the unrounded value, and so does the C now (the two agreed only to one bit).

## [0.2.0] - 2026-11-25

Standalone applications (no Python needed) on the release page.

### Added
- Standalone applications for macOS, Windows and Linux (no Python needed), attached to every release.
- Simulink `.mdl` import (the text format), next to `.slx`: `nervus.simulink.read_model`.
- Versioned documentation: a version selector on https://ikjbi.github.io/nervus/ (`latest`, each release, `dev`).
- Help ▸ About Nervus: the version and the environment (copy for a bug report), links, the contributors with
  their contributions, the licence. Merged pull requests are credited automatically (CONTRIBUTORS.md).
- The [roadmap to 1.0](https://ikjbi.github.io/nervus/roadmap/): reading from and writing to real ECUs.
- MC/DC for state chart guards with several conditions; "C coverage (tests)" in the code generation dialog.
- Coverage of the generated C code by the model's test cases (gcov lines and branches, HTML report):
  `nervus.codegen.c_coverage.coverage_of_tests`.
- The documentation is online: https://ikjbi.github.io/nervus/. Releases get a GitHub Release with their notes.
- A welcome window at startup: build your first model with its tutorial beside it, take a tour, open a beginner
  example together with its tutorial, or reopen a recent model. **Help ▸ Welcome** brings it back; it can be
  switched off.
- An editor tour (**Help ▸ Editor Tour**): the library, canvas, properties, Run, the panels and the help, one at a
  time, with the rest of the window dimmed.
- Tutorial *Scripting and testing models from Python*: loading and running models, parameters for one run or for
  good, sweeps, the model's test cases in pytest, models built in code (`examples/scripting.py`).
- Tutorial *From continuous to discrete: sample times*: a PI loop run every T ms, from no difference to
  instability, discrete poles, and aliasing (`examples/discrete_control.nervus`, `examples/aliasing.nervus`).
- A validation paper in the style of the *Journal of Fluid Mechanics* (`paper/`): every module against exact
  solutions, tank draining through an orifice against measurements, and Newton's St Paul's Cathedral drops.

### Fixed
- Generated state chart code with a single top-level state did not compile with clang `-Werror`.
- File ▸ Import Simulink, Import SPICE, Export SPICE and Code ▸ Export FMU did nothing from the menu.
- Closing the window during a simulation hung for 5 s and left the simulation thread running.
- Undo after deleting and restoring a block could fail (*list.remove(x): x not in list*) and leave a wire behind;
  restored wires also lost their manually placed corners.
- File ▸ Refresh Links marked the model as saved, so unsaved changes could be lost on closing.
- Scope windows of earlier models stayed alive and redrew on every run.
- New, Open and the examples are disabled while a simulation runs (the old run's result ended up in the new
  model).
- Simulation: an enabled or triggered subsystem with a continuous enable signal was decided only at the start and
  end of a variable-step run; the enable is now located exactly with zero-crossing events.
- Simulation: a zero-crossing signal resting at exactly 0 fired 50 false events and switched zero-crossing
  detection off with a "chatters" warning.
- Simulation: a run that failed left saturation modes frozen, so the next run (even fixed-step) gave wrong results.
- Simulation: a negative start time skipped every discrete sample before t = 0; a fixed-step start time off the
  sample grid never ran the discrete blocks (it is now an error).
- Blocks inside an enabled subsystem whose inputs are constant ignored the enable; coverage reported outcomes for
  subsystems that never ran.
- Expressions: lists are vectors in arithmetic (`[1, 2] + [3, 4]` was concatenated), MATLAB brackets work inside
  larger expressions (`[0 0.5 1] * v_max`), and type errors are reported as parameter errors.
- State Chart: the initial state is entered in the first sample with the real inputs (its entry actions saw every
  input as 0), so `after(n)` and `t_in_state` count from its entry (they were one sample early); a transition to
  an enclosing state exits and re-enters it (its entry ran twice without its exit). The *charging system* example
  now raises the idle speed after 3.0 s and sheds loads at 8.0 s (15 samples of 0.2 s), not 2.8 s and 7.8 s.
- Generated chart code: `%` is a floored modulo and `and`/`or` return an operand, as in the simulation.
- Lookup tables: *nearest* interpolation rounds exact midpoints up in every extrapolation mode, as the C code does.
- Linear analysis: phase and margins of loops with poles at the origin or a negative gain were off by 360° (a phase
  margin of +340° for an unstable loop); PID tuning of integrating plants used the wrong margin.
- Integer-only code: Compare To Constant with `==`/`!=` and a constant the input type cannot hold gave wrong
  results; infinite saturation limits and thresholds raised an internal error.
- FMU export: integer and fixed-point inputs and outputs corrupted memory (read and written as doubles); reusable
  functions were not compiled into the FMU.
- A2L files for integer-only code declared every measurement as a 64-bit float at the wrong offset.
- C code: block names that are C keywords or collide after conversion to C names no longer break the build.
- The software-in-the-loop check rounds fixed-point inputs (truncation gave false failures).
- A damaged `.nervus` or `.slx` file gives a clear error instead of an internal one; Simulink ranges keep their
  digits; Simulink settings that are not imported are listed in the import report.
- OBD-II: trouble codes from multi-frame and multi-ECU replies, VINs from non-CAN cars, and the generic/
  manufacturer classification of B2/C2/U2 codes.
- MDF4: channel names that occur in several groups (e.g. CRC) are kept as `CRC@0`, `CRC@1` instead of dropped.
- XCP: the master follows the slave's byte order (Motorola ECUs got wrong addresses and values).
- In-app help: `\left(` and `\leq` in block equations were shown as `≤ft(` and `≤q`.
- MISRA findings with Windows paths were dropped; library links saved on Windows did not resolve elsewhere.

### Changed
- The editor follows its model–view–controller rules more strictly, checked by `tests/test_architecture.py`:
  Refresh Links is undoable, resizing a block changes the model only when the drag ends, and file import/export,
  test-suite handling and the wire annotations moved from the views to the controllers.

## [0.1.0] - 2026-11-24

The first release on PyPI: `pip install "nervus[gui]"`.

### Changed
- Simulation 10-25 % faster: physical networks are assembled in plain lists and solved once per time point;
  cheaper Step sources and integrators.

### Fixed
- A model that needs an optional package says which and how to install it (e.g. `pip install "nervus[can]"`),
  instead of an error about missing ports.
- Setting several block parameters at once (and undoing it) validates them together, so combinations that are
  only valid as a whole work; a failed change also restores the expressions.
- Wires between blocks can be drawn straight: every port sits on the grid (ports 20 px apart, centred), so a
  two-input Sum's output is level with the next block's input.
- Editor crash when a parameter was entered with Enter in the Properties panel (e.g. the PID's `I` in Tutorial
  1): the panel touched the field it had just rebuilt.
- `nervus` without the editor's packages explains how to install them (`uv sync --extra gui`) instead of a
  traceback; troubleshooting section in Getting started.
- Variable-step solvers: a zero crossing whose bracket is lost to rounding (platform dependent) is located at
  the step's end instead of stopping the simulation with "f(a) and f(b) must have different signs".
- Generated code: blocks with a sample-time offset output their initial values from the first step, as in
  the simulation (they were 0 until their first hit).
- `examples/fixed_point_sensor.py` subtracted the sensor offset in counts instead of kPa, so the ADC read 0;
  the test now checks that the pressure crosses the limit.
- XCP: frames from real hardware could be missed when another block polled the interface at the same instant;
  the XCP master discards late answers to earlier commands.
- Gain, Sum, Product and Bias inherited the boolean type of a comparison, so `3 · true` gave 1; arithmetic on
  booleans now gives double.
- A continuous PID with clamping anti-windup followed a wrong trajectory with variable-step solvers when it
  slid along its output limit (the integrator stayed clamped too long; only the final value was right), or
  chattered for tens of seconds. Clamping now uses a boundary layer during variable-step integration and
  matches a fine fixed-step reference. The derivative filter no longer integrates when D = 0.
- Blocks with a parameter given as a not-yet-resolved workspace expression were validated with the default
  value (e.g. a 2-D Interpolation with `table="ign_map"` failed); they are now validated once resolved.
- On Linux and Windows, Help and Help for Selected Block were both on F1, so F1 did nothing; Help is now Ctrl+?.
- Test checks failed to notice NaN/inf: a bounds check passed on a diverged signal. Checks now fail.
- `generate_c` for an atomic subsystem ignored its own sample time.
- Out blocks could be scheduled before the block driving them, so generated C output last step's value.
- Generated C for 2-point lookup axes compared an unsigned value with 0 (rejected by GCC with -Werror).
- A Transfer Fcn without dynamics (e.g. `3/2`) failed to build its state-space form.
- 1-D lookup with `nearest` interpolation and linear extrapolation rounded halves to even.
- An empty diagram passed to the editor model or a Subsystem was replaced by a default one.
- Discrete blocks with an inherited sample time used −1 as their period (Rate Limiter, Discrete Filter, ...).

### Added
- Integer-only code generation (no floating point, for processors without an FPU): "Integer arithmetic only" in
  the code generation dialog, `generate_c(..., integer_only=True)`; bit-true with the simulation.
- Simulink `.slx` import (File ▸ Import Simulink Model, `nervus.simulink.read_slx`): the common blocks with their
  parameters and positions, subsystems and masks; untranslated blocks become empty subsystems, listed in a report.
- Condition coverage and MC/DC for Logical Operator decisions: in the Test Manager, the coverage report (with
  the evaluations a test still needs) and `Coverage.mcdc_percent` / `mcdc_missing()`.
- Packaging for PyPI: `pip install "nervus[gui]"`; the examples are in the package (File ▸ Open Example,
  `nervus --copy-examples DIR`); `nervus --version`; a release workflow (tag `vX.Y.Z`) with trusted publishing.
- Code generation: subsystems with a *function_name* become one reusable C function, called once per subsystem
  with its own signals, states and calibration (in the A2L file; back-to-back tested, MISRA checked).
- Signal Builder block and signal editor: piecewise-linear test signals in groups (scenarios), drawn by dragging
  points (double-click the block), with a table and a text view.
- Properties panel: clicking in (or hovering over) a field shows what can be written there, with examples (e.g.
  Sum *signs*: `+-` subtracts the second input), the unit, the range and the default.
- Graphical chart editor: double-click a State Chart block to edit states, transitions, priorities and the
  chart's interface as a diagram (with a synchronised text view); the layout is saved in the model.
- MISRA C:2012: the generated code follows it (checked with cppcheck's MISRA addon for every block template);
  `nervus.codegen.misra.misra_check` and a MISRA check button in the code generation dialog.
- FMI 2.0: Code ▸ Export FMU (co-simulation, from the generated C code) and the FMU block (import, with fmpy:
  extra `fmi`). Example `fmi_exchange.py` and tutorial.
- Results can be read by a subsystem's name (`res["ECU"]`, `res["ECU:1"]`). Tutorial on reusable components
  (subsystems, masks and libraries).
- Blocks: Variable Resistor (resistance from a signal) and Thermistor (NTC, β model). Example `ntc_sensor.py` and
  tutorials: NTC sensor interface, sensor fault diagnosis (P0117/P0118), on-board diagnostics.
- Tutorials grouped by topic (a registry in `nervus.tutorials` generates the overview, navigation and help
  list). New tutorials: mass-spring-damper, DC motor, coupled tanks and inverted pendulum (control lab
  experiments), engine operating modes, radiator fan, from model to ECU C code, fixed point, and live calibration
  over XCP (`examples/xcp_tool.py`, a command-line calibration tool).
- CAN Bus block: the `udp_multicast` interface connects several programs on one computer (needs msgpack, now in
  the `can` extra).
- State Charts: nested and parallel states, history, events (`send`), transitions across levels; generated C
  matches the simulation.
- Requirements traceability: a Requirements tab (CSV import, HTML report), links from blocks (right-click ▸
  Requirements…) and test cases, status per requirement from the test results, and a Model Advisor rule.
- Algebraic loop solver (Simulation ▸ Settings ▸ Algebraic loops = solve): loops are torn and solved with
  Newton's method at every evaluation, reported as warnings; code generation refuses them.
- Tutorial 1, *your first model*: a cruise control built step by step in the editor, with screenshots
  (`examples/cruise_control.py`); a tutorial overview with learning paths; every tutorial now starts with what
  you will learn, what to do first and how to follow along, and ends with a link to the next one. The app's
  tutorial pages are generated from the docs.
- README and docs home list all features.
- Data dictionary: signal objects (type, unit, range, description) bound to named block outputs (*Name
  Signal…* on a wire); type checks, range warnings, results by signal name, named A2L measurements.
- Scripting console (View ▸ Console): Python with the model, the results and the block classes in scope;
  changes to the model are one undo step.
- MDF4 import and export (`nervus.mdf`, extra `mdf`): Data Inspector *Load…* reads `.mf4` measurements,
  *Export* writes them.
- XCP on CAN (`nervus.xcp`): the XCP Slave block makes a running model measurable and calibratable by INCA,
  CANape or `XcpMaster`; `XcpMaster` reads and writes a real ECU by A2L name; `read_a2l`.
- CAN FD frames (up to 64 bytes, bit-rate switching on the bus), multiplexed signals (held when not sent),
  value tables in the trace, and Model Workspace ▸ Import DBC (signals and value tables as variables); pack and
  unpack C code now extracts runs of bits, for any frame length. Example DBC `examples/data/chassis.dbc`.
- Simulated CAN buses (`nervus.canbus`): CAN Transmit / Receive / Bus / Rest Bus / Gateway blocks with
  arbitration, stuff-bit timing, bus load, fault injection (lost, delayed, corrupted frames, bus-off), E2E
  Protect / Check (CRC-8 and alive counter, with C code), Tools ▸ CAN Bus Trace with ASC/BLF export, and real
  interfaces through python-can. Example `can_network.py` and tutorial.
- Relative file paths (DBC files) inside subsystems now resolve while a model file is loading.
- Example `truck.py` and tutorial: 40 t truck with heavy-duty diesel, 12-speed AMT and exhaust brake.
- The official WLTC class 3b (UNECE GTR 15) and FTP-75 (US EPA) speed tables, `nervus.cycles`, and the Drive
  Cycle block (speed and acceleration); the drive-cycle example runs them with `build("wltc3b")`.
- Adaptive Map block (a learning 2-D table, with C code); example `fuel_film.py` and tutorial: wall wetting
  and x-tau compensation, jump-and-ramp lambda control, long-term trims per load cell.
- Example `ignition_knock.py` and tutorial: spark advance map, knock sensor and knock control.
- Sensor Model and Actuator Model blocks: gain/offset errors, reproducible noise, delay, quantization, range,
  rate limit, and injected faults (stuck, open circuit, short to supply, drift).
- Example `traction_control.py` (tyre slip, magic formula, TCS ECU) with a tutorial; a BSFC fuel map in
  `gear_shift.py` (fuel consumption per gear in the tutorial).
- Examples `starter_motor.py` and `electronic_throttle.py` with a tutorial; the PID tuner linearizes around
  zero controller output and cancels unobservable pole-zero pairs (`minreal`).
- Automotive electrics (solenoid, fuel injector, relay, glow plug, alternator) and hydraulics (tank, pump,
  pressure source, orifice, relief valve, volume, sensors) on the physical network solver.
- Example `circuits.py` and tutorial: rectifier (from a netlist), relay driver with freewheeling diode, buck
  converter, Sallen-Key filter.
- SPICE-like electronics: Shockley diode (Zener, LED), BJT, MOSFET and op-amp solved with Newton-Raphson
  (junction limiting), E/G controlled sources, sparse solving for big circuits, `nervus.circuit` operating
  point and DC sweep, SPICE netlist import/export (File menu, `nervus.spice`).
- Drawing circuits in the editor: physical ports in domain colours, links dragged between them (undo,
  delete, context menu), Connection Ports for physical ports on subsystems, symbols for physical blocks.
- Physical modelling: electrical, rotational and thermal components with physical ports joined by links
  (`Diagram.link`), solved by modified nodal analysis together with the block diagram: R, C, L, sources,
  switch, diode, battery, DC motor, H-bridge, inertia, spring, damper, gear, thermal mass and resistance,
  sensors.
- Tools → Record from OBD-II…: record PIDs from an ELM327, a CAN interface or a simulated ECU with live
  plots; save the drive or open it in the Data Inspector.
- A simulated OBD-II ECU (`nervus.obd_sim`) answering the ELM327 protocol (also on a pseudo-terminal) and
  CAN; the OBD Responder block feeds it from a model; `python -m nervus.obd simulate`; example `obd_ecu.py`.
- OBD over CAN without an ELM327 (`nervus.obd_can`, ISO 15765-4 with ISO-TP); `--can-interface` in the CLI.
- Diagnostic Monitor block: debounced trouble codes with pending/confirmed (two-trip) status, MIL and
  healing over operation cycles, readiness, clear, and the UDS status byte; generates C code.
- Linear Analysis: Nyquist and root-locus tabs (with poles and zeros), the closed-loop step response, and PID
  Tuning: the plant seen by a PID block (`plant_at`) and loop-shaping gains (`tune_pid`) with Apply to Block.
- Analysis → Parameter Sweep / Monte Carlo: vary workspace variables, overlay a signal of every run, plot a
  metric against the parameters or as a histogram, export the table; `nervus.sweep.metric()` and `run_points()`.
- Parameter fields complete workspace and mask variable names; Model Workspace → Find Usages lists where a
  variable is used (`Diagram.usages()`).
- Scopes open when a simulation starts and plot live while it runs; simulation pacing (Simulation Settings)
  runs a model no faster than a multiple of real time.
- Wires are routed around blocks; wire segments can be dragged (manual corners, saved with the model, moving
  a branch point moves all its wires), and right-click → Reset Route returns to automatic routing.
- Editor: rotate blocks (Ctrl+Shift+R, vertical signal flow), resize them with a corner grip, and move them
  with the arrow keys; wires route into ports on the top and bottom of rotated blocks.
- View → Show Signal Widths and Sample Time Colours: vector wires labelled and drawn thicker; blocks and
  wires coloured by sample time, with a legend in the status bar.
- Example `gear_shift.py` and tutorial: automatic-gearbox shift logic (shift maps, kickdown, hysteresis)
  on a car with engine, gearbox and road grade; the TCU generates C code.
- Initial Condition block (Signal Attributes): a defined output in the first step, then the input; in C too.
- Interpolation using Prelookup handles 3-D and 4-D tables (n-D maps), in simulation and C.
- Integrator: *initial_source* `external` adds an **x0** input (start and reset value from a signal);
  *saturation_port* adds an output that shows when the integrator is at a limit.
- Blocks can declare which inputs feed through (`feedthrough_ports()`), and that they are never constant.
- State charts: `param` declarations read calibration parameters from the workspace or a mask; in C they are
  calibration parameters (typed, in the A2L file).
- Example `engine_modes.py`: engine operating modes with scenario test cases and C code.
- Model outputs are available in results under the name of their Out block (`res["fuel"]`).
- Function-call subsystems: *trigger* = `function_call` runs the subsystem once per change of the trigger
  value, e.g. a call counter incremented by a State Chart; identical C code.
- Continuous Integrator: *external_reset* input (rising, falling, either, level). Variable-step solvers stop
  exactly at the reset edge and restart from the initial value. Blocks can make their state jump at a major
  step (`Block.major_step`).
- Workspace variables have a data type (`int16`, `fixdt(1,16,7)`, ...) and a calibratable flag (Type and Cal.
  columns). Typed parameters are stored as integers in C and scaled where they are read (scalars, lookup
  tables, breakpoints); the simulation uses the stored values (bit-true); the A2L file has the matching record
  layouts and linear conversions. Non-calibratable variables become constants in ROM (`const <name>_C`).
- C code with one function per task for an RTOS (`generate_c(..., tasks=True)`, a checkbox in the Generate C
  dialog), an RTOS `main_example.c`, and the Rate Transition block (fast_to_slow, slow_to_fast) that makes data
  transfer between tasks deterministic; missing transitions are reported. Blocks can declare the rate their
  outputs pass on (`output_sample_time`).
- Test suites as `.nervtest` files (Test Manager: Export…/Import…), an HTML test report (Report…), and
  parameter sweeps and Monte Carlo runs from Python (`nervus.sweep`).
- Prelookup and Interpolation using Prelookup blocks (1-D/2-D maps over shared axes), with C code.
- Documentation: a feature overview in the README, the docs home page and the in-app Getting started page;
  in-app pages *Concepts*, *Coming from Simulink* (rewritten: masks, variants, libraries, tasks, codegen,
  verification) and *Model files*; the GitHub editor page now has all sections of the in-app one; calibration
  maps over shared axes; all examples listed. Tests keep the Help window, the GitHub navigation and the
  example lists complete.
- Discrete-Time Integrator: *external_reset* input (rising, falling, either, level); identical C code.
- Port tooltips show input names (e.g. "input 2: reset (rising)").
- Flip blocks (Ctrl+Shift+F): inputs on the right and outputs on the left, for feedback paths; saved with the model.
  The lambda and drive-cycle examples use it.
- Example and tutorial: a car with a driver model on the ECE-15 urban drive cycle (driver and vehicle
  subsystems, road loads, wheel energy, effect of mass).
- Right-click menus on blocks, subsystems, wires and the canvas (rename, open, mask, variants, library, code,
  delete wire, layout, ...).
- Example and tutorial: lambda closed-loop control with short- and long-term fuel trims (vacuum leak, clogged
  injector), with the link to the OBD-II fuel trim PIDs.
- Atomic subsystems: a subsystem *sample_time* makes it a task; inherited blocks inside run at that period,
  inputs are sampled and outputs held; the period is shown on the block; multirate C code.
- OBD-II: read stored, pending and permanent trouble codes (with descriptions of common codes), freeze frame
  values and the VIN; `python -m nervus.obd dtc`. Clearing codes is deliberately not supported.
- Example `engine_library.py`: a mean-value engine and a throttle actuator as masked library components,
  used twice in `engine_comparison.nervus` to compare a 1.6 l and a 2.0 l engine.
- Python Function blocks have a *parameters* vector (`p[0]`, `p[1]`, ...) that can use workspace and mask
  variables.
- Component libraries: `.nervlib` files whose subsystems are reusable components; linked copies are updated
  from the library when a model opens, keep their own mask values, are read-only inside, and fall back to the
  saved copy when the library is missing. Library panel, Save Subsystem to Library, Break Link, Update
  Library Links.
- Variant subsystems: alternative implementations chosen by conditions on workspace variables (or by hand);
  Variants dialog, active variant in the Properties panel and on the block; saved in model files.
- Expressions support comparisons (`==`, `!=`, `<`, ...) and `and`/`or`/`not`, also in MATLAB spelling
  (`~=`, `&&`, `||`, `~`).
- Triggered subsystems: a trigger input (rising, falling or either edge) runs the subsystem only on edges;
  works together with the enable input; edge detection in generated C matches the simulation.
- OBD-II (read-only): decoding of 21 standard mode 01 PIDs, an ELM327 client and `python -m nervus.obd record`
  to record a drive into a `.nervres`/CSV file for the Data Inspector and test inputs (optional extra `obd`).
- Roadmap: OBD-II diagnostics (Phase 22).
- Enabled subsystems: an enable input gates every block inside (outputs and states held, optional reset when
  enabled again), decided at major steps; gated C code.
- Roadmap: electrical/physical modelling (Phase 20) and CAN bus networks (Phase 21).
- Masked subsystems: mask parameters (values or expressions of workspace variables, nested masks), icon text
  and description; Edit Mask dialog and mask parameters in the Properties panel; per-instance values in C.
- Model coverage (`nervus.coverage`): decision outcomes of switches, comparisons, saturations, limits, relays,
  rate limiters, lookups and charts; `simulate(coverage=...)`, `run_tests(coverage=...)`, HTML report; the Test
  Manager shows coverage and opens the report.
- Model Advisor (`nervus.advisor`, Analysis → Model Advisor) with 10 rules for ECU modelling practice.
- CAN: DBC files (optional `cantools`), CAN Pack and CAN Unpack blocks (Intel/Motorola, signed, factor/offset,
  rounding and saturation), bit-exact C code; file pickers and message suggestions in the editor.
- Data types: double, single, boolean, int8…uint32 and fixed point (`fixdt`), with rounding and overflow modes;
  type propagation; bit-true simulation; Data Type Conversion block; `output_type` on In, Constant, Gain, Sum,
  Product, Bias and lookup tables; View → Show Data Types.
- Generated C: typed input/output structs and quantization helpers matching the simulation bit for bit.
- Example: fixed-point pressure sensor chain compared with double.
- Linear analysis (`nervus.analysis`): linearize between In and Out blocks around initial or trimmed
  states, transfer function, poles, DC gain, Bode, gain/phase margins, step response; Analysis → Linear
  Analysis dialog (Ctrl+L).
- Example and tutorial: idle speed control on a mean-value engine model (throttle flow, manifold, cylinder
  flow, torque, crankshaft) with PI control, AC feed-forward, requirement tests and C code.
- A2L (ASAM MCD-2 MC) file with every C code generation: parameters as CHARACTERISTICs with units/limits from
  the workspace, signals as MEASUREMENTs; `fill_addresses()` resolves addresses from the built binary.
- State Chart block: state machines with entry/during/exit actions, prioritised transitions with guards and
  actions, local variables, `after(n)` and `t_in_state`; written in a small text language, evaluated safely,
  and generated as C.
- Zero-crossing detection for variable-step solvers: discontinuous blocks freeze their mode during
  integration and events are located exactly; a chattering guard reports a warning. A clamped continuous PID
  that took 33 s now takes 0.1 s. Toggle with `settings.zero_crossing`.
- Stop Simulation and Assertion blocks.
- Test cases saved with the model (schema version 4): input signals for top-level In blocks, parameter
  overrides or a parameter-set file, stop time, and checks (`bounds`, `final_value`, `reaches`, `max`, `min`,
  `baseline`). `nervus.testing.run_tests()` runs them.
- `simulate(..., inputs={...})` drives top-level In blocks with `Signal`s (steps, ramps, CSV).
- Results: `SimResult.save()/load()` (`.nervres`), `to_mat()`, and `compare_results()`.
- Editor: Test Manager panel (background test runs, pass/fail, undoable edits) and Data Inspector (overlay and
  compare runs, differences, save/load/export).
- The throttle_ecu example stores three requirement test cases.
- C code generation (`nervus.codegen.generate_c`) for models and subsystems: `<name>.h`/`<name>.c` with
  `_initialize()`/`_step()`, static memory, input/output/parameter/state structs, shared calibration
  parameters for workspace variables, base-rate multi-rate scheduling, a `main_example.c` template and an
  HTML report with block-to-code traceability. Templates for 38 block types.
- Software-in-the-loop back-to-back testing (`nervus.codegen.sil`): compiles the generated code and compares
  it with the Python model step by step; tested for every block template.
- Editor: Code → Generate C Code (Ctrl+B) with a code viewer, SIL check, save and report.
- Example `throttle_ecu.py` with its generated code committed in `examples/generated/ECU`.
- Subsystems: Subsystem, In and Out blocks; hierarchies are flattened at compile time; results and errors use
  path names (`ECU/throttle_pi`); model file schema version 3 stores nested systems.
- Editor: open subsystems by double-click, breadcrumb navigation, Up to Parent, Create Subsystem from
  Selection (Ctrl+G), Auto Layout (Ctrl+Shift+L); undo works across levels.
- ECU block library: 1-D and 2-D Lookup Tables (linear/nearest/flat, clip/linear extrapolation), Relational
  Operator, Compare To Constant, Logical Operator, Dead Zone, Quantizer, Relay (hysteresis), Rate Limiter,
  Integer Delay, Counter, Edge Detect, Debounce, Discrete Filter (PT1), Moving Average, MinMax, Bias, Ground,
  each with equations, figures and help.
- Example: radiator fan control with sensor filtering, hysteresis and a lookup table.
- Model workspace: named variables (value, unit, min/max, description) stored in the model; block
  parameters can be expressions of them (`Gain(gain="Kp")`, `"1/tau"`, `sample_time="Ts"`).
- Parameter sets (`.nervcal`): save, load and apply calibrations; `simulate(..., params={...})` overrides.
- Model Workspace panel in the editor, with undo and parameter-set load/save.
- Model file schema version 2 (adds `workspace`); version 1 files are migrated automatically.
- Desktop editor (`nervus` command), built with PySide6 in a Model–View–Controller structure: canvas with
  drag-and-drop blocks and wires, block library with search, property editor with expressions and MATLAB-style
  matrices, undo/redo for every edit, copy/paste, diagnostics panel, threaded simulation with progress and stop,
  scope windows with hover readout, simulation settings dialog, recent files, light and dark themes.
- In-app help: user guide pages and the full block reference (F1 on a selected block), with typeset LaTeX
  equations and explanatory figures.
- Block figures (`scripts/gen_figures.py`) and editor screenshots (`scripts/screenshots.py`) for the docs.
- LaTeX equations in every block's documentation.
- Automatic left-to-right layout for diagrams without block positions.
- Simulation engine: block base class, diagrams, width propagation, execution ordering, algebraic loop
  detection, sample-time inheritance, multi-rate discrete scheduling.
- Solvers: fixed-step Euler and RK4; variable-step RK45, RK23, DOP853, Radau, BDF and LSODA (via SciPy).
  Variable-step solvers stop exactly at discontinuities declared by blocks.
- Simulation results with access by block name, CSV and pandas export.
- Model files (`.nervus`, JSON) with schema versioning and migrations; simulation settings stored per diagram.
- Examples: PID control of a mass-spring-damper, electronic throttle control with a discrete PI.
- Documentation: getting started, concepts, coming from Simulink, model files, architecture, writing blocks,
  and a block reference generated from the code.
- Block library (30 blocks): Constant, Step, Ramp, Sine Wave, Pulse Generator, Clock, From Workspace, Gain,
  Sum, Product, Abs, Saturation, Math Function, Integrator, Derivative, Transfer Fcn, State-Space, Unit Delay,
  Zero-Order Hold, Discrete-Time Integrator, Discrete Transfer Fcn, PID Controller, Discrete PID Controller,
  Scope, To Workspace, Terminator, Mux, Demux, Switch, Python Function.
- Project setup: packaging (uv/hatchling), linting (ruff), type checking (mypy), tests (pytest), CI, docs skeleton.
