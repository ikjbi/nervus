# Coming from Simulink

Nervus uses the same ideas as Simulink, and most defaults match, so moving between the two is easy. This page
maps Simulink names to Nervus names.

## Models and simulation

| Simulink | Nervus |
|---|---|
| model (`.slx`) | `Diagram`, saved as a `.nervus` JSON file ([Model files](model-files.md)) |
| Model Configuration Parameters | Simulation → Settings, `diagram.settings` (`SimulationSettings`) |
| `sim('model')` | `simulate(diagram)`, or ▶ Run in the editor |
| `out.logsout`, To Workspace | `SimResult`: `res["block"]`; every block output is logged. `ToWorkspace(variable=...)` |
| Simulation Data Inspector | Data Inspector (Ctrl+I): runs, signals, comparisons |
| sample time `-1`, `0`, `inf`, `[T, o]` | the same |
| ode45 / ode23 / ode15s | `RK45` / `RK23` / `BDF` or `LSODA` |
| ode4 / ode1 (fixed step) | `rk4` / `euler` |
| zero-crossing detection | the same, per block, with a chattering (Zeno) guard |
| Model Workspace, `Simulink.Parameter` | Model Workspace variables with unit, min, max, description ([Workspace](workspace.md)) |
| parameter sets / data dictionary `.sldd` | parameter sets (`.nervcal` files) |
| `.mat` results | `res.to_mat("run.mat")`; results also save as `.nervres` |

## Structure

| Simulink | Nervus |
|---|---|
| Subsystem | Subsystem ([Subsystems](subsystems.md)) |
| Mask, mask parameters, mask icon | Edit Mask…: mask parameters, icon text, description |
| Enabled Subsystem (held / reset) | Subsystem with *enable_port* and *when_enabled* |
| Triggered Subsystem (rising / falling / either) | Subsystem with *trigger* |
| Function-Call Subsystem, called from Stateflow | Subsystem with *trigger* = `function_call`, called by incrementing a chart output |
| If, Switch Case, If Action Subsystem, Merge | If, Switch Case, Action Subsystem, Merge | conditions in the same spelling (`u1 ~= 0 && u2 > 1`); elseif conditions separated by `;` |
| Atomic Subsystem with a sample time | Subsystem with *sample_time* (one ECU task) |
| Rate Transition, "single-tasking" / "multitasking" code | Rate Transition block; `generate_c(..., tasks=True)` for one function per task |
| Variant Subsystem, variant conditions | Variants…: conditions such as `ENGINE == 2` |
| Library (`.slx` library), library links | Component libraries (`.nervlib`), linked subsystems ([Libraries](libraries.md)) |
| Model block (model reference), model arguments | Model Reference: a `.nervus` file as a block; the referenced model's workspace variables are the block's parameters |
| Flip block (Ctrl+I), rotate block (Ctrl+R) | Flip Block (Ctrl+Shift+F), Rotate Block (Ctrl+Shift+R) |
| Stateflow chart | State Chart block with a text definition ([State machines](statecharts.md)); imported with the model |
| Simscape (Electrical, rotational mechanics, thermal) | physical blocks joined by links ([Physical modelling](physical.md)) |
| LTspice / SPICE netlists | File → Import SPICE Netlist…, `nervus.spice` |
| MATLAB Function block | Python Function block (with a *parameters* vector) |
| S-Function | a Python `Block` subclass ([Writing blocks](developer/custom-blocks.md)) |

## Code generation and verification

| Simulink | Nervus |
|---|---|
| Embedded Coder / Simulink Coder | Code → Generate C (Ctrl+B): `model.c/.h`, report, A2L ([C code generation](codegen.md)) |
| fixed-point designer, `fixdt` | data types `int8` … `uint32`, `fixdt(1,16,8)`, bit-true simulation ([Data types](datatypes.md)) |
| SIL testing, back-to-back | `back_to_back()`: compiles the C and compares it with the simulation |
| Simulink Test, Test Manager | test cases stored in the model; Test Manager panel ([Test cases](testing.md)) |
| Simulink Coverage | model coverage of decisions ([Verification](verification.md)) |
| Model Advisor | Model Advisor (Ctrl+Shift+A) |
| Linear Analysis Tool, Bode, margins | Analysis → Linear Analysis (Ctrl+L) ([Linear analysis](analysis.md)) |
| Vehicle Network Toolbox, CAN Pack / Unpack | CAN Pack / CAN Unpack with DBC files ([CAN](can.md)) |

