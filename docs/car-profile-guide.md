# Your car's profile: getting more values out of your car

A scanner app such as Car Scanner shows more values from a car than a plain OBD-II tool, because it knows the car
maker's own values too. This page explains where values come from, what Nervus does with each kind, and a plan to
build your own car's **profile** step by step, in a few sessions in the car. Come back to it when you forget: it is
in the help (search for *car profile*, *PID finder* or *asking and listening*).

## Three ways to get values out of a car

| | How | Which values | What Nervus needs | Kept in |
|---|---|---|---|---|
| **1. Standard OBD-II values** | *asking*: the recorder asks the engine ECU by number (`01 0C`), it answers | some 150 values the law defines: engine speed, boost, fuel rail pressure, exhaust and DPF temperatures, torque … | nothing: Nervus knows them all, and after **Connect** lists those your car reports | built in |
| **2. The maker's own values** | *asking*, with the maker's numbers (`22 1310`) | the gear, oil temperature, DPF soot, battery charge … | the request, ECU and formula of each: from a shared list, by watching another app ask, or with the **PID finder** | the car profile (`.nervcar`) |
| **3. Sniffing** | *listening*: the ECUs talk to each other all the time, nobody asks | the brake switch, steering angle, each wheel's speed, buttons … | to work out which bits are what, by doing things in the car and watching | the car profile (as a DBC) |

**Asking** is like asking at a reception desk: you get answers only to questions you know how to ask. The standard
questions (1) are public, so Nervus has them all; the maker's (2) are not, so someone has to find them. **Listening**
(3) is like overhearing the conversations in the corridor: nothing is numbered for you, but you hear things nobody
would answer at the desk. It works only if the car lets its own traffic through to the OBD port.

Sniffing can find values that are not in OBD at all, but for *more values in the recorder*, 1 and 2 give the most.

## What Nervus has for this

- **Every standard OBD-II value**: the recorder knows some 150 (it knew 21 before 0.3.11). After **Connect**, the
  list shows only those your car reports, with a search field. A 2016 diesel typically reports 25–40 of them.
- **The PID finder** (OBD recorder ▸ **Car profile ▾ ▸ Find manufacturer PIDs…**): finds the maker's own values
  with only your OBD adapter, in three steps. **Scan** asks one ECU for every identifier in some ranges (read
  requests only) and lists those that answer. The **discovery drive** reads them again and again beside the standard
  values. **Match** compares every byte of every answer with the standard values and suggests a formula (`B-40`,
  `(A*256+B)*0.25`); **Find changes** finds the bits a switch or the gear changes.
- **Car profiles** (`.nervcar`): one file per car with its manufacturer PIDs, its CAN messages (a DBC), the car
  itself (fuel, engine size, mass, fuel price) and where each value came from. The OBD recorder opens and saves
  them, the PID finder and the CAN Monitor's Reverse tab add to them, the CAN Monitor decodes with them. No VIN and
  no recording is ever in one, so it can be shared.
- **The CAN Monitor and its sniffing tutorial** for the third way: **Find…** finds the adapter, **Auto** finds the
  bus speed, **Ask the car** gives the Reverse tab values to match with only one adapter, and the practice car
  teaches it all before the real one ([the tutorial](tutorials/can-sniffing.md)).

## The plan: building your car's profile

Four sessions, each 15–45 minutes. Do them in order; each one tells you something the next one uses. The car stays
parked unless the step says *drive*. Everything here only *reads* from the car.

### Session 1: what the car reports by itself (15 minutes, a short drive)

1. Update Nervus (`git pull`, or the newest release), plug in the adapter, ignition on.
2. **Tools ▸ Record from OBD-II…**, choose the adapter, **Connect**. The status line says how many standard values
   the car reports: note the number.
3. Tick the interesting ones (search *boost*, *rail*, *egt*, *dpf*, *torque*, *egr*) and record a 10–15 minute
   drive.
4. **Car…**: set the fuel (diesel), the engine size (1.6) and the mass, then **Car profile ▾ ▸ Save as a car
   profile…**: `kia_ceed_crdi_2016.nervcar`. This is the profile everything else goes into.

