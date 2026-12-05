# Measurement and calibration

**Tools → Calibration…** measures and calibrates an ECU while it runs, like ETAS INCA or Vector CANape: it
reads the ECU's variables (**measurements**) and changes its parameters (**characteristics**: values, curves and
maps) over **XCP**. What the ECU contains, and where, comes from its **A2L file**.

![The Calibration window measuring the virtual ECU of the throttle example](images/calibration.png)

!!! warning "Only on a bench or a test vehicle"
    Changing an ECU's calibration changes how the vehicle behaves. Use it on test benches and test vehicles,
    never on a vehicle on public roads. Changes to emissions or safety functions are illegal in most countries.
    Nervus refuses values outside the limits in the A2L file and logs every write, but you are responsible for
    what you change.

## Connect

Choose the **target**:

| Target | For | Address |
|---|---|---|
| **Virtual ECU of this model** | trying everything without hardware: the generated C code of the model (or of a subsystem such as `ECU`) runs in real time on your computer | the subsystem |
| **XCP on UDP** / **XCP on TCP** | ECUs and development boards on Ethernet | `host:port`, e.g. `192.168.1.10:5555` |
| **XCP on CAN** | ECUs on CAN, through a CAN adapter ([Hardware](hardware.md)) | `interface:channel:bitrate:request id:response id`, e.g. `pcan:PCAN_USBBUS1:500000:0x7E0:0x7E8` |
| **CCP on CAN** | older ECUs (CCP 2.1, before XCP): reading, calibrating and seed and key; values are measured with CCP's DAQ lists (each value up to 7 bytes; a double is polled, and the status says so) | `interface:channel:bitrate:CRO id:DTO id:station address`, e.g. `pcan:PCAN_USBBUS1:500000:0x7F0:0x7F1:0x0000` |

For a real ECU, choose its **A2L file** first. If the A2L file describes the connection (the CAN identifiers and
baud rate, or the IP address and port in its `IF_DATA XCP`), the address is filled in from it. Press
**Connect**.

ECUs that protect calibration ask for **seed and key**: the ECU sends a random *seed*, and the tool must answer
with the *key* computed by the supplier's algorithm. Put that algorithm in a Python file with a function
`key(seed: bytes) -> bytes` and choose it with **Seed & key…** before you connect.

The supplier usually gives the algorithm as a **library** instead: a Windows DLL (or a `.so` / `.dylib`).
**Seed & key…** takes that too. Nervus knows Vector's KeyGen interface (`GenerateKeyEx`, `GenerateKeyExOpt`, as
CANoe and CANape load) and ASAM's for XCP (`XCP_ComputeKeyFromSeed`) and CCP (`ASAP1A_CCP_ComputeKeyFromSeed`),
and tells the library the security level (for XCP, the resource being unlocked). A library is a program: Nervus
asks before it loads one, so load only the one the ECU's supplier gave you. A 32-bit DLL needs a 32-bit Python;
the error says so when the two do not match. In Python: `nervus.seedkey.load_seed_key("SeedKey.dll", level=0x11)`.

The **virtual ECU** needs a C compiler (as for [software-in-the-loop tests](codegen.md)). Nervus generates the
code, compiles it, takes the addresses of the variables from the compiled code and writes them into the A2L file,
so it behaves like a real ECU: the same windows, the same protocol, the same file.

