# Tutorial: Ball and beam: cascade control

| | |
|---|---|
| **You will learn** | cascade control, a double integrator, why the inner loop must be faster |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_ball_beam.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Motion and mechanics ([all tutorials](index.md)) |

A ball rolls on a beam that a motor tilts. To move the ball you tilt the beam, and to tilt the beam you drive
the motor: two loops, one inside the other. This is **cascade control**, and the order of tuning matters: the
inner loop first, and much faster than the outer.

```bash
uv run python examples/pid_lab.py ball_beam
```

## The plant

The ball accelerates with the beam's angle, $\ddot x = \tfrac{5}{7} g\,\theta$ (a rolling ball), so the position
is a double integral of the angle. The beam's motor turns it at up to 3 rad/s. Two controllers:

- **inner, beam_motor** (`Kp_in`): the beam angle, from an angle setpoint. P is enough: the motor integrates its
  speed into an angle by itself.
- **outer, tilt** (`Kp`, `Ki`, `Kd`): the ball position, giving the angle setpoint, limited to ±0.25 rad.

## What good control is here

*Ball rolls to 30 cm*: within ±1 cm after 8 s, overshoot under 3 cm.

## Tune it

Two Scopes: **scope** (ball) and **inner_loop** (beam angle). Use **Simulation ▸ All Scopes in One Window** to see
both on one time axis. Right-click **tilt** ▸ **Tune**, then **+ Add** ▸ *beam_motor* ▸ `Kp_in`.

1. **Outer P only** (Kp 2, Ki 0, Kd 0). The ball overshoots to 1.38 m, swings back to −0.67 m and keeps going:
   a double integrator with only P is an undamped oscillator.
2. **PD** (Kd 1.2). At 30 cm in 2.2 s with no overshoot. Passes.
3. **PID** (Ki 0.1). Not needed for the step (the double integrator has no steady error), but it holds the ball
   on a beam that is not quite level. 2 % overshoot, 1.9 s.
4. **Slow inner loop** (`Kp_in` 5 instead of 40). The beam now lags the angle it is given, and the outer loop
   sees a slower plant than it was tuned for: 6.5 % overshoot, 6.4 s.

![Ball and beam: the outer loop's steps and a slow inner loop](../images/blocks/pid_ball_beam.png)

| Step | Overshoot | Settling | Test |
|---|---|---|---|
| P: Kp 2 | 360 % | — | fails 2 of 2 |
| PD: + Kd 1.2 | 0 % | 2.2 s | passes |
| PID: + Ki 0.1 | 2 % | 1.9 s | passes |
| PID, slow inner loop: Kp_in 5 | 6.5 % | 6.4 s | passes |

## What this plant teaches

- **Cascade**: the inner loop makes an awkward actuator (a motor's speed) into a simple one (an angle you can
  ask for). Tune it first, with the outer loop off.
- **Rule of thumb: inner at least 5 times faster than outer.** `Kp_in` 40 gives the beam a 25 ms time constant;
  at 5, 200 ms, and the outer loop starts to feel it.
- **A double integrator needs D** (or an inner velocity loop): P alone oscillates for ever.

## Experiments

- Set the angle limit of *tilt* (upper/lower) to ±0.1 rad: the ball cannot accelerate as hard. What happens to
  the overshoot?
- Tilt the beam: add a **Constant** of 0.01 rad to the beam angle before *rolling*. PD now stops off target; I
  finds the level.
- Lower `Kp_in` to 2: is the outer loop still stable?

## Next

Next in this topic: [Flow control with a noisy meter](pid-flow.md). Or pick another one from the [tutorial overview](index.md).
