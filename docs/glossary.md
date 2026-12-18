# Glossary

What the words in Nervus mean, in a few lines each, and where they are used. Searching the help for one of
them shows its explanation here first.

## A2L file

The description of an ECU's memory for a calibration tool (ASAM MCD-2 MC): which variables can be measured, which
values, curves and maps can be calibrated, where they are in memory and how raw numbers convert to physical units.
Nervus reads them in the [Calibration window](calibration.md) and writes them for generated code.

## Alive counter

A number in a CAN message that counts up by one in every frame (0, 1, 2 … 15, 0 …), so the receivers can tell
the sender is alive and no frame was lost or repeated. In the CAN Monitor it is a byte (or half a byte) that
changes in every frame, also when nothing happens in the car.

## Anti-windup

What keeps a controller's integral term from growing ("winding up") while its output is at a limit, which would
make it overshoot when the limit is left. *clamping* stops integrating at the limit. A parameter of the PID
Controller blocks; the first tutorial shows why it matters.

## ASC, BLF, TRC, candump

File formats of CAN logs: ASC (Vector, text), BLF (Vector, binary), TRC (PEAK), candump (Linux). Each holds every
frame with its time. The CAN Monitor records them (**● Record…**), and **Tools ▸ Open Vehicle Log** opens them
in the Data Inspector, decoded with a DBC file.

## Bus

