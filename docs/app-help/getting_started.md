# Getting started

Nervus models a system as a **block diagram**: blocks are small dynamic systems (a gain, an integrator, a
PID controller), and the lines between them carry signals.

New here? **Help ▸ Editor Tour** shows the parts of the editor in a minute, and **Help ▸ Welcome** offers the
first tutorial (a cruise control, built step by step) and the beginner examples, each with its tutorial.
Came for your car or an ECU? The welcome window's **Your car and ECU** goes straight to recording a drive
([OBD-II](obd.md)), opening a drive log, the CAN Monitor and the [Calibration window](calibration.md).
**Search the help** in the box at the top right of the editor: type *PID*, *trigger* or *seed key* and press
Enter: what the word means comes first (the **Glossary**: *DBC file*, *J1939*, *DLC* …), then where it is used. **Help ▸ Find a Command…** (⌘K / Ctrl+K) runs any menu command by a few
letters of its name, or searches the help (its last line). **Help ▸ Show the
Crash Log** opens the folder of the crash log, for a bug report; **Help ▸ Check for Updates…** asks PyPI for the
newest version (only when you choose it). **Help ▸ What's New** shows what changed in this version; after an
update, Nervus shows it once by itself, for every release since the one you used before.
**View ▸ Preferences…** (⌘, / Ctrl+,) sets the theme, the units, the time axis and the CSV number format.

**Svenska, Deutsch.** *Preferences… ▸ Language* shows the menus, buttons, tabs, window titles and the common
messages in Swedish or German, from the next start, and the help pages that have been translated (this one, OBD-II
and the keyboard shortcuts; each links to its English original). The other help pages, block names and file
contents stay in English.

![The Data Inspector with Swedish menus and buttons](../images/language-swedish.png)

**One window or several.** The Data Inspector, Diagnostics, Calibration and the CAN Monitor open as windows of
their own. Tick **View ▸ Tools in This Window** to have them as tabs in the main window instead: drag a tab to
another side, beside another tab, or out of the window to float it; closing a tab closes the tool. **View ▸
Layouts ▸ Save Layout…** keeps the open tools, docked or not, and where everything is, under a name ("Logs",
"Calibration"); choose the name in **View ▸ Layouts** to go back to it.

![The Data Inspector and Diagnostics as tabs in the main window](../images/docked-tools.png)

## Build your first model in 5 steps

1. **Add blocks.** Drag a block from the **Library** (left) onto the canvas, or double-click it in the
   library. Add a *Step*, a *Transfer Fcn* and a *Scope*.
2. **Connect them.** Press on a block's **output port** (the small triangle on its right side) and drag to
   another block's **input port** (left side). Releasing on the body of a block connects to its first free
   input.
3. **Set parameters.** Select a block and edit its parameters in the **Properties** panel (right).
   Values accept expressions like `2*pi`, `1/0.05` and matrices like `[1 2; 3 4]`.
4. **Run.** Press **▶ Run** (⌘R / Ctrl+R or F5). The stop time is in the toolbar.
5. **Look at the result.** Scope windows open after the first run. Double-click a Scope block to reopen
   it. Hover over the plot to read values.

## Starting from a template

**File ▸ New from Template** starts a new model from one that already has the usual structure, instead of an empty
page:

| Template | What is in it |
|---|---|
| ECU software with two tasks | an ECU subsystem with a 10 ms and a 100 ms task (an idle speed PI controller and a fan relay), its calibration parameters in the workspace, ready for C code (generate code for the subsystem *ecu*) |
| Closed loop: controller and plant | a discrete PID controller on a first-order plant with a dead time; the gains and the plant in the workspace |
| Test harness for a component | a subsystem between In and Out blocks, with two test cases that drive and check it: put your component inside and run the tests |
| State machine | a State Chart with two states and hysteresis (a fan switched by a temperature), running every 10 ms |

The new model is unsaved: **File ▸ Save As** gives it its name. **Save as Template…** (in the same menu) keeps a copy
of the open model as a template of your own, listed below the built-in ones; **Open Templates Folder** shows where
they are, to share them with colleagues. 

## What Nervus can do

Every feature has a page in this Help window (the list on the left). To look something up, type in the
**search** field above the list (⌘F / Ctrl+F): *CAN*, *trigger*, *seed and key*, *map*.

