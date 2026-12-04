# Tutorial: The charge air cooler and the intake air temperature

| | |
|---|---|
| **You will learn** | the compressor's outlet temperature, a heat exchanger's effectiveness, heat soak, torque derating, an efficiency monitor like OBD's P026A |
| **Before this** | [Boost pressure control with a wastegate](boost-control.md) |
| **Level and time** | intermediate, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/charge_air_cooler.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Air path and diesel ([all tutorials](index.md)) |

This tutorial follows `examples/charge_air_cooler.py`: how hot the boost air gets, what the charge air cooler
(intercooler) takes away, and what the ECU does with the intake air temperature.

```bash
uv run python examples/charge_air_cooler.py      # simulates, saves charge_air_cooler.nervus, runs the tests
uv run nervus examples/charge_air_cooler.nervus  # open it in the editor
```

## Why boost air is hot

Compressing air heats it. For a compressor with an efficiency $\eta_c$ and a pressure ratio $PR$ (boost over
ambient pressure), the outlet temperature is

$$ T_2 = T_1 \left( 1 + \frac{PR^{(\gamma-1)/\gamma} - 1}{\eta_c} \right), \qquad \frac{\gamma - 1}{\gamma} = 0.286 \text{ for air} $$

in kelvin. At 2.2 bar and 25 °C that is about 130 °C. Hot air is thin: at 130 °C the engine gets a quarter less
oxygen per stroke than at 25 °C, a petrol engine knocks, and a diesel makes more NOx and smoke. The **charge air
cooler** between the compressor and the engine cools it with the air flowing through the front of the car:

$$ T_{out} = T_2 - \varepsilon\,(T_2 - T_{amb}) $$

The **effectiveness** $\varepsilon$ (0 to 1) is high when a lot of cooling air flows (speed) and little charge
air has to be cooled (load); here it comes from a map over the charge air flow and the vehicle speed.

## The model

![The plant: compressor, cooler, sensor](../images/cooler-model.png)

**Plant**: a drive of five minutes (the `drive` Signal Builder: speed, boost and air flow): the motorway at
110 km/h, a long climb at full load (2.2 bar), a traffic jam at a standstill, and a full-load pull-away out of it.

- The compressor draws its air from the engine bay: at low speed the hot engine warms it by up to 20 °C
  (**heat soak**, `engine_bay_warming`).
- The compressor outlet temperature is the formula above, built from Math Function blocks (`ln`, `exp`).
- The cooler's effectiveness is a 2-D lookup table; `fouling` takes some of it away (a cooler clogged with dirt
  and insects, or oil inside).
- The cooler's metal and the intake air temperature sensor are first-order lags (`tau_cooler` = 15 s,
  `tau_iat` = 2 s).

**ECU** (100 ms):

![The air temperature task](../images/cooler-ecu.png)

- **Torque derating**: full torque up to 55 °C intake air, down to 70 % at 75 °C (`derating`).
- **Charge density** compared to 1 bar and 25 °C: $\rho_{rel} = p / T \cdot 298.15$.
- **Cooler efficiency monitor**: the ECU works out the compressor outlet temperature itself (from the boost and
  the ambient temperature sensor) and so the cooler's effectiveness as it sees it,
  $\hat\varepsilon = (\hat T_2 - T_{IAT}) / (\hat T_2 - T_{amb})$. Below `eps_min` = 0.6 for 5 s while the boost
  is above 1.6 bar (only then is there enough to cool to tell), it sets a fault. OBD-II has a code for exactly
  this: **P026A** *Charge Air Cooler Efficiency Below Threshold*.

## What happens

![Temperatures and the torque allowed](../images/blocks/charge_air_cooler.png)

1. On the motorway the compressor's air is 68 °C and the cooler brings it down to 30 °C.
2. On the climb the compressor's air is 133 °C. The cooler, with less ram air and more charge air, brings it down
   to 47 °C: no derating.
3. In the traffic jam there is no boost; the engine bay warms the inlet air.
4. Flooring it out of the jam is the hardest case: hot inlet air, a slow car (little cooling air) and full
   boost. The intake air reaches 57 °C and the ECU takes 3 % of the torque away for a few seconds.

With a **clogged cooler** (`fouling = 0.5`, dashed) the intake air reaches 90 °C on the climb: the torque is
derated to 70 % and after 5 s of it the monitor sets P026A.

## Experiments

| Try | What you will see |
|---|---|
| `fouling = 0.3` | already enough for the fault, and 72 °C intake air with the torque down to 74 % |
| `T_amb = 35` | a hot summer day: 58 °C on the climb and 68 °C on the pull-away, the torque down to 81 % |
| `eta_c = 0.6` | a less efficient compressor (or one far from its best point) makes hotter air: 61 °C on the pull-away |
| `tau_cooler = 40` | a heavier cooler soaks up the pull-away's heat: the intake air stays below 48 °C |
| `eta_model = 0.6` | the ECU's own compressor model is wrong: it expects hotter air, so it believes the cooler does more than it does (0.83 instead of 0.80 on the climb). A monitor is only as good as its model, which is why it only judges at high boost |

The test cases check a healthy cooler (no fault, only the short derating after the jam), a clogged one (the fault
and the derating) and the compressor outlet temperature.

## Compare with your car

The intake air temperature is an OBD-II PID (`intake_temp`); on many turbo cars it is measured after the cooler.
Log it with `map` and the speed: you will see it rise on a long climb and after standing in traffic, and fall
again when the car rolls.

## Next

Next in this topic: [Lambda in a diesel: the smoke limiter](diesel-smoke-limiter.md). Or pick another one from the [tutorial overview](index.md).
