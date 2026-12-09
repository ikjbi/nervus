# Tutorial: A compressed-air receiver

| | |
|---|---|
| **You will learn** | an integrating process, when an offset is acceptable, loose and tight tuning |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | intermediate, about 20 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_pressure.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Process control ([all tutorials](index.md)) |

A workshop's compressed-air tank (the *receiver*) is filled by a compressor through an inlet valve and emptied by
the tools. The pressure is the integral of the difference: an **integrating** process. A requirement of
"between 6.6 and 7.4 bar" leaves room, and that changes what good tuning means.

```bash
uv run python examples/pid_lab.py pressure
```

## The plant

$$ \dot p = 0.3\,u - q_{tools} - 0.05 $$

in bar per second, with the inlet valve $u$ from 0 to 1 and a constant 0.05 bar/s of leaks and base use. The
tools take 0.12 bar/s more in pulses: 48 s on, 72 s off.

## What good control is here

*Pressure for the tools*: between 6.6 and 7.4 bar from 30 s on, whatever the tools take.

## Tune it

Right-click the **inlet** controller ▸ **Tune**.

1. **P only** (Kp 1.5, Ki 0). It passes: the pressure stays between **6.62 and 6.89 bar**, always a little below
   7 bar, because P only opens the inlet when the pressure is low.
2. **PI** (Ki 0.08). The average is now 7 bar, but the integral overshoots after each pulse: **6.78 to 7.21 bar**.
3. **Tight PI** (Kp 8, Ki 1): 6.96 to 7.04 bar. The inlet valve moves with every pulse.

![Pressure: P, PI and a tight PI](../images/blocks/pid_pressure.png)

| Step | Pressure after 30 s | Test |
|---|---|---|
| P: Kp 1.5 | 6.62 to 6.89 bar | passes |
| PI: + Ki 0.08 | 6.78 to 7.21 bar | passes |
| PI, tight: Kp 8, Ki 1 | 6.96 to 7.04 bar | passes |

## What this plant teaches

- **All three pass.** When the requirement is a band, the simplest controller inside it is the right one. A real
  compressor is often an on/off controller with two pressure switches.
- **Integrating process + I = overshoot after every disturbance**: the tank has to be over-filled to give back
  the pressure lost while the integral was catching up.
- **The leak is why P leaves an offset here.** Without the 0.05 bar/s base use, a P controller would hold 7 bar
  exactly (the tank integrates the error away by itself, as in the hydraulic tutorial).

## Experiments

- Set *leaks_and_base* to 0: P alone ends at 7 bar between the pulses.
- Halve the compressor (Gain *compressor* 0.15): during a pulse the inlet is fully open and the pressure still
  falls. No gains help; a bigger compressor (or tank) does.
- Use a **Relay** block instead of the PID: on at 6.7 bar, off at 7.3 bar. How often does the compressor start?

## Next

Next in this topic: [A surge tank: averaging level control](pid-surge-tank.md). Or pick another one from the [tutorial overview](index.md).
