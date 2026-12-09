# Tutorial: A robot arm against gravity

| | |
|---|---|
| **You will learn** | a load that changes with the position (gravity), PD sag, I to hold a load, picking up a payload |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_robot_arm.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Motion and mechanics ([all tutorials](index.md)) |

A robot joint lifts an arm against gravity, and the torque gravity takes depends on the angle: nothing when the arm
hangs, the most when it is level. Then it picks up a payload and everything is heavier. Each PID term has a
clear job.

```bash
uv run python examples/pid_lab.py robot_arm
```

## The plant

$$ J \ddot\theta = \tau - 0.5\,\dot\theta - m g l \sin\theta $$

with $J$ = 0.6 kg·m², the end mass $m$ = 1 kg (2 kg after picking up the payload at 5 s), $l$ = 0.5 m, and a motor
limited to ±25 N·m. The arm moves from 0 (hanging down) to 90° (π/2 rad, level).

## What good control is here

*Reaches 90° and holds the payload*: within ±0.02 rad (1.1°) after 2.5 s, overshoot under 0.1 rad, within
±0.03 rad 1.5 s after picking up the payload.

## Tune it

Right-click the **motor** controller ▸ **Tune**.

1. **P only** (Kp 120, Ki 0, Kd 0). The arm swings past to **141°** (57 % overshoot), and oscillates: nothing
   damps it but a little friction.
2. **PD** (Kd 18). No overshoot at all, but the arm hangs **2.3° low** (0.041 rad): the motor needs 4.9 N·m to
   hold the arm level, and PD gives it only with an error. With the payload it sags to 4.7°.
3. **PID** (Ki 150). The integral supplies the holding torque: at 90° in 1.6 s with 5.7 % overshoot, and holding
   the payload within 0.03 rad. Passes.

![The robot arm: P, PD and PID](../images/blocks/pid_robot_arm.png)

| Step | Overshoot | Settling | Error left | Test |
|---|---|---|---|---|
| P: Kp 120 | 57 % | — | oscillates | fails 3 of 3 |
| PD: + Kd 18 | 0 % | — | 2.3° | fails 2 of 3 |
| PID: + Ki 150 | 5.7 % | 1.6 s | 0 | passes |

## What this plant teaches

- **D is damping.** A mass on a joint with little friction is an oscillator; D supplies the damping it lacks.
- **Gravity is a load that changes with the position**, so the holding error of a PD changes with the angle and
  the payload.
- **Feed-forward is the alternative to I**: a robot controller usually adds the gravity torque it can compute
  ($m g l \sin\theta$) to the PID output, so the integral only has to cover what the model misses.

## Experiments

- Ki 600: 18 % overshoot (fails). The integral grows during the long swing up.
- Add gravity feed-forward: a **Gain** of 4.905 from *sin* (the model's `sin` block) into a Sum with the PID
  output. With feed-forward, try PD alone again.
- Set the payload mass to 3 kg: at 90° the motor needs 9.8 N·m. Does the arm still pass?

## Next

Next in this topic: [Magnetic levitation: an unstable plant](pid-maglev.md). Or pick another one from the [tutorial overview](index.md).
