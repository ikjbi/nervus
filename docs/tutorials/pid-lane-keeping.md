# Tutorial: Lane keeping

| | |
|---|---|
| **You will learn** | a plant whose gain depends on the speed, PD on the lateral offset, a crosswind |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_lane_keeping.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Vehicles, ships and aircraft ([all tutorials](index.md)) |

A lane-keeping assist steers the car to the middle of the lane. The same steering angle turns the car faster at
higher speed, and its heading moves it sideways faster too: the plant's gain grows with the **square of the
speed**. Gains tuned at one speed are wrong at another.

```bash
uv run python examples/pid_lab.py lane_keeping
```

## The plant

A kinematic bicycle model with a 2.7 m wheelbase at speed $v$ (the workspace variable `v`, 25 m/s = 90 km/h):

$$ \dot\psi = \frac{v}{2.7}\,\delta, \qquad \dot y = v\,\psi + w $$

The steering actuator lags 0.1 s and is limited to ±0.05 rad at the wheels. The setpoint moves the car 0.5 m to
the left at 1 s; from 7 s a crosswind pushes it sideways at 0.3 m/s ($w$).

## What good control is here

*Stays in the lane*: overshoot under 0.15 m, within ±5 cm after 4 s, within ±10 cm in the crosswind.

## Tune it

Right-click the **steering** controller ▸ **Tune**, then **+ Add** ▸ *Workspace variable* ▸ `v`.

1. **90 km/h** (saved: Kp 0.04, Ki 0.01, Kd 0.04). 0.5 m to the left with 8 % overshoot, and 7.6 cm off in the
   crosswind. Passes.
2. **126 km/h** (`v` 35). The plant is twice as strong (35²/25²): faster, 9.7 % overshoot, and still passing. The
   steering now runs into its ±0.05 rad limit.
3. **43 km/h** (`v` 12). The plant is four times weaker: the car drifts **13 cm** in the crosswind before the
   integral catches up, and 16 % overshoot. Fails.
4. **No D** (Kd 0). The car weaves across the lane, wider each time. A double integrator again.

![Lane keeping at three speeds, and without D](../images/blocks/pid_lane_keeping.png)

| Step | Overshoot | In the crosswind | Test |
|---|---|---|---|
| 90 km/h | 8.3 % | up to 0.58 m | passes |
| 126 km/h | 9.7 % | up to 0.56 m | passes |
| 43 km/h | 16 % | up to 0.63 m | fails 2 of 3 |
| No D | 490 % | leaves the lane | fails 3 of 3 |

## What this plant teaches

- **Gain scheduling.** A real lane-keeping controller divides its gains by the speed (or its square), or uses a
  model that knows the speed: one set of gains is a compromise.
- **D on a double integrator** again: the heading is the integral of the steering, the offset the integral of the
  heading.
- **Limits are part of comfort and safety.** ±0.05 rad at the wheels is a gentle correction; the system must never
  steer the car hard.

## Experiments

- Schedule the gains: in the **Model Workspace** set Kp to `0.04 * (25 / v) ** 2`, Ki to `0.01 * (25 / v) ** 2`
  and Kd to `0.04 * (25 / v) ** 2`. At 43 km/h the crosswind now costs 8.8 cm instead of 13 and that check passes; the lane change is still too slow
  for the 4 s check. What else would you schedule?
- Raise the crosswind to 1 m/s: the steering limit is reached. How far does the car drift?
- Slow the steering actuator to 0.3 s: which gain has to change?

## Next

Next in this topic: [Wind turbine pitch control](pid-wind-turbine.md). Or pick another one from the [tutorial overview](index.md).
