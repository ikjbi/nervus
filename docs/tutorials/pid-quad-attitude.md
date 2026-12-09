# Tutorial: Quadcopter roll: rate and angle loops

| | |
|---|---|
| **You will learn** | the cascade in every flight controller, a noisy gyro, a gust |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_quad_attitude.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Vehicles, ships and aircraft ([all tutorials](index.md)) |

A flight controller holds a quadcopter level with a cascade in each axis: an inner loop on the **rate** from the
gyro (fast, the motors' job) and an outer loop on the **angle** (from the attitude estimate) that asks for a rate.
The settings screen of every hobby flight controller has exactly these gains, often called *rate PID* and
*angle P*.

```bash
uv run python examples/pid_lab.py quad_attitude
```

## The plant

Roll inertia $J$ = 0.01 kg·m²; the motors give a torque with a 20 ms lag, limited to ±0.5 N·m; the gyro is noisy
(0.02 rad/s) and sampled every 2 ms. The quadcopter rolls 0.3 rad (17°) at 0.2 s, and a gust pushes with 0.05 N·m
from 1.5 s.

- **rate_ctrl** (inner, `Kp_in` 0.2, `Ki_in` 2, `Kd_in` 0.002): from the rate setpoint and the gyro to the torque.
- **angle_ctrl** (outer, `Kp` 8): from the angle setpoint to a rate setpoint, limited to ±4 rad/s.

## What good control is here

*Rolls 0.3 rad and holds against the gust*: overshoot under 0.05 rad, within ±0.015 rad after 0.6 s, back within
±0.02 rad 0.5 s after the gust.

## Tune it

Scopes **scope** (angle) and **inner_loop** (rate); open **All Scopes in One Window**. Right-click **angle_ctrl** ▸
**Tune**, then **+ Add** ▸ *rate_ctrl* ▸ `Kp_in`, `Ki_in`.

1. **Inner P** (`Ki_in` 0). The roll is fine (0.5 % overshoot), but the gust's torque needs a rate error to be
   answered, and the outer P turns that into an angle error: the quad leans **0.03 rad** off. Fails.
2. **Inner PID** (saved). The rate integral takes the gust: back to 0.30 rad. Passes.
3. **Outer Kp 30**. The angle loop now asks for rates the inner loop cannot follow that fast: 51 % overshoot.
4. **Inner Kp 0.05**. The inner loop is too slow for the outer one: the quad wobbles, and after the gust it ends at 0.58 rad.

![Quadcopter roll: the inner loop and the outer gain](../images/blocks/pid_quad_attitude.png)

| Step | Overshoot | Settling | After the gust | Test |
|---|---|---|---|---|
| Inner P | 0.5 % | 0.30 s | 0.27 rad | fails 1 |
| Inner PID | 0 % | 0.53 s | 0.30 rad | passes |
| Outer Kp 30 | 51 % | 1.3 s | 0.30 rad | fails 2 |
| Inner Kp 0.05 | 119 % | — | wobbling | fails 3 |

## What this plant teaches

- **The rate loop is where disturbances are fought.** Gusts, a heavier camera, a weak motor: all of them are
  torques, and the rate loop's integral (often called *I-term* in the configurator) takes them.
- **The angle loop is usually P only.** Its plant is an integrator (rate → angle), which needs no I.
- **Tune inside out.** Flight controller tuning guides start in *acro* mode (rate loop only) for this reason.

## Experiments

- Raise the gyro noise to 0.1 rad/s and look at the motor torque: what does `Kd_in` do with noise? Try `Kd_in` 0.
- Halve the motors' lag (0.02 → 0.01 s): how high can `Kp_in` go now?
- Make the quad heavier (*1/J* 100 → 50): the same gains are now half as strong.

## Next

Next in this topic: [A ship's autopilot](pid-ship-heading.md). Or pick another one from the [tutorial overview](index.md).
