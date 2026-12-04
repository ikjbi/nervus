# Tutorial: The exhaust brake valve

| | |
|---|---|
| **You will learn** | a truck's exhaust brake, back pressure and braking torque, enable conditions as logic, a pressure controller with a ramped target, a valve-float guard |
| **Before this** | [Boost pressure control with a wastegate](boost-control.md) |
| **Level and time** | intermediate, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/exhaust_brake.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | Powertrain and engine control ▸ Air path and diesel ([all tutorials](index.md)) |

This tutorial follows `examples/exhaust_brake.py`: a 40-tonne truck on a long descent, and the ECU function that
closes its **exhaust brake** valve: when it may, how far, and why the pressure behind it is controlled.

```bash
uv run python examples/exhaust_brake.py      # simulates, saves exhaust_brake.nervus, runs the tests
uv run nervus examples/exhaust_brake.nervus  # open it in the editor
```

## How an exhaust brake brakes

A loaded truck's service brakes would overheat on a long descent, so trucks have **auxiliary brakes**. The
simplest is a butterfly valve in the exhaust, behind the turbo. Closing it raises the **back pressure** the
pistons must push the exhaust out against: the engine works as a compressor, and that work brakes the truck. For a
four-stroke engine with displacement $V_d$ the braking torque from a back pressure $\Delta p$ above the intake
pressure is

$$ T_{eb} = \frac{\Delta p \, V_d}{4\pi} $$

about 100 N·m per bar for this 12.8 L engine, plus the engine's friction. The back pressure itself grows with how
far the valve is closed and with the exhaust flow (the engine speed): here $p = 1 + 6\,x^3 (n/2000)^2$ bar.

Too much back pressure is dangerous: it can push the exhaust valves open against their springs (**valve
float**), and a floating valve can hit the piston. So the ECU does not simply shut the valve; it controls the back
pressure.

The [truck tutorial](truck.md) uses an exhaust brake as a simple on/off torque. This one looks inside it.

## The model

![The truck, the valve and the ECU](../images/exhaust-brake-model.png)

**Plant**: the driver (a Signal Builder) switches the brake's stalk to stage 3 at 3 s, changes gear at 20 s
(clutch pressed for 1.5 s), touches the accelerator at 30 s and goes down to stage 1 at 45 s. The valve is a
pneumatic cylinder (full stroke in 0.2 s), the back pressure sensor has a small lag, and the truck (40 t on a 2 %
descent, in a fixed gear: 30 rpm per km/h) is a simple longitudinal model.

**ECU** (10 ms):

![The exhaust brake task](../images/exhaust-brake-ecu.png)

- **Allowed** (`allowed`, an AND of four conditions): the stalk on, the accelerator released, the clutch
  engaged, and the engine above 900 rpm, since an exhaust brake can stall an idling engine. Any of them gone and
  the valve opens at once.
- **Target** per stage (`stage_target`): 2.5, 3.5 and `p_bp_max` = 4.5 bar. It **ramps** up at `bp_ramp` =
  3 bar/s (`target_ramp`), so the braking comes on without a jerk and the controller is not asked for a step.
- **Feed-forward** (`valve_map`): the valve position for the target at this engine speed, from the plant's
  formula. **PI** on the measured back pressure corrects it; its error is zero while the brake is not allowed, so
  it does not wind up in the meantime.
- **Valve float guard** (`valve_float_guard`, a relay): above `p_float` = 5.5 bar the valve opens fully until the
  pressure is below 4.5 bar.

## What happens

![Back pressure and speed](../images/blocks/exhaust_brake.png)

1. At stage 3 the back pressure ramps up to 4.5 bar (overshooting to 4.8) and holds it while the engine speed
   changes. The truck, which was gaining speed, now slowly loses it: about 500 N·m of engine braking.
2. The clutch at 20 s and the accelerator at 30 s open the valve within 0.2 s (its full stroke); the
   truck gains speed until the brake comes back.
3. Stage 1 at 45 s holds 2.5 bar: not enough on this grade, and the truck gains speed slowly.

The thin orange line is `regulate = 0`: the valve simply shut. The back pressure shoots to 7.5 bar, the valve
float guard opens the valve, it closes again, and so on: the guard protects the engine, but the braking pulses.

## Experiments

| Try | What you will see |
|---|---|
| `regulate = 0` | the valve simply shut: the float guard cycles between 2.5 and 7.5 bar |
| `bp_ramp = 8` | a faster ramp: the back pressure overshoots to 5.1 bar, close to the guard |
| `p_bp_max = 3.5` | less braking: the truck gains speed even in stage 3 (76.6 km/h at the end instead of 73.2) |
| `Kp_eb = 0`, `Ki_eb = 0` | the map alone: fine here, since the map is exact; change `C_BP` in the script and it is not |
| change the grade in `exhaust_brake.py` to 4 % | the exhaust brake alone cannot hold the truck: why trucks also have a retarder |

The test cases check that each stage's pressure is held, that the clutch and accelerator open the valve at once,
and that the float guard acts when the valve is simply shut.

## Next

Next in this topic: [Gear-shift logic](gear-shift.md). Or pick another one from the [tutorial overview](index.md).
