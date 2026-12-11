# OBD-II: read live data from a car

Every petrol car since 2001 (EU) / 1996 (US), and every diesel since 2004, has an **OBD-II** diagnostic port,
usually under the dashboard near the steering column. With an **ELM327** adapter (USB, Bluetooth, Bluetooth LE or
WiFi) Nervus can read the standard live values that SAE J1979 defines as *mode 01 PIDs*: engine speed, vehicle
speed, temperatures, air flow, throttle position, fuel trims and more.

Use it to:

- record a real drive and compare it with your model in the **Data Inspector**, or open a log you made with
  a scanner app or a CAN logger ([below](#logs-from-scanner-apps-and-can-loggers));
- replay the recording as the input of a **test case** (for example, real rpm and throttle into your idle
  controller);
- check that your plant model behaves like your car.

!!! note "Reading"
    Recording sends only standard *read* requests (modes 01, 02, 03, 07, 09 and 0A). Codes are cleared only with *Clear codes…*, after a warning (see [Codes and readiness](#codes-and-readiness)). Nervus never writes to or reprograms the car's ECUs from here.

## Where the values come from: asking and listening

There are three ways to get values out of a car, and they are easy to mix up:

| | How | Which values | What Nervus needs | Kept in |
|---|---|---|---|---|
| **1. Standard OBD-II values** | *asking*: the recorder asks the engine ECU by number (`01 0C`), it answers | some 150 values the law defines (SAE J1979): engine speed, boost, fuel rail pressure, exhaust and DPF temperatures, torque … | nothing: Nervus knows them all; after **Connect** it lists those your car reports | built in |
| **2. The maker's own values** | *asking*, with the maker's numbers (`22 1310`) | the gear, oil temperature, DPF soot, battery charge …: what the car maker adds | the request, ECU and formula of each one: from a shared list, by watching another app ask, or with the [PID finder](#finding-manufacturer-pids-the-pid-finder) | a PID file (`.nervpid`): [Manufacturer PIDs](#manufacturer-pids) |
| **3. Sniffing** | *listening*: the ECUs talk to each other all the time, nobody asks | the brake switch, steering angle, each wheel's speed, buttons …: often not in OBD at all | to work out which bits are what, by doing things in the car (press the brake) and watching | a DBC file: the [CAN Monitor](can.md#a-real-bus-the-can-monitor) |

**Asking** is like asking at a reception desk: you get answers only to the questions you know how to ask. The
standard questions (1) are public, so Nervus has them all; the maker's (2) are not, so someone has to find them.
**Listening** (3) is like overhearing the conversations in the corridor: nothing is numbered for you, but you hear
things nobody would answer at the desk. It works only if the car lets its own traffic through to the OBD port (many
cars from about 2018 do not: a gateway lets only the questions and answers through).

A scanner app such as Car Scanner shows more values than the standard list because it has the maker's PIDs (2)
for many cars. To get them in Nervus, import such a list into **Manufacturer PIDs…** or start from a car profile
that comes with Nervus, or find them with the PID finder. A [car profile](#car-profiles) (`.nervcar`) keeps
both halves together: the PIDs for asking (2) and the CAN messages for listening (3), grown over time. A step-by-step
plan for building one: [Your car's profile](car-profile-guide.md). The [CAN sniffing
tutorial](tutorials/can-sniffing.md) shows how listening finds values.

## Connecting the adapter

ELM327 adapters reach the computer in one of four ways. The adapter's box or app store page says which:

| Adapter | How it connects | In Nervus |
|---|---|---|
| **USB** | a cable; it appears as a serial port | *ELM327: USB or Bluetooth (serial port)*, or `--port /dev/cu.usbserial-1110` |
| **Bluetooth** (classic, "SPP"; usually sold for Android and Windows) | pair it in the system's Bluetooth settings (PIN often `1234` or `0000`); it then appears as a serial port | the same: `--port /dev/cu.OBDII` (macOS), `COM5` (Windows), `/dev/rfcomm0` (Linux) |
| **Bluetooth LE** (Low Energy; adapters made for iPhones, such as the vLinker MC+ for iOS, OBDLink CX, Veepeak BLE+) | no pairing and no serial port: Nervus finds it by a scan | *ELM327: Bluetooth LE*, **Scan**, choose it; or `--ble vLinker` |
| **WiFi** | the adapter is a small WiFi network: join it, then connect to its address | *ELM327: WiFi*, address `192.168.0.10:35000` (the usual one); or `--wifi` |

**Bluetooth or Bluetooth LE?** Both are Bluetooth radio, but they speak differently. Classic Bluetooth
imitates a serial cable; Bluetooth LE (used by iPhones, which do not allow classic serial Bluetooth) sends small
packets to named "characteristics". If the adapter works with an iPhone app, it is most likely Bluetooth LE.
A *Scan* finds only Bluetooth LE adapters; a classic one does not show up there but in the serial port list
after pairing.

![Tools → Record from OBD-II with a Bluetooth LE adapter found by a scan](images/obd-connect.png)

Before connecting: plug the adapter in, switch the ignition on, and **close the phone app** (or switch off the
phone's Bluetooth): an adapter talks to one device at a time. On macOS, the first scan asks whether Nervus may use Bluetooth;
from a source checkout, start it with the app `nervus --mac-app` makes (see the note below). While the computer is on an adapter's WiFi network it usually has no internet.

```bash
uv run python -m nervus.obd scan                                 # Bluetooth LE devices, OBD adapters first (*)
uv run python -m nervus.obd supported --ble vLinker              # by part of its name, or by the address
uv run python -m nervus.obd record --wifi 192.168.0.10:35000 --pids rpm,speed --duration 60
```

The standalone Nervus applications include everything needed. From a source checkout, install it with
`uv sync --all-extras` (pyserial for serial ports, bleak for Bluetooth LE, and the rest).

!!! note "Bluetooth on macOS"
    macOS asks once whether a program may use Bluetooth, and asks the *app* that started it. The Nervus app from
    the release page asks for itself. Started from a terminal (`uv run nervus`) it is the terminal's turn, and
    Terminal, Warp and the terminals of most editors cannot ask for Bluetooth at all: macOS stops the program
    (Nervus notices and says so instead of scanning), and turning them on in System Settings does not help.
    Make a Nervus app from your checkout once instead:

    ```bash
    uv run nervus --mac-app      # makes ~/Applications/Nervus.app (needs the Xcode command line tools)
    ```

    and start Nervus with it (the Finder, Launchpad or Spotlight). It asks for Bluetooth the first time and runs
    the code of your checkout, so it follows every `git pull`. Make it again if you move the checkout.

## Checking an adapter

Before a drive, check the adapter with the car (ignition on):

```bash
uv run python -m nervus.hwcheck obd --ble vLinker          # or --port /dev/cu.OBDII, or --wifi
uv run python -m nervus.hwcheck obd --port COM5 --custom my_car.nervpid
```

It connects, asks the adapter what it is and the car which PIDs it reports, measures how fast one PID and a sweep
over all of them are answered (and whether the car takes several PIDs per request), counts the trouble codes,
reads the VIN, and tries your manufacturer PIDs. Every step says whether it worked; a report
(`hwcheck-<date>.md`) is written next to you. It leaves out the VIN and the codes themselves, so it can be sent
with a bug report as it is. Only read requests are sent.

## Reading from the command line

```bash
uv sync --all-extras         # installs pyserial and bleak, and keeps the window's packages
uv run python -m nervus.obd pids                                 # PIDs Nervus can decode
uv run python -m nervus.obd supported --port /dev/tty.usbserial-1110
uv run python -m nervus.obd record --port /dev/tty.usbserial-1110 \
    --pids rpm,speed,coolant_temp,throttle --duration 120 --out drive.nervres
```

On Windows the port is called `COM3` or similar; on Linux `/dev/ttyUSB0` or `/dev/rfcomm0` for Bluetooth.
Turn the ignition on (or start the engine) before connecting.

Open `drive.nervres` with **File → Open Result** in the Data Inspector, or save it as CSV with
`--out drive.csv`.

## Recording in the editor

**Tools → Record from OBD-II…** does the same as `record` with live plots. Choose the source: an **ELM327**
adapter (by its serial port, by a Bluetooth LE scan, or by its WiFi address, see
[above](#connecting-the-adapter)), a **CAN interface** (python-can: SocketCAN, PEAK, Kvaser, Vector, ...) or a
**simulated ECU** (a model with an OBD Responder running in Nervus, see below). Press **Connect**: PIDs that
the car does not report are greyed out. Tick the PIDs (**Tick all** ticks every one the list shows: all the car
reports, or those the search finds), set a duration (or record until **Stop**) and an
interval, and press **Record**. Each PID gets its own plot while it records. Afterwards, **Save…** writes a
`.nervres` or `.csv` file and **Open in Data Inspector** adds the drive as a run, to compare with a simulation.

The **Dashboard** tab shows the values as gauges, bars, numbers, lamps and texts, with warning and alarm limits,
and the **Trigger** row records only what you want: from `throttle > 90` to `throttle < 20`, with the seconds
before. See [Dashboards and recording triggers](dashboard.md).

**How fast?** Each answer takes the adapter and the car some tens of milliseconds. Cars with CAN (most cars since
2008) answer up to six PIDs in one request, and Nervus asks them that way, so a sweep over six values takes about
as long as one value; older cars (K-line) are asked one PID at a time. If the drive goes away during a recording
(the engine is switched off before **Stop**), what was recorded is kept.

**Fast and slow values.** *Slow values less often* (on to begin with) reads the temperatures, the fuel level,
the battery voltage and the time since start only every tenth sweep, so engine speed, speed and throttle are read
several times as often. When the recording ends, the status says how often each value was read. In the Data
Inspector, *Samples* shows where each was really read.

**OBDLink adapters.** Nervus asks the adapter what it is. An OBDLink (its STN chip answers `STI`) is told how many
answers to wait for when only one ECU answers (`010C1`): it returns as soon as the engine ECU has answered,
instead of waiting for others that never come, which makes each request quicker. Every adapter is set to adaptive
timing (`AT AT2`). As a CAN listener, an OBDLink uses its own monitor (`STMA`), which keeps up with a busier bus.

**By itself.** *Record when connected* starts the recording as soon as the car answers (with the ticked PIDs and
the trigger), and *Then open in the Data Inspector* adds it there when it stops; both are kept for the next time.

**A route for live recordings.** A laptop has no GPS. Give the recorder one under **GPS**: a USB GPS receiver (its
serial port, such as `/dev/cu.usbmodem1101` or `COM4`), or a phone app that sends NMEA over the network (for
example *GPS2IP* on an iPhone or *Share GPS* on Android: put the phone and the laptop on the same network, start
the app's TCP server and write `tcp:<the phone's address>:<port>`). The recording then gets *Latitude*,
*Longitude* and *Speed (GPS)*, the **Map** tab shows the route as you drive (following the car; untick
*Follow the car* to look around), and the Data Inspector's map shows the drive afterwards.

**Your iPhone as the GPS, on its Personal Hotspot.** The simplest in a car: the laptop is on the phone's hotspot,
so they are on the same network wherever you drive.

1. On the iPhone, install **GPS2IP** (the free *GPS2IP Lite* works too) and open it. In its settings, keep the
   *Socket mode* (TCP server) on port **11123**, and switch on *Operate in background* (or keep the app open), so
   it keeps sending when the screen locks.
2. Switch on **Personal Hotspot** on the iPhone and join it from the laptop's WiFi.
3. In GPS2IP, switch it **on**. In the recorder, write **`hotspot`** under **GPS** (it means
   `tcp:172.20.10.1:11123`: an iPhone always has that address on its own hotspot) and press **Test**: the status
   line shows the position, or says what to check.
4. **On a Mac, the first time:** macOS lets an app reach devices on the local network only when allowed. If *Test*
   says *cannot reach 172.20.10.1 (No route to host)* although the Mac is on the hotspot, open **System Settings ▸
   Privacy & Security ▸ Local Network** and switch on the app that runs Nervus (*Terminal*, *iTerm*, *Visual Studio
   Code*, or *Nervus*), then quit and start it again.

A recording starts also when the phone is not ready yet: the status line says what is wrong (*GPS: … (trying
again)*), and the position comes as soon as the phone answers. *GPS: no position yet* means connected but no fix
(outdoors, a few seconds); *the GPS link dropped: connecting again…* that the phone stopped sending for a moment.
Nervus connects again by itself, and the samples in between have no position. Another network: `tcp:<the phone's address>:11123`
(GPS2IP shows it). If the app sends to the laptop instead (GPS2IP's *UDP push* to the laptop's address), write
`udp:11123`. The position stays in the recording file: share recordings with care.

**Nothing is lost.** Every recording is also written, sample by sample, to a CSV file in
`Documents/Nervus/recordings` (the status names it), so a crash or a flat battery in the adapter keeps the drive.
If the link drops during a drive (out of Bluetooth range, the adapter restarted), Nervus connects again for up to
a minute and records on, with a gap; the status says so.

**The car.** *Car…* (under the PID list) keeps the car's fuel, engine size, mass, tank and fuel price. When the car
reports no fuel rate (PID 5E; many petrol cars do not), the recording gets an estimated **fuel_rate_est** (L/h)
from the air flow (MAF), or, without a MAF sensor, from the manifold pressure, engine speed and intake
temperature with the engine size: petrol burns 14.7 g of air per g of fuel. The Data Inspector's map then shows the
fuel used and, with a price, its cost. A diesel runs lean by a varying amount, so its fuel needs the fuel rate. With the speed recorded, it also gets **wheel_power_est** (kW): the power at the wheels from the
acceleration, the mass, the drag area (Cd × frontal area) and the rolling resistance in *Car…*; on a level road
it is within some 10 %, good for comparing runs of the same car. In
computed signals: `fuel_from_maf({MAF})` and `maf_from_map({MAP}, {RPM}, {Intake temperature}, 1.4)`.



![Recording from the simulated engine ECU of examples/obd_ecu.py](images/obd-record.png)

## Codes and readiness

The **Codes & readiness** tab of the recorder reads, with one press:

- whether the car is **ready for an emissions inspection**: the warning lamp (MIL) and every emission monitor
  the engine has (catalyst, EVAP, oxygen sensors, EGR, … for a petrol engine; the particulate filter, NOx and
  boost for a diesel), complete or not since the codes were last cleared. A monitor that is not complete needs
  more driving (often a cold start, a steady motorway stretch and a stop), for example after a battery change;
- the **trouble codes**, stored, pending and permanent, each with its meaning (*P0302: Cylinder 2 misfire
  detected*; manufacturer codes are named as such);
- the **freeze frame**: the engine speed, load, temperatures, fuel trims and speed when the code was set, and
  which code set it;
- the VIN.

With headers shown by the adapter, Nervus also asks **which ECUs answer** (the engine at 7E8, the gearbox at 7E9,
a hybrid system …) and lists each one's codes. The car's **on-board test results** (mode 06, CAN cars) come
last: every test the engine ran, its value and limits and whether it passed, failed ones first, with the
**misfire counts per cylinder** (the last drive, and the average of the last ten). Cars from before CAN (about
1996-2007) give their **oxygen sensor tests** instead (mode 05): the threshold voltages and switch times of
each sensor; one that switches quickly (well under a tenth of a second) is healthy.

**Report (PDF)…** saves it all, for example before buying a used car or going to the inspection. **Clear
codes…** (mode 04) clears the stored and pending codes and the freeze frame, after a warning: it also resets the
readiness monitors, so the car is *not ready* for an inspection until it has been driven enough again (often
several days). Clear after a repair, not before an inspection.

![The codes and readiness of a simulated car with a misfire on cylinder 2](images/obd-codes.png)

## Manufacturer PIDs

The standard PIDs stop at what emissions law asks for. The gear, the oil temperature, the battery's state of
charge, the soot in the particulate filter and much more are only in the makers' own data, read with **mode 22**
(*read data by identifier*: `22 1310`) or **mode 21** (older cars), often from one ECU: the gearbox at `7E1`
rather than the engine at `7E0`. Apps such as Torque and Car Scanner define them by the request, the ECU and a
formula over the answer's bytes, and so does Nervus.

**Manufacturer PIDs…** (under the PID list) opens the editor: one row per value.

| Column | Example | Meaning |
|---|---|---|
| Name | `oil_temp` | the signal's name in the recording (and in trigger conditions) |
| Request | `22 1310` | mode and identifier, in hex |
| ECU (header) | `7E0` | the CAN identifier the request goes to; empty: every emissions ECU (7DF) |
| Formula | `A-40`, `(A*256+B)/10`, `signed(A)`, `{A:7}` | the value from the answer's data bytes `A`, `B`, `C`, … |
| Unit, Min, Max | `°C`, `-40`, `160` | for the plots and the dashboard |

**Import…** reads a Torque custom PID file (`.csv`, as Torque exports it and many shared lists come) or a
Nervus PID list (`.nervpid`); **Export…** writes either. **Test** reads the selected row once from the
connected car: *no answer* means that ECU does not have that identifier, or the header is wrong. The PIDs are
listed after the standard ones (in the accent colour), are ticked and recorded like them, and are kept for the
next time. A formula is never run as code: only numbers, the byte names, arithmetic, comparisons and the functions
`signed`, `signed16`, `bit`, `abs`, `min`, `max` and `round` are allowed.

![The manufacturer PID editor: an oil temperature from the engine and the gear from the gearbox, tested against a simulated car](images/obd-pids.png)

The identifiers and formulas differ for every make, and often for every model year: they come from forums, the
apps' shared lists or the maker's documentation. Check a value against what the car shows (the oil temperature
gauge, the gear indicator) before trusting it. Reading them is a read request like the standard PIDs; Nervus
does not send writing or coding requests.

From the command line: `uv run python -m nervus.obd record --port … --custom my_car.nervpid --pids rpm,oil_temp,gear`.
In Python, `record(elm, ["rpm", "oil_temp"], 60, custom=load_pids("my_car.nervpid"))` (see
`nervus.obd_custom`).

## Finding manufacturer PIDs: the PID finder

When nobody has published your car's manufacturer PIDs, Nervus can find them with only your OBD adapter.
**Car profile ▾ ▸ Find manufacturer PIDs…** (connected to the car) does it in three steps:

1. **Scan** (parked, ignition on or engine running): choose the **ECU** (`7E0` the engine, `7E1` the gearbox …),
   the **service** (`22` for most cars since about 2008, `21` for older Hyundai, Kia and others) and the
   **identifiers** to ask for (the common ranges take a few minutes over Bluetooth, the wide ones half an hour or
   more, or type your own: `0100-01FF, 1310`). Nervus asks for each and lists those the ECU answers. Only these
   two *read* services are sent: nothing that changes the car.
2. **Discovery drive**: press *Start*, then drive, idle, let the engine warm up, use the gears; Nervus reads the
   answers again and again, beside the standard values the car reports (engine speed, coolant temperature,
   boost …). For something you can switch (the A/C, the lights, a gear), press **Mark an action…** and
   follow the countdown: nothing while it says *Don't touch anything*, then do it while it says *Listening*; with a
   warm engine, standing still. (5 and 5 seconds; change them in Preferences.)
3. **Match**: every byte and pair of bytes of every answer is compared with every standard value. An answer whose
   byte follows the coolant temperature exactly is a coolant temperature, and Nervus writes its formula (`B-40`,
   `(A*256+B)*0.25`, with the scales ECUs use). **R²** says how closely (1: exactly). **Find changes** lists the
   bits that changed only in the action stretch: a switch or a gear.
   The last drive is kept by itself (**Open drive…** finds it again, also after a restart); **Save drive…** keeps
   one under another name, to match again later.

Tick the ones to keep, give them names (`oil_temp`, `gear`), and **Add the kept ones to my PIDs**, or **Save to a
car profile…**. A value that matches the standard one is useful as a check, and often comes with neighbours that
are new (the byte next to the coolant temperature is often the oil temperature: check it on the dashboard). Values
that follow nothing standard (DPF soot, the gear) are found with *Find changes* and by watching them while you
know what the car does. Check every value against the car before trusting it.

In Python: `nervus.pid_discovery` (`scan`, `record_drive`, `match`, `changes`).

## Car profiles

A **car profile** (`.nervcar`) keeps everything known about reading one car in one file: its manufacturer PIDs
(for asking), its CAN messages as a DBC (for listening), the car itself (**Car…**: fuel, engine size, mass, fuel
price), and where each value came from. **Car profile ▾ ▸ Open a car profile…** uses its PIDs and car; **Save as
a car profile…** writes them (into an existing profile, keeping its CAN messages). The PID finder and the CAN
Monitor's Reverse tab add to it, and the CAN Monitor's **DBC file…** opens it to decode the car's messages. Make
one per car (`kia_ceed_crdi_2016.nervcar`) and let it grow; profiles of one make can be merged. It is a JSON text
file, with no VIN or recording in it, so it can be shared.

In Python: `nervus.car_file.CarFile`.

## Logs from scanner apps and CAN loggers

Already have a log? **Tools → Open Vehicle Log…** (or *Load…* in the Data Inspector) opens it as a run in the
Data Inspector, next to your simulations. Nervus reads:

| Log | From | How it looks |
|---|---|---|
| CSV, one column per value | Torque, OBD Fusion, OBDLink, FORScan, ScanMaster, Nervus's own export, most loggers | `Device Time,Engine RPM(rpm),Speed (OBD)(km/h)` |
| CSV, one row per sample | Car Scanner (CSV #1, vertical: the best of its exports) | `"SECONDS";"PID";"VALUE";"UNITS"` |
| CSV, one column per value | Car Scanner (CSV #2 and #3, horizontal) | `time,"Motor RPM (rpm)","Kylvätsketemperatur (℃)"` |
| CAN log with a DBC file | CAN loggers, CANalyzer, PCAN-View, SavvyCAN, candump; trucks (J1939) | `.asc`, `.blf`, `.trc`, `.log` |
| CAN log without a DBC file | a CAN log of a scan tool talking to the car | the OBD-II answers (0x7E8 to 0x7EF) |

For CSV files, Nervus finds the header (lines above it, such as the vehicle name, are skipped), the separator
(`,`, `;` or tab), a decimal comma, and the unit in the column name (`Engine RPM(rpm)` or `Fuel rate [l/h]`
becomes the value *Engine RPM* in rpm). The time column is the first one called *time*, *seconds*,
*timestamp* and the like, in seconds (milliseconds if its name or unit says *ms*), or as dates and clock times,
counted from the first line (Car Scanner's time of day in seconds too). Empty cells and `-` (a value that was
not read that time) are filled in from the samples around them; text columns are left out.

For a CAN log, Nervus asks for a **DBC file** and decodes every signal of every message in it. A truck's
J1939 messages are matched by their parameter group, whichever controller sent them, so one J1939 DBC file
fits any truck. Cancel the DBC question to decode only the OBD-II answers in the log, with the PIDs Nervus
knows.

Every value has its own time stamps (a scanner reads one PID after the other); Nervus puts them on the time
stamps of the value with the most samples, linearly interpolated. The units are shown in the plot.

![A scanner app's log (examples/data/obd_scanner_log.csv) in the Data Inspector](images/vehicle-log.png)

In Python:

```python
from nervus.logs import log_channels, read_log

log_channels("examples/data/obd_scanner_log.csv")  # {'Engine RPM': 'rpm', 'Speed (OBD)': 'km/h', ...}
rec = read_log("examples/data/obd_scanner_log.csv", ["Engine RPM"], raster=0.1)
truck = read_log("truck.blf", dbc="j1939.dbc")
FromWorkspace(time=rec.t, data=rec["Engine RPM"])  # drive a model with the recorded engine speed
```

## Trouble codes, freeze frame and VIN

```bash
uv run python -m nervus.obd dtc --port /dev/tty.usbserial-1110
```

```text
VIN: WVWZZZ1KZAW000001
stored trouble codes: 2
  P0133  O2 sensor slow response (bank 1 sensor 1)
  P0300  Random/multiple cylinder misfire detected
pending trouble codes: none
permanent trouble codes: none
freeze frame: rpm=1726, speed=50, coolant_temp=83, engine_load=40.4
```

| Kind | OBD mode | Meaning |
|---|---|---|
| stored | 03 | Confirmed faults; these switch on the check-engine lamp (MIL) |
| pending | 07 | Seen in the current or last drive cycle, not yet confirmed |
| permanent | 0A | Stay until the ECU itself sees the fault is gone; a tool cannot clear them |
| freeze frame | 02 | Snapshot of live values when the first code was stored |

A code such as **P0133** reads as: letter = system (**P**owertrain, **C**hassis, **B**ody, network **U**),
first digit 0/2 = generic SAE code (1/3 = manufacturer specific), then the subsystem (1 = air/fuel metering,
3 = ignition/misfire, 4 = emissions, ...) and the fault number. Nervus knows the descriptions of common generic
codes; look up others in the SAE J2012 list or your car's service information.

Clearing the codes (mode 04: *Clear codes…* in the recorder, or `elm.clear_codes()`) also resets the readiness
monitors that an emissions inspection checks, so clear them once the cause is fixed, not before an inspection.

In Python: `elm.trouble_codes("stored")`, `elm.freeze_frame(PIDS["rpm"])`, `elm.vin()`.

!!! tip "More than OBD-II"
    OBD-II shows the codes the law requires, of the engine ECU. The manufacturers' testers use **UDS**: every
    ECU's codes with their full status, its identification, data, routines, and flashing. See
    [Diagnostics over UDS](uds.md) and **Tools ▸ Diagnostics (UDS)…**.

## Trouble codes in your own models

The **Diagnostic Monitor** block (Library → Diagnostics) is the ECU side of a trouble code: it turns the raw
result of a monitor (e.g. `misfire_rate > limit`) into a debounced DTC, the way the diagnostic event manager of
an engine ECU does:

1. **Debouncing**: a counter goes up by *fail_step* for each failed sample and down by *pass_step* for each
   passed one. At +*threshold* the test has failed, at −*threshold* it has passed; short glitches do nothing.
2. **Pending**: the first failure makes the code pending immediately.
3. **Confirmed and MIL**: after *confirm_cycles* operation cycles in a row with a failure (2: OBD's two-trip
   detection) the code is confirmed and the MIL (check-engine lamp) comes on.
4. **Healing**: after *heal_cycles* passed cycles in a row the MIL goes off; the code stays stored as confirmed.
5. **Readiness**: the *ready* output is 1 once the monitor has completed (passed or failed) since the codes were
   last cleared, which is what an inspection checks; clearing the codes (the optional *clear* input, like
   mode 04) sets it back to "not complete".

![A misfire monitor over four operation cycles](images/blocks/diagnostic_monitor.png)

The optional *enable* input holds the test while its conditions are not met (e.g. only with a warm engine),
and a rising edge on the optional *cycle* input starts a new operation cycle (key on). The *status* output is
the UDS DTC status byte (ISO 14229), the same bits a scan tool shows. The block generates C code, so the
diagnostic logic can run in the ECU code and be tested back to back like the rest of the model.

## A simulated car: test diagnostic tools without a vehicle

`nervus.obd_sim.SimulatedEcu` answers OBD requests like a car's engine ECU: live data (mode 01, including
PID 01 with the MIL and the number of codes), stored, pending and permanent codes (03, 07, 0A), clearing
(04) and the VIN (09). It speaks the **ELM327** text protocol, so the Nervus client works with it directly:

```python
from nervus.obd import PIDS, Elm327
from nervus.obd_sim import SimulatedEcu

car = SimulatedEcu({"rpm": 2175, "coolant_temp": 88}, {"P0302": 0x8C}, vin="WVWZZZ1KZAW123456")
elm = Elm327(car)  # instead of a serial port
elm.initialize()
elm.read(PIDS["rpm"])
elm.trouble_codes()
elm.vin()
```

In a model, the **OBD Responder** block (Library → Diagnostics) publishes model signals as PIDs and the status
of Diagnostic Monitors as trouble codes while the simulation runs. When a tool clears the codes, its *clear*
output resets the monitors in the model. `examples/obd_ecu.py` is an engine ECU with a misfire monitor
(P0302: pending in the first key cycle, MIL in the second) and a lean monitor. Run it in real time, and
connect any OBD program to the serial port it prints (a pseudo-terminal, on macOS and Linux):

```bash
uv run python -m nervus.obd simulate examples/obd_ecu.nervus
#   ECU 'ecu': ELM327 on /dev/ttys007
uv run python -m nervus.obd dtc --port /dev/ttys007        # in another terminal
```

With `--tcp 35000` the simulated ECU also answers like a **WiFi adapter** on that port (on Windows too), so the
WiFi path can be tried without a car: `uv run python -m nervus.obd dtc --wifi 127.0.0.1:35000`, or *ELM327:
WiFi* with the address `127.0.0.1:35000` in the editor.

## OBD over CAN, without an ELM327

Cars since about 2008 use CAN for OBD-II (ISO 15765-4: 11-bit identifiers, 500 kbit/s). A request goes to the
functional address 0x7DF and the engine ECU answers from 0x7E8. Answers longer than 7 bytes (the VIN, many
codes) are split by **ISO-TP**: a first frame, a flow-control frame from the tool, then consecutive frames.
With a CAN interface supported by `python-can` (PEAK, Kvaser, Vector, SocketCAN on Linux) Nervus talks to the
car directly:

```bash
uv run python -m nervus.obd dtc --can-interface socketcan --can-channel can0
uv run python -m nervus.obd record --can-interface pcan --can-channel PCAN_USBBUS1 --pids rpm,speed
```

```python
from nervus.obd_can import CanObd

obd = CanObd(interface="socketcan", channel="can0")
obd.initialize()
obd.read(PIDS["rpm"])
obd.vin()
```

The simulated ECU answers on CAN too (`--can-interface virtual --can-channel test` with `simulate`, or
`nervus.obd_can.serve_can`), which is how the CAN client is tested without hardware.

## How a PID is decoded

The adapter sends a request such as `010C` (mode 01, PID 0x0C = engine speed). The car answers with
`41 0C A B`, where *A* and *B* are data bytes. Each PID has a formula, for example:

$$ n_{\text{engine}} = \frac{256\,A + B}{4}\ \text{rpm}, \qquad T_{\text{coolant}} = A - 40\ \text{°C} $$

| Name | PID | Unit | Formula |
|---|---|---|---|
| `engine_load` | 04 | % | A·100/255 |
| `coolant_temp` | 05 | °C | A − 40 |
| `stft_b1`, `ltft_b1` | 06, 07 | % | (A − 128)·100/128 |
| `map` | 0B | kPa | A |
| `rpm` | 0C | rpm | (256A + B)/4 |
| `speed` | 0D | km/h | A |
| `timing_advance` | 0E | ° | A/2 − 64 |
| `intake_temp` | 0F | °C | A − 40 |
| `maf` | 10 | g/s | (256A + B)/100 |
| `throttle` | 11 | % | A·100/255 |
| `o2_b1s1` | 14 | V | A/200 |
| `run_time` | 1F | s | 256A + B |
| `fuel_level` | 2F | % | A·100/255 |
| `baro` | 33 | kPa | A |
| `module_voltage` | 42 | V | (256A + B)/1000 |
| `lambda_cmd` | 44 | – | 2(256A + B)/65536 |
| `ambient_temp` | 46 | °C | A − 40 |
| `pedal_d` | 49 | % | A·100/255 |
| `oil_temp` | 5C | °C | A − 40 |
| `fuel_rate` | 5E | L/h | (256A + B)/20 |

These are some of them: Nervus decodes every standard value with a physical meaning, some 150
(`uv run python -m nervus.obd pids` lists them all). Some PIDs hold several values: `70` the boost target and the
actual boost, `78` four exhaust temperatures; they are listed and recorded as values of their own, and asked for
once. Diesel examples:

| Name | PID | Unit | Formula |
|---|---|---|---|
| `fuel_rail_pressure` | 23 | kPa | 10(256A + B) |
| `egr_cmd`, `egr_error` | 2C, 2D | % | A·100/255, (A − 128)·100/128 |
| `torque_demand`, `torque_actual` | 61, 62 | % | A − 125 |
| `boost_cmd`, `boost` | 70 | kPa | (256B + C)/32, (256D + E)/32 |
| `vgt_cmd`, `vgt` | 71 | % | B·100/255, C·100/255 |
| `egt_b1s1` … `egt_b1s4` | 78 | °C | (256B + C)/10 − 40, … |
| `dpf_dp_b1` | 7A | kPa | (256B + C)/100 |
| `dpf_temp_in_b1`, `dpf_temp_out_b1` | 7C | °C | (256B + C)/10 − 40, … |

Not every car reports every PID; `supported` asks the car which ones it has, and the recorder lists only those.

### Sensors, and a value that looks wrong

A PID of several values starts with a byte that says which sensors the car has (bit 0 the first value, bit 1 the
second …). A value whose bit is not set stays empty instead of showing a made-up number. Some cars, Kia and Hyundai
among them, answer such a PID shorter than the standard says: the support byte, then only the sensors that are
there. Nervus reads both, and asks these PIDs one at a time: in a request of several PIDs, a short answer would make
the next PID's number be read as data (before 0.3.12 this gave constant nonsense such as a boost of 912 kPa).

Many cars also announce PIDs of sensors they do not have and answer them with only a support byte of 0
(`41 70 00`: no boost sensor). **Connect** asks each of these once and hides the values that come back empty; the
status line says how many. A 2016 Kia Ceed diesel announces some 30 and answers all but two empty: the MAF and the
DPF differential pressure, which it sends with a support byte of 0 all the same (`41 7A 00 00 BE`: 1.9 kPa). Nervus
reads such data in order. Its boost and exhaust temperatures are not in standard OBD at all: they are manufacturer
PIDs, for the [PID finder](#finding-manufacturer-pids-the-pid-finder).

When a value still looks wrong, connect, then **Car profile ▾ ▸ Copy the car's answers**: Nervus asks for every
value the car reports, each alone, and copies the adapter's replies as text (`0170 -> 41 70 03 0C 80 0D 00`).
Paste them into a message or an issue to find out what the car really sends. They hold only live values: no VIN,
no position.

## In Python

```python
from nervus.core import Signal
from nervus.obd import Elm327, SerialTransport, record

elm = Elm327(SerialTransport("/dev/tty.usbserial-1110"))
elm.initialize()
drive = record(elm, ["rpm", "throttle"], duration=60)
drive.save("drive.nervres")

rpm_input = Signal(drive.t, drive["rpm"], "linear")  # use as a test-case input
```

Over an ELM327 each PID takes roughly 30–100 ms, so polling 4 PIDs gives a few samples per second; an OBDLink,
several PIDs per request, or a CAN interface ([above](#obd-over-can-without-an-elm327)) is faster.
