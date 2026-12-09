# Tutorial: Magnetic levitation: an unstable plant

| | |
|---|---|
| **You will learn** | an unstable plant, a minimum gain, why D is essential, a smoothed setpoint |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_maglev.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Motion and mechanics ([all tutorials](index.md)) |

A steel ball floats under an electromagnet. Closer to the magnet it pulls harder, so the ball either falls or
jumps up and sticks: the plant is **unstable**. Every other tutorial's plant settles somewhere by itself; this one
only stays where the controller holds it, and that changes the rules.

```bash
uv run python examples/pid_lab.py maglev
```

## The plant

Linearized at a 10 mm gap, with $x$ the ball's movement up (towards the magnet) and $\Delta i$ the coil current
above what holds the ball's weight:

$$ \ddot x = 1960\,x + 30\,\Delta i $$

The $1960\,x$ term is the instability: a ball 1 mm too high is pulled up with 1.96 m/s² more. The coil's current
follows the command with a 2 ms lag, limited to ±2 A. The setpoint, 2 mm higher at 0.2 s, is smoothed with a
30 ms lag (a step would kick the ball), and at 0.6 s someone taps the ball (5 ms of 0.3 m/s²).

## What good control is here

*Floats where it is told*: within ±0.1 mm of the new position after 0.25 s, overshoot under 0.5 mm, back within
±0.1 mm 0.2 s after the tap.

## Tune it

Right-click the **coil** controller ▸ **Tune**. Keep the Scope's time short: everything happens in a second.

1. **P only** (Kp 300, Ki 0, Kd 0). The ball oscillates, the swing grows, and it is lost: P alone cannot hold an
   unstable plant that has no damping of its own.
2. **PD** (Kd 6). Stable. But the ball floats **0.56 mm** past where it should: the magnet's pull grows with the
   movement (the $1960\,x$), and P can only hold against it with an error. Fails all three checks.
3. **PID** (Ki 3000). The integral removes the offset: settled in 0.22 s with 13 % overshoot (0.27 mm), and back
   after the tap. Passes.
4. **Kp too low** (60). Below 1960 / 30 = 65 A/m the magnet's own pull is stronger than the controller's P:
   only the integral holds the ball, it overshoots by 85 % and ends a millimetre from where it should.

![Magnetic levitation: PD, PID and too little P](../images/blocks/pid_maglev.png)

| Step | Overshoot | Settling | Test |
|---|---|---|---|
| PD: Kp 300, Kd 6 | 28 % | — (0.56 mm off) | fails 3 of 3 |
| PID: + Ki 3000 | 13 % | 0.22 s | passes |
| PID, Kp too low: 60 | 85 % | — (1 mm off) | fails 3 of 3 |

## What this plant teaches

- **An unstable plant has a minimum gain**, not only a maximum. Here Kp must exceed 65 A/m before anything holds.
- **D is not optional**: the open plant has no damping, and P alone only turns the instability into an
  oscillation.
- **Smooth the setpoint.** The new position is approached through a 30 ms lag; with a plain step the D term
  would kick the ball hard (set the *setpoint* block's denominator to [0.0001, 1] and see).

## Experiments

- Slow the coil (*coil_lag* denominator [0.01, 1]): the lag eats the phase D gives. Which gains still hold?
- Lower Kd step by step from 6 with **Earlier runs** on: where does the ball start to ring?
- Raise the tap to 3 m/s²: the coil hits its ±2 A limit. Is the ball lost?

## Next

Next in this topic: [Ball and beam: cascade control](pid-ball-beam.md). Or pick another one from the [tutorial overview](index.md).
