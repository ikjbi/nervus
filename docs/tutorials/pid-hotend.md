# Tutorial: A 3D printer hot end

| | |
|---|---|
| **You will learn** | a heat-up at full power, PID with a filtered D, little headroom (the part-cooling fan) |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_hotend.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Thermal ([all tutorials](index.md)) |

A printer's hot end heats a small aluminium block to 210 °C with a 40 W cartridge, measured by a thermistor. Every
printer firmware has a PID for it, and an *autotune* command to find its gains. Here you can see what those gains
do, and how little room a small heater leaves.

```bash
uv run python examples/pid_lab.py hotend
```

## The plant

The block holds 8 J/K and loses heat to the 25 °C air through 6 K/W. The thermistor lags 2 s. At 200 s the
part-cooling fan starts and blows on the nozzle: the loss grows by 0.03 W/K (from 0.167 to 0.197 W/K).

$$ 8\,\dot T = P_{heater} - (0.167 + fan)\,(T - 25) $$

At 210 °C the heater needs 31 W without the fan and **36 W with it**: the 40 W cartridge has only 4 W to spare.

## What good control is here

*Prints at 210 °C*: at most 3 °C over (the filament burns), within ±1 °C two minutes after the start, and within
±2 °C when the fan starts.

## Tune it

Right-click the **heater** controller ▸ **Tune**.

1. **P only** (Kp 4, Ki 0, Kd 0): the nozzle stops at **201.3 °C**. 31 W at Kp 4 needs 7.4 °C of error, and the
   fan adds more.
2. **PI** (Ki 0.3). The offset goes: 210 °C after 75 s, no overshoot, and when the fan starts the temperature
   dips to 208.6 °C. Passes.
3. **PID** (Kd 12). The same heat-up (the heater is at 40 W most of it, no gain changes that), and the fan dip is
   smaller: **209.0 °C**.

![The hot end: P, PI and PID](../images/blocks/pid_hotend.png)

| Step | Overshoot | Settling | Error left | Fan dip | Test |
|---|---|---|---|---|---|
| P: Kp 4 | 0 % | — | 7.4 °C | — | fails 2 of 3 |
| PI: + Ki 0.3 | 0 % | 75 s | 0 °C | 208.6 °C | passes |
| PID: + Kd 12 | 0.1 % | 72 s | 0 °C | 209.0 °C | passes |

## What this plant teaches

- **D is a modest gain on a thermal plant.** It trims the dip from 1.4 to 1.0 °C. Printers use it because the
  block heats fast compared with its sensor lag, and a little D lets the other gains be higher.
- **Headroom.** With 4 W to spare, any disturbance bigger than the fan (a draught, a cold filament feed) is more
  than the heater can answer. Check the controller output in the Scope: how close to 40 W does it run?
- **A filtered D.** The block's *N* is 2 rad/s: D reacts to changes slower than about half a second, not to
  every flicker of the thermistor.

## Experiments

- Set the fan's final value to 0.06: the heater needs 42 W at 210 °C. Watch the output sit at 40 W and the
  temperature sag, whatever the gains.
- Raise Ki to 0.8 with Kd 12: 211.9 °C at the top. Then set Kd to 0: what happens to that overshoot?
- Kp 8, Ki 0.6, Kd 24: the fan dip is only 0.5 °C. Why not always use high gains? Add noise to the measurement
  (put a **Sensor** block with *noise* 0.5 after the thermistor) and look at the heater output.

## Next

Next in this topic: [Battery pack cooling](pid-battery-cooling.md). Or pick another one from the [tutorial overview](index.md).
