# Tutorials

68 tutorials, grouped by topic. Each one uses a finished model in `examples/`: open it in the editor, run it, read why it behaves as it does, then change it. They are built around problems from the automotive industry and the classic experiments of engineering lab courses.

Every tutorial has the same parts:

- **At a glance**: what you will learn, what to do first, the level and the time it takes.
- **Follow along**: which model to open, and what to run and look at.
- **Experiments**: changes to try, each with the effect you should see.
- **Next**: the next tutorial on the same topic.

New to Nervus? Start with **[Your first model: a cruise control](tutorial_first_model.md)**: it builds a model from scratch in the editor, step by step, with a screenshot for each step. Then pick a topic.

## Getting started

Start here: the editor, and how to organise larger models.

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Your first model: a cruise control](tutorial_first_model.md) | beginner | 30 min | the editor, blocks and wires, workspace variables, scopes, the Data Inspector, PI control and integrator windup |
| [Reusable components with subsystems, masks and libraries](tutorial_component_libraries.md) | beginner | 30 min | subsystems, masks (parameters for a subsystem), component libraries and linked copies, updating every model from one library |
| [Scripting and testing models from Python](tutorial_python_scripting.md) | beginner | 25 min | loading and running a model from a script, changing parameters for one run or for good, parameter sweeps, running a model's test cases in pytest, building a model in code |

## Control engineering

The experiments of a control-engineering lab course, each with a plant you can touch in the lab and the controller design that goes with it.

### Classic lab experiments

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Position control of a mass-spring-damper](tutorial_mass_spring_damper.md) | beginner | 30 min | what the P, I and D terms do, natural frequency and damping ratio, steady-state error, actuator limits and anti-windup |
| [DC motor speed and position control](tutorial_dc_motor.md) | intermediate | 45 min | system identification from a step response, PI design by pole-zero cancellation, PD design from damping and natural frequency, a physical motor model and a 1 kHz controller |
| [Level control of coupled water tanks](tutorial_coupled_tanks.md) | intermediate | 40 min | a nonlinear process, linearization at an operating point, PI design for a second-order process, gain scheduling, actuator limits |
| [Balancing an inverted pendulum with state feedback](tutorial_inverted_pendulum.md) | advanced | 45 min | an unstable plant, state-space models, LQR state feedback, non-minimum-phase behaviour, redesigning a gain in the Console |

## PID control by example

24 plants from different fields of engineering, each with a PID loop to tune with the Tune panel: what P, I and D do, and what each kind of plant needs. Every model starts tuned; each tutorial takes the gains back to a P controller and builds them up again, with the numbers of every step.

### Thermal

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [An electric oven](tutorial_pid_oven.md) | intermediate | 25 min | why P control leaves an offset, integral action, the overshoot after a disturbance, a filtered D term, a heater that can only heat |
| [A shower with a long pipe: dead time](tutorial_pid_shower.md) | intermediate | 25 min | dead time and why it limits the gains, why D does not help against a delay, a hard limit (scalding) |
| [A greenhouse through a day and a night](tutorial_pid_greenhouse.md) | intermediate | 20 min | a disturbance that never stops (the weather), why only I follows a slowly changing load, a heater that cannot cool |
| [A 3D printer hot end](tutorial_pid_hotend.md) | intermediate | 25 min | a heat-up at full power, PID with a filtered D, little headroom (the part-cooling fan) |
| [Battery pack cooling](tutorial_pid_battery_cooling.md) | intermediate | 20 min | a reverse-acting loop (negative gains), a gain that changes with the operating point, a pump with a minimum flow, when P alone is enough |

### Motion and mechanics

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [A conveyor belt under load](tutorial_pid_conveyor.md) | intermediate | 20 min | load disturbances, droop with P control, integral action against it, too much I |
| [A hydraulic cylinder with a dead band](tutorial_pid_hydraulic.md) | intermediate | 25 min | an integrating plant (P is enough), a valve dead band, why I only adds overshoot here |
| [A robot arm against gravity](tutorial_pid_robot_arm.md) | intermediate | 30 min | a load that changes with the position (gravity), PD sag, I to hold a load, picking up a payload |
| [Magnetic levitation: an unstable plant](tutorial_pid_maglev.md) | advanced | 30 min | an unstable plant, a minimum gain, why D is essential, a smoothed setpoint |
| [Ball and beam: cascade control](tutorial_pid_ball_beam.md) | advanced | 35 min | cascade control, a double integrator, why the inner loop must be faster |

