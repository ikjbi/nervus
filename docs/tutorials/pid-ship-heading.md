# Tutorial: A ship's autopilot

| | |
|---|---|
| **You will learn** | a slow integrating plant (Nomoto model), rudder limits, why D matters more than I, a sea current |
| **Before this** | [Position control of a mass-spring-damper](mass-spring-damper.md) |
| **Level and time** | advanced, about 30 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/pid_ship_heading.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | PID control by example ▸ Vehicles, ships and aircraft ([all tutorials](index.md)) |

A ship turns slowly: the rudder starts a turn, the turn rate builds up over half a minute, and the heading is the
integral of the turn rate. Steer a ship with P alone and it swings past the new course by 30° and back. The
autopilot's most important term is D, and I only has a job when a current pushes the ship off course.

```bash
uv run python examples/pid_lab.py ship_heading
```

## The plant

The **Nomoto model**: the turn rate $r$ follows the rudder angle $\delta$ with a time constant $T$ = 25 s and a
gain $K$ = 0.08 (°/s per degree of rudder):

$$ T\,\dot r + r = K\,\delta, \qquad \dot\psi = r + r_{current} $$

The rudder is limited to ±35° and turns at most 3°/s (a **Rate Limiter**). The order to come to 30° is given at
10 s; from 150 s a sea current turns the ship 0.3°/s off its course.

## What good control is here

*Holds the new course*: overshoot under 3°, within ±1° 100 s after the order, never more than 3° off when the
current sets in, and within ±0.5° 250 s later.

## Tune it

Right-click the **autopilot** ▸ **Tune**.

1. **P only** (Kp 6, Ki 0, Kd 0). The rudder goes hard over, the ship turns, passes 30° at full turn rate and
   swings to **61°**, then back past 0. It never settles: P alone on a slow integrating plant is an oscillator.
2. **PD** (Kd 90). D sees the turn rate and takes the rudder back before the course is reached: 6.9 % overshoot,
   settled in 74 s. But when the current sets in, PD needs a lasting heading error to hold the counter-rudder: the
   ship stays **0.63°** off. Fails the last check.
3. **PID** (Ki 0.02, saved). The integral builds the counter-rudder, and the error goes. Passes.
4. **PID with Kd 30**: too little D, and the ship swings 56 % past the course.

![The ship: P, PD, PID and too little D](../images/blocks/pid_ship_heading.png)

| Step | Overshoot | Settling | With the current | Test |
|---|---|---|---|---|
| P: Kp 6 | 92 % | — | swinging | fails 4 of 4 |
| PD: + Kd 90 | 6.9 % | 74 s | 0.63° off | fails 1 |
| PID: + Ki 0.02 | 6.9 % | 71 s | 0.3° off, closing | passes |
| PID, Kd 30 | 56 % | — | swinging | fails 3 |

The rudder in the lower plot is at ±35° for most of the turn, and moves no faster than 3°/s: the autopilot is
limited by the steering gear, not by its gains, for any large course change.

## What this plant teaches

- **D is the damping a ship does not have.** Kd/Kp = 15 s here: the autopilot steers on where the ship will be in
  15 s.
- **I for the current, slowly.** Real autopilots have a *weather* or *counter-rudder* setting for it; too fast an
  integral makes the ship *yaw* (swing) in waves.
- **Actuator limits shape the response.** A 3°/s steering gear cannot make a fast turn, and the controller should
  not ask for one.

## Experiments

- Make the ship bigger: T 25 → 60 s (in *turn_rate*). What does Kd have to be now?
- Lower the rudder's rate limit to 1°/s: the overshoot grows with the same gains. Why?
- Add waves: a **Sine** of 0.2°/s, period 8 s, into the *drift* sum. Watch the rudder with Kd 90: should an
  autopilot answer every wave?

## Next

Next in this topic: [Lane keeping](pid-lane-keeping.md). Or pick another one from the [tutorial overview](index.md).
