# CAN communication

ECUs exchange signals over **CAN**. Which bits of a frame carry which signal, and how to convert them to
physical units, is described in a **DBC** file. Nervus reads DBC files (`uv sync --extra can`). Two blocks in
the **CAN** library convert between signals and bytes; the others simulate whole
[CAN buses](#simulated-can-buses):

| Block | Input | Output |
|---|---|---|
| **CAN Unpack** | the frame's data bytes (a vector: 8, or up to 64 for CAN FD) | one output per signal, in physical units |
| **CAN Pack** | one input per signal, in physical units | the data bytes (`uint8`) |

Set *dbc_file* (relative paths are relative to the model file), choose the *message* from the drop-down, and
optionally list the *signals* to use (empty = all, in DBC order).

![The bit layout of the EngineData message in examples/data/vehicle.dbc](images/blocks/can_frame.png)

## Which CAN window?

| Window | What it shows | When |
|---|---|---|
| **Tools ▸ CAN Monitor…** | a **real** CAN bus, live, through a CAN adapter: every identifier, DBC signals, sending, recording, reverse engineering | with a car, an ECU on the bench, or a logger |
| **Tools ▸ CAN Bus Trace…** | the frames of the **simulated** buses of the model's last run (the CAN blocks) | after running a model with CAN blocks |
| **Tools ▸ Open Vehicle Log…** | a **recorded** log (BLF, ASC, candump, TRC, CSV) decoded with a DBC file, in the Data Inspector | to analyse a drive afterwards |

## Conversion

Each signal occupies *length* bits starting at *start bit*:

$$ \mathrm{physical} = \mathrm{raw} \cdot \mathrm{factor} + \mathrm{offset} $$

- **Intel** byte order (`@1` in the DBC): the start bit is the signal's least significant bit; bytes are in
  little-endian order.
- **Motorola** byte order (`@0`): the start bit is the signal's most significant bit; bytes are in
  big-endian order.
- Signed signals (`-`) are two's complement.

**CAN Pack** rounds to the nearest raw value (half away from zero) and saturates to the bit field, so an
out-of-range value is sent as the closest representable one.

## Bit-exact and generatable

Packing and unpacking use the same 64-bit integer arithmetic in the simulation and in the generated C code.
The test suite checks the decoding against the `cantools` library for random frames, and checks the
generated C against the simulation with zero tolerance. A typical use is an ECU subsystem with a CAN Unpack
at its inputs and a CAN Pack at its outputs; the generated `step()` function then reads and writes raw frames.

## CAN FD, multiplexing and value tables

**CAN FD** frames carry up to 64 data bytes, and the data part is sent at a faster bit rate (e.g. 2 Mbit/s
after arbitration at 500 kbit/s). Messages that the DBC file marks as FD (`VFrameFormat`) work everywhere:
CAN Pack outputs and CAN Unpack expects as many bytes as the message has, the bus computes the frame time with
both bit rates (*data_bitrate* on the CAN Bus block), and the trace and log files mark them as FD frames.

**Multiplexed** messages reuse the same bytes for different signals, chosen by a **multiplexer** signal
(`M` in the DBC; the multiplexed ones are `m1`, `m2`, ...). For example `Diagnostics` in
`examples/data/chassis.dbc` sends the oil temperature and pressure when `Page` = 1 and the battery voltage
and ambient temperature when `Page` = 2. CAN Pack writes a multiplexed signal only when the multiplexer value
selects it; CAN Unpack outputs it when it is in the frame and **holds the last value** otherwise.

Signals with a **value table** (`VAL_`, e.g. `GearSelector`: 0 Park, 1 Reverse, 2 Neutral, 3 Drive) are
shown with their names in the CAN Bus Trace (`GearSelector=3 (Drive)`).

How each signal's bits are spread over the bytes (both byte orders, any frame length) is computed once from
the DBC file; the simulation and the generated C code extract the same runs of bits, so FD and multiplexed
messages are bit-exact in C too.

### DBC signals in the workspace

**Model Workspace ▸ Import DBC…** adds the signals and value tables of a DBC file as workspace variables:

- every value-table entry as a constant `<Signal>_<Name>`, e.g. `GearSelector_Drive = 3`, so the model
  compares with `GearSelector_Drive` instead of a magic 3;
- every signal as a variable with its initial value, unit, range and comment: a data dictionary of the bus.

They are constants (not calibratable); names that already exist are kept, and one Undo removes the whole
import. In Python: `nervus.can.dbc_variables("chassis.dbc")`.

## Simulated CAN buses

Pack and Unpack turn signals into bytes; the blocks below put those bytes on a **simulated bus**, so several
ECUs can talk to each other with realistic timing, and faults can be injected.

| Block | What it does |
|---|---|
| **CAN Transmit** | sends a message: *periodic* (its *sample_time*; 0 = the DBC's `GenMsgCycleTime`), *on_change* or *on_trigger*; signals or raw bytes (*payload*); fault injection |
| **CAN Receive** | the last received frame: one output per signal (or the 8 bytes), then **new** (a frame arrived this sample) and **age** (seconds since the last frame) |
| **CAN Bus** | bit rate of a bus, its **load** as an output, and optionally a **real interface** |
| **CAN Rest Bus** | sends every message of the ECUs that are not modelled, at their DBC cycle times |
| **CAN Gateway** | forwards chosen identifiers from one bus to another |
| **E2E Protect / E2E Check** | AUTOSAR-style end-to-end protection: CRC-8 and alive counter (with C code) |

Buses are identified by name (*bus*, default `can0`); blocks anywhere in the model, also inside ECU
subsystems, that use the same name share the bus.

### Timing and arbitration

A standard data frame with *n* data bytes has $44 + 8n$ bits (from the start bit to the end of frame) plus **stuff bits** (after five equal bits the
sender inserts an opposite one), plus 3 bits of inter-frame space. The simulation counts the stuff bits of
the real bit pattern, including the CRC-15. At 500 kbit/s an 8-byte frame takes about 0.25 ms.

When the bus becomes idle, every waiting frame starts at once and the **lowest identifier wins** the
arbitration; the others wait. Low-priority messages therefore see the longest delays, which grow quickly
with the bus load:

![Arbitration: 0x300 waits until all higher-priority frames are sent](images/blocks/can_arbitration.png)

A frame reaches the CAN Receive blocks when its last bit has been sent; the receiver's task reads it at its
next sample, like a mailbox. The CAN Bus block outputs the **load** (the share of time the bus was busy);
keep a real bus below about 50 to 70 %.

### Fault injection

CAN Transmit can make its frames misbehave from *fault_time* on: *drop* (probability that a frame is lost),
*delay* (extra latency), *corrupt* (probability of a flipped data bit: an error behind the CAN CRC, e.g. in
a gateway, which only an E2E check detects) and *bus_off* (the node stops sending). A receiver sees lost
frames as a growing **age**; this is how timeout monitors and U-codes (lost communication) are tested.

### End-to-end protection (E2E)

Safety-relevant signals carry their own check, independent of the bus: **E2E Protect** writes an **alive
counter** (0 to 14, one step per frame) and a **CRC-8** (SAE J1850, polynomial 0x1D) over a 16-bit *data
ID* and the other bytes. **E2E Check** at the receiver reports *ok*, *no_new_data*, *wrong_crc*,
*repeated* (stuck sender) or *wrong_sequence* (more than *max_delta* frames lost) and a *valid* flag. Put
Protect between CAN Pack and CAN Transmit (*payload* = bytes), and Check after CAN Receive (*payload* =
bytes). Both generate C code that matches the simulation bit for bit.

### Rest-bus simulation and gateways

An ECU under test expects all the messages of its bus. **CAN Rest Bus** sends the messages of the *nodes*
you do not model (every sender in the DBC file if empty) at their cycle times, with signal values from
*values* (e.g. `VehicleSpeed=50`). **CAN Gateway** routes identifiers from one bus to another, as the
central gateway does between powertrain and body CAN; it adds up to one task period of latency.

### Trace and log files

**Tools ▸ CAN Bus Trace** lists every frame of the last simulation (for a real bus, see
[the CAN Monitor](#a-real-bus-the-can-monitor)): time, identifier, message, sender,
bytes and the decoded signals, with the bus load. Export to **ASC** (text) or **BLF** (binary), the Vector
log formats that CANalyzer, CANoe, SavvyCAN and python-can read. 
![The body CAN of the vehicle-network example](images/can-trace.png)

In Python:

```python
from nervus.canbus import bus

b = bus("powertrain")  # after a simulation
b.load(0.0, 1.0)  # 0.037
b.latency(0x100)  # queue-to-receive time of each frame
b.write_asc("powertrain.asc")
```

### Real hardware

Set *interface* on the CAN Bus block (`socketcan`, `pcan`, `kvaser`, `vector`, `slcan`; needs python-can
and the vendor driver) and *channel* (e.g. `can0` or `PCAN_USBBUS1`). Every frame the model sends also goes
out on the interface, and frames from it reach the CAN Receive blocks. With real-time pacing
(Simulation ▸ Settings) the model can act as the rest of the car for a real ECU on the bench (HIL-style).

See the [vehicle network tutorial](tutorials/can-network.md).

## A real bus: the CAN Monitor

**Tools → CAN Monitor…** shows a real CAN bus live, like PCAN-View, CanKing or SavvyCAN. Choose the interface
(python-can: `socketcan`, `pcan`, `kvaser`, `vector`, `slcan`, `gs_usb` for candleLight and CANable, …), the
channel (**Find…** lists them) and the **bit rate** (most cars 500 kbit/s; trucks 250), and press **Connect**. A **DBC file…** decodes the
frames.

| Tab | What it shows |
|---|---|
| **Monitor** | one row per identifier: the message's name (from the DBC file), the data bytes (a byte that changed in the last second is highlighted), how many frames came and the cycle time. Select a row to see its signals decoded beside it. |
| **Trace** | every frame as it came: time, direction, identifier, length, bytes |
| **Signals** | tick DBC signals to plot them live (the last 30 s) |
| **Dashboard** | DBC signals as gauges, bars and numbers, as in the [OBD recorder](dashboard.md) |
| **Transmit** | frames to send: identifier, data in hex, a period. *From DBC ▾* starts from a message with its signals' start values. **Send once** sends the selected rows, **Send periodically** every row with a period until pressed again, and **Replay a log…** sends a recorded log (BLF, ASC, TRC, candump) with its timing. |

**Edit DBC…** opens the messages and signals in two tables: add, remove and change them (the start bit as a DBC
file counts it: Intel the least significant bit, Motorola the most significant), **Save…** a DBC file, or **Use in
the monitor** at once. With the Reverse tab, that is how a car's own messages get a description.

**Scripts.** From the scripting console (*View ▸ Console*), `mon = can_monitor()` gives the window:
`mon.on_message(0x3E9, fn)` calls `fn(message)` for every frame of that identifier (`None`: every frame),
`mon.send(0x3F0, b"\x01")` sends one (with *Listen only* off), and `mon.values()` holds the latest DBC signals; so a
script can answer a frame, count events or check a value, as CANoe's CAPL nodes do. A function that raises an error
is dropped and the status line says so.

**Trucks and machines (J1939).** Tick **J1939** (and set 250 kbit/s, the usual J1939 rate): the trace names the
29-bit frames by their parameter group (*EEC1 engine speed from 00*), joins the messages longer than 8 bytes
(BAM broadcasts and RTS/CTS connections), and shows the active trouble codes of DM1 messages as SPN and FMI (what
is wrong and how: *SPN 110 FMI 0* is the coolant temperature above its normal range). In Python, `nervus.j1939`
splits identifiers, joins transport messages, reads DM1 and sends BAM messages and requests.

**With an OBD adapter.** No CAN interface? Choose the interface **elm327** and press **Find…**: it lists the
Bluetooth LE adapters near you (OBD-like names first), the serial ports and the Wi-Fi adapter, and fills in the
channel (`ble:vLinker …`, a serial port, or `wifi:192.168.0.10:35000`). **Bit rate** *Auto (ask the car)* lets
the adapter ask the car one OBD question and use the bus it answered on (the status line says which: *500 kbit/s,
found by asking the car*); a car without CAN on its OBD port (K-line, before about 2008) is told so. The adapter's
*monitor all* mode (`AT MA`) then shows every frame on the OBD port's CAN. It only listens. A cheap adapter's
buffer overflows on a busy bus (the status line says *buffer full* in red: frames in between are lost); one
identifier in the filter before **Connect** (`3E9`) makes the adapter pass only that one, so none are lost.
OBDLink adapters, which Nervus puts in their own monitor mode `STMA`, keep up far better. **Ask the car** asks for
engine speed and speed once a second while listening (missing some 0.1 s of frames each time), so the Reverse
tab can fit the car's own messages to them with only one adapter. Many cars put only the diagnostic answers on
the OBD port (behind a gateway); others show their own traffic there too.

**A practice car.** The interface **practice** is a made-up car with controls (accelerator, brake, cruise
control, seat heating, lights) on a simulated bus: the [CAN sniffing tutorial](tutorials/can-sniffing.md) finds
its messages step by step, to learn every part of this window before a real car.

In the **Trace**, diagnostic frames (7DF and 7E0–7EF) are named: `OBD live data engine speed`, `answer: … = 2000
rpm`, `read data F190 (VIN)`, a refusal with its reason; a message split over several frames is joined
(first frame, consecutive frames, flow control) and named when it is complete.

Under the tabs: **Pause**, a **filter** of identifiers (`7E8-7EF, 100, 18DA*`, and `!200` to hide one),
**Clear**, and **● Record…**, which writes every frame to a BLF, ASC, candump, CSV or MF4 file; open it with
*Tools → Open Vehicle Log* and the DBC file to look at the signals in the Data Inspector. The status line gives
the frames per second, the bus load (an estimate without bit stuffing) and the error frames. When the interface
reports it (SocketCAN error frames, PCAN and others), it also gives the controller's **error state**: *warning*
(an error counter past 96), *passive* (past 127) or *bus off* (it stopped sending), with the transmit and receive
error counters and what the last error frame said (*no acknowledge* usually means no other node is on the
bus, or the bit rate is wrong). Error frames are listed in the Trace too.

![The CAN Monitor on a bus with the chassis.dbc messages and an OBD answer; the highlighted bytes changed in the last second](images/can-monitor.png)

**Listen only** is on when the window opens: Nervus then never sends, and asks the interface not to acknowledge
frames where it can (`PASSIVE`, e.g. PEAK). Untick it to send or replay; the first frame after connecting asks
once more. Frames you send reach every ECU on the bus and can change how the vehicle behaves: send only on a
bench or with the vehicle standing still, never while driving.

In Python, `nervus.can_monitor.BusMonitor` keeps the same statistics from frames you give it (for example from
`can.Bus.recv()` or a log), and `replay(bus, "drive.blf", stop_event)` sends a log.

### Reverse engineering: a car without a DBC file

A car maker's own CAN messages are rarely documented. The **Reverse** tab finds them, only by listening:

1. **● Capture** (or **Open a log…**): keep every frame for the tools below.
2. **Bit activity**: for an identifier, how often each bit changed. Empty bits are constant, a few changes look
   like a switch, many like a counter or a value.
3. **Find an action**: press **Mark an action…** and follow the countdown: do nothing
   while it says *Don't touch anything*, then press the brake (switch the lights on, turn the wheel) while it says
   *Listening*. (5 and 5 seconds; change them in Preferences. The stretches can also be typed in.) **Find** lists the bits that changed only during the action;
   switch-like ones (whose neighbours were quiet too) first. Double-click one to see its identifier in the monitor.
4. **Fit to a value**: give an identifier and a value known at the same time, such as engine speed from the OBD-II
   answers in the capture (record with the OBD recorder while capturing) or a DBC signal. **Fit** tries every
   8- and 16-bit field (both byte orders, signed or not) and shows the ones that follow it best, with the
   factor and offset (R² 1: exactly).
5. **Keep as a signal…** (under the bits found, or under the fits) and **Save DBC…**: the switches and values
   found go into a DBC file, which the monitor loads at once (**Add to a car profile…** puts them into the
   car's [profile](obd.md#car-profiles) instead);
   the Data Inspector decodes logs with it too.

![The Reverse tab: the brake switch found (byte 2, bit 4 of 3E9) and engine speed fitted to the OBD answers (0C9, bytes 1-2, 0.25 rpm per bit)](images/can-reverse.png)

In Python: `nervus.can_reverse` (`bit_activity`, `find_action`, `fit_signal`, `obd_references`, `write_dbc`).

### Two interfaces joined: a gateway for tests

With two interfaces, Nervus can sit between an ECU and the rest of the car (or a bench) and pass every frame on,
except where a rule blocks or changes it. That shows what an ECU does when a message is missing or says
something else:

```bash
python -m nervus.can_gateway pcan:PCAN_USBBUS1 pcan:PCAN_USBBUS2 --bitrate 500000 \
    --rule "block 0x3E9 a>b" --rule "change 0x100 XX XX 10" --log both_sides.asc
```

| Rule | What it does |
|---|---|
| `block 0x3E9` | the frame is not sent on |
| `change 0x100 XX XX 10` | bytes replaced on the way (`XX` keeps a byte) |
| `id 0x7E0 0x7E1` | sent on with another identifier |

Identifiers are written as in the CAN Monitor's filter (`0x700-0x7FF`, `7E*`, `all`). A rule may end with `a>b`
or `b>a` to apply in one direction only, and the first rule that matches decides. `--rules file.txt` reads them
from a file, one per line. When it stops, `--log` writes both sides into one log on one clock: channel 1 is what
came from side A, channel 2 what came from side B, so the two buses can be compared frame by frame. From Python,
`nervus.can_gateway.Gateway` does the same, and its rules can change while it runs.

Use it on a bench or a car standing still: a blocked or changed message can make an ECU do something unexpected.

### Checking an interface

`uv run python -m nervus.hwcheck can --interface pcan --channel PCAN_USBBUS1 --bitrate 500000` (or
`--interface elm327 --channel ble:vLinker` with an OBD adapter) listens for
5 s (it sends nothing) and reports the frames, the identifiers, the fastest messages, the bus load and the error
frames, with a report file to keep or to send. No frames usually means the wrong bitrate, a bus that is asleep
(ignition off) or the wiring (CAN H, CAN L and ground).

## Pack and unpack in Python

```python
from nervus.can import load_dbc, pack, unpack

msgs = load_dbc("examples/data/vehicle.dbc")
engine = msgs["EngineData"]
frame = pack(engine, {"EngineSpeed": 812.3, "CoolantTemp": 90})
unpack(engine.signal("EngineSpeed"), frame)  # 812.25 (0.25 rpm resolution)
```

## LIN: the body electronics' bus

**LIN** is the slow, single-wire bus (up to 20 kbit/s) under a car's body electronics: window lifters, mirrors,
seats, wipers, rain and light sensors. One **master** (often the body control module) asks for every frame in
turn, by a **schedule table**; the node that *publishes* the frame answers with its data. A frame is the master's
header (a break, the sync byte 0x55 and the *protected identifier*: the 6-bit identifier and two parity bits),
then 1 to 8 data bytes and a checksum: *classic* over the data (LIN 1.x and the diagnostic frames 0x3C and 0x3D)
or *enhanced* over the protected identifier and the data (LIN 2.x).

What a LIN cluster sends is described in an **LDF file** (LIN Description File), as a DBC file describes a CAN
bus: the nodes and the speed, the signals (size, initial value, publisher), the frames (identifier, publisher,
length, and the bit offset of each signal, least significant bit first), the schedule tables, and how raw values
read (`physical_value`: scale, offset and unit; `logical_value`: a text such as "up").
`examples/data/body.ldf` is a made-up driver's door: a window lifter and a mirror.

```bash
uv run python -m nervus.lin show examples/data/body.ldf          # frames, signals, schedules, and their problems
uv run python -m nervus.lin simulate examples/data/body.ldf --seconds 5 --set WindowCmd=up --out door.csv
```

`show` lists every frame with its protected identifier and how long it takes on the wire, and checks each
schedule table: a slot shorter than its frame may take (40 % over the nominal time), or not a multiple of the
master's time base, is reported. `simulate` runs the master's schedule and writes the frames as a CSV log.

**Logs of LIN frames** are CSV files with the columns `time`, `id` and `data` (hex bytes, `01 2A`), and a
`checksum` column when the logger writes one; most LIN interfaces and logic analyzer decoders can export that.
**Load…** in the Data Inspector asks for the LDF file when it opens such a log, and every signal becomes a plot;
frames with a wrong checksum are left out.

```python
from nervus.lin import decode, load_ldf, simulate
from nervus.logs import read_log

ldf = load_ldf("examples/data/body.ldf")
ldf.frames["DoorStatus"].decode(bytes([80, 0, 25]))  # {'WindowPos': 40.0, ..., 'MotorCurrent': 2.5}
ldf.frames["BCM_Command"].encode({"WindowCmd": "up"})  # b'\x01\x00'
frames = simulate(ldf, 2.0, {"WindowPos": lambda t: 20 * t})
channels = decode(ldf, frames)  # name -> (times, values, unit)
read_log("door.csv", dbc="examples/data/body.ldf")  # the same, as a SimResult (nervus.logs)
```

Nervus does not yet talk to a LIN bus itself: python-can has no LIN interfaces. Logs from a LIN interface, a
Macchina M2 or a logic analyzer are read as above.

## SOME/IP: services on the car's Ethernet

Newer cars also talk over **automotive Ethernet**. Besides diagnostics ([DoIP](uds.md#over-ethernet-doip)), ECUs
there exchange data as **SOME/IP** services: an ECU *offers* a service; others call its *methods* (a request
and a response) and *subscribe* to its *events* (sent by themselves, often periodically). **Service discovery**
(SOME/IP-SD) announces which ECU offers which service, and at which address.

Nervus reads SOME/IP from a network capture: a `.pcap` or `.pcapng` file from Wireshark or tcpdump (on a Mac:
a USB-C Ethernet adapter and an automotive Ethernet media converter, or a capture someone else made).

```bash
uv run python -m nervus.someip car.pcapng              # services, methods and events, and the discovery
uv run python -m nervus.someip car.pcapng --messages   # every message too
```

The summary lists every service and method or event with how many messages, how many a second, their size and
who sent them, and the methods' errors (*unknown method*, *not ready* …); the discovery shows the offers, finds and
subscriptions in time order.

The payloads are not self-describing (their layout is in the car maker's ARXML or FIBEX files), so values are
read by a small layout of your own: for a service and event, each value's byte offset, type, scale and unit.

```python
from nervus.someip import decode, read_capture, sd_entries

messages = read_capture("car.pcapng")
speed = decode(messages, {"0x1234.0x8001": [("Speed", 0, "u16", 0.01, "km/h")]})  # name -> (times, values, unit)
```

FlexRay, the other fast bus of newer cars, needs interfaces that cost more than the rest of a bench together, and
is not read by Nervus.

## XCP: live measurement and calibration

**XCP** (ASAM MCD-1) is how calibration tools such as INCA and CANape read and change an ECU's memory while it
runs. The tool (the *master*) sends a command in one CAN frame (`request_id`, e.g. 0x7F0) and the ECU (the
*slave*) answers in one frame (`response_id`, e.g. 0x7F1). The tool knows where each variable is from the A2L
file. Nervus implements the basic commands (CONNECT, DISCONNECT, GET_STATUS, SET_MTA, UPLOAD, SHORT_UPLOAD,
DOWNLOAD, SHORT_DOWNLOAD): enough for polled measurement and for calibration. Event-driven measurement (DAQ
lists) is not implemented.

**The simulation as a slave.** The **XCP Slave** block makes a running model reachable. Its inputs are
**measurements** (*measurements*: their names) and its outputs are **calibration values** (*calibrations*:
workspace variables), which start at the variables' values and change when the tool writes them, like an
ECU's calibration RAM. Wire the outputs where the tunable value is needed. `write_a2l("slave.a2l")` on the
block writes the matching A2L file (8-byte doubles: calibrations from 0x10000, measurements from 0x20000).
Connect the CAN Bus block to an interface and turn on real-time pacing (Simulation ▸ Settings), and a
calibration tool on a real CAN adapter can measure and tune the model.

![A tool reading the output and writing Kp while the model runs](images/blocks/xcp_live.png)

**Nervus as the tool.** `nervus.xcp.XcpMaster` connects to any XCP-on-CAN slave, the simulated one or a real
ECU, through python-can, and reads and writes variables by name from an A2L file (the one Nervus generates
with the C code, after `fill_addresses`, or the ECU supplier's):

```python
import can
from nervus.xcp import CanTransport, XcpMaster

ecu = can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000)
tool = XcpMaster(CanTransport(ecu, request_id=0x7F0, response_id=0x7F1), a2l="ecu.a2l")
tool.connect()
tool.read("engine_rpm")  # polled measurement
tool.write("Kp_idle", 0.8)  # calibration
```

