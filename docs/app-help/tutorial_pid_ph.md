# Tutorial: pH neutralization

| | |
|---|---|
| **You will learn** | an extremely nonlinear process (the titration curve), tuning for the steepest point |
| **Before this** | [Position control of a mass-spring-damper](tutorial_mass_spring_damper.md) |
| **Level and time** | advanced, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_ph.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Process control ([all tutorials](tutorials.md)) |

Waste water must leave a plant neutral, at pH 7. Base is dosed into an acid stream, and the pH follows the
**titration curve**: flat far from 7, and nearly vertical at 7. A tiny excess of base takes the pH from 4 to 10.
The process gain at the setpoint is enormous, and a hundred times smaller a little way off.

```bash
uv run python examples/pid_lab.py ph
```

## The plant

The base dosing (0–2) minus the acid load (1, then 1.2 from 150 s) mixes into the tank with a 30 s time constant;
the excess base goes through the titration curve (a **1-D Lookup Table**) to a pH:

| excess base | −1 | −0.1 | −0.01 | 0 | 0.01 | 0.1 | 1 |
|---|---|---|---|---|---|---|---|
| pH | 2.0 | 3.1 | 4.2 | 7.0 | 9.8 | 10.9 | 12.0 |

Between −0.01 and 0.01 the pH moves 5.6 units; between 0.1 and 1, only 1.1.

## What good control is here

*Neutral water out*: pH 7 ±0.3 before 150 s, **never below 5.5** when the acid load grows, back within ±0.3 a
minute later, and pH 8 ±0.3 after the setpoint change at 300 s.

## Tune it

Right-click the **dosing** controller ▸ **Tune**.

1. **Gentle PI** (Kp 0.1, Ki 0.01). When the acid load grows by 20 %, the dosing follows too slowly and the pH
   dips to **5.39**. Fails.
2. **PI** (Kp 0.3, Ki 0.02). The dip is **6.39**; settles at pH 8 in 1.4 s. Passes.
3. **Strong PI** (Kp 1, Ki 0.1). The dip is only 6.81. Passes.

![](../images/blocks/pid_ph.png)

| Step | pH after the acid load grows | pH 8 settling | Test |
|---|---|---|---|
| PI: Kp 0.1, Ki 0.01 | dips to 5.39 | 15 s | fails |
| PI: Kp 0.3, Ki 0.02 | dips to 6.39 | 1.4 s | passes |
| PI: Kp 1, Ki 0.1 | dips to 6.81 | 0.4 s | passes |

Why doesn't the strong PI oscillate at pH 7, where the curve is steepest? Because the controller acts on the
**excess base** through the curve: near 7 a small error in pH is a tiny error in base, and the loop's gain there is
the curve's slope times Kp. Far from 7 (an upset to pH 3) the curve is flat, the loop gain is a hundred times
lower, and the same controller is slow to bring the pH back.

## What this plant teaches

- **A nonlinear plant has no single gain.** Tune for the worst point that matters, and check the others.
- **Real pH loops** schedule their gains on the pH, or control a linearized signal (the excess base computed from
  the pH through the inverse curve), or dose in two stages (coarse, then fine).

## Experiments

- Start an upset: set the acid load's final value to 3 (three times the base the pump can give, at full dose
  2). The pH falls to the flat part of the curve and stays there: the dosing pump is too small.
- Change the setpoint to 4 (acid side): settling on the flat part is much slower with the same gains.
- Linearize: put a second **Lookup Table** with the curve's axes swapped after *pH_meter*, so the PID controls
  the excess base. Then one set of gains works everywhere.

## Next

Next in this topic: [A steam heat exchanger in cascade](tutorial_pid_heat_exchanger.md). Or pick another one from the [tutorial overview](tutorials.md).
