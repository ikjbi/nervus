# Tutorial: Motor speed with a current loop

| | |
|---|---|
| **You will learn** | cascade control with a current (torque) loop, limiting the current, an inner loop much faster than the outer |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_motor_cascade.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Electrical and power ([all tutorials](index.md)) |

Every servo drive and electric vehicle inverter controls a motor in two loops: an inner **current** loop (the
current is the torque) and an outer **speed** loop that asks for a current. The inner loop is fast, a few
milliseconds; the outer loop is ten times slower, and limiting the current request protects the motor.

```bash
uv run python examples/pid_lab.py motor_cascade
```

## The plant

A small DC motor: $R$ = 1 Ω, $L$ = 2 mH, $k$ = 0.05 V·s/rad (and N·m/A), $J$ = 2·10⁻⁴ kg·m².

$$ L\,\dot i = V - R\,i - k\,\omega, \qquad J\,\dot\omega = k\,i - \tau_{load} $$

The electrical time constant $L/R$ is 2 ms; the mechanical one much longer. At 0.6 s a load of 0.3 N·m comes on.

- **current_ctrl** (inner, `Kp_in` 2 V/A, `Ki_in` 1000): sets the voltage, ±24 V.
- **speed_ctrl** (outer, `Kp` 0.5, `Ki` 10): sets the current, **±10 A** (the motor's limit).

## What good control is here

*Speed held under load*: 100 rad/s ±2 % after 0.2 s, the current within ±10 A, and back within ±2 % 0.15 s after
the load.

## Tune it

Two Scopes, **scope** (speed) and **inner_loop** (current). Open **All Scopes in One Window**, and set the time
axis to the first 0.2 s with the mouse wheel to see the current loop. Right-click **speed_ctrl** ▸ **Tune**, then
**+ Add** ▸ *current_ctrl* ▸ `Kp_in`, `Ki_in`.

1. **Cascade** (saved). The current jumps to the 10 A limit, the motor accelerates at full torque, and reaches
   100 rad/s in 46 ms with 1.9 % overshoot. Under load the speed is back within 2 % in a few milliseconds. Passes.
2. **Outer loop P only** (Ki 0). The same start, but under load the speed settles at **88 rad/s**: the load takes
   6 A, and P gives it only with 12 rad/s of error. Fails.
3. **Slow inner loop** (`Kp_in` 0.2, `Ki_in` 50). The current now lags its setpoint by several milliseconds, the
   outer loop sees a slower motor, and the speed overshoots **10 %**. It still passes, just.

![The motor: the cascade, the outer loop without I, and a slow inner loop](../images/blocks/pid_motor_cascade.png)

| Step | Overshoot | Settling | Under load | Test |
|---|---|---|---|---|
| Cascade | 1.9 % | 46 ms | 100 rad/s | passes |
| Outer loop P only | 0 % | 50 ms | 88 rad/s | fails |
| Slow inner loop | 10 % | 0.15 s | 100 rad/s | passes |

## What this plant teaches

- **The current loop is a torque source.** Once it works, the speed loop sees a simple inertia, and the current
  limit is simply the limit of the speed controller's output.
- **Tune the inner loop first**, and make it 5–10 times faster than the outer one. A classic choice cancels the
  electrical pole: Kp_in/Ki_in = L/R = 2 ms.
- **Limits belong where they protect something**: the current limit is in the outer controller's output, so the
  motor never sees more than 10 A, whatever the speed error.

## Experiments

- Set the speed controller's limits to ±20 A: faster acceleration, and twice the current the motor is rated for.
- Remove the inner loop's integral (`Ki_in` 0): the current settles below its setpoint (the back EMF needs a
  voltage). Does the outer loop notice?
- Raise `Kp` to 3: 0.6 % overshoot and a stiffer response to the load. Look at the current: how close to 10 A does
  it run?

## Next

Next in this topic: [A buck converter's voltage loop](pid-buck-converter.md). Or pick another one from the [tutorial overview](index.md).