One line in a model that carries several named signals, as one cable carries many wires. A Bus Creator makes
it, a Bus Selector takes signals out by name ([Buses](subsystems.md#buses-many-signals-on-one-line)). Not the same as a CAN bus, the network.

## Bit rate

How fast a bus sends its bits, in bits per second: CAN in cars runs at **500 kbit/s** (500 000 bit/s; the OBD
port of almost every car since 2008), trucks and machines (J1939) at 250 kbit/s, some body buses at 125 kbit/s.
Every node on a bus must use the same bit rate; a wrong one gives no frames, only error frames. With an OBD
adapter, the CAN Monitor's *Auto* asks the car. Also called *bitrate* or *baud rate*.

## Bus load

How much of the time a bus is busy sending, in percent. Above about 70 % the low-priority messages start to wait.
The CAN Monitor's status line shows it (an estimate without the stuff bits).

## Asking and listening

The two ways to get values from a car. *Asking*: a tool sends a question (an OBD-II PID, a manufacturer PID) and
an ECU answers, as the OBD recorder does. *Listening* (sniffing): the tool only hears what the ECUs send each other,
as the CAN Monitor does. See [where the values come from](obd.md#where-the-values-come-from-asking-and-listening).

## Byte order (Intel, Motorola)

How a number longer than one byte is laid out in a message. **Intel** (little endian): the low byte first.
**Motorola** (big endian): the high byte first. Engine speed in bytes 1 and 2 as `1F 40` is 0x1F40 = 8000 in
Motorola order, 0x401F in Intel. A DBC file says which, for each signal.

## Car profile

Everything known about one car (or one make, one truck) in one file (`.nervcar`): the manufacturer PIDs to *ask*
for, the CAN messages found by *listening* (a DBC), the car's fuel, engine size and mass, and where each value came
from; it grows as more are found. See [car profiles](obd.md#car-profiles) and the plan for [building
yours](car-profile-guide.md).

## Calibration history

Every change of an ECU's calibration with who made it, when, from what to what and why, kept per A2L file; the
Calibration window's **History…** shows it and can go back to before a change. See [the history of
changes](calibration.md#the-history-of-changes).

## CAN

*Controller Area Network*: the bus most ECUs in a car use to talk to each other. Every message (a **frame**) has an
**identifier** and up to 8 data bytes; any ECU can send, and when two send at once the lower identifier wins
(it has priority). A car has several CAN buses (powertrain, chassis, body …). See [CAN communication](can.md).

## CAN FD

*CAN with Flexible Data rate*: up to 64 data bytes per frame, and the data part sent faster (often 2 Mbit/s) than
the identifier. Newer cars use it alongside classic CAN. Tick **CAN FD** in the CAN Monitor for an interface and a
bus that use it.

## CAN Monitor

The window that shows a real CAN bus live (**Tools ▸ CAN Monitor…**): every message, its bytes and cycle time,
decoded with a DBC file, plotted, sent and recorded, and the Reverse tab for finding a car's messages. See [CAN
communication](can.md) and the [CAN sniffing tutorial](tutorials/can-sniffing.md).

## Channel

Which connection of an interface to use: `can0` (Linux SocketCAN), `PCAN_USBBUS1` (PEAK), `0` (Kvaser, Vector), a
serial port, or for an OBD adapter `ble:vLinker` (Bluetooth LE), a serial port or `wifi:192.168.0.10:35000`. In
the CAN Monitor, **Find…** lists them.

## Checksum (CRC)

A number computed from a message's other bytes and sent with it, so the receiver can tell the message is intact.
Safety-related messages carry one with an alive counter (E2E protection).

## Connect

Opens the chosen interface and starts listening (the CAN Monitor) or talking (the OBD recorder, the Diagnostics
and Calibration windows).

## Count

In the CAN Monitor: how many frames of a message have come since **Connect** (or **Clear**).

## Cycle time

How often a message is sent: every 10 ms (100 times a second) for engine speed, 100 ms or 1 s for slow values. The
CAN Monitor's **Cycle [ms]** column. A message whose cycle time varies is sent on events instead.

## Dashboard

Signals shown as gauges, bars, numbers and lamps, live. In the CAN Monitor and the OBD recorder (the Dashboard
tab) and the Data Inspector. See [Dashboards](dashboard.md).

## Data Inspector

The window that plots runs and logs (simulations, OBD recordings, CAN logs, MF4 files) and compares them, with
cursors, statistics, computed signals and a map. **Simulation ▸ Data Inspector** (⌘I / Ctrl+I). See [Data
Inspector](data-inspector.md).

## DBC file

A text file that describes the messages of a CAN bus: for each **identifier**, its name and length, and its
**signals**: which bits hold them, the byte order, and how the raw number converts to a physical value (factor,
offset, unit). Without one, the CAN Monitor shows raw bytes (`3E9: 12 34 10 …`); with one it shows `brake_switch
= 1`. Car makers keep theirs secret; you can build one for your car with the CAN Monitor's Reverse tab (the [CAN
sniffing tutorial](tutorials/can-sniffing.md)). **DBC file…** in the CAN Monitor loads one, **Edit DBC…** changes
it. The format is Vector's; most CAN tools read it.

## DLC

*Data Length Code*: how many data bytes a CAN frame has (0 to 8; up to 64 with CAN FD). The CAN Monitor's **DLC**
column.

## DoIP

*Diagnostics over IP*: UDS diagnostics over the car's Ethernet port instead of CAN, in newer cars (port 13400,
3496 with TLS). See [Diagnostics over UDS](uds.md).

## DTC

*Diagnostic Trouble Code*: a fault an ECU has stored, such as P0171 (system too lean). P codes are the engine and
gearbox, C chassis, B body, U the networks. Read and cleared over OBD-II or UDS. See [OBD-II](obd.md).

## ECU

*Electronic Control Unit*: a small computer in the car that controls one part of it (the engine, the gearbox, the
brakes, the doors) from its sensors, and talks to the others over CAN.

## ELM327

The chip (and its many copies) in most cheap OBD-II adapters: it turns text commands from a computer or phone into
OBD requests on the car's bus. vLinker, Veepeak, OBDLink (STN chip, compatible) and others speak its commands.
Nervus uses it for the OBD recorder and, in its *monitor* mode, as a listen-only CAN interface (interface
`elm327`).

## Error frame

