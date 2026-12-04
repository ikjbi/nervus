# Tutorial: Two-point lambda control with a switching sensor

| | |
|---|---|
| **You will learn** | a switching (narrowband) oxygen sensor, the jump-and-ramp controller, the limit cycle and what sets its frequency, switching delays that shift the mean lambda |
| **Before this** | [Lambda control and fuel trims](lambda-control.md) |
| **Level and time** | intermediate, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/lambda_two_point.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Engine management ([all tutorials](index.md)) |

This tutorial follows `examples/lambda_two_point.py`: lambda control with a **switching** (narrowband) oxygen
sensor, as in most petrol cars until about 2010 and as the sensor after the catalyst in every petrol car since.

```bash
uv run python examples/lambda_two_point.py      # simulates, saves lambda_two_point.nervus, runs the tests
uv run nervus examples/lambda_two_point.nervus  # open it in the editor
```

## A sensor that only says rich or lean

The [lambda control tutorial](lambda-control.md) uses a wideband sensor that measures lambda itself. A switching
sensor (a zirconia *Nernst* cell) is cheaper and more robust but tells far less: about 0.8 V when the mixture is
rich, 0.1 V when lean, with a steep step at lambda = 1. Between those it says nothing about *how* rich or lean.

Here the sensor is modelled as

$$ U = 0.45 + 0.4 \tanh\bigl(60\,(1 - \lambda)\bigr) \ \text{V} $$

A PI controller on such a sensor's voltage would only see "far too rich" or "far too lean". The classic answer
is **two-point control**:

- while the sensor says lean, the fuel correction **ramps** up (`I_ramp` = 5 % per second); while rich, down;
- each time the sensor switches, the correction **jumps** by `P_jump` (1 %) the other way, so it does not have
  to ramp back through the whole exhaust delay first.

In the model that is a PI controller whose input is +1 (lean) or −1 (rich): the P part makes the jump, the I part
the ramp.

## The model

![Plant and controller](../images/lambda-two-point-model.png)

**Plant**: a constant air charge (250 mg per stroke), the fuel from the ECU times an injector error (+4 % from
10 s: the injectors start delivering too much), the exhaust transport delay to the sensor (`n_exh` = 20 × 10 ms)
and the sensor's lag (`tau_sensor` = 50 ms), then the sensor's voltage.

**ECU** (10 ms):

![The two-point controller](../images/lambda-two-point-ecu.png)

- `rich`: the voltage above 0.45 V.
- `switching_delays` (a Debounce block): the sensor must read rich for `n_rich` samples before the ECU believes
  it, and lean for `n_lean` samples.
- `jump_and_ramp`: the PI on ±1, limited to ±25 %.

## What happens

![Lambda, the sensor and the correction](../images/blocks/lambda_two_point.png)

The mixture never settles. Lambda swings between about 0.984 and 1.017 at **1.8 Hz**, a **limit cycle**: the
correction ramps, the gas takes 0.2 s to reach the sensor, the sensor switches, the correction jumps back and
ramps the other way. The mean over a second stays within ±0.2 % of 1. This is intended:

- the catalyst stores oxygen in the lean half-wave and gives it back in the rich one (see the
  [next tutorial](catalyst-oxygen-storage.md));
- a sensor that switches often shows it is alive; OBD's sensor monitors measure exactly this switching.

At 10 s the injectors deliver 4 % more fuel. The mixture goes rich, the sensor stays high, and the correction
ramps down for about a second until it reaches −4 %; then the limit cycle continues around the new centre.

The swing comes from the delay: the longer the gas takes to reach the sensor, the further the correction ramps
before anything happens. That is why two-point control is slower and swings more at idle (slow gas) than at high
load.

## Experiments

| Try | What you will see |
|---|---|
| `n_rich = 10`, `injector_error = 0` | believing rich 100 ms late keeps adding fuel that long: the mean lambda shifts rich, to 0.996 |
| `n_lean = 10`, `injector_error = 0` | the other way: lean, 1.005. This is the knob manufacturers use to trade NOx against CO and HC |
| `n_exh = 40` | twice the delay: the cycle slows to 0.9 Hz and swings more |
| `P_jump = 0` | ramp only: slower, 0.9 Hz, since every half-wave must ramp back through the delay |
| `I_ramp = 0.2` | a steep ramp overshoots further during the delay: lambda swings by 10 % instead of 3 %, and more slowly (1.2 Hz) |

The test cases check the limit cycle, the recovery from the injector drift and that a switching delay shifts the
mean.

## Compare with your car

A petrol car's OBD-II reports the front sensor's voltage (`o2_b1s1`, if it is a switching sensor) and the
short-term fuel trim. Record them at idle: a healthy switching sensor goes between about 0.1 and 0.8 V a few times
a second, and the STFT saw-tooths with it, the jump and the ramp.

## Next

Next in this topic: [The catalyst's oxygen storage and the second lambda sensor](catalyst-oxygen-storage.md). Or pick another one from the [tutorial overview](index.md).
