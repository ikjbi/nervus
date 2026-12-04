# Tutorial: The catalyst's oxygen storage and the second lambda sensor

| | |
|---|---|
| **You will learn** | how a three-way catalyst stores oxygen, lean and rich breakthrough, a slow outer loop with the sensor after the catalyst trimming the fast inner loop, an ageing front sensor |
| **Before this** | [Lambda control and fuel trims](lambda-control.md) |
| **Level and time** | intermediate, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/catalyst_control.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Engine management ([all tutorials](index.md)) |

This tutorial follows `examples/catalyst_control.py`: why a petrol car has a second lambda sensor after the
catalyst, and how its slow outer loop trims the fast inner loop of the sensor before it.

```bash
uv run python examples/catalyst_control.py      # simulates, saves catalyst_control.nervus, runs the tests
uv run nervus examples/catalyst_control.nervus  # open it in the editor
```

## Oxygen storage

A three-way catalyst does not only convert; it **stores oxygen** (in the ceria of its coating). In lean gas it
takes up the spare oxygen; in rich gas it gives it back to burn the CO and HC. As long as it is neither full nor
empty, the gas leaving it is clean and at lambda = 1, whatever small swings come in. That is why the swings of
[two-point control](lambda-two-point.md) do no harm.

- **Full** (after too long lean): NOx passes through, a **lean breakthrough**.
- **Empty** (after too long rich): CO and HC pass through, a **rich breakthrough**.

Here the storage is a fill level from 0 (empty) to 1 (full), integrating the lambda deviation of the gas that
reaches it:

$$ \dot f = k_{fill}\,(\lambda_{in} - 1), \qquad 0 \le f \le 1 $$

and near the ends (below 5 %, above 95 %) the deviation passes through.

## Two sensors, two loops

- The **wideband sensor before the catalyst** drives the fast **inner loop**: a PI on its lambda, as in the
  [lambda control tutorial](lambda-control.md).
- The **switching sensor after the catalyst** shows the fill level: about 0.6 V half full, towards 0.85 V empty
  (rich), towards 0.1 V full (lean).
- The slow **outer loop** compares that voltage with 0.6 V and moves the inner loop's lambda **target** by up to
  ±3 %, so the storage stays about half full.

![Plant and the two loops](../images/catalyst-model.png)

![The ECU's two loops](../images/catalyst-ecu.png)

Why both? The inner loop is fast but only as right as its sensor. Front sensors age: they get slower and their
reading drifts. The rear sensor sits behind the catalyst, in clean, cooler gas, and ages far less; and what it
measures, the storage, is what matters for the emissions.

## What happens

![The storage and lambda after the catalyst](../images/blocks/catalyst_control.png)

At 20 s the front sensor starts to read 1 % lean (`sensor_offset`). The inner loop believes it and makes the
mixture 1 % rich, and the storage starts to empty.

- **Inner loop only** (orange): it empties in 20 s; from then on the catalyst cannot help, lambda after it is
  0.99 and CO and HC break through. The engine runs rich and nothing in the inner loop notices.
- **With the outer loop** (blue): the rear sensor's voltage rises as the storage empties, the outer loop raises
  the target to 1.01 (the sensor's error), the storage refills to half and stays there. Lambda after the catalyst
  never leaves 1.

The outer loop's final trim, +1 %, is the front sensor's error: ECUs store it and set a fault (such as P2096,
*post-catalyst fuel trim too lean*, or P2097) when it gets too large.

## Experiments

| Try | What you will see |
|---|---|
| `Kp_outer = 0`, `Ki_outer = 0` | the inner loop alone: the catalyst empties at 40 s |
| `sensor_offset = -0.01` | the front sensor reads rich: the storage fills instead, the outer trim ends at −1 % |
| `k_fill = 5` | a smaller (or older) catalyst stores half as much: the same trim, but the storage dips a little further first (to 30 % instead of 34 %) |
| `v_rear_target = 0.45` | a leaner target: the storage settles fuller, at two thirds |
| `Ki_outer = 0.05` | a faster outer loop corrects sooner (the storage stays above 40 %) |
| `Ki_outer = 0.1` | too fast: the outer loop overshoots and the storage keeps swinging between 37 % and 60 % |

The test cases check that the outer loop keeps the storage between 30 % and 70 % with the ageing sensor, and
that without it the storage empties.

## The catalyst monitor

OBD-II checks the catalyst itself with the same storage: the ECU makes the mixture lean, then rich on purpose
and measures how long the rear sensor takes to follow. A worn catalyst stores little and follows fast: **P0420**
*Catalyst system efficiency below threshold*. Try it in the model: set `Kp_outer` and `Ki_outer` to 0, give
`sensor_offset` a step of ±2 % and compare how long the storage takes to empty with `k_fill` = 2.5 and 10.

## Next

Next in this topic: [Boost pressure control with a wastegate](boost-control.md). Or pick another one from the [tutorial overview](index.md).