| Area | Features | Help page |
|---|---|---|
| Editor | block library, wires, undo, copy/paste, right-click menus, flip blocks, auto layout, themes | [Using the editor](editor.md), [Keyboard shortcuts](shortcuts.md) |
| Simulation | continuous, discrete and multirate models, solvers, zero crossings, stop and assertion blocks | [Running simulations](simulation.md), [Concepts](concepts.md) |
| Parameters | model workspace, expressions, parameter sets (`.nervcal`), data dictionary | [Workspace and calibrations](workspace.md) |
| Structure | subsystems, masks, enabled/triggered subsystems, atomic tasks, variants, component libraries | [Subsystems](subsystems.md), [Component libraries](libraries.md) |
| Logic | State Chart block with a graphical editor | [State machines](statecharts.md) |
| Physical models | electrical, mechanical and hydraulic networks, SPICE netlists | [Physical modelling](physical.md) |
| ECU code | C code, A2L file, fixed-point data types, software-in-the-loop check, FMI | [C code generation](codegen.md), [Data types and fixed point](datatypes.md) |
| Development boards | board projects (STM32, ESP32), building and flashing | [Development boards](boards.md) |
| Testing | test cases, Signal Builder, Test Manager, coverage, requirements, Model Advisor | [Test cases and results](testing.md), [Coverage, requirements, Model Advisor](verification.md) |
| Plots and logs | Data Inspector: several plots, lines and zones, cursors and statistics, computed signals, x-y plots, vehicle logs, projects | [Data Inspector](data_inspector.md) |
| Analysis | linearisation, trim, Bode, margins | [Linear analysis](analysis.md) |
| Vehicle networks | CAN with DBC files, gateways, E2E; OBD-II live data and trouble codes (USB, Bluetooth, WiFi) | [CAN communication](can.md), [OBD-II live data](obd.md) |
| Diagnostics | Diagnostics (UDS) window: trouble codes with status, data by identifier, sessions, flashing HEX/S-record images; a simulated ECU | [Diagnostics over UDS](uds.md) |
| Calibration | Calibration window: any ECU's A2L file, XCP on CAN and Ethernet, DAQ, values, curves and maps, reference page, recording, data sets (DCM, CDF, HEX, S-records), a virtual ECU | [Measurement and calibration](calibration.md) |
| Simulink users | how Simulink names map to Nervus; importing `.slx`/`.mdl` models and Stateflow charts | [Coming from Simulink](coming_from_simulink.md) |
| Files | what is stored in a `.nervus` file | [Model files](model_files.md) |

## Where to go next

- **[Using the editor](editor.md)**: selecting, moving, copying and undoing.
- **[Running simulations](simulation.md)**: solvers, sample times and what to do when something goes wrong.
- **[Block reference](../blocks/index.md)**: every block, its equation and parameters (the last section in the list on the left).
  Select a block and press **F1** to jump to its page.
- **[Tutorials](tutorials.md)**: one for every area above, from your first model to analysing a drive, calibrating
  an ECU and reading its trouble codes.

Complete example models come with Nervus: **File → Open Example** lists the model of every tutorial by topic, and
*All examples…* opens the folder. To run and change the example *scripts*, copy them to a folder of your own with
`nervus --copy-examples ~/nervus-examples`. The examples:

