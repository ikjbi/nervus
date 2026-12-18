# Ports & Subsystems

## In

`ports.inport` · Ports & Subsystems

An input port.

Inside a subsystem it is the subsystem's input number *port*. At the top level of a model it is an
external input: during simulation it outputs *value*; in generated C code it is a field of the inputs
struct.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `port` | `1` |  | Port number (1, 2, ...) |
| `value` | `0.0` |  | Value used when simulating the model on its own (top level) |
| `sample_time` | -1 (inherited) | s | Sample time of the external input (-1 = inherit) |
| `output_type` | `'double'` |  | Output data type: inherit, double, single, boolean, int8…uint32, fixdt(signed, bits, fraction) |

*Direct feedthrough:* yes · no inputs

---

## Out

`ports.outport` · Ports & Subsystems

An output port. Inside a subsystem it is the subsystem's output number *port*; at the top level it is an
external output of the model (logged in the results, and a field of the outputs struct in generated C).

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `port` | `1` |  | Port number (1, 2, ...) |

*Direct feedthrough:* yes · no outputs

---

## Subsystem

`ports.subsystem` · Ports & Subsystems

A block that contains its own diagram. Double-click it in the editor to open it.

A subsystem can be **masked**: it then has its own parameters (e.g. ``displacement``) that the blocks inside
use in their expressions, so several copies of the same component can have different values.

A subsystem can have **variants**: alternative implementations with the same inputs and outputs, e.g. a
petrol and a diesel engine model. Each variant can have a condition such as ``ENGINE == 2`` on workspace
variables; the one whose condition is true is simulated and turned into C code.

With a *sample_time* the subsystem is an **atomic task**, like one task of an ECU's operating system: every
block inside that inherits its sample time runs at that period. Its inputs are sampled at the start of each
period and its outputs held until the next one. Blocks with continuous states are not allowed inside.

With *enable_port* the subsystem gets an extra last input, **enable**. While it is ≤ 0 nothing inside
runs: outputs and discrete states are held and continuous states stop. With *when_enabled* = ``reset``
the discrete states return to their initial values each time the subsystem is enabled again.

With *trigger* the subsystem gets a last input, **trigger**, and runs only when that signal has an edge
(``rising``: from ≤ 0 to > 0, ``falling``: from > 0 to ≤ 0, or ``either``). Between triggers its outputs
and states are held. The trigger is checked each time the blocks inside would execute, so drive it with a
discrete signal of the same rate. Blocks with continuous states are not allowed inside.

With *trigger* = ``function_call`` the subsystem runs once every time the trigger value **changes**. A State
Chart (or any logic) calls it by incrementing a counter output, e.g. ``calls = calls + 1`` in a state's entry
action: the subsystem then runs in the same time step, after the chart.

Its inputs and outputs are the In and Out blocks inside, in the order of their *port* numbers. Subsystems
structure a model the way functions structure code: one subsystem per ECU function (e.g. "idle control",
"fuel", "ignition"). Parameters inside can use the model workspace.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `sample_time` | -1 (inherited) | s | Task period for the blocks inside that inherit theirs (-1 = no own rate) |
| `enable_port` | `False` |  | Add an enable input: the subsystem only runs while it is > 0 |
| `when_enabled` | `'held'` |  | Discrete states when the subsystem is enabled again — one of `held`, `reset` |
| `trigger` | `'none'` |  | Add a trigger input: the subsystem only runs when it has this kind of edge — one of `none`, `rising`, `falling`, `either`, `function_call` |
| `function_name` | `''` |  | C code: generate this subsystem as a reusable function with this name (empty = inline) |

*Direct feedthrough:* yes

---

## If

`ports.if` · Ports & Subsystems