## Blocks

| Simulink | Nervus | Notes |
|---|---|---|
| Constant, Step, Ramp, Sine Wave, Pulse Generator, Clock | same names | Sine frequency in rad/s, as in Simulink |
| From Workspace | From Workspace | arrays or a CSV file |
| Gain, Sum, Product, Abs, Saturation, Math Function | same names | Sum signs as `"+-"`, Product ops as `"*/"` |
| Integrator, Derivative, Transfer Fcn, State-Space | same names | Integrator: limits, external reset, x0 input, saturation port; Derivative is filtered (see its help) |
| Unit Delay, Zero-Order Hold, Discrete-Time Integrator, Discrete Transfer Fcn | same names | Discrete-Time Integrator has an external reset |
| PID Controller (continuous/discrete) | PID Controller, Discrete PID Controller | parallel form, filter coefficient N, anti-windup |
| Scope, To Workspace, Terminator, Stop Simulation, Assertion | same names | |
| Mux, Demux, Switch | same names | Switch control input is the middle port |
| Goto, From (local, scoped, global tags) | Goto, From | *visibility* `local` or `global`; scoped tags are imported as global |
| Bus Creator, Bus Selector (virtual buses) | Bus Creator, Bus Selector | element names in the block (*elements*), not from the line names; nested buses as `engine.rpm` |
| Data Store Memory, Read, Write | same names | the store's name is *store*; a Read always gives the value at the start of the step (Simulink: the value written earlier in the same step, if the Write ran first) |
| 1-D / 2-D Lookup Table | 1-D Lookup Table, 2-D Lookup Table | interpolation `linear`/`nearest`/`flat`; extrapolation `clip`/`linear` |
| Prelookup, Interpolation Using Prelookup | Prelookup, Interpolation using Prelookup | 1-D to 4-D tables over shared axes (n-D lookup) |
| Relational Operator, Logical Operator, Compare To Constant | same names | booleans are 1.0 / 0.0 |
| Relay, Dead Zone, Rate Limiter, Quantizer | same names | Relay and Rate Limiter run at a discrete rate |
| Delay / Integer Delay, Counter Limited, Detect Rise/Fall | Integer Delay, Counter, Edge Detect | |
| Discrete Filter (first order), Moving Average, debouncing | Discrete Filter (PT1), Moving Average, Debounce | |
| MinMax, Bias, Ground, Data Type Conversion, IC | same names (IC: Initial Condition) | |
| Trigonometric Function, Rounding Function, Sign | Math Function | one block: *function* `sin` … `atan2`, `floor`, `ceil`, `round`, `fix`, `sign`; also `hypot`, `pow`, `mod`, `rem` |
| Transport Delay | Transport Delay | with a discrete sample time: a delay of round(T / Ts) samples (also in C code) |
| Backlash, Coulomb & Viscous Friction | same names | |
| Bitwise Operator, Arithmetic Shift | Bitwise Operator, Shift Arithmetic | Bitwise: unsigned integers (uint8 … uint32); AND, OR, XOR, NOT |
| Random Number, Uniform Random Number, Band-Limited White Noise | Random Number | *distribution* `normal` or `uniform`; white noise: a normal distribution with the variance power / Ts; the numbers differ from MATLAB's for the same seed |
| Chirp Signal, PWM | Chirp, PWM | Chirp frequencies in Hz; PWM's duty cycle is its input |
| Display | Display | the value on the block, also while the simulation runs |

## Importing a Simulink model

**File ▸ Import Simulink Model…** opens an `.slx` file, or an `.mdl` file (the classic text format, and the newer one
of R2019b and later), as a new Nervus model (save it as `.nervus`). From Python: `model = nervus.simulink.read_model("controller.slx")`.

