"""The tutorials, by category: the single source for the tutorial overview, the docs navigation, the in-app help
list and the "at a glance" box and "Next" link of every tutorial (``scripts/gen_block_reference.py`` writes them).

Every tutorial is a page ``docs/tutorials/<slug>.md`` with a finished model in ``examples/``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tutorial:
    slug: str
    title: str
    category: str
    subcategory: str
    level: str  # beginner, intermediate, advanced
    minutes: int
    learn: str
    models: tuple[str, ...]
    before: tuple[str, ...] = ()
    """Slugs of tutorials to do first."""
    read_first: str = ""
    """A guide page to read first, as a docs link, e.g. ``[Physical modelling](../physical.md)``."""
    app_page: str = ""
    """Name of the in-app help page (default: ``tutorial_<slug with _>``)."""
    follow: str = ""
    """What to open to follow along, for a tutorial without a model (the box says it)."""

    @property
    def help_page(self) -> str:
        return self.app_page or "tutorial_" + self.slug.replace("-", "_")


CATEGORIES: list[tuple[str, str, list[tuple[str, str]]]] = [
    ("Getting started", "Start here: the editor, and how to organise larger models.", [("", "")]),
    ("Control engineering", "The experiments of a control-engineering lab course, each with a plant you can "
     "touch in the lab and the controller design that goes with it.",
     [("Classic lab experiments", "")]),
    ("PID control by example", "24 plants from different fields of engineering, each with a PID loop to tune with the "
     "Tune panel: what P, I and D do, and what each kind of plant needs. Every model starts tuned; each tutorial "
     "takes the gains back to a P controller and builds them up again, with the numbers of every step.",
     [("Thermal", ""), ("Motion and mechanics", ""), ("Process control", ""), ("Electrical and power", ""),
      ("Vehicles, ships and aircraft", "")]),
    ("Powertrain and engine control", "ECU functions of petrol and diesel engines and their transmissions, as "
     "they run in production cars.",
     [("Engine management", ""), ("Air path and diesel", ""), ("Transmission and driveline", "")]),
    ("Vehicle dynamics and energy", "How a vehicle moves, uses energy, and stays controllable.",
     [("Longitudinal dynamics and energy", ""), ("Chassis control", "")]),
    ("Electrics and electronics", "Circuits from the textbook to the car's wiring harness and the ECU's "
     "circuit board, simulated like in LTspice.",
     [("Circuit fundamentals", ""), ("Vehicle electrical system", ""), ("ECU hardware and PCB", "")]),
    ("ECU software, communication and diagnostics", "What happens inside and between ECUs: networks, "
     "calibration, diagnostics and the C code itself.",
     [("Vehicle networks", ""), ("Diagnostics", ""), ("From model to ECU code", "")]),
    ("Testing and verification", "Showing that a function does what it should: requirements, tests and "
     "tolerances.", [("", "")]),
]  # fmt: skip

_ENGINE = "Powertrain and engine control"
_VEH = "Vehicle dynamics and energy"
_EL = "Electrics and electronics"
_ECU = "ECU software, communication and diagnostics"
_PID = "PID control by example"

TUTORIALS: list[Tutorial] = [
    # ------------------------------------------------------------------ getting started
    Tutorial("first-model", "Your first model: a cruise control", "Getting started", "", "beginner", 30,
             "the editor, blocks and wires, workspace variables, scopes, the Data Inspector, PI control and "
             "integrator windup", ("cruise_control.nervus",)),
    Tutorial("component-libraries", "Reusable components with subsystems, masks and libraries", "Getting started",
             "", "beginner", 30, "subsystems, masks (parameters for a subsystem), component libraries and linked "
             "copies, updating every model from one library", ("engine_comparison.nervus",), ("first-model",)),
    Tutorial("python-scripting", "Scripting and testing models from Python", "Getting started", "", "beginner", 25,
             "loading and running a model from a script, changing parameters for one run or for good, parameter "
             "sweeps, running a model's test cases in pytest, building a model in code", ("cruise_control.nervus",),
             ("first-model",)),
    # ------------------------------------------------------------------ control labs
    Tutorial("mass-spring-damper", "Position control of a mass-spring-damper", "Control engineering",
             "Classic lab experiments", "beginner", 30,
             "what the P, I and D terms do, natural frequency and damping ratio, steady-state error, actuator "
             "limits and anti-windup", ("mass_spring_damper_pid.nervus",), ("first-model",)),
    Tutorial("dc-motor", "DC motor speed and position control", "Control engineering", "Classic lab experiments",
             "intermediate", 45, "system identification from a step response, PI design by pole-zero "
             "cancellation, PD design from damping and natural frequency, a physical motor model and a 1 kHz "
             "controller", ("dc_motor_speed.nervus", "dc_motor_position.nervus"), ("mass-spring-damper",)),
    Tutorial("coupled-tanks", "Level control of coupled water tanks", "Control engineering", "Classic lab experiments",
             "intermediate", 40, "a nonlinear process, linearization at an operating point, PI design for a "
             "second-order process, gain scheduling, actuator limits", ("coupled_tanks.nervus",),
             ("dc-motor",)),
    Tutorial("inverted-pendulum", "Balancing an inverted pendulum with state feedback", "Control engineering",
             "Classic lab experiments", "advanced", 45, "an unstable plant, state-space models, LQR state "
             "feedback, non-minimum-phase behaviour, redesigning a gain in the Console",
             ("inverted_pendulum.nervus",), ("dc-motor",)),
    # ------------------------------------------------------------------ PID control by example
    Tutorial("pid-oven", "An electric oven", _PID, "Thermal", "intermediate", 25,
             "why P control leaves an offset, integral action, the overshoot after a disturbance, a filtered D "
             "term, a heater that can only heat",
             ("pid_oven.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-shower", "A shower with a long pipe: dead time", _PID, "Thermal", "intermediate", 25,
             "dead time and why it limits the gains, why D does not help against a delay, a hard limit "
             "(scalding)",
             ("pid_shower.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-greenhouse", "A greenhouse through a day and a night", _PID, "Thermal", "intermediate", 20,
             "a disturbance that never stops (the weather), why only I follows a slowly changing load, a heater "
             "that cannot cool",
             ("pid_greenhouse.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-hotend", "A 3D printer hot end", _PID, "Thermal", "intermediate", 25,
             "a heat-up at full power, PID with a filtered D, little headroom (the part-cooling fan)",
             ("pid_hotend.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-battery-cooling", "Battery pack cooling", _PID, "Thermal", "intermediate", 20,
             "a reverse-acting loop (negative gains), a gain that changes with the operating point, a pump with "
             "a minimum flow, when P alone is enough",
             ("pid_battery_cooling.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-conveyor", "A conveyor belt under load", _PID, "Motion and mechanics", "intermediate", 20,
             "load disturbances, droop with P control, integral action against it, too much I",
             ("pid_conveyor.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-hydraulic", "A hydraulic cylinder with a dead band", _PID, "Motion and mechanics", "intermediate", 25,
             "an integrating plant (P is enough), a valve dead band, why I only adds overshoot here",
             ("pid_hydraulic.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-robot-arm", "A robot arm against gravity", _PID, "Motion and mechanics", "intermediate", 30,
             "a load that changes with the position (gravity), PD sag, I to hold a load, picking up a payload",
             ("pid_robot_arm.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-maglev", "Magnetic levitation: an unstable plant", _PID, "Motion and mechanics", "advanced", 30,
             "an unstable plant, a minimum gain, why D is essential, a smoothed setpoint",
             ("pid_maglev.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-ball-beam", "Ball and beam: cascade control", _PID, "Motion and mechanics", "advanced", 35,
             "cascade control, a double integrator, why the inner loop must be faster",
             ("pid_ball_beam.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-flow", "Flow control with a noisy meter", _PID, "Process control", "intermediate", 20,
             "a fast loop, measurement noise and why D is left out, valve wear",
             ("pid_flow.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-pressure", "A compressed-air receiver", _PID, "Process control", "intermediate", 20,
             "an integrating process, when an offset is acceptable, loose and tight tuning",
             ("pid_pressure.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-surge-tank", "A surge tank: averaging level control", _PID, "Process control", "intermediate", 20,
             "when the best tuning is a loose one, smoothing a flow instead of holding a level",
             ("pid_surge_tank.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-ph", "pH neutralization", _PID, "Process control", "advanced", 30,
             "an extremely nonlinear process (the titration curve), tuning for the steepest point",
             ("pid_ph.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-heat-exchanger", "A steam heat exchanger in cascade", _PID, "Process control", "advanced", 35,
             "cascade control against a supply disturbance, dead time in the outer loop, tuning the inner loop "
             "first",
             ("pid_heat_exchanger.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-grid-frequency", "Grid frequency control", _PID, "Electrical and power", "intermediate", 25,
             "droop (P) and secondary control (I), why the frequency dip depends on inertia and not on the gains",
             ("pid_grid_frequency.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-battery-charger", "A CC/CV battery charger", _PID, "Electrical and power", "intermediate", 25,
             "an output limit that is an operating mode (constant current), integrator windup and the "
             "anti-windup methods",
             ("pid_battery_charger.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-motor-cascade", "Motor speed with a current loop", _PID, "Electrical and power", "advanced", 35,
             "cascade control with a current (torque) loop, limiting the current, an inner loop much faster than "
             "the outer",
             ("pid_motor_cascade.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-buck-converter", "A buck converter's voltage loop", _PID, "Electrical and power", "advanced", 35,
             "an LC resonance that P and I cannot damp, why D is needed, microsecond time scales, load steps",
             ("pid_buck_converter.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-drone-altitude", "Drone altitude hold", _PID, "Vehicles, ships and aircraft", "intermediate", 25,
             "a double integrator against gravity, feed-forward against integral action, a downdraft",
             ("pid_drone_altitude.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-quad-attitude", "Quadcopter roll: rate and angle loops", _PID, "Vehicles, ships and aircraft", "advanced", 35,
             "the cascade in every flight controller, a noisy gyro, a gust",
             ("pid_quad_attitude.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-ship-heading", "A ship's autopilot", _PID, "Vehicles, ships and aircraft", "advanced", 30,
             "a slow integrating plant (Nomoto model), rudder limits, why D matters more than I, a sea current",
             ("pid_ship_heading.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-lane-keeping", "Lane keeping", _PID, "Vehicles, ships and aircraft", "advanced", 30,
             "a plant whose gain depends on the speed, PD on the lateral offset, a crosswind",
             ("pid_lane_keeping.nervus",), ("mass-spring-damper",)),
    Tutorial("pid-wind-turbine", "Wind turbine pitch control", _PID, "Vehicles, ships and aircraft", "advanced", 30,
             "a plant gain that grows with the wind, why one set of gains is a compromise, a rate-limited "
             "actuator",
             ("pid_wind_turbine.nervus",), ("mass-spring-damper",)),
    # ------------------------------------------------------------------ engine
    Tutorial("engine-modes", "Engine operating modes", _ENGINE, "Engine management", "beginner", 30,
             "an ECU's mode logic as a State Chart: cranking, starter protection, idle, fuel cut-off, stall; "
             "calibration parameters in a chart; behaviour specified by test cases", ("engine_modes.nervus",),
             ("first-model",)),
    Tutorial("coolant-fan", "Radiator fan control", _ENGINE, "Engine management", "beginner", 25,
             "on/off control with hysteresis, a thermal model with a lookup table, sensor filtering and its "
             "delay, switching rate versus temperature swing", ("coolant_fan.nervus",), ("first-model",)),
    Tutorial("idle-speed-control", "Idle speed control", _ENGINE, "Engine management", "beginner", 45,
             "how an ECU holds the idle speed: a mean-value engine model, a PI controller with feed-forward, "
             "requirements as test cases, C code", ("idle_speed_control.nervus",), ("first-model",), app_page="tutorial_idle"),
    Tutorial("lambda-control", "Lambda control and fuel trims", _ENGINE, "Engine management", "intermediate", 45,
             "why petrol engines run at lambda = 1, closed-loop fuel control with a lambda sensor, short- and "
             "long-term fuel trims (as read over OBD-II), an ECU task in an atomic subsystem",
             ("lambda_control.nervus",), ("idle-speed-control",), app_page="tutorial_lambda"),
    Tutorial("ignition-knock", "Ignition timing and knock control", _ENGINE, "Engine management", "intermediate", 30,
             "spark advance from a speed/load map (2-D lookup table), knock and the knock limit, a knock "
             "controller that retards and recovers, noisy sensors", ("ignition_knock.nervus",),
             ("idle-speed-control", "lambda-control"), app_page="tutorial_ignition"),
    Tutorial("fuel-film", "Wall wetting and learned fuel trims", _ENGINE, "Engine management", "intermediate", 30,
             "fuel film dynamics (x-tau) and transient compensation, a switching lambda sensor, long-term trims "
             "learned per load cell (Adaptive Map)", ("fuel_film.nervus",), ("lambda-control",)),
    Tutorial("lambda-two-point", "Two-point lambda control with a switching sensor", _ENGINE, "Engine management",
             "intermediate", 30, "a switching (narrowband) oxygen sensor, the jump-and-ramp controller, the limit "
             "cycle and what sets its frequency, switching delays that shift the mean lambda",
             ("lambda_two_point.nervus",), ("lambda-control",)),
    Tutorial("catalyst-oxygen-storage", "The catalyst's oxygen storage and the second lambda sensor", _ENGINE,
             "Engine management", "intermediate", 30, "how a three-way catalyst stores oxygen, lean and rich "
             "breakthrough, a slow outer loop with the sensor after the catalyst trimming the fast inner loop, an "
             "ageing front sensor", ("catalyst_control.nervus",), ("lambda-control",)),
    Tutorial("boost-control", "Boost pressure control with a wastegate", _ENGINE, "Air path and diesel",
             "intermediate", 40, "a turbocharger and its lag, a wastegate, feed-forward map plus PI correction, "
             "limiting a controller's authority against windup, overboost protection",
             ("boost_control.nervus",), ("idle-speed-control",)),
    Tutorial("charge-air-cooler", "The charge air cooler and the intake air temperature", _ENGINE,
             "Air path and diesel", "intermediate", 35, "the compressor's outlet temperature, a heat exchanger's "
             "effectiveness, heat soak, torque derating, an efficiency monitor like OBD's P026A",
             ("charge_air_cooler.nervus",), ("boost-control",)),
    Tutorial("diesel-smoke-limiter", "Lambda in a diesel: the smoke limiter", _ENGINE, "Air path and diesel",
             "beginner", 25, "why a diesel runs lean, black smoke and lambda, the smoke limiter (fuel capped by "
             "the measured air), turbo lag as a feedback loop", ("diesel_smoke_limit.nervus",), ("boost-control",)),
    Tutorial("exhaust-brake", "The exhaust brake valve", _ENGINE, "Air path and diesel", "intermediate", 35,
             "a truck's exhaust brake, back pressure and braking torque, enable conditions as logic, a pressure "
             "controller with a ramped target, a valve-float guard", ("exhaust_brake.nervus",),
             ("boost-control",)),
    Tutorial("gear-shift", "Gear-shift logic", _ENGINE, "Transmission and driveline", "intermediate", 60,
             "an automatic gearbox's shift schedule, hysteresis, a State Chart in its own ECU task, kickdown and "
             "hills, fuel consumption per gear", ("gear_shift.nervus",), ("first-model", "drive-cycle"),
             "[State machines](../statecharts.md)"),
    Tutorial("truck", "A truck on a mountain road", _ENGINE, "Transmission and driveline", "intermediate", 30,
             "heavy-duty vehicles: a diesel's narrow torque band, a 12-speed automated gearbox (State Chart), "
             "cruise control, an exhaust brake on a descent", ("truck.nervus",), ("drive-cycle", "gear-shift")),
    # ------------------------------------------------------------------ vehicle
    Tutorial("drive-cycle", "A car on a drive cycle", _VEH, "Longitudinal dynamics and energy", "beginner", 40,
             "vehicle longitudinal dynamics, a driver model, standard drive cycles (ECE-15, WLTC, FTP-75), where "
             "the energy goes, fuel consumption", ("drive_cycle.nervus",), ("first-model",)),
    Tutorial("ev-range", "Electric vehicle range on the WLTP cycle", _VEH, "Longitudinal dynamics and energy",
             "beginner", 30, "the energy chain of an electric car, drivetrain efficiency, regenerative braking, the "
             "winter heater, consumption in kWh/100 km and range", ("ev_range.nervus",), ("drive-cycle",)),
    Tutorial("traction-control", "Tyre slip and traction control", _VEH, "Chassis control", "intermediate", 30,
             "tyre slip and Pacejka's magic formula, wheel and vehicle dynamics, a traction control ECU on dry, "
             "wet and snowy roads", ("traction_control.nervus",), ("first-model",), app_page="tutorial_traction"),
    Tutorial("abs", "Anti-lock braking (ABS)", _VEH, "Chassis control", "intermediate", 35,
             "braking slip and the tyre's friction peak, a quarter-car model, hydraulic pressure modulation, a "
             "threshold ABS as a State Chart, stopping distances on dry, wet and icy roads", ("abs_braking.nervus",),
             ("traction-control",)),
    # ------------------------------------------------------------------ electrics and electronics
    Tutorial("rc-rlc", "RC and RLC circuits", _EL, "Circuit fundamentals", "beginner", 30,
             "time constant and step response, cut-off frequency and the Bode plot, resonance, damping and the "
             "quality factor, physical circuit blocks and linear analysis", ("rc_filter.nervus", "rlc_circuit.nervus"),
             ("first-model",)),
    Tutorial("circuits", "Rectifier, relay driver, buck converter and active filter", _EL, "Circuit fundamentals",
             "advanced", 45, "circuit simulation like LTspice: a rectifier, a relay driver and its freewheeling "
             "diode, a buck converter, an active filter; SPICE netlists",
             ("rectifier.nervus", "relay_driver.nervus", "buck_converter.nervus", "active_filter.nervus"),
             ("rc-rlc", "physical-models")),
    Tutorial("physical-models", "Starter motor and electronic throttle", _EL, "Vehicle electrical system",
             "intermediate", 45, "physical modelling (circuits, shafts, springs connected by links instead of "
             "signals): cranking an engine on a weak battery, a drive-by-wire throttle servo",
             ("starter_motor.nervus", "electronic_throttle.nervus"), ("first-model",),
             "[Physical modelling](../physical.md)", app_page="tutorial_physical"),
    Tutorial("charging-system", "The 12 V charging system and energy management", _EL, "Vehicle electrical system",
             "intermediate", 35, "the power balance of battery, alternator and loads, alternator output versus engine "
             "speed, an electrical energy management function (idle boost and load shedding) as a State Chart",
             ("charging_system.nervus",), ("physical-models",)),
    Tutorial("ntc-sensor", "An NTC temperature sensor interface", _EL, "ECU hardware and PCB", "intermediate", 35,
             "a thermistor in a voltage divider, the ECU's pull-up, input filter and ADC, a conversion table, "
             "resolution over the range, why software and hardware must match", ("ntc_sensor.nervus",),
             ("first-model",)),
    Tutorial("injector-driver", "The injector driver power stage", _EL, "ECU hardware and PCB", "intermediate", 30,
             "a low-side switch driving a solenoid injector, opening delay versus battery voltage, freewheeling "
             "diode versus clamp, why injection needs a battery voltage correction", ("injector_driver.nervus",),
             ("rc-rlc",)),
    # ------------------------------------------------------------------ ECU software
    Tutorial("obd-diagnostics", "On-board diagnostics and trouble codes", _ECU, "Diagnostics", "intermediate", 35,
             "diagnostic monitors: debouncing, enable conditions, pending and confirmed codes, two-trip detection, "
             "the MIL, readiness; reading the codes with an OBD tool", ("obd_ecu.nervus",), ("engine-modes",),
             "[OBD-II live data](../obd.md)"),
    Tutorial("drive-log-analysis", "Analysing a drive in the Data Inspector", _ECU, "Diagnostics", "beginner", 30,
             "a scanner app's log of a real drive: several plots, renamed signals, a limit line, highlighted stretches "
             "of time, two cursors with statistics, computed signals (gear ratio, acceleration), an x-y plot of the "
             "gears, finding where the car was fast, and saving it all as a project",
             ("drive_analysis.nervplot",), ("first-model",), "[Data Inspector](../data-inspector.md)"),
    Tutorial("sensor-diagnostics", "Sensor fault diagnosis and substitute values", _ECU, "Diagnostics",
             "intermediate", 30, "range checks on a sensor signal, open circuit and short to ground (P0117/P0118), "
             "debouncing, substitute values for limp-home, fault injection in a test", ("ntc_sensor.nervus",),
             ("ntc-sensor",)),
    Tutorial("discrete-control", "From continuous to discrete: sample times", _ECU, "From model to ECU code",
             "beginner", 30, "what running a controller every T milliseconds does to a loop, the zero-order hold, "
             "choosing a sample time, discrete poles and stability, aliasing and anti-aliasing filters",
             ("discrete_control.nervus", "aliasing.nervus"), ("first-model",),
             "[Sample times](../concepts.md#sample-times)"),
    Tutorial("model-to-code", "From model to ECU C code", _ECU, "From model to ECU code", "intermediate", 40,
             "an ECU software component with an interface, generated C code and its structure, calibration "
             "parameters and the A2L file, a back-to-back (SIL) test of the code, a MISRA C check", ("throttle_ecu.nervus",),
             ("first-model",), "[C code generation](../codegen.md)"),
    Tutorial("fixed-point", "A sensor signal chain in fixed point", _ECU, "From model to ECU code", "intermediate",
             30, "fixed-point data types (word length, fraction bits, resolution, range), an ADC model, "
             "quantization error, and the silent failure of a badly chosen range", ("fixed_point_sensor.nervus",),
             ("model-to-code",), "[Data types and fixed point](../datatypes.md)"),
    Tutorial("fmi", "Exchanging models with FMI", _ECU, "From model to ECU code", "intermediate", 30,
             "FMI 2.0 co-simulation FMUs: exporting a subsystem, running it in another tool (fmpy, Simulink), "
             "importing an FMU as a block, and the communication-step delay of co-simulation",
             ("fmi_plant.nervus",), ("model-to-code",)),
    Tutorial("can-network", "A vehicle network (CAN)", _ECU, "Vehicle networks", "advanced", 40,
             "ECUs on simulated CAN buses: DBC files, arbitration and bus load, a gateway, rest-bus simulation, "
             "E2E protection, fault injection and timeouts, the bus trace", ("can_network.nervus",),
             ("first-model",), "[CAN communication](../can.md)"),
    Tutorial("can-sniffing", "Sniffing a car's CAN bus: find the brake, the gear and the cruise control", _ECU,
             "Vehicle networks", "beginner", 40,
             "every part of the CAN Monitor on a practice car: the monitor, cycle times, changing bytes, the filter, "
             "the trace and OBD requests, finding a switch (the brake, the cruise control, the seat heating) and a "
             "value (engine speed) with the Reverse tab, saving them as a DBC file, plotting and recording them; then "
             "the same on your own car with an OBD adapter", (), ("first-model",), "[CAN communication](../can.md)",
             follow="start the editor (`uv run nervus`), **Tools ▸ CAN Monitor…**, interface **practice**, **Connect**:"
             " a made-up car with its controls, no adapter needed; the figures below come from it"),
    Tutorial("xcp-calibration", "Live calibration over XCP", _ECU, "Vehicle networks", "intermediate", 35,
             "how calibration tools work: XCP on CAN, A2L files, measuring and changing values in a running ECU, "
             "a command-line calibration tool, real-time simulation", ("xcp_calibration.nervus",),
             ("first-model",)),
    Tutorial("calibration-data-sets", "Calibrating an ECU and keeping its data sets", _ECU, "Vehicle networks",
             "intermediate", 35, "the Calibration window against a virtual ECU made from a model's C code: "
             "measuring with DAQ, changing values within their limits, the reference page, recording; saving the "
             "calibration as a DCM data set, comparing and loading one; flash images (Intel HEX, S-records)",
             ("throttle_ecu.nervus",), ("model-to-code", "xcp-calibration"), "[Measurement and calibration](../calibration.md)"),
    # ------------------------------------------------------------------ testing and verification
    Tutorial("requirements-testing", "Requirements-based testing and coverage", "Testing and verification", "",
             "intermediate", 40, "requirements imported from a CSV file, traceability from requirements to blocks "
             "and tests, model coverage to find untested behaviour, closing the gap, review reports",
             ("idle_requirements.nervus",), ("idle-speed-control",)),
    Tutorial("robustness-monte-carlo", "Robustness and tolerances with Monte Carlo", "Testing and verification", "",
             "intermediate", 30, "parameter spread in a vehicle range, Monte Carlo studies in the editor and in "
             "Python, custom metrics, why the average hides the failures", ("cruise_control.nervus",),
             ("first-model",)),
]  # fmt: skip


def by_slug() -> dict[str, Tutorial]:
    return {t.slug: t for t in TUTORIALS}


def ordered() -> list[Tutorial]:
    """All tutorials in the order of the categories and subcategories."""
    out = []
    for cat, _intro, subs in CATEGORIES:
        for sub, _ in subs:
            out += [t for t in TUTORIALS if t.category == cat and t.subcategory == sub]
    return out
