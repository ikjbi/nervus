# Tutorial: A CC/CV battery charger

| | |
|---|---|
| **You will learn** | an output limit that is an operating mode (constant current), integrator windup and the anti-windup methods |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_battery_charger.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Electrical and power ([all tutorials](index.md)) |

A lithium-ion cell is charged in two phases: a **constant current** (CC) until the voltage reaches 4.2 V, then a
**constant voltage** (CV) while the current falls. One PI controller on the voltage does both: its output is the
current, and the output **limit** is the CC phase. That makes this a lesson in integrator windup.

```bash
uv run python examples/pid_lab.py battery_charger
```

## The plant

A small 0.25 Ah cell, starting at 20 % charge. Its open-circuit voltage rises with the charge (a lookup table:
3.0 V empty, 3.75 V half, 4.2 V full), and the charging current raises the terminal voltage through 60 mΩ:

$$ V = OCV(soc) + 0.06\,I, \qquad \dot{soc} = \frac{I}{3600 \cdot 0.25} $$

The voltmeter lags 0.5 s. The charger may give 0 to 2 A.

## What good control is here

*Charged safely*: **never above 4.22 V**, the current never above 2 A, and 4.2 V ±10 mV at the end.

## Tune it

The gains stay the same here (Kp 20, Ki 5); what changes is the PID block's **anti_windup** setting. Open the
**charger** block's parameters in the Properties panel.

During the CC phase the voltage is far below 4.2 V, the controller wants far more than 2 A, and the output sits at
the limit. The question is what the integral does meanwhile.

1. **back_calculation** (saved). The integral is pulled back by the amount the output exceeds the limit, so P
   plus I stays at about 2 A: as the error shrinks, the integral has already moved to where it is needed. At
   4.2 V (265 s) the current starts to fall at once: **4.208 V** at most. Passes.
2. **clamping**. The integral is frozen while the output is at the limit, from the first second. It only starts
   when the P part alone drops below 2 A, 0.1 V before the target, and then it grows while the error is still
   positive and carries the voltage over: **4.24 V**. Fails.
3. **none**. The integral grows for 265 seconds of CC phase. When the voltage reaches 4.2 V, it is so large that
   the current stays at 2 A for the rest of the run: **4.32 V**, an overcharged cell. Fails.

![The charger with three anti-windup methods](../images/blocks/pid_battery_charger.png)

| anti_windup | Highest voltage | End | Test |
|---|---|---|---|
| back_calculation | 4.208 V | 4.200 V | passes |
| clamping | 4.24 V | 4.200 V | fails |
| none | 4.32 V | 4.32 V | fails 2 of 3 |

## What this plant teaches

- **Windup** is an integral growing while the output is limited and cannot act on it. When the error changes
  sign, all of it has to be unwound first.
- **The output limit can be the plan.** In a CC/CV charger it is the CC phase, not a failure; the controller must
  be ready to take over the moment the limit is left.
- **Anti-windup methods differ.** Back-calculation (with its gain *Kb*) tracks the limit continuously; clamping
  only freezes the integral, at whatever value it had.

## Experiments

- With **none**, set Ki to 0.5: the windup grows ten times more slowly. Is the cell safe now?
- Change I_max: set the PID's *upper* to 1 A. The CC phase takes twice as long; does clamping pass now?
- Raise the internal resistance (Gain 0.06 → 0.15): the voltage jumps more when the current falls. What happens to
  the CV phase?

## Next

Next in this topic: [Motor speed with a current loop](pid-motor-cascade.md). Or pick another one from the [tutorial overview](index.md).
