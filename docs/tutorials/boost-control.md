# Tutorial: Boost pressure control with a wastegate

| | |
|---|---|
| **You will learn** | a turbocharger and its lag, a wastegate, feed-forward map plus PI correction, limiting a controller's authority against windup, overboost protection |
| **Before this** | [Idle speed control](idle-speed-control.md) |
| **Level and time** | intermediate, about 40 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/boost_control.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Air path and diesel ([all tutorials](index.md)) |

This tutorial follows `examples/boost_control.py`: a turbocharged engine accelerating at full throttle in third
gear, and the ECU function that holds its boost pressure with the **wastegate**.

```bash
uv run python examples/boost_control.py      # simulates, saves boost_control.nervus, runs the tests
uv run nervus examples/boost_control.nervus  # open it in the editor
```

## The turbocharger and the wastegate

A turbocharger is a turbine in the exhaust driving a compressor in the intake. The more exhaust energy (engine
speed × load), the faster it spins and the more **boost** it makes. Left alone it would make too much at high
speed, so a valve, the **wastegate**, lets part of the exhaust go past the turbine:

- wastegate shut: all the exhaust drives the turbine, the most boost;
- wastegate open: most of it goes past, little boost.

Two things make it hard to control: the turbo needs time to spin up (**turbo lag**, `tau_turbo` = 0.6 s here),
and at low engine speed it cannot make the target at all, however shut the wastegate is.

## The model

![The plant and the ECU's boost task](../images/boost-model.png)

**Plant**: the driver floors the pedal at 2 s and lifts off from 12 s to 15 s, while the engine speed rises from
1500 rpm by 150 rpm per second. The turbo's available boost grows with the engine speed and the load
(`turbo_room_bar`, a lookup table), the wastegate takes up to 85 % of it away, and the turbo lag and the
wastegate actuator (`tau_wg` = 0.1 s) are first-order lags.

**ECU** (`ECU`, an atomic subsystem running every 10 ms):

![The boost task](../images/boost-ecu.png)

- **Target**: 1.0 bar (no boost) up to 20 % pedal, rising to `p_max` = 2.2 bar absolute at full pedal.
- **Feed-forward** (`wastegate_map`, a 2-D table of target × engine speed): the wastegate position that gives the
  target for a turbo as the map assumes it. It does most of the work, at once.
- **PI** (`pi`) on the boost error. It corrects what the map gets wrong, such as an older turbo or the altitude,
  but only within ±`pi_limit` (0.15) of the map.
- **Limits**: the wastegate between shut (0) and open (1).
- **Overboost protection** (`overboost`, a relay): above `p_overboost` = 2.5 bar the wastegate opens fully and the
  torque is halved, and it stays so until the boost is below 2.1 bar.

$$ x_{wg} = \mathrm{sat}_{[0,1]}\bigl(x_{map}(p_{target}, n) - u_{PI}\bigr), \qquad |u_{PI}| \le 0.15 $$

## What happens

![Boost and wastegate](../images/blocks/boost_control.png)

1. At 2 s the target jumps to 2.2 bar. At 1800 rpm the turbo cannot make it: the wastegate shuts and the boost
   rises as fast as the turbo spins up.
2. At about 6 s (2400 rpm) the turbo can make 2.2 bar. The wastegate starts to open, and with the engine speed
   rising it keeps opening to hold the target. The boost overshoots by 0.05 bar.
3. The lift-off at 12 s opens the wastegate fully; at 15 s the boost returns within about 1.5 s, since the turbo is
   still spinning.

The thin orange line is the same with `pi_limit` = 0.6. While the wastegate was shut (steps 1 and 2) the PI kept
integrating the error the turbo could not remove, and once the turbo caught up, that stored correction held the
wastegate shut too long: 2.42 bar, close to the overboost limit. This is **integrator windup through an outer
limit**: the PI's own clamping only knows its own limits, not that the wastegate was already shut. Limiting how
far the PI may move the output from the feed-forward is the simplest cure, and a common one in ECUs.

## Experiments

To try one: change the value in the **Model Workspace** tab, press **▶** and compare with the previous run in
the **Data Inspector** (Ctrl+I). **Ctrl+Z** undoes the change.

| Try | What you will see |
|---|---|
| `pi_limit = 0.6` | windup: the boost overshoots to 2.42 bar |
| `Kp_wg = 0`, `Ki_wg = 0` | the map alone: 2.22 bar, close, because the map matches the turbo exactly |
| the same, and `turbo_eff = 0.9` | the map alone with an older turbo: 2.10 bar, 0.1 bar short; with the PI back on it reaches 2.2 |
| `wg_stuck = 1` | the wastegate sticks shut at 9 s: the overboost protection trips at 2.5 bar, halves the torque, and the boost falls |
| `tau_turbo = 1.2` | a bigger, slower turbo: more lag on the way up |

The test cases in the **Test Manager** check that the target is held, that an older turbo is corrected and that a
stuck wastegate trips the protection. **Code ▸ Generate C** on the `ECU` block gives the boost task as ECU code.

## Compare with your car

Many cars report the boost over OBD-II as the intake manifold pressure (`map`, kPa absolute: 100 kPa is no
boost) and some the turbo's target too (as a manufacturer PID). Record `map`, `rpm` and `engine_load` while you
pull away in third gear and look at how long the boost takes to reach its plateau.

## Next

Next in this topic: [The charge air cooler and the intake air temperature](charge-air-cooler.md). Or pick another one from the [tutorial overview](index.md).
