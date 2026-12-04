# Tutorial: Lambda in a diesel: the smoke limiter

| | |
|---|---|
| **You will learn** | why a diesel runs lean, black smoke and lambda, the smoke limiter (fuel capped by the measured air), turbo lag as a feedback loop |
| **Before this** | [Boost pressure control with a wastegate](boost-control.md) |
| **Level and time** | beginner, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/diesel_smoke_limit.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Air path and diesel ([all tutorials](index.md)) |

This tutorial follows `examples/diesel_smoke_limit.py`: why a turbo diesel hesitates for a moment when you floor
it at low engine speed, and the ECU function behind it, the **smoke limiter**.

```bash
uv run python examples/diesel_smoke_limit.py      # simulates, saves diesel_smoke_limit.nervus, runs the tests
uv run nervus examples/diesel_smoke_limit.nervus  # open it in the editor
```

## A diesel always runs lean

A petrol engine controls its torque with the throttle (the air) and keeps lambda at 1. A diesel has no throttle:
it takes in all the air it can and controls the torque with the **fuel** injected. So its lambda changes with the
load: 3 to 5 at light load, down to about 1.2 at full load.

With too little air for the fuel the fuel cannot burn completely: **black smoke**, soot. Below about lambda 1.2
the soot rises steeply. Today's particulate filter catches it, but must then burn it off (regenerate) more often.

The stoichiometric air-fuel ratio of diesel fuel is 14.5, so for a fuel mass $q$ per stroke and an air mass
$m_{air}$:

$$ \lambda = \frac{m_{air}}{14.5\,q} $$

## The smoke limiter

When you floor the accelerator at 1500 rpm, the driver's fuel request jumps from 11 to 45 mg per stroke at once.
The air does not: the turbo needs a second or two to spin up. The ECU therefore caps the fuel at what the
**measured** air (from the air flow sensor) can burn cleanly:

$$ q = \min\left(q_{driver},\ \frac{m_{air,meas}}{14.5\,\lambda_{min}}\right) $$

and the torque follows the boost instead of the pedal. Real ECUs take $\lambda_{min}$ from a map over engine speed
(and the boost, and the altitude); here it is one number, `lambda_min` = 1.2.

## The model

![Engine, turbo and ECU](../images/diesel-smoke-model.png)

- **ECU** (10 ms): the driver's request from the pedal (3 to 45 mg), the smoke limit from the air flow sensor,
  the smaller of the two (MinMax), and a flag when the limit is the smaller.
- **Turbo**: the boost above ambient grows with the fuel (the exhaust energy), with the turbo lag
  `tau_turbo` = 1.2 s.
- **Air**: 430 mg per stroke at 1 bar (a 1.6 L engine, 400 cc per cylinder) times the boost; the air flow sensor
  is a little slow (`tau_maf` = 50 ms).
- **Smoke**: an opacity from a lookup table over lambda, and the torque 6.5 N·m per mg.

![The fuel quantity task](../images/diesel-smoke-ecu.png)

Notice the loop: more fuel makes more exhaust energy, which spins the turbo up, which brings more air, which the
smoke limiter turns into more fuel. That loop **is** the turbo lag you feel: the torque climbs with the boost.

## What happens

![Torque, lambda and smoke after flooring it](../images/blocks/diesel_smoke_limit.png)

- **No limit** (orange): the full 292 N·m at once, lambda falls to 0.82 and the smoke to 80 % opacity, a black
  cloud for about a second.
- **lambda_min = 1.05** (yellow): 90 % of the torque in 0.4 s, with 44 % smoke.
- **lambda_min = 1.2** (blue): 200 N·m at once, then the torque rises with the boost and reaches 90 % after 1 s;
  the smoke stays below 8 %.

This is the compromise every diesel calibration makes: response against smoke. A "smoke tune" (a smoke limiter
calibrated away) is why some tuned diesels blow black clouds.

## Experiments

| Try | What you will see |
|---|---|
| `lambda_min = 1.35` | cleaner but sluggish: 90 % torque after 2.2 s, smoke below 2 % |
| `lambda_min = 0.7` | as good as none: instant torque, thick smoke |
| `tau_turbo = 0.6` | a smaller, quicker turbo: 90 % torque after 0.5 s instead of 1 s, with the same small smoke |
| `k_turbo = 0.8` | a turbo that makes too little boost: lambda stays at the limit, 1.2, and the full torque is never reached (90 % after 3.2 s): the limiter now limits the power, as with a leaking boost hose |
| `tau_maf = 0.5` | a slow (or dirty) air flow sensor: the limiter lags behind the real air, 90 % torque after 1.7 s instead of 1 s, and lambda stays higher than it needs to |

The test cases check that lambda stays above 1.2 with the limiter, how fast the torque comes, and that without it
the engine smokes.

## Compare with your diesel

Your car reports the air flow (`maf`, g/s), the boost (`map`, kPa absolute) and the load over OBD-II. Floor it in
third gear at about 1500 rpm and record them: the load jumps, the MAF and boost rise over a second or two, and the
load follows them, the smoke limiter at work. From the MAF, the engine speed and your engine's displacement you
can work out the air per stroke yourself with a computed signal in the Data Inspector.

## Next

Next in this topic: [The exhaust brake valve](exhaust-brake.md). Or pick another one from the [tutorial overview](index.md).