- The common blocks are translated with their parameters and positions: sources (Constant, Step, Sine Wave, Ramp,
  Clock), math (Gain, Sum, Product, Bias, Abs, MinMax), continuous and discrete blocks (Integrator, Transfer Fcn,
  State-Space, Unit Delay, Memory, Zero-Order Hold, Discrete-Time Integrator, Discrete Transfer Fcn), discontinuities
  (Saturation, Dead Zone, Rate Limiter, Relay, Quantizer, Backlash, Coulomb & Viscous Friction), Repeating
  Sequence, Math, Trigonometric and Rounding Function, Sign, Transport Delay, Random Number, Uniform Random Number,
  Band-Limited White Noise, Chirp Signal, Display, Bitwise Operator, Arithmetic Shift, logic (Relational Operator, Logical Operator, Compare To
  Constant), If, Switch Case, Merge and action subsystems, routing (Switch, Mux, Demux, Goto, From, Bus Creator, Bus Selector, Data Store Memory, Read and Write, Data Type Conversion), lookup tables (1-D, 2-D), PID controllers, sinks,
  ports and subsystems with their masks.
- **Stateflow charts** become State Chart blocks: see [Stateflow charts](#stateflow-charts) below.
- The stop time, the solver (fixed or variable step) and the fixed step size come along.
- Parameters stay expressions with their workspace variables (`Kp`, `2*pi`, `[1 2 3]`); MATLAB's `^` becomes `**` and
  `0:0.5:2` becomes a list. The variables the model uses are added to the Model Workspace with the value 1: give them
  their values (they live in a MATLAB script or data dictionary that the `.slx` does not contain).
- A block that is not translated (an S-Function, a MATLAB Function block, a block from another toolbox) becomes an empty
  subsystem with the same ports, named like the Simulink block, so the wiring stays and you can rebuild it there.
- The import report lists the blocks that were not translated and the workspace variables.

### Stateflow charts

![A Stateflow chart made in MATLAB R2025b, imported into the chart editor](images/stateflow-import.png)

A Stateflow chart becomes a [State Chart](statecharts.md) block with the same states, positions, inputs and outputs:

| Stateflow | State Chart |
|---|---|
| exclusive (OR) and parallel (AND) states, at any depth | nested states and `parallel` states; a parallel chart becomes one parallel top state |
| `entry:`/`en:`, `during:`/`du:`, `exit:`/`ex:`, `en, du:` | `entry:`, `during:`, `exit:` |
| `event[condition]{condition action}/transition action` | `guard / action` |
| connective junctions | one transition for each way through them, with the guards joined by `and` |
| default transitions (with actions) | the initial state; the action runs in the enclosing state's entry action |
| history junctions | `history` |
| execution order of the transitions | the order of the `transition` lines |
| a transition drawn in a state above both its ends | `transition A -> B within S` (it leaves and enters again every state below S) |
| `after(n, sec)`, `after(n, msec)`, `before(n, sec)` | `t_in_state >= n`, `t_in_state >= n/1000`, `t_in_state < n` |
| `after(n, tick)` | `after(n)` |
| MATLAB (`~=`, `&&`, `~`, `^`, `mod`) and C (`!=`, `||`, `!`, `x++`, `x += 1`) action language | the chart language |
| input, output, local, constant and parameter data; local events, `send(e)` | `input`, `output`, `local`, `param`, `event`, `send(e)` |
| the first sample only enters the chart (unless *Execute at initialization*) | `first_sample: enter` |

The chart computes what Stateflow computes: the test suite runs two models made in MATLAB R2025b (a lamp and a gearbox with
hierarchy, parallel states, a junction and timers) and compares every sample with Simulink's results: they are
equal. The generated C code of the imported charts is checked against the simulation too.

Not imported (the import report lists each place): graphical, MATLAB, Simulink and truth-table functions, input and
output events (triggered charts), vectors and matrices, `every`, `duration`, inner transitions (they leave and enter
their state again in Nervus), and conditional default paths. Integer and fixed-point chart data are computed as
double. MATLAB Function blocks and State Transition Tables are not imported either.

Compare the results: run the same scenario in both tools, export Simulink's results to a CSV or MAT file, and load
them in the **Data Inspector** next to Nervus's.

## Differences

- **Unconnected inputs are errors**, not warnings. Simulink silently treats them as zero; Nervus makes you
  decide (use a Constant 0 or Ground).
- **Everything is logged.** Every block output is available in the result; Scopes only mark what the editor
  plots.
- **Models are text.** `.nervus` files are JSON and diff well in git.
- **Charts are also text.** State charts are drawn in the chart editor and stored in a small text language, which
  diffs well and can be edited directly.
- **A transition belongs to the state it is drawn in** in Stateflow, so moving an arrow can change what it does.
  In Nervus it belongs to the innermost state containing both ends, unless it says `within S`.
