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
