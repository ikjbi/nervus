# Signal Routing

## Mux

`routing.mux` · Signal Routing

Combines its inputs into one vector signal, in port order.

![Mux and Demux](../images/blocks/mux_demux.png)

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `num_inputs` | `2` |  | Number of inputs |

*Direct feedthrough:* yes

---

## Demux

`routing.demux` · Signal Routing

Splits a vector signal into *num_outputs* equally sized parts.

![Mux and Demux](../images/blocks/mux_demux.png)

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `num_outputs` | `2` |  | Number of outputs |

*Direct feedthrough:* yes

---

## Switch

`routing.switch` · Signal Routing

Passes input 0 when the control input (input 1) satisfies *criterion*, otherwise input 2:

$$ y = \begin{cases} u_0 & \text{if } u_1 \geq \mathrm{threshold} \\ u_2 & \text{otherwise} \end{cases} $$

![Switch ports](../images/blocks/switch.png)

Criteria: ``u1 >= threshold``, ``u1 > threshold`` or ``u1 != 0``. The control input must be scalar.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `criterion` | `'u1 >= threshold'` |  | Condition on the control input — one of `u1 >= threshold`, `u1 > threshold`, `u1 != 0` |
| `threshold` | `0.0` |  | Threshold |

*Direct feedthrough:* yes

---

## Goto

`routing.goto` · Signal Routing

Sends its input to the From blocks with the same *tag*, without a line.

![Goto and From](../images/blocks/goto_from.png)

A *local* Goto is seen by the From blocks in the same subsystem; a *global* one by the From blocks anywhere in
the model. A From looks for a local Goto first. A tag can have one Goto (per subsystem for local ones, in the
whole model for global ones) and any number of From blocks. When the model runs, the Goto and its From blocks
become one signal, as if a line were drawn, in the simulation and in the generated C code.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `tag` | `'A'` |  | The name the From blocks use |
| `visibility` | `'local'` |  | Where the From blocks can be — one of `local`, `global` |

*Direct feedthrough:* yes · no outputs

---

## From

`routing.from` · Signal Routing

Outputs the signal of the Goto block with the same *tag*.

![Goto and From](../images/blocks/goto_from.png)

It looks for a local Goto in the same subsystem first, else a global one anywhere in the model.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `tag` | `'A'` |  | The tag of the Goto block to read |

*Direct feedthrough:* yes · no inputs

---

## Bus Creator

`routing.bus_creator` · Signal Routing

Bundles its inputs into a **bus**: one line that carries several named signals.

![A bus from a Bus Creator to a Bus Selector](../images/blocks/bus.png)

*elements* names the inputs, one name per input, separated by commas (``rpm, speed, coolant_temp``); the number
of names is the number of inputs. An input that is a bus itself becomes a bus inside the bus: its elements are
then named with a dot (``engine.rpm``). Bus Selector blocks take elements out by name, wherever the bus goes:
into subsystems, through Goto and From, Unit Delay, Rate Transition and Switch blocks. In the simulation and in
the generated C code a bus is the vector of its elements, one after the other, as with Mux.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `elements` | `'signal1, signal2'` |  | The names of the inputs, separated by commas |

*Direct feedthrough:* yes

---

## Bus Selector

`routing.bus_selector` · Signal Routing

Takes signals out of a bus by name: one output per name in *elements*.

![A bus from a Bus Creator to a Bus Selector](../images/blocks/bus.png)

An element of a bus inside the bus is named with a dot (``engine.rpm``); naming the inner bus itself
(``engine``) outputs it as a bus. In the Properties panel, **Choose…** lists the names on the bus.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `elements` | `'signal1'` |  | The elements to output, separated by commas |

*Direct feedthrough:* yes

---

## Data Store Memory

`routing.data_store_memory` · Signal Routing

A named variable that Data Store Read and Data Store Write blocks share, without lines: like a global
variable in ECU code.

![Data Store Memory, Write and Read](../images/blocks/data_store.png)

The Read and Write blocks with the same *store* in this subsystem, and in the subsystems inside it, use it. A
Read gives the value at the start of the time step, so reading, adding one and writing back counts; it never
makes an algebraic loop. A Write stores its input at the end of the step, when it runs: not while its enabled
or triggered subsystem is off. When several Writes run in one step, the last in the model's order wins. The
store changes at the fastest rate of its writers, or at *sample_time* when that is set.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `store` | `'A'` |  | The name the Read and Write blocks use |
| `initial` | `0.0` |  | The value before the first write (its size is the store's size) |
| `sample_time` | -1 (inherited) | s | How often the store takes what was written (-1: the fastest rate of its writers) |

*Direct feedthrough:* yes · no inputs, no outputs

---

## Data Store Read

`routing.data_store_read` · Signal Routing

Outputs the value of the Data Store Memory with the same *store* name, as it was at the start of the time step.

![Data Store Memory, Write and Read](../images/blocks/data_store.png)

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `store` | `'A'` |  | The name of the Data Store Memory |

*Direct feedthrough:* yes · no inputs

---

## Data Store Write

`routing.data_store_write` · Signal Routing

Writes its input into the Data Store Memory with the same *store* name, at the end of the time step.

![Data Store Memory, Write and Read](../images/blocks/data_store.png)

It writes only when it runs: not while its enabled or triggered subsystem is off.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `store` | `'A'` |  | The name of the Data Store Memory |
| `sample_time` | -1 (inherited) | s | How often it writes (-1: the rate of its input) |

*Direct feedthrough:* yes · no outputs

---
