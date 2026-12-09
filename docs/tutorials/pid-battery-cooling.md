# Tutorial: Battery pack cooling

| | |
|---|---|
| **You will learn** | a reverse-acting loop (negative gains), a gain that changes with the operating point, a pump with a minimum flow, when P alone is enough |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_battery_cooling.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Thermal ([all tutorials](index.md)) |

An electric car's battery heats up when it is driven hard, and a pump pushes coolant through the pack. Here the
controller works backwards (more output cools), the plant's gain depends on how warm the pack is, and the pump
never stops completely.

```bash
uv run python examples/pid_lab.py battery_cooling
```

## The plant

The pack holds 20 kJ/K. It heats with 500 W all the time and 3 kW more in pulses (150 s on, 150 s off: a hard
drive, then a calmer stretch). The coolant is at 25 °C; the heat it takes out is

$$ \dot Q = 600 \cdot u \cdot (T - 25) $$

with the pump command $u$ from 0.05 (the pump's minimum) to 1. The **product** makes the loop nonlinear: the
warmer the pack, the more one step of pump flow cools.

## What good control is here

*Cells kept cool*: **never above 38 °C**, and within ±1.5 °C of 35 °C after the first 200 s.

## Tune it

The error is *setpoint − temperature*: when the pack is too warm the error is negative, and the pump must speed
up. So the gains are **negative** (a *reverse-acting* loop). Right-click the **pump** controller ▸ **Tune**; the
sliders run from the negative gains to 0.

1. **P only** (Kp −0.4, Ki 0). It passes: the temperature stays between 35.2 and 36.3 °C. It never comes down to
   35 °C (P needs an error to run the pump), but the requirement is a ceiling, and the ceiling holds.
2. **PI** (Ki −0.02). The offset goes on average: 34.2 to 35.8 °C. The pump works harder in the pulses.
3. **PI × 5** (Kp −2, Ki −0.1): 34.8 to 35.2 °C. Tight, at the cost of a pump that follows every change.

![Battery cooling: P, PI and a tight PI](../images/blocks/pid_battery_cooling.png)

| Step | Temperature after 200 s | Pump command | Test |
|---|---|---|---|
| P: Kp −0.4 | 35.2 to 36.3 °C | up to 0.52 | passes |
| PI: + Ki −0.02 | 34.2 to 35.8 °C | up to 0.64 | passes |
| PI ×5 | 34.8 to 35.2 °C | up to 0.61 | passes |

## What this plant teaches

- **Reverse acting.** When more output lowers the measurement, the gains change sign. (Some controllers have a
  *direction* switch instead.)
- **When P is enough.** If the requirement is a limit rather than an exact value, a P controller with an offset
  can be the simplest right answer. An I term costs pump work and gives the pack nothing it needs.
- **A gain that changes.** The cooling per unit of pump flow is proportional to $T - 25$: at 35 °C it is 6 kW,
  at 30 °C only 3 kW. Gains tuned warm are half as strong when the pack is cooler.

## Experiments

- Set the setpoint to 30 °C. The same gains are now half as effective (the coolant is only 5 °C colder): does the
  temperature still stay close?
- Raise the pulses to 6 kW: is 1.0 of pump enough? Watch for the output at its limit.
- Set Kp to +0.4 (the wrong sign): the pump slows when the pack heats. Positive feedback.

## Next

Next in this topic: [A conveyor belt under load](pid-conveyor.md). Or pick another one from the [tutorial overview](index.md).
