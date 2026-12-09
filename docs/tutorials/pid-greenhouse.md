# Tutorial: A greenhouse through a day and a night

| | |
|---|---|
| **You will learn** | a disturbance that never stops (the weather), why only I follows a slowly changing load, a heater that cannot cool |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_greenhouse.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Thermal ([all tutorials](index.md)) |

A greenhouse never gets a single step to answer: the outdoor temperature falls all night and the sun heats it all
afternoon. This is a loop that lives on disturbances, and it shows why integral action is what follows a load
that changes slowly.

```bash
uv run python examples/pid_lab.py greenhouse
```

## The plant

Air, soil and plants hold $C$ = 3 MJ/K; the glass loses $UA$ = 1.5 kW/K to the outside; a 40 kW heater:

$$ C \dot T = P_{heater} + P_{sun} - UA\,(T - T_{out}) $$

Over 24 hours (86 400 s) the outdoor temperature swings from −4 °C at night to 8 °C in the afternoon, and the sun
gives up to 12 kW around noon (the **weather** Scope). The heater can only heat.

## What good control is here

*Plants kept at 20 °C*: within ±1 °C all day, from the first hour on.

## Tune it

Right-click the **heater** controller ▸ **Tune**.

1. **P only** (Kp 8000 W/K, Ki 0). At night the greenhouse needs 36 kW to stay at 20 °C. P gives that only with
   4.5 °C of error: the temperature falls to **16.2 °C**. As the sun comes up the heater needs less, and the
   error shrinks: the offset follows the weather.
2. **PI** (Ki 4). The integral carries the slowly changing heat need, so P only has to answer what is left:
   between **19.1 and 20.4 °C** all day. Passes.
3. **Slow I** (Ki 0.5). The integral cannot keep up with the morning, when the heat need falls fast: from 16.8 °C
   at night to 21.1 °C in the afternoon. Fails.

![The greenhouse over 24 hours](../images/blocks/pid_greenhouse.png)

| Step | Temperature from the first hour on | Test |
|---|---|---|
| P: Kp 8000 | 16.2 to 19.4 °C | fails |
| PI: + Ki 4 | 19.1 to 20.4 °C | passes |
| PI, slow I: Ki 0.5 | 16.8 to 21.1 °C | fails |

There is no step response to measure here: the Scope's **Step response** shows *no step*, and the numbers that
matter are the minimum and maximum. Use the **Cursors** to read them.

## What this plant teaches

- **A slowly changing load needs I.** P alone holds an error proportional to the load; I removes it if it is
  fast enough to follow the load.
- **The integral is a memory of the load.** At midnight it holds about 36 kW; watch the heater output in the
  Scope.
- **A heater cannot cool.** On a sunny day warmer than this one, nothing in the loop can stop the temperature
  rising above 20 °C: that needs a second actuator (vents), and two controllers that share the work.

## Experiments

- Kp 30 000 with Ki 4: 19.3 to 20.3 °C. More P helps, as long as the heater has power to spare.
- Raise the sun's amplitude (the **sun_wave** block) to 30 000 W: the afternoon is too warm whatever the gains.
- Double the heat capacity `C_house`: the temperature changes more slowly, but the integral has twice the heat
  to make up in the morning: 18.9 to 20.4 °C, a little worse. A slower plant is not always an easier one.

## Next

Next in this topic: [A 3D printer hot end](pid-hotend.md). Or pick another one from the [tutorial overview](index.md).
