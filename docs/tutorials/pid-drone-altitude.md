# Tutorial: Drone altitude hold

| | |
|---|---|
| **You will learn** | a double integrator against gravity, feed-forward against integral action, a downdraft |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_drone_altitude.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Vehicles, ships and aircraft ([all tutorials](index.md)) |

A quadcopter holds its height with thrust against gravity. The height is the double integral of the net force,
and the thrust that just holds the weight (11.8 N for 1.2 kg) is needed all the time. That can come from the
integral, or it can be computed and added: **feed-forward**. This tutorial compares both.

```bash
uv run python examples/pid_lab.py drone_altitude
```

## The plant

$$ m\,\ddot z = T - m g - 0.3\,\dot z - F_{down} $$

with $m$ = 1.2 kg and thrust $T$ from 0 to 29.4 N (2.5 times the weight). The drone hovers at 2 m and is told to
climb to 10 m at 1 s. At 14 s it flies into a 2.5 N downdraft. The thrust is the PID output plus the workspace
variable `hover` (11.77 N), the feed-forward.

## What good control is here

*Climbs to 10 m and holds it*: overshoot under 1 m, within ±0.3 m 10 s after the start, back within ±0.3 m 5 s
after the downdraft.

## Tune it

Right-click the **altitude** controller ▸ **Tune**, then **+ Add** ▸ *Workspace variable* ▸ `hover`.

1. **PD, no feed-forward** (`hover` 0, Ki 0). The PD has to hold the weight by itself, and it needs 1.5 m of error
   to give 11.8 N: the drone hovers at **8.5 m**, and lower in the downdraft.
2. **PID, no feed-forward** (`hover` 0, Ki 0.3). The integral slowly builds up the hover thrust: 9.2 m after
   25 s, still climbing. A larger Ki gets there sooner, with overshoot.
3. **PD + feed-forward** (`hover` 11.77, Ki 0). The weight is covered from the start: 10 m in 3.2 s, no
   overshoot. But the downdraft is not in the feed-forward: it pushes the drone down to **9.69 m**, and PD holds it
   there. Fails that check.
4. **PID + feed-forward** (Ki 0.3, saved). The feed-forward does the big part, the integral the rest: 2.2 %
   overshoot, and back at 10 m after the downdraft. Passes.

![Drone altitude: with and without feed-forward and integral](../images/blocks/pid_drone_altitude.png)

| Step | Overshoot | Settling | In the downdraft | Test |
|---|---|---|---|---|
| PD, no feed-forward | 0 % | — | 8.2 m | fails 2 of 3 |
| PID, no feed-forward | 0 % | — | 9.0 m | fails 2 of 3 |
| PD + feed-forward | 0 % | 3.2 s | 9.69 m | fails 1 |
| PID + feed-forward | 2.2 % | 9.6 s | 10 m | passes |

## What this plant teaches

- **Feed-forward for what you know, feedback for what you don't.** The weight is known: add it. The downdraft is
  not: the integral finds it.
- **An integral that must carry a big constant load is slow** to build it up, and overshoots when it is fast
  enough. Feed-forward leaves it only the small part.
- **A double integrator needs D** (as in the ball and beam): P alone would make the drone bob up and down.

## Experiments

- Set `hover` to 13 (the battery got lighter, or the estimate is wrong): the integral corrects the error, and the
  feed-forward still did most of the work.
- Set Kd to 0: watch the drone oscillate around 10 m.
- Raise the downdraft to 18 N: the thrust reaches its 29.4 N limit. What happens to the height, and to the
  integral when the downdraft ends?

## Next

Next in this topic: [Quadcopter roll: rate and angle loops](pid-quad-attitude.md). Or pick another one from the [tutorial overview](index.md).