A frame an ECU sends when it sees a broken frame on the bus (a wrong bit, a bad CRC). A few are normal; many mean
a wrong bit rate, a missing terminating resistor or a bad wire. Counted in the CAN Monitor's status line.

## Factor and offset

How a raw number in a message becomes a physical value: *value = raw × factor + offset*. Engine speed stored in
quarters of an rpm has factor 0.25; a temperature stored from −40 °C has offset −40. Part of every DBC signal.

## Filter

In the CAN Monitor: the identifiers to show (`7E8-7EF, 100, 18DA*`, `!200` to hide one). With an OBD adapter, one
identifier in the filter before **Connect** makes the adapter itself pass only that one, so none are lost.

## FMU, FMI

*Functional Mock-up Unit*: a model packed as a file (`.fmu`) by the FMI standard, so it runs in other tools (and
theirs in Nervus). See the [FMI tutorial](tutorials/fmi.md).

## Frame

One message as sent on the bus once: an identifier, the data bytes, and a time. A message sent every 10 ms is
100 frames a second.

## Gateway

An ECU between two buses that passes some messages from one to the other. Many newer cars have one behind the OBD
port, so only diagnostic messages reach it, not the car's own traffic.

## ID (identifier)

The number at the start of every CAN frame that says which message it is (and its priority: the lower, the
higher). 11 bits (`000`-`7FF`, written in hex) on most car buses, 29 bits (`18DAF110`) on trucks (J1939) and for
some diagnostics. The CAN Monitor's **ID** column.

## Interface

The hardware (and its driver) that connects the computer to a CAN bus: `pcan` (PEAK), `kvaser`, `vector`,
`socketcan` (Linux), `slcan` and `gs_usb` (cheap USB adapters such as CANable), `elm327` (an OBD adapter, listen
only), `virtual` (a bus inside the computer) or `practice` (Nervus's practice car). See
[Hardware](hardware.md).

## ISO-TP

*ISO 15765-2*: how messages longer than one CAN frame (a VIN, a UDS answer) are split into frames and joined
again: a first frame, consecutive frames and a flow-control frame. The CAN Monitor's trace joins them.

## J1939

The CAN protocol of trucks, buses, tractors and machines (SAE J1939): 29-bit identifiers that carry a *parameter
group* (PGN, what the message is) and the sender's address, at 250 kbit/s, with standard signals (engine speed is
EEC1) and trouble codes (DM1). Tick **J1939** in the CAN Monitor to have its messages named. Cars do not use it.

## Lambda

The air-fuel ratio compared with the ideal one for complete burning: λ = 1 is ideal (14.7 kg of air per kg of
petrol), above 1 lean (more air), below 1 rich. Petrol engines run at 1 for the catalyst; diesels always lean.
See the lambda tutorials.

## Listen only

The CAN Monitor never sends a frame, and asks the interface not to even acknowledge frames where it can. On when
the window opens; untick it only to send on a bench or with the car standing still.

## Manufacturer PID

A value a car maker adds beyond the standard OBD-II list (the gear, oil temperature, DPF soot), asked for with
the maker's own number, usually mode 22 (`22 1310`) and often from one ECU (`7E1`, the gearbox). Not published:
found in shared lists or by testing. Kept in a `.nervpid` file; **Manufacturer PIDs…** in the OBD recorder. Also
called *custom PID* or *extended PID*.

## Message

A kind of frame, by its identifier: *EngineData* is the message with ID 0x0C9, sent every 10 ms, and each of
those is a frame. A message holds one or more **signals**. The CAN Monitor's **Message** column shows its name
from the DBC file.

## MF4 (MDF)

*Measurement Data Format* (ASAM MDF 4): the file format of measurement tools such as INCA and CANape, holding many
signals with their times. Nervus reads and writes it (Data Inspector, recordings).

## Monitor (tab)