| Example | What it shows |
|---|---|
| [`cruise_control.nervus`](tutorial_first_model.md) | the cruise control built step by step in the tutorial [Your first model](tutorial_first_model.md) |
| [`throttle_pi.nervus`](tutorial_model_to_code.md) | an electronic throttle controller running as a 10 ms ECU task |
| [`throttle_ecu.nervus`](tutorial_model_to_code.md) | the same controller as an ECU subsystem, with generated C and A2L |
| [`dc_motor_speed.nervus`](tutorial_dc_motor.md), [`dc_motor_position.nervus`](tutorial_dc_motor.md) | DC motor lab: identification, PI speed and PD position control (tutorial) |
| [`coupled_tanks.nervus`](tutorial_coupled_tanks.md) | level control of two coupled tanks: a nonlinear process (tutorial) |
| [`inverted_pendulum.nervus`](tutorial_inverted_pendulum.md) | balancing a pendulum on a cart with LQR state feedback (tutorial) |
| [`rc_filter.nervus`](tutorial_rc_rlc.md), [`rlc_circuit.nervus`](tutorial_rc_rlc.md) | RC low-pass and series RLC: step and frequency response (tutorial) |
| [`mass_spring_damper_pid.nervus`](tutorial_mass_spring_damper.md) | continuous PID position control with actuator limits |
| [`pid_oven.nervus`](tutorial_pid_oven.md), [`pid_shower.nervus`](tutorial_pid_shower.md), [`pid_greenhouse.nervus`](tutorial_pid_greenhouse.md), [`pid_hotend.nervus`](tutorial_pid_hotend.md), [`pid_battery_cooling.nervus`](tutorial_pid_battery_cooling.md), [`pid_conveyor.nervus`](tutorial_pid_conveyor.md), [`pid_hydraulic.nervus`](tutorial_pid_hydraulic.md), [`pid_robot_arm.nervus`](tutorial_pid_robot_arm.md), [`pid_maglev.nervus`](tutorial_pid_maglev.md), [`pid_ball_beam.nervus`](tutorial_pid_ball_beam.md), [`pid_flow.nervus`](tutorial_pid_flow.md), [`pid_pressure.nervus`](tutorial_pid_pressure.md), [`pid_surge_tank.nervus`](tutorial_pid_surge_tank.md), [`pid_ph.nervus`](tutorial_pid_ph.md), [`pid_heat_exchanger.nervus`](tutorial_pid_heat_exchanger.md), [`pid_grid_frequency.nervus`](tutorial_pid_grid_frequency.md), [`pid_battery_charger.nervus`](tutorial_pid_battery_charger.md), [`pid_motor_cascade.nervus`](tutorial_pid_motor_cascade.md), [`pid_buck_converter.nervus`](tutorial_pid_buck_converter.md), [`pid_drone_altitude.nervus`](tutorial_pid_drone_altitude.md), [`pid_quad_attitude.nervus`](tutorial_pid_quad_attitude.md), [`pid_ship_heading.nervus`](tutorial_pid_ship_heading.md), [`pid_lane_keeping.nervus`](tutorial_pid_lane_keeping.md), [`pid_wind_turbine.nervus`](tutorial_pid_wind_turbine.md) | PID control by example: 24 plants to tune with the Tune panel, from an oven to a wind turbine (tutorials) |
| [`idle_speed_control.nervus`](tutorial_idle.md) | idle speed control on a mean-value engine model (tutorial) |
| [`coolant_fan.nervus`](tutorial_coolant_fan.md) | radiator fan control with hysteresis and a lookup table |
| [`fixed_point_sensor.nervus`](tutorial_fixed_point.md) | a sensor signal path in fixed-point data types |
| [`engine_comparison.nervus`](tutorial_component_libraries.md) | two engines from one library component |
| [`lambda_control.nervus`](tutorial_lambda.md) | lambda control with short- and long-term fuel trims (tutorial) |
| [`drive_cycle.nervus`](tutorial_drive_cycle.md) | a car with a driver model on the ECE-15 drive cycle (tutorial) |
| [`engine_modes.nervus`](tutorial_engine_modes.md) | engine operating modes as a State Chart: crank, idle, run, fuel cut-off, stall |
| [`gear_shift.nervus`](tutorial_gear_shift.md) | gear-shift logic of an automatic gearbox on a car with a hill (tutorial) |
| [`rectifier.nervus`](tutorial_circuits.md) | half-wave rectifier with a smoothing capacitor, from a SPICE netlist (tutorial) |
| [`relay_driver.nervus`](tutorial_circuits.md) | a transistor switching a relay coil, with its freewheeling diode (tutorial) |
| [`buck_converter.nervus`](tutorial_circuits.md) | a 12 V → 5 V switching regulator (tutorial) |
| [`active_filter.nervus`](tutorial_circuits.md) | an op-amp Sallen-Key low-pass filter, 1 kHz (tutorial) |
| [`starter_motor.nervus`](tutorial_physical.md) | cranking: battery, starter relay and motor, compression (tutorial) |
| [`electronic_throttle.nervus`](tutorial_physical.md) | drive-by-wire throttle: H-bridge, DC motor, gear, spring, PID (tutorial) |
| [`traction_control.nervus`](tutorial_traction.md) | tyre slip and a traction control ECU on a wet road (tutorial) |
| [`ignition_knock.nervus`](tutorial_ignition.md) | spark advance map and knock control on low-octane fuel (tutorial) |
| [`fuel_film.nervus`](tutorial_fuel_film.md) | wall wetting, switching lambda sensor, fuel trims learned per load cell (tutorial) |
| [`lambda_two_point.nervus`](tutorial_lambda_two_point.md) | two-point lambda control with a switching sensor: jump, ramp, limit cycle (tutorial) |
| [`catalyst_control.nervus`](tutorial_catalyst_oxygen_storage.md) | the catalyst's oxygen storage and the sensor after it (tutorial) |
| [`boost_control.nervus`](tutorial_boost_control.md) | boost pressure control with a wastegate and overboost protection (tutorial) |
| [`charge_air_cooler.nervus`](tutorial_charge_air_cooler.md) | the charge air cooler: intake air temperature, heat soak, derating (tutorial) |
| [`diesel_smoke_limit.nervus`](tutorial_diesel_smoke_limiter.md) | a diesel's smoke limiter and turbo lag (tutorial) |
| [`exhaust_brake.nervus`](tutorial_exhaust_brake.md) | a truck's exhaust brake valve and its back pressure control (tutorial) |
| [`truck.nervus`](tutorial_truck.md) | a 40 t truck: diesel, 12-speed AMT, exhaust brake on a mountain road (tutorial) |
| [`can_network.nervus`](tutorial_can_network.md) | two CAN buses, gateway, rest bus, E2E checks and fault injection (tutorial) |
| [`xcp_calibration.nervus`](tutorial_xcp_calibration.md) | the cruise control with an XCP slave: calibrate it live from `xcp_tool.py` (tutorial) |
| [`ntc_sensor.nervus`](tutorial_ntc_sensor.md) | a coolant temperature sensor: NTC circuit, ADC, conversion table, P0117/P0118 diagnosis (tutorials) |
| [`abs_braking.nervus`](tutorial_abs.md) | an emergency stop with and without ABS on dry, wet and icy roads (tutorial) |
| [`idle_requirements.nervus`](tutorial_requirements_testing.md) | the idle controller with requirements, traceability and coverage (tutorial) |
| [`charging_system.nervus`](tutorial_charging_system.md) | battery, alternator, loads and electrical energy management on a winter night (tutorial) |
| [`ev_range.nervus`](tutorial_ev_range.md) | an electric car on the WLTC: consumption, regenerative braking, winter range (tutorial) |
| [`injector_driver.nervus`](tutorial_injector_driver.md) | an injector power stage: opening and closing delays, freewheel diode versus clamp (tutorial) |
| [`fmi_plant.nervus`](tutorial_fmi.md) | the throttle plant with the ECU as an FMU (run `examples/fmi_exchange.py` first to build the FMU; tutorial) |
| [`obd_ecu.nervus`](tutorial_obd_diagnostics.md) | an engine ECU with trouble codes that answers OBD-II tools (`python -m nervus.obd simulate`) |
| [`drive_analysis.nervplot`](tutorial_drive_log_analysis.md) | a Data Inspector project of a logged drive: limits, zones, computed gear ratio, the gears as an x-y plot (open it with *Open project…* in the Data Inspector; tutorial) |
| [`data_sets.py`](tutorial_calibration_data_sets.md) | an ECU's flash image (Intel HEX) and its calibration as a DCM data set: compare, tune, write back (tutorial) |
| [`uds_diagnostics.py`](tutorial_obd_diagnostics.md) | the OBD example ECU read with UDS on a virtual CAN bus: codes with status, seed and key, routines (tutorial) |
| [`discrete_control.nervus`](tutorial_discrete_control.md) | one PI loop run continuously and as a sampled ECU task: overshoot and instability as the sample time grows (tutorial) |
| [`aliasing.nervus`](tutorial_discrete_control.md) | a 45 Hz vibration sampled at 50 Hz looks like 5 Hz (tutorial) |
