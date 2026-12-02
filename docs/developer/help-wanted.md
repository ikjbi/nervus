# Help wanted

Things where Nervus needs something only a user can provide.

## Stateflow sample models (needs MATLAB)

The [Stateflow import](../coming-from-simulink.md#stateflow-charts) is tested with two models made in MATLAB R2025b
(thank you!). More samples from other releases, or charts that use what the samples do not, make it better. If you
have MATLAB with Simulink and Stateflow:

1. In MATLAB, go to the folder `scripts/matlab` of the Nervus repository (`cd <the nervus folder>/scripts/matlab`).
2. Run `make_stateflow_samples`. It builds two small models (a lamp with three states; a gearbox with states
   inside states, parallel states, timers and a junction), simulates them, and saves both models and Simulink's
   results in a new folder, `stateflow_samples`.
3. Open a pull request with that folder, or attach it as a zip file to an
   [issue](https://github.com/ikjbi/nervus/issues).

If the script stops with an error, report the error message (releases differ in small ways). The
[README in scripts/matlab](https://github.com/ikjbi/nervus/blob/main/scripts/matlab/README.md) also explains how to
build the lamp model by hand.

## A drive with your OBD-II adapter

Nervus's OBD-II side is tested against a simulated car; a real adapter in a real car is what it needs most. About
half an hour, with the car parked for the first steps and a short drive for the last. Update first
(`git pull`, then `uv sync --all-extras`), and close the adapter's phone app: an adapter talks to one device at a
time.

**1. The hardware check (car parked, ignition on or engine running).**

```bash
uv run python -m nervus.obd scan                       # Bluetooth LE adapters nearby; note your adapter's name
uv run python -m nervus.hwcheck obd --ble <name>       # or --port /dev/cu.<adapter> (classic Bluetooth, USB),
                                                       # or --wifi (join the adapter's WiFi first)
```

It writes `hwcheck-<date>.md`. The report leaves out the VIN and the trouble codes; send it as it is. If the scan
does not find the adapter, or the check stops at *Open the link*, note what it says (and whether the adapter is
Bluetooth LE, classic Bluetooth or WiFi, and its make).

**2. The recorder (car parked).** `uv run nervus` ▸ *Tools ▸ Record from OBD-II…*:

- choose the source and **Connect**: how long did it take? How many PIDs does it report?
- **Codes & readiness ▸ Read codes and readiness**: does the result look right (the warning lamp as on the
  dashboard, the monitors)? A screenshot helps; cover the VIN.
- tick a few PIDs, **Record** for 30 s with the engine idling, **Stop**: the status line says how often each value
  was read (*rpm 4.1/s, …*). Copy that line.

**3. A short drive (someone else drives, or record and look afterwards).** Record with the **Dashboard** tab
open; try a trigger such as `speed > 30`. Afterwards, *Open in Data Inspector*, then the **Map** (only if your
logs have GPS) and **Table**. Note anything that looked wrong, froze or was slow. The drive is also in
`Documents/Nervus/recordings` as a CSV file: keep it, it has no position in it.

**4. If the link dropped** during the drive (out of range, the adapter restarted): did the status say
*reconnecting* and did the recording go on?

**5. Optional: manufacturer PIDs.** If you have a Torque PID list for your car, import it under *Manufacturer
PIDs…* and press **Test** on a few rows; note which answer.

**Optional: a route.** If your phone has an NMEA app (GPS2IP, Share GPS), put its `tcp:address:port` under
**GPS** in the recorder: the drive then shows on the map.

**6. Optional: the OBD port's CAN.** With the car on, `uv run python -m nervus.hwcheck can --interface elm327
--channel ble:<name>` (or a serial port) listens for 5 s through the adapter; then *Tools ▸ CAN Monitor…*,
interface **elm327**, to watch it. Does it see frames beyond the diagnostic answers (7E8)? Does it say *BUFFER
FULL*?

Send the report from step 1 and your notes (an issue, or in the chat). Do not send the VIN or the trouble codes
unless you want to; nothing else in these steps identifies the car.

## Logs from your scanner app

Nervus reads [logs from OBD-II scanner apps and CAN loggers](../obd.md#logs-from-scanner-apps-and-can-loggers).
If a log from your app does not open, attach a short piece of it to an issue (remove the GPS columns if you
like).

## A test on your hardware

Once the [development-board targets](../roadmap.md) are out: try them on your board and report what happens. See
[Hardware](../hardware.md) for what to buy.
