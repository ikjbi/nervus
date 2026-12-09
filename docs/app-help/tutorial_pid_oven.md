# Tutorial: An electric oven

| | |
|---|---|
| **You will learn** | why P control leaves an offset, integral action, the overshoot after a disturbance, a filtered D term, a heater that can only heat |
| **Before this** | [Position control of a mass-spring-damper](tutorial_mass_spring_damper.md) |
| **Level and time** | intermediate, about 25 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_oven.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Thermal ([all tutorials](tutorials.md)) |

An oven is the classic first temperature loop: slow, with a heater that can only heat, and a door that someone
opens. Each of P, I and D has a job here you can see on the Scope.

```bash
uv run python examples/pid_lab.py oven
```

prints the numbers of each step below.

## The plant

The oven's heat capacity $C$ = 2000 J/K, its loss to the 20 °C room through $R$ = 0.1 K/W, a 3 kW heater:

$$ C \dot T = P_{heater} - \frac{T - 20}{R} - P_{door} $$

The time constant $RC$ is 200 s, and the most the heater can reach is 20 + 3000 · 0.1 = 320 °C. The thermocouple
lags 20 s behind the air (a first-order lag). At 900 s the door is open for a minute: 1 kW more loss.

## What good control is here

The test case *Bakes at 180 °C*: at most 5 °C over the setpoint, within ±3 °C after 10 minutes, and back within
±5 °C two minutes after the door was open. Run it in the **Test Manager**, or press ▶ and check the Scope.

## Tune it

Open `examples/pid_oven.nervus`, right-click the **heater** block ▸ **Tune**, and tick **Step response** in the
Scope. The model is saved tuned; take it apart first:

1. **P only** (Ki 0, Kd 0, Kp 300). The heater runs at full power until the oven is near 180 °C, then backs off,
   and the temperature stops at **174.8 °C**: 5.2 °C short. A P controller needs an error to give any power at
   all, and holding 180 °C takes 1600 W: 1600 / 300 = 5.3 °C of error. More Kp shrinks it, never to 0.
2. **PI** (Ki 1.5). The integral adds power as long as there is an error, so the offset goes (0.13 °C left at
   900 s). But the oven now overshoots to **187.2 °C** (the test allows 185) and, after the door closes, the
   integral that grew while the door was open pushes it over again.
3. **PID** (Kd 3000). D brakes when the temperature rises fast: the overshoot drops to **181.8 °C** (0.4 %) and
   all three checks pass.

![](../images/blocks/pid_oven.png)

| Step | Overshoot | Settling (2 %) | Error left | Test |
|---|---|---|---|---|
| P: Kp 300 | 4.4 % | — | 5.2 °C | fails 3 of 3 |
| PI: + Ki 1.5 | 4.4 % | 291 s | 0.13 °C | fails 1 (over 185 °C) |
| PID: + Kd 3000 | 0.4 % | 216 s | 0.09 °C | passes |

The heat-up is the same in all three: the heater is at its 3 kW limit until about 150 s, and no tuning makes it
faster. The PID block's **clamping** anti-windup stops the integral while the heater is at full power; without it
(set *anti_windup* to `none`) the overshoot is far larger.

## What this plant teaches

- **P leaves an offset** when holding the setpoint takes output (here 1600 W to cover the loss).
- **I removes it, and causes overshoot** when it has grown during a long error (the heat-up, the open door).
- **D brakes** a fast rise. Its filter matters on a slow plant: the block's *N* is 0.5 rad/s here (2 s), so D
  does not react to every small change of the measurement.

## Experiments

- Raise Ki to 6: settling 170 s, but 183.7 °C over the setpoint. Where is the limit of 185?
- Set the door's amplitude to 2000 W: the heater has only 1400 W to spare at 180 °C, so it cannot hold the
  temperature while the door is open, whatever the gains.
- Halve the thermocouple's lag (20 → 10 s): the same gains now give less overshoot, and higher gains work.

## Next

Next in this topic: [A shower with a long pipe: dead time](tutorial_pid_shower.md). Or pick another one from the [tutorial overview](tutorials.md).