### Process control

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Flow control with a noisy meter](tutorial_pid_flow.md) | intermediate | 20 min | a fast loop, measurement noise and why D is left out, valve wear |
| [A compressed-air receiver](tutorial_pid_pressure.md) | intermediate | 20 min | an integrating process, when an offset is acceptable, loose and tight tuning |
| [A surge tank: averaging level control](tutorial_pid_surge_tank.md) | intermediate | 20 min | when the best tuning is a loose one, smoothing a flow instead of holding a level |
| [pH neutralization](tutorial_pid_ph.md) | advanced | 30 min | an extremely nonlinear process (the titration curve), tuning for the steepest point |
| [A steam heat exchanger in cascade](tutorial_pid_heat_exchanger.md) | advanced | 35 min | cascade control against a supply disturbance, dead time in the outer loop, tuning the inner loop first |

### Electrical and power

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Grid frequency control](tutorial_pid_grid_frequency.md) | intermediate | 25 min | droop (P) and secondary control (I), why the frequency dip depends on inertia and not on the gains |
| [A CC/CV battery charger](tutorial_pid_battery_charger.md) | intermediate | 25 min | an output limit that is an operating mode (constant current), integrator windup and the anti-windup methods |
| [Motor speed with a current loop](tutorial_pid_motor_cascade.md) | advanced | 35 min | cascade control with a current (torque) loop, limiting the current, an inner loop much faster than the outer |
| [A buck converter's voltage loop](tutorial_pid_buck_converter.md) | advanced | 35 min | an LC resonance that P and I cannot damp, why D is needed, microsecond time scales, load steps |

### Vehicles, ships and aircraft

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Drone altitude hold](tutorial_pid_drone_altitude.md) | intermediate | 25 min | a double integrator against gravity, feed-forward against integral action, a downdraft |
| [Quadcopter roll: rate and angle loops](tutorial_pid_quad_attitude.md) | advanced | 35 min | the cascade in every flight controller, a noisy gyro, a gust |
| [A ship's autopilot](tutorial_pid_ship_heading.md) | advanced | 30 min | a slow integrating plant (Nomoto model), rudder limits, why D matters more than I, a sea current |
| [Lane keeping](tutorial_pid_lane_keeping.md) | advanced | 30 min | a plant whose gain depends on the speed, PD on the lateral offset, a crosswind |
| [Wind turbine pitch control](tutorial_pid_wind_turbine.md) | advanced | 30 min | a plant gain that grows with the wind, why one set of gains is a compromise, a rate-limited actuator |

## Powertrain and engine control

ECU functions of petrol and diesel engines and their transmissions, as they run in production cars.

### Engine management

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Engine operating modes](tutorial_engine_modes.md) | beginner | 30 min | an ECU's mode logic as a State Chart: cranking, starter protection, idle, fuel cut-off, stall; calibration parameters in a chart; behaviour specified by test cases |
| [Radiator fan control](tutorial_coolant_fan.md) | beginner | 25 min | on/off control with hysteresis, a thermal model with a lookup table, sensor filtering and its delay, switching rate versus temperature swing |
| [Idle speed control](tutorial_idle.md) | beginner | 45 min | how an ECU holds the idle speed: a mean-value engine model, a PI controller with feed-forward, requirements as test cases, C code |
| [Lambda control and fuel trims](tutorial_lambda.md) | intermediate | 45 min | why petrol engines run at lambda = 1, closed-loop fuel control with a lambda sensor, short- and long-term fuel trims (as read over OBD-II), an ECU task in an atomic subsystem |
| [Ignition timing and knock control](tutorial_ignition.md) | intermediate | 30 min | spark advance from a speed/load map (2-D lookup table), knock and the knock limit, a knock controller that retards and recovers, noisy sensors |
| [Wall wetting and learned fuel trims](tutorial_fuel_film.md) | intermediate | 30 min | fuel film dynamics (x-tau) and transient compensation, a switching lambda sensor, long-term trims learned per load cell (Adaptive Map) |
| [Two-point lambda control with a switching sensor](tutorial_lambda_two_point.md) | intermediate | 30 min | a switching (narrowband) oxygen sensor, the jump-and-ramp controller, the limit cycle and what sets its frequency, switching delays that shift the mean lambda |
| [The catalyst's oxygen storage and the second lambda sensor](tutorial_catalyst_oxygen_storage.md) | intermediate | 30 min | how a three-way catalyst stores oxygen, lean and rich breakthrough, a slow outer loop with the sensor after the catalyst trimming the fast inner loop, an ageing front sensor |

### Air path and diesel

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Boost pressure control with a wastegate](tutorial_boost_control.md) | intermediate | 40 min | a turbocharger and its lag, a wastegate, feed-forward map plus PI correction, limiting a controller's authority against windup, overboost protection |
| [The charge air cooler and the intake air temperature](tutorial_charge_air_cooler.md) | intermediate | 35 min | the compressor's outlet temperature, a heat exchanger's effectiveness, heat soak, torque derating, an efficiency monitor like OBD's P026A |
| [Lambda in a diesel: the smoke limiter](tutorial_diesel_smoke_limiter.md) | beginner | 25 min | why a diesel runs lean, black smoke and lambda, the smoke limiter (fuel capped by the measured air), turbo lag as a feedback loop |
| [The exhaust brake valve](tutorial_exhaust_brake.md) | intermediate | 35 min | a truck's exhaust brake, back pressure and braking torque, enable conditions as logic, a pressure controller with a ramped target, a valve-float guard |