### Session 2: which identifiers the ECUs answer (30–45 minutes, parked)

1. Connected as above, engine running (or ignition on). **Car profile ▾ ▸ Find manufacturer PIDs…**.
2. ECU `7E0 engine`, service **22**, the common ranges, **1. Scan**. It takes a few minutes; the list fills with the
   identifiers that answer. If none answer, use service **21** (older Kias): `00-FF`.
3. The same for `7E1 gearbox` (the gear, the gearbox oil temperature are often there).
4. Keep the window open for session 3, or note what was found (the scan's list can be copied).

### Session 3: what the answers are (30 minutes, a drive from cold)

Best started with a **cold engine**, so the temperatures change a lot.

1. In the PID finder, after the scan: **2. Start the discovery drive**. Idle a minute, drive in town and on a
   faster road, use every gear, let the engine warm up fully.
2. For things you can switch, stop somewhere safe with a warm engine and press **Mark an action…**: it
   counts down 5 seconds of *Don't touch anything*, then 5 seconds of *Listening*, in which you do one thing (A/C on,
   lights on, a gear change in an automatic). One thing each time. (The times can be changed in Preferences.)
3. Stop the drive, **3. Match**. Each suggestion says which bytes follow which standard value, its formula and its R²
   (1 is exact; *when steady* means a fast value, compared at the moments it held still). Only the best match of
   each standard value is ticked: keep it that way, five coolant temperatures help nobody. **Find changes** lists
   the bits of your action: with more than ten or so identifiers, set the action time to 10 seconds in
   Preferences first, so each is read a few times in it. The drive is kept by itself: if the window closes
   or Nervus stops, **Open drive…** brings it back (no car needed); **Save drive…** keeps one under a name of your
   own. A drive holds the raw answers, which can include the VIN: keep it to yourself and share the car profile.
4. Tick the ones to keep, give them names (`oil_temp`, `gear`, `boost_target_kia` …), **Save to a car profile…**
   (the same `kia_ceed_crdi_2016.nervcar`).
5. Check what you kept against the car: the coolant or oil temperature on the dashboard, the gear you are in.

A match with a standard value is a check that the method works and often points at new values next to it (the
byte beside the coolant temperature is often the oil temperature). Values that follow nothing standard (DPF soot,
regeneration status) take patience: watch them on a drive when you know what the car does (after a regeneration
the soot drops).

### Session 4: listening (30 minutes, parked)

1. First the **practice car**: the [CAN sniffing tutorial](tutorials/can-sniffing.md), to learn the CAN Monitor.
2. Then the real car: **Tools ▸ CAN Monitor…**, interface `elm327`, **Find…** for the adapter, bit rate **Auto**,
   **Connect**. Look at the Monitor: **many identifiers** means your car's own traffic reaches the OBD port and
   sniffing works; **only 7DF and 7E8** means a gateway keeps it out (then skip this session).
3. If there is traffic: the Reverse tab, **Mark an action…** for each thing (brake, lights,
   steering), **Keep as a signal…**, **Add to a car profile…** into the same file.

## What to send to work on it together

After a session, the **car profile** (`kia_ceed_crdi_2016.nervcar`) is enough: it holds what was found and where it
came from, and nothing private (no VIN, no recording, no position). Together we can then decide what the
unexplained identifiers are, test formulas, and fill the profile in. The same works later for other makes, trucks
and semi trucks (J1939 uses its own standard messages, which the CAN Monitor already names).

## Safety

Everything above only reads: the PID finder sends only *read data* requests (services 22 and 21), the CAN Monitor
listens. Do the scans parked, **Mark an action…** standing still, and let someone else drive when you watch
values. Nothing in Nervus writes to the car from these windows.

## Read more

[OBD-II live data](obd.md) (the recorder, manufacturer PIDs, the PID finder, car profiles) ·
[CAN communication](can.md) (the CAN Monitor and the Reverse tab) · [Glossary](glossary.md).