Takes one branch of an ``if`` / ``elseif`` / ``else``: outputs 1 on the port of the first condition that is
true (or on *else*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

![If, action subsystems and Merge](../images/blocks/if_action.png)

The conditions use the inputs ``u1``, ``u2`` …: ``u1 > 0``, ``u1 >= 2 && u2 ~= 0``, ``abs(u1) < 0.5``
(comparisons, ``and``/``&&``, ``or``/``||``, ``not``/``~``, ``+ - * /``, numbers, ``abs``, ``min``, ``max``).
In the generated C code the block is an ``if``/``else if``/``else`` around the action subsystems.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `num_inputs` | `1` |  | Number of inputs (u1, u2 …) |
| `if_expression` | `'u1 > 0'` |  | The condition of the if branch |
| `elseif_expressions` | `''` |  | The conditions of the elseif branches, separated by ; |
| `show_else` | `True` |  | An else output: 1 when no condition is true |

*Direct feedthrough:* yes

---

## Switch Case

`ports.switch_case` · Ports & Subsystems

Takes one branch of a ``switch``: outputs 1 on the port of the case that holds the input's value (or on
*default*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

![If, action subsystems and Merge](../images/blocks/if_action.png)

*cases* lists the values of each case: ``{1, [2 3], 4}`` has three cases, the second for 2 and 3. The input is
cut to a whole number first (2.7 is 2, -2.7 is -2), as C does. In the generated code it is a ``switch``.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `cases` | `'{1, 2}'` |  | The values of each case |
| `show_default` | `True` |  | A default output: 1 when no case holds the value |

*Direct feedthrough:* yes

---

## Action Subsystem

`ports.action_subsystem` · Ports & Subsystems

A subsystem that runs only in the time steps when its **action** input is 1: connect it to an output of an
If or Switch Case block. Otherwise it is a subsystem with an enable input (see Subsystem): when it does not
run its outputs and states are held, or its states start again (*when_enabled* = ``reset``). A Merge passes on
the output of whichever action subsystem ran.

![If, action subsystems and Merge](../images/blocks/if_action.png)

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `sample_time` | -1 (inherited) | s | Task period for the blocks inside that inherit theirs (-1 = no own rate) |
| `enable_port` | `True` |  | Add an enable input: the subsystem only runs while it is > 0 |
| `when_enabled` | `'held'` |  | Discrete states when the subsystem is enabled again — one of `held`, `reset` |
| `trigger` | `'none'` |  | Add a trigger input: the subsystem only runs when it has this kind of edge — one of `none`, `rising`, `falling`, `either`, `function_call` |
| `function_name` | `''` |  | C code: generate this subsystem as a reusable function with this name (empty = inline) |

*Direct feedthrough:* yes

---

## Merge

`ports.merge` · Ports & Subsystems

Passes on the input from the action subsystem (or enabled subsystem) that ran in this time step; when none
ran, the output of the one that ran last (before any has run, *initial*).

![If, action subsystems and Merge](../images/blocks/if_action.png)

Each input must come from a subsystem with an action or enable input: that is how the Merge knows which one
ran. When several ran in the same step, the first input wins. In a continuous-time model nothing is held: when
none ran the output is *initial*, so give the If an else branch there (or the Merge a *sample_time*).

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `num_inputs` | `2` |  | Number of inputs |
| `initial` | `0.0` |  | The output before any of its subsystems has run |
| `sample_time` | -1 (inherited) | s | How often it is computed (-1: the rate of its inputs) |

*Direct feedthrough:* yes

---

## FMU

`fmi.fmu` · Ports & Subsystems

Runs an **FMU** (Functional Mock-up Unit, FMI 2.0 co-simulation) from another tool: Simulink, Dymola,
OpenModelica, SimulationX, AMESim, CANoe, or Nervus itself (``Code ▸ Export FMU``). The block's ports are the
FMU's real-valued inputs and outputs, in the order of its model description.

The FMU is a **co-simulation** slave: every *sample_time* (the communication step; 0 = the FMU's default step)
the block sets the inputs, lets the FMU advance by one step, and reads the outputs, which it holds until the
next step. The outputs therefore lag the inputs by one communication step, as in every co-simulation.
*parameters* sets the FMU's parameters before it starts, e.g. ``Kp = 2.0, Ki = 30``. Needs fmpy
(``uv sync --extra fmi``).

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `fmu_file` | `''` |  | FMU file (relative paths are relative to the model file) |
| `parameters` | `''` |  | Parameter values for the FMU, e.g. Kp = 2.0, Ki = 30 |
| `sample_time` | `0.0` | s | Communication step; 0 = the FMU's default step |

*Direct feedthrough:* no

---

## Model Reference

`ports.model_reference` · Ports & Subsystems

Runs another model file as a block: a component (a controller, an engine model) that has its own file,
tested on its own, and used in larger models.

![A model reference](../images/blocks/model_reference.png)

The referenced model's top-level In and Out blocks are the block's ports, in their *port* order. Its model
workspace variables become this block's parameters: each Model Reference block can give them its own values
(the others keep the model's). The contents are read again from the file when the model is opened, when
*model_file* changes and with **Edit ▸ Update Library Links**; they are edited in the referenced model itself
(double-click to look inside). In the simulation and the generated C code it is a subsystem; it can have a
sample time, an enable or a trigger input like one. When the referenced model's In blocks have a sample time
(all the same), the block runs at that rate, as a task, unless it has a *sample_time* of its own.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `model_file` | `''` |  | The model file (.nervus) it runs |
| `sample_time` | -1 (inherited) | s | Task period for the blocks inside that inherit theirs (-1 = no own rate) |
| `enable_port` | `False` |  | Add an enable input: the subsystem only runs while it is > 0 |
| `when_enabled` | `'held'` |  | Discrete states when the subsystem is enabled again — one of `held`, `reset` |
| `trigger` | `'none'` |  | Add a trigger input: the subsystem only runs when it has this kind of edge — one of `none`, `rising`, `falling`, `either`, `function_call` |
| `function_name` | `''` |  | C code: generate this subsystem as a reusable function with this name (empty = inline) |

*Direct feedthrough:* yes

---

## Connection Port

`ports.connection_port` · Ports & Subsystems

A physical port of the subsystem it is in: what is linked to it inside is linked to whatever is linked
to the subsystem's port of the same name outside. Use it to put a motor, a battery or a heat path into a
subsystem. The ports appear on the subsystem in the order of *port*; *domain* must match the links.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `port` | `1` |  | Position among the subsystem's physical ports |
| `domain` | `'electrical'` |  | Physical domain — one of `electrical`, `rotational`, `thermal`, `hydraulic` |

*Direct feedthrough:* yes · no inputs, no outputs

---