The CAN Monitor's first tab: one row per message (identifier) with its newest bytes, a byte that changed in the
last second highlighted, how many frames came and how often; selecting a row shows its signals decoded (with a
DBC file) beside it.

## OBD-II

*On-Board Diagnostics*: the standard (since 2001 in the EU for petrol, 2004 diesel) that every car's engine ECU
answers through the OBD port under the dashboard: live values (PIDs), trouble codes, readiness and the VIN. See
[OBD-II live data](obd.md).

## PID (OBD-II)

*Parameter ID*: the number of an OBD-II value: 0C engine speed, 0D speed, 05 coolant temperature. A scan tool asks
`01 0C` (mode 01, PID 0C) and the car answers. Nervus knows all the standard ones (some 150); manufacturer PIDs go
beyond them. Not the same as a PID controller.

## PID controller

A controller that sets its output from the error (target − actual) in three parts: **P**roportional to the error,
the **I**ntegral of it (removes a lasting error) and the **D**erivative (damps). The PID Controller and Discrete
PID Controller blocks; not the same as an OBD-II PID.

## Pause

In the CAN Monitor: freezes the table and the trace so they can be read; frames keep coming in the background
(and are recorded, if a recording runs).

## Record

Writes every frame (CAN Monitor: **● Record…**) or every value (OBD recorder) to a file as it comes, for looking
at later in the Data Inspector or another tool. Also called *logging*.

## PID finder

Finds a car's manufacturer PIDs with only an OBD adapter: asks an ECU for identifiers (read requests only), reads
those that answer on a drive beside the standard values, and matches them. See [the PID
finder](obd.md#finding-manufacturer-pids-the-pid-finder).

## Reverse engineering (Reverse tab)

Working out what a car's undocumented messages mean, only by listening: which bit changes when you press the
brake, which bytes follow engine speed. The CAN Monitor's **Reverse** tab does it (*Find an action*, *Fit to a
value*) and saves what it finds as a DBC file. See the [CAN sniffing tutorial](tutorials/can-sniffing.md).

## Sample time

How often a block (or an ECU task) computes: every 10 ms, say. `-1` inherits it from the input, `0` is
continuous. See [Concepts](concepts.md).

## Seed and key

The lock on an ECU's protected functions (flashing, calibration): the ECU sends a random *seed*, the tool must
answer the right *key* computed from it with the maker's secret algorithm.

## Signal

One value inside a message: `EngineSpeed` in bytes 1-2 of message 0x0C9, factor 0.25, unit rpm. A DBC file lists
the signals of each message. In a model, a signal is what a line carries between blocks.

## Sniffing

Listening to a bus to see what is sent, without taking part: the first step of reverse engineering. The CAN
Monitor with *Listen only* does it. See the [CAN sniffing tutorial](tutorials/can-sniffing.md).

## Solver

The method that steps a model through time: fixed-step (rk4, every *step* seconds) or variable-step (shorter
steps where things change fast). **Simulation ▸ Settings**.

## Trace

Every frame in the order it came, with its time, direction, identifier and bytes (the CAN Monitor's **Trace**
tab), against the Monitor tab's one row per message. Diagnostic frames are named there.

## Transmit

The CAN Monitor's tab for sending frames: once, or periodically, typed in hex or from a DBC message (with *Listen
only* off, on a bench).

## UDS

*Unified Diagnostic Services* (ISO 14229): the diagnostic protocol of modern ECUs, beyond OBD-II: read data by
identifier, trouble codes with freeze frames, routines, security access, flashing. See [Diagnostics over
UDS](uds.md).

## VIN

*Vehicle Identification Number*: the car's 17-character serial number, readable over OBD-II (mode 09). It
identifies the car (and so its owner): Nervus never puts it in shared files.

## XCP, CCP

The protocols calibration tools use to measure an ECU's variables while it runs and change its parameters live
(XCP on CAN, Ethernet and USB; CCP, its predecessor, on CAN). See [Measurement and
calibration](calibration.md).