### Transmission and driveline

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Gear-shift logic](tutorial_gear_shift.md) | intermediate | 60 min | an automatic gearbox's shift schedule, hysteresis, a State Chart in its own ECU task, kickdown and hills, fuel consumption per gear |
| [A truck on a mountain road](tutorial_truck.md) | intermediate | 30 min | heavy-duty vehicles: a diesel's narrow torque band, a 12-speed automated gearbox (State Chart), cruise control, an exhaust brake on a descent |

## Vehicle dynamics and energy

How a vehicle moves, uses energy, and stays controllable.

### Longitudinal dynamics and energy

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [A car on a drive cycle](tutorial_drive_cycle.md) | beginner | 40 min | vehicle longitudinal dynamics, a driver model, standard drive cycles (ECE-15, WLTC, FTP-75), where the energy goes, fuel consumption |
| [Electric vehicle range on the WLTP cycle](tutorial_ev_range.md) | beginner | 30 min | the energy chain of an electric car, drivetrain efficiency, regenerative braking, the winter heater, consumption in kWh/100 km and range |

### Chassis control

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Tyre slip and traction control](tutorial_traction.md) | intermediate | 30 min | tyre slip and Pacejka's magic formula, wheel and vehicle dynamics, a traction control ECU on dry, wet and snowy roads |
| [Anti-lock braking (ABS)](tutorial_abs.md) | intermediate | 35 min | braking slip and the tyre's friction peak, a quarter-car model, hydraulic pressure modulation, a threshold ABS as a State Chart, stopping distances on dry, wet and icy roads |

## Electrics and electronics

Circuits from the textbook to the car's wiring harness and the ECU's circuit board, simulated like in LTspice.

### Circuit fundamentals

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [RC and RLC circuits](tutorial_rc_rlc.md) | beginner | 30 min | time constant and step response, cut-off frequency and the Bode plot, resonance, damping and the quality factor, physical circuit blocks and linear analysis |
| [Rectifier, relay driver, buck converter and active filter](tutorial_circuits.md) | advanced | 45 min | circuit simulation like LTspice: a rectifier, a relay driver and its freewheeling diode, a buck converter, an active filter; SPICE netlists |

### Vehicle electrical system

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Starter motor and electronic throttle](tutorial_physical.md) | intermediate | 45 min | physical modelling (circuits, shafts, springs connected by links instead of signals): cranking an engine on a weak battery, a drive-by-wire throttle servo |
| [The 12 V charging system and energy management](tutorial_charging_system.md) | intermediate | 35 min | the power balance of battery, alternator and loads, alternator output versus engine speed, an electrical energy management function (idle boost and load shedding) as a State Chart |

### ECU hardware and PCB

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [An NTC temperature sensor interface](tutorial_ntc_sensor.md) | intermediate | 35 min | a thermistor in a voltage divider, the ECU's pull-up, input filter and ADC, a conversion table, resolution over the range, why software and hardware must match |
| [The injector driver power stage](tutorial_injector_driver.md) | intermediate | 30 min | a low-side switch driving a solenoid injector, opening delay versus battery voltage, freewheeling diode versus clamp, why injection needs a battery voltage correction |

## ECU software, communication and diagnostics

What happens inside and between ECUs: networks, calibration, diagnostics and the C code itself.