**Virtual measurements and variants.** A measurement the A2L file marks `VIRTUAL` is not in the ECU's memory but
computed from others (`X1`, `X2`, … of its conversion's formula: the power from the engine speed and torque, say):
Nervus reads those and computes it (such measurements are measured by polling). When the A2L file describes
several **variants** of the software (`VARIANT_CODING`: a manual or an automatic gearbox, a market), **Variant…**
chooses this ECU's: the characteristics that differ are then read and written at that variant's addresses. Where
the A2L file names the measurement that tells the variant, the dialog reads it from the ECU and fills it in.
`examples/data/variants.a2l` is a small example.

**The right A2L file.** When the A2L file names the software it describes (`EPK` and `ADDR_EPK` in `MOD_PAR`),
Nervus reads that identifier from the ECU on connecting. If they differ, the ECU runs other software, its
addresses may not fit, and *Allow writes* stays off until the right A2L file is loaded. In Python,
`XcpMaster.checksum(address, size)` asks the ECU for a CRC-32 over a block (BUILD_CHECKSUM), to compare its memory
with an image without reading it.

## Measure

Tick measurements in the list on the left. They appear in the plot (the last 10 seconds) and in the table
with their current value. Nervus asks the ECU to send them by itself at every cycle of its task (**DAQ lists**,
with the ECU's time stamps). If the ECU cannot (no DAQ, or a value is too big for a CAN packet), Nervus reads
them in turn (**polling**); the status line says which.

The **Every** column sets how often each value is sent: every cycle of the ECU's task, or every 2nd, 5th, 10th
or 100th cycle. A temperature does not need 100 values a second; measured every 10th cycle it leaves room in
the packets for the fast values (on CAN, eight bytes each). Nervus sets up one DAQ list per rate.

**● Record** records the ticked measurements until you press it again. The recording opens in the
[Data Inspector](testing.md#data-inspector), next to simulations, and can be saved as **MDF4** (for INCA,
CANape and other tools) or as a Nervus result.

The **Dashboard** tab next to the plot shows the measurements as gauges, bars, numbers, lamps and state texts,
with the limits of the A2L file; the **Trigger** row starts and stops a recording by itself
(`{nEng} > 3000`). See [Dashboards and recording triggers](dashboard.md).

## Calibrate

Click a characteristic to read it from the ECU:

- a **value**: one cell;
- a **curve**: its values over the axis points, with a plot;
- a **map**: a table with the X axis down the side and the Y axis across the top, coloured by value, a plot
  with one line per column (**Curves**), and the map as a surface (**3-D**). Drag the surface to turn it
  (double-click: back to the first view); the table's current cell is marked on it with its axis values, and
  clicking a point of the surface selects that cell in the table.

**The operating point.** When the A2L file names the measurements a curve or map is read at (each axis's
*input quantity*: engine speed and load for an ignition map), Nervus measures them and shows where the ECU
reads the map now: a ring around the nearest cell in the table, a point with a fading trail on the 3-D view, a
line on a curve, and the interpolated value under the table. That is the cell to change for the engine's
present state.

![The ignition advance map of examples/ignition_knock.nervus: the ring and the point are where the ECU reads it now; the bold value was changed](images/calibration-map.png)

The A2L file Nervus generates for a model describes each Lookup Table block as a calibration tool expects:
its table as a **CURVE** (1-D) or **MAP** (2-D) and its breakpoints as **AXIS_PTS** objects, shared by every
table that uses the same breakpoint variable (`rpm_axis` below the advance, knock-limit and MBT maps). So
INCA, CANape and the Calibration window show them as curves and maps with their axes, and a DCM data set has
them as KENNLINIE / KENNFELD with their STUETZSTELLENVERTEILUNG. Each axis names the signal the block reads
along it (`INPUT_QUANTITY`, here `ECU_B.rpm` and `ECU_B.load_pct`), so the operating point is shown.

**Allow writes** must be ticked before anything is written. It is off when you connect to a real ECU, so
looking at the calibration never changes it by accident, and on for the virtual ECU of a model. Changing a
calibration changes how the engine or the vehicle behaves: write only on a bench, or in a test vehicle standing
still or on a closed track, never in traffic.

Edit a cell and press Enter: Nervus checks the value against the limits in the A2L file, converts it to the
ECU's raw value (with the conversion method of the A2L file), writes only the bytes that change, and reads the
characteristic back. Every write is listed in the **write log** with the old and the new value.

A step of more than a quarter of the allowed range (from 2 to 8 of 0 … 10, say) is asked about before it is
written, as a typo (`80` for `8.0`) usually is. A refused write is listed in the write log too.

**Several cells at once.** Select cells (drag, or Shift/⌘-click) and use **Edit ▾** (or right-click):

| Edit | What it does |
|---|---|
| *Set to…*, *Add…*, *Multiply by…* | the same to every selected cell (+2° of advance, ×0.95 of fuel) |
| *Interpolate between the corners* | straight lines between the corner cells of the selection: a row or a column becomes linear, a block a smooth surface between its four corners |
| *Smooth* | each selected cell becomes the mean of itself and its neighbours |
| *Copy* / *Paste* (⌘C / ⌘V) | tab-separated values, to and from a spreadsheet; pasted from the current cell on |

All selected values are written in one step, with the same checks as a single value (the limits, and one
question if the largest step is big). **Undo** (⌘Z in the table) writes back the values before the last change,
as many steps back as you made. Values changed since connecting are **bold**; hover one for the value it had.

**Working page / Reference page.** ECUs keep two copies of their calibration: the **working page** in RAM,
which you change, and the **reference page** with the original, safe values. Switching to the reference page
puts the safe calibration back in one click (it cannot be changed); switching back restores your changes.

## Data sets

A **data set** is a whole calibration by name: every characteristic with its values and axis points. Nervus
reads and writes them as **DCM** files (DAMOS) and **CDF** files (ASAM CDF 2.0, XML, `.cdfx`), the formats INCA and
CANape save calibrations in, and the memory of
an ECU as a **memory image**: **Intel HEX** (`.hex`) or **Motorola S-records** (`.s19`, `.s28`, `.s37`), as a
compiler writes it and a flashing tool loads it. The A2L file connects the two.

- **Save data set…** reads every characteristic from the ECU and saves them as a DCM or CDF file (by the name you
  give it): the calibration you
  worked out on the bench, for a colleague, for the next day, or for version control.
- **Load data set…** reads a DCM or CDF file, compares it with the ECU and lists what differs. Say *Yes* and Nervus
  writes those characteristics, each only if all its values are within the limits of the A2L file and in a
  calibration memory segment; every write goes into the write log.

The same works without an ECU, on files, from Python or the command line:

```python
from nervus.a2l import load_a2l
from nervus.datasets import MemoryImage, apply, compare, from_image, read_dcm, write_dcm

a2l = load_a2l("ecu.a2l")
image = MemoryImage.load("ecu.hex")  # or .s19
data = from_image(image, a2l)  # every characteristic in the image, by name
write_dcm(data, "ecu.dcm")
for difference in compare(data, read_dcm("tuned.dcm")):
    print(difference)  # idle_rpm: 1 values differ, by up to 50
result = apply(image, a2l, read_dcm("tuned.dcm"))  # result.written, result.outside (the A2L limits), ...
image.save("ecu_tuned.hex")
```

```sh
python -m nervus.datasets info ecu.hex                          # the memory in the image
python -m nervus.datasets convert ecu.hex ecu.s19               # HEX <-> S-records (DCM <-> CDF too)
python -m nervus.datasets read ecu.hex --a2l ecu.a2l --out ecu.dcm
python -m nervus.datasets write ecu.hex tuned.dcm --a2l ecu.a2l --out ecu_tuned.hex
python -m nervus.datasets compare ecu.dcm tuned.dcm             # or two images, with --a2l
python -m nervus.datasets merge ecu.dcm tuned.dcm --names idle_rpm,spark --out merged.dcm
python -m nervus.datasets convert ecu.dcm ecu.cdfx                            # DCM <-> CDF
```

Wherever a data set is read or written, the suffix chooses the format: `.dcm` for DCM, `.cdfx` (or `.cdf`) for
CDF. In Python: `read_data_file(path)`, `write_data_file(data, path)`, or `read_cdf`/`write_cdf`.

DCM files with `FESTWERT` (also verbal values, `TEXT "Drive"`), `FESTWERTEBLOCK`, `KENNLINIE`, `KENNFELD`
(also the `FEST` and `GRUPPEN` kinds), `STUETZSTELLENVERTEILUNG` and `TEXTSTRING` are read. A characteristic's
axis points are taken from the ECU's memory; if the data set has other ones, Nervus says so. CDF files with the
categories `VALUE` (also a text), `VALUE_ARRAY`/`VAL_BLK`, `CURVE`, `MAP`, `ASCII` and `COM_AXIS` are read.

## The history of changes

Every value written to the ECU is kept in the **calibration history**: when, **who**, which characteristic (and
which cell of a curve or map), the values before and after, **why**, and from where (the editor, a data set file,
a script, an undo). Write your name in **Who** once (it is kept) and the reason in **Why** before you change
something: it is saved with every change until you change it.

**History…** shows every change of this ECU's calibration, the newest first, and can show only those of one
characteristic, one person or with a word of the reason. **Go back to before this…** writes back the values from
before the selected change, for its characteristic and every one changed after it; the usual checks apply (*Allow
writes*, the A2L limits). Nothing is ever removed from the history: going back is new changes, and the history says
so.

The history is kept for each A2L file (the ECU's software) in `Documents/Nervus/calibration/<a2l name>.calhistory`,
a text file of one change per line, so it lasts from one session to the next and can be put in version control
next to the data sets. **Save data set…** writes the history of its characteristics into the file's comment, so a
DCM or CDF file says how its values came about.

In Python:

```python
from nervus.cal_history import ChangeHistory

history = ChangeHistory("~/Documents/Nervus/calibration/ecu.calhistory")
for change in history.of("idle_rpm"):
    print(change)  # 2026-12-05 18:02:11  anna  idle_rpm: 800 → 850  (idle too low when cold)
history.record("idle_rpm", 850, 820, who="script", why="sweep result")  # from your own tools
```

## Experiments and scripts

**Experiment ▾ → Save experiment…** keeps this session as a `.nervexp` file: the target (the virtual ECU of
a subsystem, or XCP with its address), the A2L file, the seed and key file, the ticked measurements, the open
characteristic, the dashboard and the recording trigger. **Open experiment…** sets the window up the same way;
press **Connect** and the measurements and the characteristic come back. Paths are saved relative to the
experiment file, so keep the experiment next to its A2L file and the folder can be moved or shared.

A seed and key file is Python code, so opening an experiment never runs it by itself: Nervus asks first.

In the **Python console** (View → Console), `calibration()` is this window, to script a test on the bench:

```python
cal = calibration()
cal.read("ECU_P.Kp")  # 1.5: a value; a list for a curve; rows for a map
cal.write("ECU_P.Kp", 2.0)  # checked against the A2L limits, logged in the write log
cal.write("ECU_P.advance_map", 30.0, row=3, column=1)
cal.value("ECU_B.error")  # the latest value of a ticked measurement
```

**Label lists.** *Experiment ▾ ▸ Save label list…* writes the measured variables and the shown characteristic as
a `.lab` file, the label list INCA and CANape read; *Open label list…* measures a list's variables (those the A2L
file has) and shows its first characteristic, so a set of labels moves between the tools.

## Automatic calibration

**Experiment ▾ ▸ Automatic calibration…** finds a good setting by measuring, as ETAS ASCMO and AVL CAMEO do on a
larger scale. Choose up to three values to sweep (each from–to, in steps), the measurement that tells how good a
setting is (torque, a control error, fuel flow), and how long to wait at each point before measuring (*to
settle*) and to average over. **Run the sweep** writes every point through the window (with its limits and its
write log), measures, and gives the values their first settings back at the end.

![A sweep of spark advance on a made-up engine bench: the measured torque, the fitted model and the best](images/calibration-autocal.png)

A polynomial model is fitted to the points (degree 1 to 4; R² near 1 means it describes them well, and *spread*
shows points that were noisy or had not settled). **Find the best** gives the setting where the model is highest,
lowest or nearest a target, and **Write the best** writes it. With three or more values, *Spread points (Latin
hypercube)* covers the ranges with fewer points than every combination.

From Python, `nervus.autocal` does the same steps (`grid`, `sweep`, `fit`, `optimum`), and fills a curve or a
map from the model (`curve_values`, `map_values`), for example the best advance at every speed and load measured:

```python
from nervus.autocal import fit, grid, map_values, sweep

cal = calibration()  # in the console
points = sweep(grid({"spark_advance": (5, 45)}, 9), cal.write, cal.value, ["torque"], settle=2, average=3)
model = fit(points, "torque", degree=2)
```

A sweep changes the ECU's calibration point by point: run it only where that is safe, on a bench or a test vehicle.

## Remote control

Test automation (a test bench, a HIL rig, a CI job) can drive the window from outside, as it drives INCA or CANape
through ASAP3 or MCD-3. **Experiment ▾ ▸ Remote control…** starts a small HTTP interface that speaks JSON, and
shows its address and a token. Any language can use it; with `curl`:

```bash
TOKEN=...  # shown in the window (Copy the token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/api/characteristics/ECU_P.Kp
# {"name": "ECU_P.Kp", "value": 1.5}
curl -X PUT -H "Authorization: Bearer $TOKEN" -d '{"value": 2.0}' http://127.0.0.1:8765/api/characteristics/ECU_P.Kp
```

| Request | What it does |
|---|---|
| `GET /api/status` | connected or not, the target, the A2L file, whether writes are allowed, recording or not |
| `GET /api/characteristics` | the names of the characteristics |
| `GET /api/characteristics/<name>` | its value: a number, a list (curve) or rows (map) |
| `PUT /api/characteristics/<name>` | `{"value": 2.0}`, `{"value": 30, "row": 3, "column": 1}` or `{"values": [...]}` |
| `GET /api/measurements` | the names of the measurements, and which are measured |
| `PUT /api/measurements` | `{"names": ["ECU_B.error"]}`: measure these |
| `GET /api/measurements/<name>` | its latest value |
| `POST /api/recording` | `{"on": true}` starts; `{"on": false, "path": "run.mf4"}` stops and saves |

An error comes back as `{"error": "..."}` with status 400 (a wrong request), 403 (refused), 404 (no such name) or
401 (no token). Only this computer can connect, and only with the token, so a web page or another user cannot.
Writes follow the window's rules: **Allow writes** must be ticked in the window (the remote side cannot tick it),
the A2L limits hold, and a step of more than a quarter of the range is refused rather than asked about. The
interface stops when the window closes. From Python, `nervus.remote.RemoteServer` puts the same interface around
your own object.

## Offline: a memory image

Choose the target **Offline: a memory image (HEX, S19)**, the A2L file, and **Connect**: Nervus asks for the image
(a HEX or S-record file read from the ECU, or the one from the supplier) and opens it in the place of the ECU. The
editors, the 3-D view, *Edit ▾*, *Undo* and the data sets work on the image as on an ECU (there is nothing to
measure). **Experiment ▾ ▸ Save the image…** writes it back, as Intel HEX or S-records by the file's suffix, to
flash with the Diagnostics window.

**Checksums.** Many ECUs keep a checksum over their calibration (or their whole flash) and refuse a changed image,
or set a fault, when it does not match. Describe the checksums once in a small JSON file (`.nervsum`): for each
block the range, where the checksum is kept, and how it is computed. The methods are `sum8`, `sum16` and `sum32`
(the bytes added), `sum16w` and `sum32w` (16- or 32-bit words added, big- or little-endian), `xor8`, `crc16`
(CCITT) and `crc32`. The result is kept as it is (`plain`), with its bits inverted (`complement`), or negated
(`negate`, so the range and the checksum add up to zero).

```json
[{"name": "Calibration", "start": "0x100", "end": "0x5FF", "store": "0xFFE",
  "algorithm": "sum16", "byte_order": "big", "form": "plain"}]
```

Choose it with **Experiment ▾ ▸ Checksums of the image…**, or keep it next to the image with the same name
(`car.bin` and `car.nervsum`) and it is used by itself. The status says whether each checksum matches the image;
**Save the image…** corrects them, and the log says which changed. From the command line:
`python -m nervus.image_checksums check car.bin car.nervsum` (or `correct`). `examples/data/demo_ecu.nervsum`
describes the made-up `demo_ecu.bin`. A real ECU's scheme is often the maker's secret: descriptions come from the
community around each ECU, or from comparing images whose changes you know.

A raw image (`.bin`, `.ori`, `.rom`: a read-out of the whole flash, as tuning tools save it) opens from address 0
and is saved the same way, at the same size.

**Programming the flash over XCP.** Connected to an ECU over XCP, **Experiment ▾ ▸ Program the ECU's flash…
(XCP)** writes a HEX or S-record image into its flash with XCP's programming commands (PGM): it starts the
programming session, clears each segment of the image, programs it, checks its CRC-32 against the ECU's own
(BUILD_CHECKSUM) and ends with PROGRAM_RESET, after which the ECU starts again and you connect anew. It asks
first and lists the ranges; the seed and key, if the ECU asks for one, is the one chosen for calibration (asked
for the programming resource). ECUs that are flashed over UDS (most production ECUs) use the **Flash** tab of the Diagnostics window
instead; XCP programming is for development ECUs and boards that offer it. The virtual ECU has no flash to
program.

### Without an A2L file: TunerPro and RomRaider definitions

Many cars have no A2L file, but a **TunerPro definition** (`.xdf`) that says where the values, curves and maps
are in the image. Choose it with **A2L file…** like an A2L file: Nervus turns it into an A2L description, so
everything above works on it. The constants become values, the tables curves or maps, with their formulas
(`X*0.75-40`), units, ranges, byte order and axes (read from the image, or the definition's labels). Flags and
tables with gaps between their elements are left out (the A2L text, from `nervus.xdf.xdf_to_a2l`, lists them).
`examples/data/demo_ecu.xdf` with `demo_ecu.bin` is a made-up ECU to try it on.

![A TunerPro definition on a raw image, offline](images/calibration-xdf.png)

A **RomRaider definition** (`ecu_defs.xml`, common for Subaru) opens the same way. One file describes many ROMs,
each with an ID string at an address in the image: choose the image first (*Offline: a memory image*, in the
address field), and Nervus picks the ROM whose ID the image has; otherwise it asks which ROM. Tables that a ROM
inherits from its base (`base="..."`) get the ROM's addresses. 1D, 2D and 3D tables are read with their storage
type, byte order, scaling (`expression` and its inverse `to_byte`), and axes from the image or a static axis's
values; switches and flipped tables are left out (`nervus.romraider.romraider_to_a2l` lists them).
`examples/data/demo_ecu_romraider.xml` describes the same made-up `demo_ecu.bin`.

This is for reading and editing images. Nervus does not help to switch off emission or safety functions.

## A2L files

Nervus reads the A2L files of any ECU (ASAM MCD-2 MC): measurements (also arrays and bit masks),
characteristics of type `VALUE`, `VAL_BLK`, `CURVE` and `MAP`, axis points stored in the record (`STD_AXIS`),
computed (`FIX_AXIS`) or shared with other maps (`COM_AXIS` and `AXIS_PTS`), conversion methods (`IDENTICAL`,
`LINEAR`, `RAT_FUNC`, tables with and without interpolation, verbal tables with single values or ranges and a
default text, and `FORM` formulas, which are evaluated from their syntax and never executed; without a
`FORMULA_INV`, a value to write is found by search), record layouts with alignment and
static layouts (every item of a record layout is counted, also those Nervus does not use, such as `RESERVED`),
byte order, memory segments (only `DATA` segments are written), and the XCP connection.

```python
from nervus.a2l import load_a2l
from nervus.xcp import UdpTransport, XcpMaster

a2l = load_a2l("ecu.a2l")
master = XcpMaster(UdpTransport("192.168.1.10", 5555))
master.connect()
ign = a2l.characteristics["ign_map"]
record = master.upload(ign.address, ign.size(a2l))
table = ign.decode(record, a2l)  # {"values": [[...], ...], "axes": [[rpm...], [load...]]}
table["values"][2][3] += 1.5  # one more degree of ignition advance at one point
master.download(ign.address, ign.encode(table["values"], a2l, record))
```

## XCP from Python

`nervus.xcp.XcpMaster` is the same tool without the window, for scripts and automated tests:

```python
from nervus.xcp import CanTransport, REFERENCE_PAGE, XcpMaster

master = XcpMaster(CanTransport(bus, 0x7E0, 0x7E8), a2l="ecu.a2l")
master.connect()
master.unlock(my_key_function)  # if the ECU is protected
master.start_daq(["engine_speed", "lambda"], event=0)
samples = master.read_daq()  # {"engine_speed": [(t, value), ...], ...}
master.set_page(REFERENCE_PAGE)  # the safe calibration
```

Three more XCP services, from Python:

- **Programming** (PGM): `master.program([(0x8000, data), ...], progress)` clears, programs and checks each
  segment (CRC-32), then resets the ECU; `master.unlock(key, RESOURCE_PGM)` first if it is protected.
- **Stimulation** (STIM, bypassing): a DAQ list the other way. `master.start_daq_lists([(["engine_speed"], 0, 1)],
  stim=(["ignition_bypass"], 0))`, then `master.stim({"ignition_bypass": 12.5})`: the ECU writes the value at its
  next cycle of event 0, so a function computed in Python (or on a laptop) can stand in for one of the ECU's.
- **Resume**: `plan = master.store_resume(0x1234)` stores the running DAQ lists in the ECU. After it restarts
  (the ignition on) it measures them by itself, before any tool connects, so the first seconds of a cold start
  are not lost; `XcpMaster(transport, a2l).resume(plan)` connects later and reads them, and `clear_resume()`
  forgets them. Keep `plan` (it is JSON) with the measurement.

The simulated slave (`XcpServer`) has all three, with `flash_regions` for programming and `restart()` for a
restart, so scripts can be tried without an ECU.

A virtual ECU from the command line, for INCA, CANape or a script:

```bash
uv run python -m nervus.vecu examples/throttle_ecu.nervus --subsystem ECU --udp 5555
```

It writes `ECU.a2l` with the real addresses and serves XCP on UDP port 5555 (and on CAN with `--can`).

## Against the simulation

A model with an [XCP Slave](blocks/can.md) block can be calibrated while it simulates: give its CAN Bus block an
interface (for example `virtual`), set pacing to real time, and connect with **XCP on CAN** to the same interface
and channel (see the [XCP tutorial](tutorials/xcp-calibration.md)).
