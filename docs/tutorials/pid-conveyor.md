# Tutorial: A conveyor belt under load

| | |
|---|---|
| **You will learn** | load disturbances, droop with P control, integral action against it, too much I |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_conveyor.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Motion and mechanics ([all tutorials](index.md)) |

A conveyor should run at the same speed whether it is empty or full of boxes. Each box that arrives brakes the
belt: a load disturbance, the job integral action was invented for.

```bash
uv run python examples/pid_lab.py conveyor
```

## The plant

The motor voltage (0–48 V) sets the belt speed through a first-order lag: 0.05 m/s per volt, time constant 0.8 s.
Boxes put on the belt at 8 s cost the motor 8 V of its voltage (in speed: 0.4 m/s); they leave at 13 s and come
again at 18 s.

$$ 0.8\,\dot v + v = 0.05\,(u - u_{load}) $$

## What good control is here

*Steady belt*: 1.5 m/s ±2 % after 4 s, back within ±2 % 1.5 s after boxes arrive or leave, never above 1.6 m/s.

## Tune it

Right-click the **motor** controller ▸ **Tune**; turn on **Step response** and **Cursors** in the Scope.

1. **P only** (Kp 60, Ki 0). The belt runs at **1.13 m/s** empty and **1.03 m/s** with boxes: P control *droops*
   under load. To give 30 V, P needs 0.5 m/s of error.
2. **PI** (Ki 120). The belt reaches 1.5 m/s in 1.2 s with 0.3 % overshoot, and when the boxes arrive the
   integral adds the 8 V back within a second. Passes.
3. **Too much I** (Ki 600). Faster at first, then **1.78 m/s**: 19 % over. The integral keeps adding voltage
   until the speed is past the setpoint, then has to take it back.

![The conveyor: P, PI and too much I](../images/blocks/pid_conveyor.png)

| Step | Overshoot | Settling (2 %) | Error left | Test |
|---|---|---|---|---|
| P: Kp 60 | 0 % | — | 0.38 m/s | fails 3 of 4 |
| PI: + Ki 120 | 0.3 % | 1.2 s | 0 | passes |
| PI, too much I: Ki 600 | 19 % | 2.1 s | 0 | fails (over 1.6 m/s) |

## What this plant teaches

- **Droop.** P alone answers a load with a lasting speed error; the bigger the load, the bigger the error.
- **I restores the speed** by remembering how much extra voltage the load takes.
- **Ki against Kp.** The ratio Kp/Ki is the *integral time* (0.5 s here). Close to the plant's own time constant
  (0.8 s) it works well; much shorter and the loop overshoots.

## Experiments

- Kp 200 with Ki 120: no overshoot, but the speed creeps to 1.5 m/s and misses the 4 s check. Why does more P
  make the end slower here?
- Make the boxes heavier (amplitude 20 V): the motor reaches its 48 V limit. Look at the output in the Scope.
- Drag Ki slowly from 120 to 600 with **Earlier runs** on and watch the overshoot grow.

## Next

Next in this topic: [A hydraulic cylinder with a dead band](pid-hydraulic.md). Or pick another one from the [tutorial overview](index.md).
