# Roadmap to Nervus 1.0

Nervus 0.1 models, simulates and tests ECU software, and generates its C code. **Nervus 1.0** closes the loop to the
real vehicle: it also **reads from and writes to a real ECU**, measuring and calibrating it while it runs, flashing
its software and reading its diagnostics, like ETAS INCA or Vector CANape. A car or truck function can then be
developed in one tool from the first model to the calibrated ECU in the vehicle.

The detailed task list is [plan.md](https://github.com/ikjbi/nervus/blob/main/plan.md); this page groups it into
releases. Each release is usable on its own.

## 0.1: model, simulate, generate (released)

Block diagrams, physical models, state charts, test cases with coverage and MC/DC, requirements, CAN and OBD-II,
C code generation (MISRA C, fixed point, integer-only code, reusable functions, FMI), an XCP slave in the model,
A2L export, Simulink `.slx` import, 33 tutorials. [Changelog](https://github.com/ikjbi/nervus/blob/main/CHANGELOG.md).

## 0.2: reach (released)

- **Standalone applications** for macOS, Windows and Linux (no Python needed), on every release page.
- **Versioned documentation**: one site per release.
- Simulink import of the older `.mdl` text format; coverage of the generated C code by the test cases; MC/DC for
  state chart guards; Help ▸ About Nervus with the contributors.

## 0.3: real hardware (released; tests on real boards still open)

- **Development-board targets** with CAN (an STM32 Nucleo and an ESP32 first): the generated code with a scheduler
  template and a small hardware layer per board, built and flashed from Nervus. The model stays the same; only the
  target changes. *Done:* [board projects](boards.md) with an XCP slave in C; *open:* tests on real boards.
- **Processor-in-the-loop (PIL)**: the generated code runs on the board, the plant in Nervus, compared step by step
  with the simulation.
- **Hardware-in-the-loop (HIL)**: the plant model in real time on the PC, talking CAN to a real ECU.
- The XCP slave on the board, so the board can be measured and calibrated like a production ECU (done for
  polling; DAQ to follow).
- Simulink import of Stateflow charts as State Chart blocks (done: [Stateflow charts](coming-from-simulink.md#stateflow-charts),
  tested against models made in MATLAB R2025b).
- **Faster simulation** for large models: accelerated mode, the model as compiled C (done; physical networks
  still run in Python).
- OBD-II adapters over Bluetooth LE and WiFi, and a Data Inspector for vehicle logs (several plots, renamed
  signals, lines and zones, two cursors with statistics, computed signals, x-y plots, projects), from logging a
  real car (done; the wireless links still to be tried with real adapters).
- What users report: bugs, missing blocks, unclear tutorials.

## Roadmap to 0.4.0: a review of Nervus against the tools people use today

This list reviews Nervus 0.3.6 for someone who logs their car, analyses the logs, and reads from and writes to CAN
buses and ECUs. It sets Nervus against the tools such people use:

- **Log analysis:** MATLAB's Simulation Data Inspector, Vector CANape and vSignalyzer, ETAS MDA, the asammdf GUI,
  PlotJuggler, MoTeC i2 and AiM Race Studio.
- **OBD apps:** Torque Pro, OBD Fusion, Car Scanner, OBDLink, FORScan, OBD Auto Doctor, Carly and OBDeleven.
- **CAN tools:** CANalyzer and CANoe, PCAN-View and PCAN-Explorer, Kvaser CanKing, BUSMASTER, SavvyCAN, cangaroo
  and Wireshark.
- **ECU tools:** INCA, CANape, ATI Vision, WinOLS, TunerPro, RomRaider and EcuFlash, HP Tuners, VCDS and ODIS.

Each category says what **should change** in what Nervus already has, and what is **missing**, with the tools that
have it. The priorities:

- **P1:** expected by anyone coming from those tools; for 0.4.0.
- **P2:** makes Nervus better than a free alternative.
- **P3:** later, or only if users ask.

The marks are a starting point for planning, not decisions.

### The most important for 0.4.0

1. **Try it on real hardware.** Bluetooth LE and WiFi OBD adapters, a CAN interface on a real car, and an XCP ECU
   or board. Nothing else gives as much confidence, and the wireless links have only run against the simulated
   car. (P1) *Ready to try:* `python -m nervus.hwcheck` checks an adapter or an interface and writes a
   report ([Hardware](hardware.md#tell-us-what-works)); the tests themselves need the hardware.
2. **A live CAN monitor and transmit window for a real bus.** Today the CAN trace shows only simulations. This is
   the first thing a CAN user looks for. (P1) *Done:* Tools → CAN Monitor.
3. **Manufacturer PIDs (mode 22) with user-defined formulas.** Gear, oil temperature, DPF soot and the battery's
   state of charge are only there. This is the main reason people use Torque and Car Scanner. (P1) *Done:* the
   editor, Torque files, mode 22 and 21 over an ELM327 and CAN.
4. **The Data Inspector's time axis, units and real samples.** Show the time as mm:ss or h:mm:ss instead of "ks",
   show which values were really measured and which were filled in, and offer unit preferences. (P1) *Done:*
   m:ss and h:mm:ss with the time of day on its own axis, *Samples*, and *Units*.
5. **Calibration on the map: the operating point live on the map and map editing tools.** Every calibration tool
   has these. (P1) *Done:* the operating point in the table and on the 3-D view, editing several cells,
   undo, and changed cells marked.
6. **Fewer separate windows.** Dock the map, the statistics and the dashboards beside the plots, and save the
   layout. (P1) *Done in the Data Inspector:* the map and a dashboard at the cursor as tabs beside the plots (or
   in windows of their own), kept for the next time.

### Data and log analysis (the Data Inspector)

**Should change**

- **The time axis.** Long logs show "time (ks)": pyqtgraph's SI prefix. Show seconds, mm:ss or h:mm:ss, chosen to
  fit the zoom, like CANape and MoTeC. (P1) *Done.*
- **Filled-in values are invisible.** A scanner reads one PID after the other, and Nervus puts every value on one
  time base and fills the gaps. A dropout of several seconds then looks like real data. Mark the real samples
  (dots when zoomed in), don't bridge gaps longer than a limit, and give each signal a "sample rate and gaps"
  summary. (P1) *Done:* the *Samples* tool and the sampling in each signal's tooltip.
- **The map opens in its own window.** It should also dock beside the plots, with the selection shared: select
  a stretch on the map, see it in the plots, and the other way round. (P1) *Done:* docked beside the plots, and a stretch selected on the map or in the plots shows in both.
- **The toolbar is crowded:** about 30 buttons in two rows. Group the rarer tools in menus and add a command
  palette (⌘K) that finds any action by name. (P2) *Done: grouped menus and Find a Command (⌘K).*
- **Comparing runs assumes they start together.** Add a time shift per run (drag it, or align on an event such
  as "speed first > 5"), and comparison **by distance** as well as by time, as MoTeC and AiM compare laps. (P1) *Done.*
- **The trip summary only knows a fuel rate in L/h.** Use L/100 km signals, or compute the fuel from MAF or MAP
  and the engine size when no fuel signal was logged, as Torque does. (P2) *Done: estimated from the air flow.*
- **Signal names depend on the app and the language** (*Fordonshastighet*, *Speed (OBD)*, *Vehicle speed*).
  Recognise the standard PIDs by name and unit, and offer one standard name. Projects and computed signals then
  work on logs from any app. (P2) *Done: Standard names.*

**Missing**

- **Units:** a preferred unit per quantity (km/h or mph, °C or °F, L/100 km or mpg) that converts on display;
  every OBD app has this. (P1) *Done:* *Units ▾*.
- **A raw data table:** the samples of the plotted signals in a table that follows the cursor, with copy to a
  spreadsheet (asammdf, CANape, PlotJuggler). (P1) *Done.*
- **The plots as in INCA's MDA:** a y axis for each signal side by side, plots of different heights, zooming
  into a rectangle with the right button, a double-click on an axis to reset it, and a timeline under the plots
  with the shown time as a window (MDA, CANape). (P1) *Done.*
- **Stepping sample by sample** with the arrow keys, with the values at the cursor in a side panel (CANape, MDA).
  (P1) *Done.*
- **Operating-point maps from a log:** a 2-D table, say engine speed × load, with the time spent, the count or
  the mean of a third signal in each cell, for example lambda or knock retard. This is the calibration engineer's
  everyday view (CANape, MDA, HP Tuners and EFI Live "histograms"). It can feed the Calibration window directly:
  "make the map from this log". (P1) *Done.*
- **Event lists:** a table of every time a condition held (coolant > 105 °C, hard braking, a gear change), with
  its duration, to jump between them. *Find* finds them one at a time today. (P2) *Done:* *Find…* lists them.
- **Splitting a long log** into trips (at standstills or ignition off), and laps or segments from a GPS line or
  a point you click on the map (MoTeC, AiM, RaceChrono). (P2) *Done: at gaps and standstills, and laps at a point clicked on the map.*
- **Spectrum and order analysis:** FFT, spectrogram, and order tracking against engine speed, for vibration and
  noise (vSignalyzer, MDA, HEAD acoustics). (P2) *Done: the spectrum with the engine orders marked, and the order analysis of a run-up.*
- **More signal maths:** percentiles and time in a range in the statistics; resampling; a median filter; a
  counter of events; a look-up table from a CSV; unit-aware arithmetic. (P2) *Done.*
- **Performance numbers:** 0–100 km/h, 80–120 km/h, ¼ mile, braking distance, and power from acceleration and the
  car's mass (Torque, Dragy, RaceChrono). (P2) *Done.*
- **Video synchronised with the log:** a dashcam or phone video that plays with the cursor (MoTeC, AiM, CANape,
  RaceRender). (P2) *Done, with the values on the video and an export of it.*
- **The map:**
  - several runs on one map;
  - points where an event happened (where did I brake hardest?);
  - a satellite or terrain background;
  - the elevation along the route;
  - export of the route to GPX or KML.

  (P2) *Done; a satellite background open (no free source).*
- **A library of drives:** a list of every log with its date, car, distance and fuel, searchable, with trends
  across drives (consumption per month, how often a fault came back). Today each file is opened on its own.
  (P2) *Done.*
- **Batch analysis:** run a project, its computed signals and a report over a folder of logs, and get one table
  or report (MDA batch, asammdf, CANape scripts). (P2) *Done: the drive library's computed signals and reports of every drive.*
- **More file formats:**
  - in: MDF3, MATLAB `.mat`, Parquet, NI TDMS, Excel `.xlsx`, VBOX `.vbo`, GPX, RaceChrono and Torque trip
    exports (*GPX: done*);
  - out: MDF4 and `.mat` from the Data Inspector (*done*, with GPX), and SVG or PDF of single plots.

  (P2) *Done.*
- **Very large files:** MDF files of several GB opened lazily, a signal read only when it is plotted, with a
  progress bar while loading (asammdf, CANape). (P3) *Done.*
- **Bookmarks:** saved views (the time range plus the plots) to come back to, and notes listed in a table. (P3) *Done.*

### OBD-II: reading cars through an ELM327

What exists:

- ELM327 over USB, classic Bluetooth, Bluetooth LE and WiFi;
- modes 01, 02, 03, 07, 09 and 0A, read-only by design;
- live plots, dashboards and triggered recording;
- a simulated car;
- logs from the common apps.

So yes: Nervus can connect to an OBD-II adapter over Bluetooth, show the values live, and record them.

**Should change**

- **Tested with real adapters:** the vLinker, OBDLink CX and MX+, Veepeak, and cheap ELM327 clones, on macOS,
  Windows and Linux. Publish a list of what works. (P1)
- **Reconnect by itself** when the Bluetooth link drops during a drive, and write the recording to disk as it
  goes, so a crash or dropout loses nothing. (P1) *Done.*
- **The speed of reading.** Ask for up to six PIDs in one request (allowed on CAN cars), use the adapter's
  adaptive timing (`AT AT2`), and use STN commands on OBDLink adapters. Read fast values (engine speed, throttle)
  more often than slow ones (temperatures), and show the samples per second of each PID (Torque, OBDLink). (P1) *Done.*
- **A clearer read-only stance.** Every OBD app can clear trouble codes (mode 04). Decide whether Nervus should,
  with a warning that it also resets the readiness monitors; today it refuses. (P2) *Done: Clear codes… after a warning.*

**Missing**

- **Manufacturer PIDs (mode 22 and 21):** a PID editor with a formula (`(A*256+B)/10`), the header (ECU address),
  the unit and the range; import of Torque's custom PID CSV files; and shared profiles per car model (Torque,
  Car Scanner, OBD Fusion). (P1) *Done, except shared profiles per car model.*
- **Gear from engine and vehicle speed:** the gear estimated from the ratio of the two, numbered right even
  when a drive skipped a gear, with the car's number of gears and the speeds you drive each at. (P2) *Done.*
- **Cars that bend the standard:** PIDs of sensors answered shorter than J1979 says (Kia, Hyundai), checked
  against real drives; a way to copy a car's raw answers when a value looks wrong. (P1) *Done for the Kia Ceed
  2016 diesel; more cars as people send their answers.*
- **Readiness monitors:** mode 01 PID 01 decoded (MIL on, the number of codes, each monitor complete or not),
  plus a "ready for inspection?" report as PDF (OBD Auto Doctor). (P1) *Done.*
- **Trouble codes with their meaning:** the text of the generic P, C, B and U codes, manufacturer codes where they
  are known, and the freeze frame per code (all apps). (P1) *Done for the generic codes.*
- **Every ECU in the car:** scan the addresses (7E0–7E7, and 29-bit), list the ECUs that answer with their
  names, and read the codes of each (Car Scanner's connection overview, VCDS auto-scan, FORScan). (P2) *Done.*
- **Mode 06**, the on-board test results such as misfire counts per cylinder and catalyst tests (OBD Auto
  Doctor, OBDLink), and **mode 05** for older cars. (P2) *Done.*
- **Car profiles:** fuel type, engine size, volumetric efficiency, mass, tank size and fuel price. These are
  needed for fuel without a MAF signal, for power, and for cost per trip (Torque). (P2) *Done.*
- **GPS while recording live:** a laptop has none. Read NMEA from a USB GPS or a phone over the network, so live
  recordings get a route on the map. (P2) *Done.*
- **A live map** during the recording, and the dashboard **full screen** (a HUD mode), with sounds on alarms
  (Torque, RaceChrono). (P2) *Done.*
- **Start by itself:** recording when the adapter connects or the engine starts, a new file per trip, and the
  last trip opened in the Data Inspector afterwards. (P2) *Done: when connected, and opened afterwards.*
- **Service functions** through UDS routines: oil service reset, battery registration, DPF regeneration and the
  electric parking brake's service mode (Carly, OBDeleven, FORScan, Autel). These need per-make descriptions and
  care. (P3)
- **Coding and adaptations** (Carly, OBDeleven, BimmerCode, VCDS). These change how the car behaves; they belong
  with the ECU writing tools, behind the same safety rules. (P3)

### CAN bus: reading and writing frames

What exists:

- DBC files (CAN FD, multiplexing, value tables) and J1939 by parameter group;
- simulated buses with timing, faults, E2E and gateways;
- a trace of the last simulation with ASC and BLF export;
- CAN logs read with a DBC file;
- the model on a real interface (python-can).

**Should change**

- **The CAN Bus Trace works only on simulations.** Make the same window a live monitor of a real interface:
  - a scrolling or fixed view (one row per identifier);
  - the cycle time, the count and the changed bytes highlighted;
  - the signals decoded with a DBC file;
  - pause, filters and a search.

  This is what PCAN-View, CanKing, SavvyCAN and CANalyzer's trace do. (P1) *Done:* the CAN Monitor.
- **Signals from a real bus in the plots and dashboards**, live, by DBC name, like CANalyzer's graphics window
  and SavvyCAN. (P1) *Done* (in the CAN Monitor).

**Missing**

- **A transmit window:**
  - send one frame or periodic frames, as raw bytes or by DBC signal;
  - counters and checksums filled in;
  - a list of frames that can be saved.

  (PCAN-View, CanKing, CANalyzer's IG block.) (P1) *Done.*
- **Recording a real bus** to BLF, ASC or MDF4, with the triggers and pre-trigger time the recorder already has,
  and **replaying** a log onto a bus with its timing (SavvyCAN, CANalyzer, `canplayer`). (P1) *Done.*
- **Bus statistics:** the load, frames per second, error frames, the error counters and bus-off, with an error
  frame view (PCAN-View, CANalyzer). (P1) *Done.*
- **Reverse engineering, for cars without a DBC file:**
  - a view of which bits change;
  - finding the signal that follows an action ("press the brake now");
  - comparing two captures;
  - guessing scale and byte order;
  - making a DBC file from what was found.

  (SavvyCAN, cabana.) This is what hobby users do most. (P2) *Done:* the CAN Monitor's Reverse tab.
- **A DBC editor:** messages, signals, value tables and nodes, saved as DBC (CANdb++, Kvaser Database Editor,
  SavvyCAN). Also import of ARXML, KCD and PCAN `.sym` files. (P2) *Done, except ARXML, KCD and SYM.*
- **Protocols decoded in the trace:**
  - ISO-TP transfers joined, and UDS and OBD requests and answers shown by name (CANalyzer, Wireshark);
  - J1939 transport protocol (BAM and RTS/CTS) and the DM1 trouble codes.

  (P2) *Done: OBD-II, UDS and KWP2000 with ISO-TP, and J1939 (transport and DM1).*
- **Scripts on bus events:** run Python on a message, a signal change or a timer, as a node that answers or
  checks (CANoe's CAPL, BUSMASTER nodes). (P2) *Done: from the console.*
- **More interfaces:**
  - gs_usb (candleLight, CANable 2.0), which python-can supports;
  - an ELM327 or OBDLink as a bus monitor (`AT MA`, the STN monitor mode), so a cheap adapter can also listen
    to the bus.

  (P2) *Done: elm327 (the monitor mode); gs_usb through python-can.*
- **Two real interfaces joined** as a gateway, with filters and changes on the way (a man-in-the-middle for
  tests), and several interfaces on one time base. (P3) *Done (python -m nervus.can_gateway).*
- **Other buses:** LIN (LDF files), automotive Ethernet with DoIP (modern cars' diagnostics), SOME/IP, and
  FlexRay. DoIP first, since newer cars need it for UDS. (P3) *DoIP done; LIN done for LDF files, simulation and
  logs (talking to a LIN interface waits for hardware); SOME/IP done for captures (.pcap, .pcapng); FlexRay open.*

### ECU measurement and calibration

What exists:

- the XCP master on CAN, CAN FD, UDP and TCP, with A2L import and DAQ at several rates;
- seed and key, and working and reference pages;
- value, curve and map editors with a 3-D view;
- MDF4 recording, dashboards, triggers, experiments, scripting and locked writes;
- a virtual ECU.

**Should change**

- **Tested against real ECUs and boards**, at least two different ones (the 1.0 goal). Until then, every XCP
  detail is checked only against Nervus's own slave. (P1)
- **The operating point on the map:** the cell the ECU is reading now, highlighted live in the table and the 3-D
  view, with a trail (INCA, CANape, HP Tuners). It tells the calibrator which cell to change. (P1) *Done.*
- **Map editing tools:**
  - select cells and set, add, multiply or interpolate between the corners;
  - smooth;
  - copy and paste with Excel;
  - drag points of a curve;
  - colour each cell by its difference to the reference page.

  (INCA, CANape, WinOLS, TunerPro.) (P1) *Done, except the colours against the reference page:* values changed this session are bold.
- **Undo for calibration changes**, with the change history and comments that are planned for data sets. (P1) *Done.*

**Missing**

- **CCP** for older ECUs (planned). (P2) *Done: reading, calibrating, seed and key, and DAQ lists.*
- **Offline calibration:** open a HEX or binary image with its A2L file, edit it without an ECU, and save it with
  its checksums corrected (INCA, CANape, WinOLS, TunerPro). (P2) *Done, with checksums corrected from a description of them.*
- **XCP features:**
  - checksums of memory (`BUILD_CHECKSUM`) and the EPK check that the A2L file fits the software;
  - flashing over XCP (PGM);
  - stimulation and bypassing (STIM);
  - resume mode.

  (P2) *Done: checksums, the EPK check, programming (PGM), STIM and resume.*
- **Seed and key from the vendor's DLL** (the usual form on Windows), loaded only after the user agrees, as the
  Python seed and key files are now. (P2) *Done.*
- **More of the A2L standard:** VIRTUAL measurements, COMPU_VTAB_RANGE and TAB_INTP conversions, variant coding,
  and several ECUs in one experiment. (P2) *Done, except several ECUs in one experiment.*
- **Label lists:** `.lab` files, to save and load a set of measurements or characteristics (INCA, CANape). (P2) *Done.*
- **Automatic calibration:**
  - sweep a characteristic on the ECU while measuring;
  - fit a model to the results;
  - generate the map from the fit.

  ETAS ASCMO and AVL CAMEO do this, and Nervus's parameter sweeps already do it on the model. (P3) *Done.*
- **A remote-control interface** (ASAM MCD-3 MC or ASAP3, or a small REST interface), so test automation can
  drive Nervus as it drives INCA or CANape. (P3) *Done: a small REST interface (Experiment ▾ ▸ Remote control…).*
- **Definitions from tuning tools:** TunerPro XDF and RomRaider definitions, to edit images of cars that have no
  A2L file. Limited to reading and editing images, never to undoing emission or safety functions. (P3) *Done (TunerPro XDF
  and RomRaider).*

### Flashing and diagnostics

What exists: UDS on CAN, from Python, the command line and the Diagnostics window; flashing of HEX and S-record
images; and a simulated ECU.

**Should change**

- **Back to a known software** when a flash fails (planned): keep the old image, check it, and offer to flash it
  back. (P1) *Done.*
- **A confirmation before flashing** that shows the software in the ECU, the new one and their versions, and a
  log of every flash. (P1) *Done.*

**Missing**

- **KWP2000 and freeze frames (snapshot records)** (planned). (P1) *Done: KWP2000 on CAN and on the K-line (a KKL cable); the K-line still to be tried on a car.*
- **ODX and PDX descriptions:** the services, data identifiers and trouble codes of an ECU, read from its ODX
  file, so values and codes are shown by name (ODIS, Monaco, CANape, DTS). (P2) *Done: data, codes, and services with parameters (routines, writing) sent by name.*
- **DoIP:** UDS over Ethernet, as newer cars need (ODIS, ISTA, CANape). (P2) *Done, also over TLS (ISO 13400-2:2019).*
- **Input and output control** (service 2F), the security levels, a tester present kept by itself, and a
  library of routines per ECU. (P2) *Done.*
- **An ECU identification report:** part numbers, software and hardware versions, and the VIN, for every ECU,
  as a PDF (VCDS auto-scan, ODIS). (P2) *Done: one ECU (UDS and KWP2000), and every ECU at the OBD addresses on CAN.*
- **Flash containers** (ODX-F, PDX), and blocks that are compressed, encrypted or signed (vendor-specific; with
  the ECU maker's tools). (P3) *Done for containers whose blocks are not compressed or encrypted; those need the
  maker's tools.*

### The application as a whole

- **One window with docks and tabs** for the editor, Data Inspector, map, dashboards, calibration and
  diagnostics, with saved layouts. (P1) *Done:* View ▸ Tools in This Window and View ▸ Layouts (the map and
  dashboards stay inside the Data Inspector).
- **Start pages:** "Record a drive" (adapter, record, map), "Open a log" and "Connect to an ECU" as guided
  first steps on the welcome page. (P1) *Done* (on the welcome window).
- **Preferences** for units, decimal comma, the time format and the theme in one place. (P1) *Done.*
- **Updates:** a "new version" notice, and a crash log to attach to a bug report. (P2) *Done: asked for; and the crash log.*
- **Signed applications** on macOS and Windows, so they open without the right-click ▸ Open step (postponed
  over the cost). (P2)
- **Translations,** Swedish and German first, because the users are there. (P3) *Done: the menus, buttons, tabs,
  titles and common messages, and the Getting started, OBD-II and shortcut pages; the other help pages stay English.*
- **A phone companion** that logs on the phone (which has GPS and is always in the car) and sends the trip to
  Nervus. The current answer is to read logs from phone apps, which already works. (P3)
- **Animations that show the application at work:** short clips (GIF, or WebM/MP4 where it plays) of the GUI in
  use beside the screenshots, for the README on GitHub and PyPI and for the documentation: tuning a PID with the
  Tune panel while the Scope compares the runs, the values under the mouse in the Data Inspector, a drive on the map
  coloured by gear, the CAN Monitor finding a signal, calibrating an ECU live. Made by a script (like
  `scripts/screenshots.py`) from made-up data, so they are made again for each release; every GUI feature that is
  shown off gets its clip. The README's are GIFs of a few MB, linked by full URL (PyPI shows images, not videos).
  (P1) *Started: `scripts/animations.py` makes the README's clips of building a model, the Tune panel and
  the Data Inspector cursor; the map, the CAN Monitor and live calibration are next.*

## 0.4 to 0.6: measurement and calibration (the first INCA part; most of it is in 0.3)

- **A2L import of any ECU's description** (not only Nervus's own): measurements, characteristics (values, curves,
  maps with their axes), conversion methods, record layouts, memory segments.
- **XCP master** over CAN, CAN FD and Ethernet (UDP and TCP), and CCP for older ECUs: connect, seed and key, read and
  write memory, DAQ lists with time stamps at several rates.
- **Measurement windows**: oscilloscope, numeric, bar and state displays of the ECU's variables while it runs; recording
  to MDF4 with triggers; the recordings open in the Data Inspector next to simulations.
- **Calibration editors**: values, curves and maps as tables and 3-D surfaces, changed live in the ECU, with
  **working and reference pages** (switch between the calibration under test and the safe one in one click).
- The same windows work against the model (simulation), the development board and a production ECU.
- *Done in 0.3:* the [Calibration window](calibration.md) with A2L import of any ECU, the XCP master on CAN,
  CAN FD, UDP and TCP with DAQ lists, seed and key, working and reference pages, value/curve/map editors,
  recording to MDF4, and a virtual ECU. *In 0.3.6:* [dashboards and recording triggers](dashboard.md), 3-D
  map views, and lookup tables as curves and maps in generated A2L files. *Since 0.3.7:* CCP.

## 0.7 and 0.8: data sets, flashing and diagnostics

- **Calibration data sets**: read and write HEX and S19 files and calibration files (DCM, CDF/CDFX); compare and merge
  two data sets; a history of changes with who changed what and why. *Done:* HEX, S-records, DCM and CDF, compare and
  merge, saved from and loaded into the ECU ([Data sets](calibration.md#data-sets)); *since 0.3.11:* the
  [history of changes](calibration.md#the-history-of-changes).
- **Flashing** over UDS (ISO 14229) through the ECU's bootloader: program, verify, checksums, and back to a known
  software if something goes wrong. *Done:* [flashing](uds.md#flashing) HEX and S-record images from Python, the command line
  and the Diagnostics window, with a backup flashed back if programming fails and a log of every flash.
- **Diagnostics** over UDS and KWP2000: read and clear trouble codes with their freeze frames, read data by identifier,
  run routines. *Done:* [UDS on CAN](uds.md) from Python, the command line and the Diagnostics window,
  with a simulated ECU; KWP2000 and snapshot records (freeze frames).

## 0.9: release candidate

- **Experiments** saved as files: the ECU connection, the windows, the variables and their layout, so a session can be
  opened again on the next day or by a colleague.
- A **stable Python API** for scripting measurements, calibrations and tests against the real ECU (automated
  calibration and end-of-line style tests).
- **Safety**: write-protection per memory area, plausibility limits for every calibration value (from the A2L file),
  a confirmation before flashing, and a log of every write.
- Tutorials on a bench: a development board with a small plant (a DC motor or a throttle), measured, calibrated and
  flashed from Nervus.
- Feedback from users who try it on their own benches.

## 1.0: what it means

Nervus 1.0 is released when:

1. **A real ECU can be read and written**: measurement (DAQ) and calibration over XCP on CAN, CAN FD and Ethernet, and
   flashing and diagnostics over UDS, tested against at least two different ECUs or boards.
2. **The file formats are stable**: models (`.nervus`), experiments and calibration data sets from 1.0 open in every
   later 1.x release. *Checked from 0.3.9:* the files saved by every release since 0.1.0 (models with their
   results, and every other kind of Nervus file) are opened, and the models simulated, in every test run.
3. **The Python API is stable**: it follows semantic versioning, so scripts written for 1.0 keep working in 1.x.
   *Since 0.3.11:* the public modules are listed, their API is recorded and checked in every test run, old names
   are deprecated before they go ([Python API](python-api.md)), and a reference is made from the docstrings.
4. **Everything is documented** in the user guide and the in-app help, with tutorials from the first model to the
   calibrated ECU on a bench. *Checked from 0.3.9:* the first tutorial is done in the editor by the tests, click by
   click, and every tutorial's model is opened, run and tested there.
5. **It installs without Python** on macOS, Windows and Linux.

## Decided along the way

- **Inside Nervus or a separate application?** *Decided:* inside Nervus, as a **Calibration** workspace, because
  the same windows then work against the model, a board and the real ECU, and a calibration found on the vehicle
  can go back into the model in one step.
- **Which hardware?** CAN interfaces through python-can (PEAK, Kvaser, Vector, SocketCAN, CANable and others).
  *Decided:* not one development board but several, through a small hardware layer per board, so users can take the
  board they have. What to buy: [Hardware](hardware.md).
- **Signed applications?** Postponed: signing costs a yearly fee. The unsigned applications open with right-click ▸
  Open (macOS) or *More info ▸ Run anyway* (Windows).

## Safety and the law

Writing to an ECU changes how a vehicle behaves. Nervus's calibration and flashing features are for **development
work on test benches and test vehicles** by people who know what they change. Changing the software or calibration
of a vehicle used on public roads can make it unsafe, and changes that affect emissions or safety systems are illegal
in most countries. Nervus will warn, limit and log, but the responsibility stays with the user.

## Help wanted

Contributions are welcome at every step: try a release on your own hardware and report what happens, add a block or
a tutorial, or take on one of the items above. See
[CONTRIBUTING.md](https://github.com/ikjbi/nervus/blob/main/CONTRIBUTING.md); merged contributions are credited in
**Help ▸ About Nervus ▸ Contributors**.
