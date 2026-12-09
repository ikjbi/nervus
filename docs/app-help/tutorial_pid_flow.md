# Tutorial: Flow control with a noisy meter

| | |
|---|---|
| **You will learn** | a fast loop, measurement noise and why D is left out, valve wear |
| **Before this** | [Position control of a mass-spring-damper](tutorial_mass_spring_damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_flow.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Process control ([all tutorials](tutorials.md)) |

Flow loops are the most common loops in a process plant, and almost all of them are PI: the valve is fast, and
flow meters are noisy. This tutorial shows what a D term does with a noisy measurement: it passes the noise
straight to the valve.

```bash
uv run python examples/pid_lab.py flow
```

## The plant

The controller sets the valve (0–100 %); the valve follows in 1 s; the flow is the opening times 0.5 L/s per %
(the supply pressure). It starts in balance at 20 L/s (40 % open) and is asked for 30 L/s at 2 s. At 25 s the supply pressure drops and the same opening gives 16 % less flow. The meter adds
noise with a standard deviation of 0.4 L/s.

## What good control is here

*Steady flow*: within ±1 L/s of 30 L/s after 8 s, and again 6 s after the pressure drop.

## Tune it

Right-click the **controller** block ▸ **Tune**; turn on **Show samples** in the Scope to see the noise.

1. **P only** (Kp 0.6, Ki 0). The flow stops at **22.3 L/s**: P adds only 0.6 % of valve per L/s of error to
   the 40 % it started with, and 60 % open needs an error of 33 L/s.
2. **PI** (Ki 1.5). 30 L/s after 6.4 s with 3.3 % overshoot, and back after the pressure drop. Passes.
3. **PID** (Kd 0.3). The flow looks the same. Look at the valve: it moves **six times as much** as with PI.

![](../images/blocks/pid_flow.png)

| Step | Overshoot | Settling | Valve movement in steady flow | Test |
|---|---|---|---|---|
| P: Kp 0.6 | 0 % | — (7.7 L/s short) | ±0.24 % | fails 2 of 2 |
| PI: + Ki 1.5 | 3.3 % | 6.4 s | ±0.25 %, 27 %/s of travel | passes |
| PID: + Kd 0.3 | 4.6 % | 7.1 s | ±1.5 %, 173 %/s of travel | passes |

(*Travel* is how far the valve moves per second, summed over every small movement: what wears a valve's packing
and actuator. Kd 1 gives ±4.6 % and 514 %/s.)

## What this plant teaches

- **D amplifies noise.** It differentiates the measurement, and the derivative of noise is large. The block's
  filter (*N* 10 rad/s here) limits it, but only a little noise has to be filtered to cost more than D gains.
- **Fast, self-regulating plants need no D.** The valve's 1 s lag is the only dynamics; PI handles it.
- **Look at the actuator, not only the measurement.** Two loops can give the same flow and very different valve
  life.

## Experiments

- Set the meter's *noise* to 0 and compare PI and PID again: now D does no harm (and little good).
- Kp 3 with Ki 1.5: less overshoot, but P passes noise to the valve too (±1.2 %). Where is the balance?
- Filter the measurement: put a **Transfer Function** 1/(0.2 s + 1) after the meter. Less noise on the valve,
  but a slower loop. Retune.

## Next

Next in this topic: [A compressed-air receiver](tutorial_pid_pressure.md). Or pick another one from the [tutorial overview](tutorials.md).
