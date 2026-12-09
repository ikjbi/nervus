# Tutorial: A hydraulic cylinder with a dead band

| | |
|---|---|
| **You will learn** | an integrating plant (P is enough), a valve dead band, why I only adds overshoot here |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_hydraulic.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Motion and mechanics ([all tutorials](index.md)) |

A proportional valve sends oil into a cylinder: the valve sets the piston's **speed**, so the position is the
integral of the valve opening. A plant that integrates by itself needs no integral in the controller, and here an
I term only makes things worse. The valve also has a dead band: its spool must move 5 % before any oil flows.

```bash
uv run python examples/pid_lab.py hydraulic
```

## The plant

The valve command (−1 to 1) moves the spool with a 30 ms lag; a **Dead Zone** of ±0.05 (the `dead_band` variable)
passes nothing inside it; at full opening the piston moves 0.5 m/s:

$$ \dot x = 0.5 \cdot \mathrm{deadzone}(u_{spool}) $$

## What good control is here

*Moves to 200 mm and stays*: within ±2.5 mm after 2 s, no overshoot over 5 mm.

## Tune it

The model is saved as a **P controller**, and that is the answer. Right-click the **valve** controller ▸ **Tune**.

1. **P** (Kp 25). The cylinder moves to 199 mm in 0.5 s and stops: **1 mm short**. That millimetre is the dead
   band: 0.05 / 25 = 2 mm of error is needed before the valve passes oil, and the piston coasts a little further.
   Passes.
2. **PI** (Ki 100). The integral pushes the valve through the dead band and removes the millimetre, but it
   brings **6.3 mm of overshoot** (3 %) on the way. Fails.
3. **Weak P** (Kp 8). The dead band now costs 6 mm: 0.05 / 8. Fails.

![The cylinder: P, PI and a weak P](../images/blocks/pid_hydraulic.png)

| Step | Overshoot | Settling | Error left | Test |
|---|---|---|---|---|
| P: Kp 25 | 0 % | 0.50 s | 1.0 mm | passes |
| PI: + Ki 100 | 3.2 % | 0.84 s | 0 | fails (overshoot) |
| P, weak: Kp 8 | 0 % | — | 6.3 mm | fails |

## What this plant teaches

- **An integrating plant needs no I** to remove a steady error from a setpoint change: the plant itself keeps
  moving until the error is 0 (or inside the dead band).
- **A dead band costs P a fixed error** of dead band / Kp. Raise Kp (80: 0.6 mm), or compensate the dead band in
  the controller (jump over it).
- **I and a dead band can hunt**: the integral grows inside the band until the valve opens, the piston jumps,
  and the integral grows the other way. Here the spool lag keeps it from a full limit cycle; on a real valve with
  friction it often does not.

## Experiments

- Set `dead_band` to 0.15: P now stops 5 mm short.
- Kp 80: overshoot 2.3 % (4.5 mm), just within 5 mm, error 0.6 mm.
- Add a constant load: put a **Constant** of −0.02 into a Sum before *flow_to_speed* (a weight pulling the piston
  back). Now P needs a lasting error to hold the weight, and I has a real job.

## Next

Next in this topic: [A robot arm against gravity](pid-robot-arm.md). Or pick another one from the [tutorial overview](index.md).