### Vehicle networks

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [A vehicle network (CAN)](tutorial_can_network.md) | advanced | 40 min | ECUs on simulated CAN buses: DBC files, arbitration and bus load, a gateway, rest-bus simulation, E2E protection, fault injection and timeouts, the bus trace |
| [Sniffing a car's CAN bus: find the brake, the gear and the cruise control](tutorial_can_sniffing.md) | beginner | 40 min | every part of the CAN Monitor on a practice car: the monitor, cycle times, changing bytes, the filter, the trace and OBD requests, finding a switch (the brake, the cruise control, the seat heating) and a value (engine speed) with the Reverse tab, saving them as a DBC file, plotting and recording them; then the same on your own car with an OBD adapter |
| [Live calibration over XCP](tutorial_xcp_calibration.md) | intermediate | 35 min | how calibration tools work: XCP on CAN, A2L files, measuring and changing values in a running ECU, a command-line calibration tool, real-time simulation |
| [Calibrating an ECU and keeping its data sets](tutorial_calibration_data_sets.md) | intermediate | 35 min | the Calibration window against a virtual ECU made from a model's C code: measuring with DAQ, changing values within their limits, the reference page, recording; saving the calibration as a DCM data set, comparing and loading one; flash images (Intel HEX, S-records) |

### Diagnostics

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [On-board diagnostics and trouble codes](tutorial_obd_diagnostics.md) | intermediate | 35 min | diagnostic monitors: debouncing, enable conditions, pending and confirmed codes, two-trip detection, the MIL, readiness; reading the codes with an OBD tool |
| [Analysing a drive in the Data Inspector](tutorial_drive_log_analysis.md) | beginner | 30 min | a scanner app's log of a real drive: several plots, renamed signals, a limit line, highlighted stretches of time, two cursors with statistics, computed signals (gear ratio, acceleration), an x-y plot of the gears, finding where the car was fast, and saving it all as a project |
| [Sensor fault diagnosis and substitute values](tutorial_sensor_diagnostics.md) | intermediate | 30 min | range checks on a sensor signal, open circuit and short to ground (P0117/P0118), debouncing, substitute values for limp-home, fault injection in a test |

### From model to ECU code

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [From continuous to discrete: sample times](tutorial_discrete_control.md) | beginner | 30 min | what running a controller every T milliseconds does to a loop, the zero-order hold, choosing a sample time, discrete poles and stability, aliasing and anti-aliasing filters |
| [From model to ECU C code](tutorial_model_to_code.md) | intermediate | 40 min | an ECU software component with an interface, generated C code and its structure, calibration parameters and the A2L file, a back-to-back (SIL) test of the code, a MISRA C check |
| [A sensor signal chain in fixed point](tutorial_fixed_point.md) | intermediate | 30 min | fixed-point data types (word length, fraction bits, resolution, range), an ADC model, quantization error, and the silent failure of a badly chosen range |
| [Exchanging models with FMI](tutorial_fmi.md) | intermediate | 30 min | FMI 2.0 co-simulation FMUs: exporting a subsystem, running it in another tool (fmpy, Simulink), importing an FMU as a block, and the communication-step delay of co-simulation |

## Testing and verification

Showing that a function does what it should: requirements, tests and tolerances.

| Tutorial | Level | Time | You will learn |
|---|---|---|---|
| [Requirements-based testing and coverage](tutorial_requirements_testing.md) | intermediate | 40 min | requirements imported from a CSV file, traceability from requirements to blocks and tests, model coverage to find untested behaviour, closing the gap, review reports |
| [Robustness and tolerances with Monte Carlo](tutorial_robustness_monte_carlo.md) | intermediate | 30 min | parameter spread in a vehicle range, Monte Carlo studies in the editor and in Python, custom metrics, why the average hides the failures |

## Tips for every tutorial

- **Running the Python version**: each model is built by a script, e.g. `uv run python examples/truck.py`. It runs the model's tests and prints the key numbers quoted in the tutorial.
- **Getting lost**: **File ▸ Open** the example again to start over; your changes are only saved if you save.
- **Looking inside**: double-click a subsystem to open it, **Ctrl+↑** to go back up. Press **F1** on any block for its help page with the equations.
- **Comparing**: every run is kept in the **Data Inspector** (Ctrl+I). Tick two runs and a signal to overlay them.
- **Scripting**: the **Console** tab runs Python on the open model, e.g. `res["speed"].max()`.
