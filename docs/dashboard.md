# Dashboards and recording triggers

While Nervus records from a car (**Tools → Record from OBD-II…**) or measures an ECU (the **Calibration**
window), the **Dashboard** tab shows the latest values as instruments, and a **trigger** can start and stop the
recording by itself: record only the full-throttle pull, only the cold start, only the moment the battery
voltage drops.

![The OBD recorder with a trigger and the dashboard, against a simulated car](images/dashboard.png)

## Instruments

Press **Suggest** for an instrument for every signal being recorded, or **+ Instrument** for one at a time.
Each one shows one signal, as:

| Shown as | For | Example |
|---|---|---|
| **Gauge** | a value you read at a glance | engine speed, vehicle speed |
| **Bar** | a value within a range | coolant temperature, throttle, engine load, fuel trims (−25 to 25 %) |
| **Number** | an exact value | battery voltage, fuel rate, ignition timing |
| **Lamp** | on or off: lit when the value is not 0 | a fault flag, the brake switch |
| **State** | a text for each value | `0=off, 1=idle, 2=running` |

*Suggest* knows the usual ranges of OBD values (0–7000 rpm, 0–200 km/h, −40–130 °C, ...); for an ECU it uses
the limits of the A2L file. Double-click an instrument to change it: its signal, title, unit, range, decimals,
the texts of a state, and its **warning** and **alarm** limits. From the warning limit on, the instrument's
frame and value turn amber; from the alarm limit on, red. When the alarm is *below* the warning, they count
downward: a battery warns at 11.8 V and alarms at 11.0 V. The limits are also marked on the gauge's ring and the
bar.

Gauges and bars mark the highest value seen with a small line; **Reset peaks** forgets them (starting a
recording does too). Right-click an instrument to show it another way, move it or remove it; *columns* sets
how many are side by side. **Save…** and **Open…** keep a dashboard as a `.nervdash` file, to use again for the
next drive or the next ECU.

## Full screen and alarms

**Full screen** shows the instruments alone, as large as the screen: a head-up display for a laptop or tablet in
the car (Esc or a double-click closes it). Tick **Sound on alarms** for a beep each time an instrument crosses its
alarm limit; it sounds again only after the value has been back below the limit.

## Triggers

The **Trigger** row sets when the recording keeps samples:

| Field | Meaning |
|---|---|
| **start when** | the recording starts when this holds; empty: at once |
| **s before** | seconds kept from before the start: the lead-up |
| **stop when** | the recording stops by itself when this holds (after the start); empty: with **Stop** or the duration |
| **s after** | seconds still recorded after the stop condition held |

Conditions are written like a [computed signal](data-inspector.md#computed-signals), with the names of the
signals being recorded: the PID names (`rpm`, `speed`, `coolant_temp`, ...) in the OBD recorder, the A2L names
in braces (`{ECU_B.error}`) in the Calibration window. Comparisons, arithmetic and `and`, `or`, `not` work:

| To record | start when | stop when |
|---|---|---|
| a full-throttle pull, with 2 s before | `throttle > 90` (2 s before) | `throttle < 20` |
| from 0 to 100 km/h | `speed > 0` (1 s before) | `speed >= 100` |
| a hot engine at idle | `coolant_temp > 100 and speed < 1` | `coolant_temp < 95` |
| the battery dipping | `module_voltage < 11.5` (5 s before) | `module_voltage > 12.5` (5 s after) |

While it waits, the status line says *Waiting until …* and the plots and the dashboard still show the live
values; only what the trigger keeps is recorded, and it starts at t = 0 (with the clock time it was recorded,
for the Data Inspector's [time of day](data-inspector.md#several-plots)). A condition with a name that is not
recorded is refused before anything starts. In the OBD recorder, a set *duration* counts from the start.

## In Python

```python
from nervus.dashboard import Dashboard, suggest
from nervus.obd import Elm327, record
from nervus.triggers import Trigger

drive = record(
    Elm327(port="/dev/tty.usbserial"),
    ["rpm", "speed", "throttle"],
    duration=0,
    interval=0.1,
    trigger=Trigger(start="throttle > 90", stop="throttle < 20", before=2.0),
)
Dashboard("Pulls", [suggest("rpm", "rpm"), suggest("speed", "km/h")]).save("pulls.nervdash")
```

`TriggerGate` applies a trigger to samples from any source: feed it each sample and keep what it returns.
