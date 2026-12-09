# Tutorial: Wind turbine pitch control

| | |
|---|---|
| **You will learn** | a plant gain that grows with the wind, why one set of gains is a compromise, a rate-limited actuator |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_wind_turbine.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Vehicles, ships and aircraft ([all tutorials](index.md)) |

Above its rated wind speed a wind turbine makes all the power it may, and turns its blades (*pitch*) to spill the
rest of the wind, holding the rotor at its rated speed. How strongly the pitch changes the torque depends on the
wind: in a strong wind a degree of pitch changes far more. The controller sees a different plant in every wind.

```bash
uv run python examples/pid_lab.py wind_turbine
```

## The plant

In per-unit torque, with the wind $V$ and the pitch $\beta$ (degrees):

$$ J\,\dot\omega = \frac{V^2}{13^2}\left(1 - \frac{\beta}{25}\right) - 1 $$

At the rated 13 m/s and no pitch the aerodynamic torque just matches the generator's (1). The wind steps to 17 m/s
at 20–25 s and to 23 m/s at 60–65 s (the **weather** Scope). The pitch is 0–30°, moved at most 8°/s.

The sensitivity of the torque to the pitch is $V^2/(13^2 \cdot 25)$: at 23 m/s it is **3.1 times** what it is at
13 m/s.

## What good control is here

*Rotor at rated speed in every wind*: 1.6 rad/s ±10 % at 17 m/s and at 23 m/s once the pitch has caught up, and
never over 2.0 rad/s (the overspeed protection).

## Tune it

The rotor is too fast when the speed is above the setpoint, and then the pitch must **increase**: the model feeds
the controller with the negative setpoint and speed, so the gains are positive. Right-click **pitch_ctrl** ▸
**Tune**.

1. **Weak** (Kp 4, Ki 1.5). When the wind rises, the pitch follows too slowly: the rotor reaches **2.47 rad/s**, an
   overspeed trip. Fails.
2. **Saved** (Kp 15, Ki 5): 1.92 rad/s at the worst, back within 10 % in seconds. Passes.
3. **Strong** (Kp 60, Ki 20): 1.69 rad/s at the worst. Also passes, here; in a real turbine strong gains excite
   the tower and the drive train, which this model leaves out.

![Wind turbine: weak, saved and strong gains](../images/blocks/pid_wind_turbine.png)

| Step | Highest rotor speed | Test |
|---|---|---|
| Kp 4, Ki 1.5 | 2.47 rad/s | fails 3 of 3 |
| Kp 15, Ki 5 | 1.92 rad/s | passes |
| Kp 60, Ki 20 | 1.69 rad/s | passes |

## What this plant teaches

- **The plant gain changes with the operating point** (the wind), so a fixed set of gains is too weak at the low
  end or too strong at the high end. Real turbines **schedule** the gains on the pitch angle: lower gains at large
  pitch (strong wind).
- **A rate-limited actuator** (8°/s) sets how fast any controller can respond to a gust.
- **What the model leaves out decides the real limit**: tower and blade vibrations make high gains dangerous even
  where this model says they are fine.

## Experiments

- Schedule the gains: multiply the PID output by a **Lookup Table** of the pitch (1 at 0°, 0.4 at 20°) and retune
  at 13 m/s.
- Make a gust instead of a step: change the *wind* table to 13 → 20 → 13 m/s within 5 s.
- Halve the pitch rate (4°/s): which gains can still keep the rotor under 2 rad/s?

## Next

That was the last tutorial on pid control by example. Continue with powertrain and engine control: [Engine operating modes](engine-modes.md), or pick another one from the [tutorial overview](index.md).
