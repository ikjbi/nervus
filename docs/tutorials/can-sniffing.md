# Tutorial: Sniffing a car's CAN bus: find the brake, the gear and the cruise control

| | |
|---|---|
| **You will learn** | every part of the CAN Monitor on a practice car: the monitor, cycle times, changing bytes, the filter, the trace and OBD requests, finding a switch (the brake, the cruise control, the seat heating) and a value (engine speed) with the Reverse tab, saving them as a DBC file, plotting and recording them; then the same on your own car with an OBD adapter |
| **Before this** | [Your first model: a cruise control](first-model.md); read [CAN communication](../can.md) first |
| **Level and time** | beginner, about 40 minutes |
| **Follow along** | start the editor (`uv run nervus`), **Tools ▸ CAN Monitor…**, interface **practice**, **Connect**: a made-up car with its controls, no adapter needed; the figures below come from it |
| **Topic** | ECU software, communication and diagnostics ▸ Vehicle networks ([all tutorials](index.md)) |

A car's ECUs talk on CAN all the time: the engine ECU says its engine speed a hundred times a second, the brake
light switch's state goes to the lamps and the cruise control, the gearbox says which gear it is in. None of it
is documented for a car owner: a CAN frame is only an **identifier** (which message) and up to **8 data bytes**.
*Sniffing* is listening to those frames and working out which bits mean what. What you find goes into a **DBC
file**, the description of the car's messages; with it, Nervus shows `brake_switch = 1` instead of `3E9: 12 34 10
24 …`, and the DBC file is your car's profile, to grow every time you find something more.

You learn it here on a **practice car**: a made-up car inside Nervus, whose controls you work while you watch its
messages. Everything is done as on a real car, which comes at the end. It only listens: nothing is sent to a car.

## 1. Connect

**Tools ▸ CAN Monitor…**, **Interface** `practice`, **Connect**. The practice car's controls appear above the
tabs: the accelerator (a slider), the brake pedal, the cruise control's main switch and **SET**, the seat heating
and the low beam, and what the car does (speed, gear, engine speed).

On a real car the row is the same with another interface (see the end); **Bit rate** is how fast the bus is, 500
kbit/s in almost every car since 2008.

## 2. Read the Monitor

![The Monitor tab on the practice car](../images/sniff-monitor.png)

One row per identifier (**ID**, in hex), whatever the order the frames come in:

| Column | What it says |
|---|---|
| **DLC** | how many data bytes the frame has (8 here) |
| **B0 … B7** | the data bytes, in hex; a byte that changed in the last second is **highlighted** |
| **Count** | frames of this ID so far |
| **Cycle [ms]** | the time between two of them: 10 ms is a hundred times a second |

Look at the cycle times first. Engine data and the steering angle come every 10 ms (they matter to many ECUs at
once), wheel speeds and the brakes every 20 ms, the gearbox every 50 ms, slow things (the cruise control at 100
ms, the body at 200 ms, the odometer at 500 ms) less often. **7DF** and **7E8** appear about once a second: a scan
tool asking the engine ECU for OBD-II values (**7DF**, to every ECU) and the answer (**7E8**, from the engine).

Now, with the car standing, move the **Accelerator** a little and back. **110** byte 1 and 2 change with it (the
engine speed rises), and so does byte 3 (the pedal itself); byte 7 changes all the time, also when you do
nothing. That is an **alive counter**: it counts 0, 1, 2 … so the receivers know the sender is alive. **260**
changes on its own too: the steering angle, which never sits completely still.

## 3. Filter, pause and the trace

Under the tabs, the **filter** takes identifiers: `3E9` shows only that, `!110, !260` hides the two busiest, and
`7E8-7EF` a range. **Pause** freezes the table to read it; **Clear** starts the counts again.

The **Trace** tab shows every frame as it came, with its time. The OBD frames are named there: `OBD live data
engine speed` for the question on 7DF, `answer: … rpm` for the answer on 7E8. That is how the CAN Monitor helps
with diagnostics too: the questions a workshop tester asks a car can be read in the trace.

## 4. Watch a byte: the gear

Give the car some throttle (the accelerator at about 60 %) and watch **2B0**. Byte 2 goes 01, 02, 03 … as the
car shifts up (the controls say which gear it is in), and goes down again when you brake: the **gear**. Byte 0
changes all the time in its upper half (a counter in the high nibble: 10, 20, … F0).

Watching is often the quickest way for a value you can see in the car. For one you cannot, the Reverse tab helps.

## 5. Find a switch: the brake light switch

Stop the car first (brake until 0 km/h; let go of the brake): on a real car too, you press the pedal standing
still, or the gearbox shifting down and the wheel speeds would change at the same time.

1. **Reverse** tab, **● Capture**: from now on every frame is kept.
2. Press **Mark an action…**. While it counts down *Don't touch anything*, do nothing.
3. When it says *Listening*, press the **Brake pedal** (and let go again) before the countdown ends.
4. **Find**.

![The Reverse tab: the brake switch found, engine speed fitted to the OBD answers](../images/sniff-reverse.png)

The list has the bits that never changed while it was quiet but changed during the action, the most switch-like
first. **3E9 byte 2 bit 4**, changed once or twice: that is the **brake light switch**. Bits of byte 3 changed
too, many times: the brake pressure, a value rather than a switch. **Bit activity** (left) shows the same for the
whole message: choose **3E9**, and each of its 64 bits says how often it changed (empty: never).

Select the row and press **Keep as a signal…** under the list; call it `brake_switch`.

Do the same for the others, a quiet stretch and an action each time:

| Action | Found | Keep it as |
|---|---|---|
| **Cruise ON/OFF** | 4F1 byte 0 bit 0 | `cruise_main` |
| **SET** (above 30 km/h, cruise on) | 4F1 byte 0 bit 1 (and byte 1: the set speed) | `cruise_active` |
| **Seat heating** once | 541 byte 3 bit 0 | `seat_heat` (a second press sets bit 1: level 2) |
| **Low beam** | 541 byte 1 bit 2 | `low_beam` |

## 6. Find a value: engine speed

A switch is one bit; a value such as engine speed is 8 or 16 bits with a scale. **Fit to a value** finds it
against a value known at the same time: the OBD answers in the capture.

Drive a little while capturing (accelerate, let go), so engine speed changes. Then type **110** in the ID field,
choose **rpm** (the OBD answers found in the capture) and press **Fit**. The best field is **byte 1-2, Motorola,
factor 0.25, offset 0, R² 1.0000**: engine speed is bytes 1 and 2 (the high byte first: *Motorola* order) in
quarters of an rpm, exactly (R² 1 means it follows the reference perfectly; below about 0.99 it is not the
right field). Press **Keep as a signal…** and call it `engine_speed`.

Speed works the same way: **1A0** against **speed** gives byte 0-1, *Intel* order (the low byte first), 0.03125
km/h per bit: the front left wheel. Bytes 2-3, 4-5 and 6-7 are the other three wheels.

## 7. Save the DBC file, and use it

**Save DBC…** writes what you kept, `practice_car.dbc`, and the monitor uses it at once: the **Message** column
names the messages, and selecting **3E9** shows `brake_switch` decoded beside the table.

![The monitor decoding the practice car with the DBC file found](../images/sniff-decoded.png)

- **Signals** tab: tick `engine_speed` to plot it live (the last 30 s).
- **Dashboard** tab: the signals as gauges and lamps.
- **Edit DBC…**: rename the messages (`MSG_3E9` → `Brakes`), add units, or a signal you worked out by
  watching (the gear: 2B0, start bit 16, 8 bits).
- **● Record…** (under the tabs) writes every frame to a log (BLF, ASC, MF4 …). **Tools ▸ Open Vehicle Log**
  with the DBC file then shows the signals in the Data Inspector, as any other log.

![engine_speed from the DBC file, live](../images/sniff-signals.png)

## 8. Your own car

The same steps, with your OBD adapter instead of the practice car:

1. Plug the adapter into the OBD port (under the dashboard, driver's side), ignition on.
2. **Interface** `elm327`, **Find…**: the Bluetooth LE adapters near you (an OBD-like name first), the serial
   ports and the Wi-Fi adapter. Choose yours (a vLinker shows as `ble:vLinker …`). On macOS, Nervus must be
   allowed to use Bluetooth (see [OBD-II live data](../obd.md)).
3. **Bit rate** *Auto (ask the car)*: the adapter asks the car one OBD question and says which bus it answered
   on; the status line then says *listening at 500 kbit/s, found by asking the car*.
4. Tick **Ask the car** for the Reverse tab's **Fit**: once a second the adapter stops listening, asks for engine
   speed and speed, and listens again, so the capture has the OBD answers to fit to with only one adapter.
5. **Connect**, and look at the Monitor.

**What you may see.** Many identifiers (dozens, with 10 to 1000 ms cycles): your car puts its own traffic on the
OBD port, and everything above works. Only 7DF and 7E8 (or nothing until a question is asked): the car has a
**gateway** that keeps its own traffic off the OBD port (most cars from about 2018-2020 on, and some before);
then the only way to its buses is behind the gateway (a CAN interface on the wiring itself), which is a job for a
workshop.

**Cheap adapters drop frames.** A busy bus has 1000-2000 frames a second; an ELM327-type adapter over Bluetooth
cannot pass them all, and the status line says *buffer full* in red. Type the identifier you are after in the
**filter** (`3E9`) *before* **Connect**: the adapter then passes only that one, and none are lost (the
OBD questions of *Ask the car* are left out then). An OBDLink adapter (its own monitor mode)
keeps up much better.

**Safely.** *Listen only* stays ticked: an adapter in monitor mode cannot send anyway. Do the actions standing
still (brake, lights, seat heating, cruise switch). For values while driving, someone else drives, or record
first (● Record…) and do the Reverse tab on the log afterwards (**Open a log…**).

**Your car's profile.** Save the DBC file under the car's name (`kia_ceed_2016.dbc`), open it with **DBC
file…** next time, and keep adding to it; manufacturer OBD PIDs (the gear, the oil temperature) go into a
custom PID file in the [OBD recorder](../obd.md). Different cars of one maker often share messages, so a DBC
file found on one is a good start for another.

## Next

Next in this topic: [Live calibration over XCP](xcp-calibration.md). Or pick another one from the [tutorial overview](index.md).
