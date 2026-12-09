# Tutorial: Grid frequency control

| | |
|---|---|
| **You will learn** | droop (P) and secondary control (I), why the frequency dip depends on inertia and not on the gains |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_grid_frequency.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Electrical and power ([all tutorials](index.md)) |

The grid's frequency is the balance of power: when load grows faster than generation, the rotating machines slow
down and the frequency falls. Every power plant answers with a **P** controller (the *droop*), and a few with an
**I** controller (the *secondary control*) that brings the frequency back to 50 Hz. Both are here.

```bash
uv run python examples/pid_lab.py grid_frequency
```

## The plant

In per-unit (1 = the rated power), with the inertia constant $H$ = 5 s and the load's own damping $D$ = 1:

$$ 2H\,\Delta\dot f = \Delta P_{turbine} - \Delta P_{load} - D\,\Delta f $$

The governor's command reaches the turbine through a valve (0.2 s) and the turbine itself (6 s), limited to ±0.3.
At 2 s the load grows by 10 %. The **frequency** block shows it in Hz: $50\,(1 + \Delta f)$.

## What good control is here

*Frequency held*: never below 49.1 Hz (load shedding starts at 49.0), and back within ±0.02 Hz of 50 Hz after a
minute.

## Tune it

Right-click the **governor** ▸ **Tune**.

1. **Droop only** (Kp 20, Ki 0). The frequency falls to **49.13 Hz** and recovers to **49.76 Hz**, where it stays.
   Kp 20 is a 5 % droop: the plant gives 100 % more power for a 5 % frequency drop, so 10 % more load costs
   0.5 % of 50 Hz (0.24 Hz, a little less because the load's damping helps).
2. **+ Ki 1**. The integral brings the frequency back to 50 Hz within a minute. Passes.
3. **+ Ki 5**. The frequency overshoots and swings: at 70 s it is still 0.5 Hz off. The 6 s turbine cannot follow
   such a fast integral. Fails.

![Grid frequency: droop, droop with secondary control, and too much I](../images/blocks/pid_grid_frequency.png)

| Step | Lowest | After a minute | Test |
|---|---|---|---|
| Droop only: Kp 20 | 49.13 Hz | 49.76 Hz | fails |
| + Ki 1 | 49.14 Hz | 50.00 Hz | passes |
| + Ki 5 | 49.17 Hz | 49.5 Hz (swinging) | fails |

The lowest point is almost the same in all three: in the first seconds the turbine has not moved yet, and only
the **inertia** of the machines (and the governor's ±0.3 limit) decides how far the frequency falls.

## What this plant teaches

- **Droop is P control on purpose.** With many plants on one grid, each with P control, they share a load step
  in proportion to their size. If every plant had an I term, they would fight over who holds the frequency.
- **Secondary control is a slow I**, in one place (the grid operator), taking minutes rather than seconds.
- **Inertia sets the first dip**, not the controller: grids with less rotating mass (more solar and wind) fall
  faster and deeper, which is why they buy *synthetic inertia* and fast reserves.

## Experiments

- Halve the inertia (the **1/2H** gain to 0.2): how low does the frequency go now?
- Set the governor's limits to ±0.1: the plant does not have the reserve for a 10 % step.
- Kp 10 (a 10 % droop): a larger lasting error without I. With Ki 1 the end is the same.

## Next

Next in this topic: [A CC/CV battery charger](pid-battery-charger.md). Or pick another one from the [tutorial overview](index.md).
