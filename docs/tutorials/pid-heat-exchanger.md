# Tutorial: A steam heat exchanger in cascade

| | |
|---|---|
| **You will learn** | cascade control against a supply disturbance, dead time in the outer loop, tuning the inner loop first |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_heat_exchanger.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Process control ([all tutorials](index.md)) |

Steam heats water in an exchanger. The water temperature is slow (a minute) and measured after a 5 s pipe; the
steam flow is fast (2 s) but disturbed whenever the boiler's pressure changes. A **cascade** puts a fast flow
loop inside the slow temperature loop: the flow controller fixes the boiler's disturbances before the water
notices them.

```bash
uv run python examples/pid_lab.py heat_exchanger
```

## The plant

- The **valve** sets the steam flow through the supply pressure (1.0, dropping to 0.85 at 450 s): flow = valve ×
  pressure, through a 2 s lag.
- The **water** warms by 40 K per kg/s of steam with a 60 s time constant, from 40 °C at the inlet.
- The **temperature sensor** sits 5 s down the pipe (a Sensor block with 25 samples of delay).

Two controllers: **temperature_ctrl** (outer, `Kp`, `Ki`) sets the flow setpoint around 0.5 kg/s;
**flow_ctrl** (inner, `Kp_in`, `Ki_in`) sets the valve. Everything starts in balance at 60 °C; at 20 s the
setpoint goes to 70 °C.

## What good control is here

*Hot water at 70 °C*: within ±1 °C after 4 minutes, overshoot under 2 °C, within ±1.5 °C when the boiler pressure
drops.

## Tune it

Two Scopes: **scope** (temperature) and **inner_loop** (steam flow). Open **All Scopes in One Window**. Right-click
**temperature_ctrl** ▸ **Tune**, then **+ Add** ▸ *flow_ctrl* ▸ `Kp_in` and `Ki_in`.

1. **Cascade** (inner Kp 1, Ki 2; outer Kp 0.05, Ki 0.001: the saved tuning). The water reaches 70 °C in 86 s
   with 0.5 % overshoot. When the boiler pressure drops at 450 s, the inner loop opens the valve within seconds:
   the water moves only **0.05 °C**. Passes.
2. **Slow inner loop** (Kp_in 0.2, Ki_in 0.1). The flow takes longer to recover, and the water now dips to
   **69.47 °C**.
3. **Very slow inner loop** (Kp_in 0.05, Ki_in 0.02). The inner loop is no faster than the water: the cascade
   has lost its point. 2.1 °C of overshoot on the step, and the dip is **1.35 °C**. Fails.

![Heat exchanger: the cascade with a fast and slow inner loops](../images/blocks/pid_heat_exchanger.png)

| Step | Overshoot | Settling | Dip when the boiler pressure drops | Test |
|---|---|---|---|---|
| Cascade | 0.5 % | 86 s | 0.05 °C | passes |
| Slow inner loop | 2.1 % | 92 s | 0.53 °C | passes |
| Very slow inner loop | 21 % | — | 1.35 °C | fails 2 of 3 |

## What this plant teaches

- **A cascade rejects the inner disturbance** (the boiler) before it reaches the outer measurement. The outer
  loop with its dead time could never react that fast.
- **Tune from the inside out.** Put the outer loop in manual (a fixed flow setpoint), tune the flow loop fast,
  then tune the temperature loop with the flow loop running.
- **The outer loop's dead time sets its speed**, just as in the shower tutorial: the 5 s pipe and the 60 s heating
  allow an integral time of about a minute (Kp/Ki = 50 s here).

## Experiments

- Raise the outer gains (Kp 0.1, Ki 0.002): no overshoot at all. How far can you go before the dead time makes
  it ring?
- Make the drop larger (*steam_pressure* final 0.7): the valve opens fully and the flow cannot be held. Watch
  the inner loop's output at its limit, and the temperature sag.
- Double the sensor's delay (50 samples): which loop needs retuning?

## Next

Next in this topic: [Grid frequency control](pid-grid-frequency.md). Or pick another one from the [tutorial overview](index.md).
