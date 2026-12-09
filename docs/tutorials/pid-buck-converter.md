# Tutorial: A buck converter's voltage loop

| | |
|---|---|
| **You will learn** | an LC resonance that P and I cannot damp, why D is needed, microsecond time scales, load steps |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_buck_converter.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Electrical and power ([all tutorials](index.md)) |

A buck converter makes 5 V from 12 V by switching. Averaged over a switching period, the duty cycle $d$ sets the
voltage before an LC filter, and that filter is the problem: an inductor and a capacitor ring at their resonance,
and nothing in the plant damps it much. P and I alone cannot; D can.

```bash
uv run python examples/pid_lab.py buck_converter
```

## The plant

The averaged model, with $L$ = 22 µH, $C$ = 100 µF and a 2 Ω load (1 Ω from 6 ms):

$$ L\,\dot i = d \cdot 12 - v, \qquad C\,\dot v = i - \frac{v}{R} $$

The LC resonance is at $1/\sqrt{LC}$ = 21 000 rad/s (3.4 kHz), damped only by the load. The whole run is 10 ms;
the setpoint goes to 5 V at 0.5 ms. The duty cycle is limited to 0–0.95.

## What good control is here

*5 V for the electronics*: within ±2 % after 2.5 ms, **never above 5.5 V**, within ±3 % after the load step.

## Tune it

Right-click the **duty_ctrl** ▸ **Tune**. Gains here are small numbers (the plant gain is 12 V per unit of duty);
type them into the value fields.

1. **PI** (Kp 0.015, Ki 800, Kd 0). The output rings at the LC resonance, and the ringing grows: up to 31 V and
   down to −20 V in the averaged model (a real converter would trip its protection long before). The controller's
   phase lag adds to the filter's.
2. **PID** (Kd 8·10⁻⁶). D adds the phase lead the filter takes away: 5 V in 0.7 ms with 3.3 % overshoot, and a
   small dip at the load step. Passes.
3. **PID with Kp 0.05**. Faster, and 11.8 % overshoot: 5.59 V. Fails the 5.5 V limit.

![The buck converter: PI, PID and a PID with too much P](../images/blocks/pid_buck_converter.png)

| Step | Overshoot | Settling | Test |
|---|---|---|---|
| PI: no Kd | grows without bound | — | fails 3 of 3 |
| PID: + Kd 8·10⁻⁶ | 3.3 % | 0.7 ms | passes |
| PID, Kp 0.05 | 11.8 % | 0.5 ms | fails (5.59 V) |

## What this plant teaches

- **A lightly damped resonance needs D.** Below the resonance PI is fine; at the resonance the filter turns the
  phase by 180°, and only a derivative's lead keeps the loop stable.
- **The filter on D is part of the design**: *N* is 20 000 rad/s here, close to the resonance. Too low and D
  comes too late; too high and it amplifies switching noise.
- **Real converters** use a *type III compensator*: a PID with an extra filter pole, designed on a Bode plot of
  the filter.

## Experiments

- Change the load to 10 Ω (*load_conductance* initial 0.1): less damping. Do the same gains still pass?
- Lower *N* to 5000: the D term arrives late. What happens to the overshoot?
- Double the capacitor (100 µF → 200 µF in *1/C*): the resonance moves down by √2. Retune.

## Next

Next in this topic: [Drone altitude hold](pid-drone-altitude.md). Or pick another one from the [tutorial overview](index.md).
