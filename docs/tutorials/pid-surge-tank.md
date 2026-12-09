# Tutorial: A surge tank: averaging level control

| | |
|---|---|
| **You will learn** | when the best tuning is a loose one, smoothing a flow instead of holding a level |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_surge_tank.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Process control ([all tutorials](index.md)) |

A surge tank sits between two processes: batches pour in at the top, and the next process wants a steady flow at
the bottom. The level is free to wander; its only limits are *don't overflow* and *don't run dry*. Here the best
tuning is a deliberately **loose** one, and a tight level controller is the mistake.

```bash
uv run python examples/pid_lab.py surge_tank
```

## The plant

A tank of 10 m² and 4 m height. A steady 0.02 m³/s comes in, and batches add 0.06 m³/s for 60 s of every 200 s.
The controller sets the outflow (0 to 0.1 m³/s):

$$ 10\,\dot h = q_{in} - q_{out} $$

On average 0.038 m³/s comes in, but in bursts of 0.08.

## What good control is here

*Smooth outflow, tank never over- or underflows*: the level between 1 and 3 m, and the outflow between 0.02 and
0.05 m³/s once settled. The next process can take the average, not the bursts.

## Tune it

More outflow lowers the level: the gains are negative. Right-click the **outlet** controller ▸ **Tune**.

1. **Averaging** (Kp −0.04, Ki −0.00005: the saved tuning). The level rides up and down between **2.0 and 2.8 m**
   with each batch, and the outflow changes gently between **0.033 and 0.049 m³/s**. Passes.
2. **Tight** (Kp −1, Ki −0.01). The level hardly moves (1.98 to 2.06 m), because the outflow copies every batch:
   up to **0.084 m³/s**. The tank does nothing; the next process gets the bursts. Fails.
3. **Too loose** (Kp −0.01, no I). The outflow barely changes, and the tank **overflows** at 4 m. Fails.

![Surge tank: averaging, tight and too loose](../images/blocks/pid_surge_tank.png)

| Step | Level | Outflow once settled | Test |
|---|---|---|---|
| Averaging: Kp −0.04 | 2.0 to 2.8 m | 0.033 to 0.049 m³/s | passes |
| Tight: Kp −1, Ki −0.01 | 1.98 to 2.06 m | 0.018 to 0.084 m³/s | fails (outflow) |
| Too loose: Kp −0.01 | 2.0 to 4.0 m (overflows) | 0.011 to 0.020 m³/s | fails 2 of 2 |

## What this plant teaches

- **Know what the loop is for.** Here the level is not the product; a smooth flow is. The tank's volume is what
  absorbs the bursts, and a tight controller throws it away.
- **Averaging control** uses the tank's whole allowed range: a gain just high enough to keep the level inside the
  limits for the biggest expected disturbance.
- **Little I.** The integral is only there so the level does not drift to one end over hours.

## Experiments

- Make the batches bigger (amplitude 0.1): with the averaging gains, does the level reach 3 m? How much more gain
  is needed?
- Turn the integral off (Ki 0): the level settles higher. Is that a problem here?
- With the **Cursors** in the Scope, measure how fast the outflow changes (Δ per Δt) in each tuning.

## Next

Next in this topic: [pH neutralization](pid-ph.md). Or pick another one from the [tutorial overview](index.md).
