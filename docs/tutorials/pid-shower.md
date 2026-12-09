# Tutorial: A shower with a long pipe: dead time

| | |
|---|---|
| **You will learn** | dead time and why it limits the gains, why D does not help against a delay, a hard limit (scalding) |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_shower.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Thermal ([all tutorials](index.md)) |

Anyone who has turned a shower too hot, waited, and turned it far too cold has met **dead time**: the water at
the mixing valve needs 2 seconds to reach you. A controller sees the effect of what it does only after the delay,
and that limits how hard it can push.

```bash
uv run python examples/pid_lab.py shower
```

## The plant

The PID sets the mixing valve, 0 (all cold) to 1 (all hot). The valve moves with a 0.5 s lag, and the mixed
water is

$$ T_{mix} = T_{cold} + u\,(T_{hot} - T_{cold}) $$

with 15 °C cold and 60 °C hot water. A **Sensor** block delays the temperature by 100 samples of 20 ms: 2 s of
pipe. At 30 s someone opens a hot tap elsewhere and the hot supply drops to 50 °C.

## What good control is here

*A comfortable shower*: 38 °C ±1 after 15 s, **never above 42 °C** (scalding), and back within ±1.5 °C 15 s after
the hot supply dropped.

## Tune it

Right-click the **valve** controller ▸ **Tune**; tick **Step response** in the Scope.

1. **P only** (Kp 0.008, Ki 0). The water ends at 20 °C, nowhere near 38. The valve needs about half open,
   and P only opens it in proportion to the error: 0.008 × 18 °C = 0.14. With dead time you cannot simply raise
   Kp: try 0.03 and the shower oscillates.
2. **PI** (Ki 0.006). The integral opens the valve step by step: 38 °C after 9 s with 4.2 % overshoot (39.6 °C,
   safe), and it finds the new valve position when the hot supply drops. All checks pass.
3. **Impatient PI** (Kp 0.03, Ki 0.02). It reacts to an error that is already 2 s old, keeps opening although
   enough hot water is on its way, and swings: up to **59 °C**. Everyone has met this controller.

![The shower: P, a calm PI and an impatient PI](../images/blocks/pid_shower.png)

| Step | Overshoot | Settling | Error left | Test |
|---|---|---|---|---|
| P: Kp 0.008 | 0 % | — | 16.9 °C | fails 2 of 3 |
| PI: + Ki 0.006 | 4.2 % | 9.0 s | 0 °C | passes |
| PI, impatient: Kp 0.03, Ki 0.02 | 55 % | — | swinging | fails 3 of 3 |

Add a D term (Kd 0.01) to the calm PI: nothing gets better. D predicts from the slope of the measurement, but the
measurement is 2 s old, so the prediction is of the past.

## What this plant teaches

- **Dead time sets the pace.** A loop cannot settle much faster than a few dead times; tuning rules (the
  *lambda* or *SIMC* rules) choose the integral time from it. Here a PI that is slow on purpose works best.
- **D does not help against a delay.** The fix for dead time is a better plant (a shorter pipe), or a model of
  the delay in the controller (a Smith predictor).
- **A hard limit (42 °C) is a reason to tune for little overshoot**, even at the cost of speed.

## Experiments

- Set the Sensor block's *delay* to 50 (1 s). The impatient gains still swing (up to 54 °C), but a calmer PI can
  now be about twice as fast as with 2 s: find the fastest that passes.
- With the calm PI, set the hot supply's final value to 45 °C: the valve has to open almost fully. Is the
  comfortable shower still reached?
- Make the valve slower (*valve_lag* denominator [2, 1]): which gains need to change?

## Next

Next in this topic: [A greenhouse through a day and a night](pid-greenhouse.md). Or pick another one from the [tutorial overview](index.md).
