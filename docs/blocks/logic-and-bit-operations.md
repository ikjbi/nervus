# Logic and Bit Operations

## Relational Operator

`logic.relational` · Logic and Bit Operations

Compares input 0 with input 1: ``y = (u0 OP u1)``, giving 1 when true and 0 when false.

$$ y = \begin{cases} 1 & \text{if } u_0 \ \mathrm{op}\ u_1 \\ 0 & \text{otherwise} \end{cases} $$

Avoid ``==`` and ``!=`` on computed floating-point signals; compare against a tolerance instead.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `operator` | `'<='` |  | Comparison — one of `==`, `!=`, `<`, `<=`, `>`, `>=` |

*Direct feedthrough:* yes

---

## Compare To Constant

`logic.compare_to_constant` · Logic and Bit Operations

Compares the input with a constant: ``y = (u OP constant)``, 1 when true, 0 when false.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `operator` | `'>='` |  | Comparison — one of `==`, `!=`, `<`, `<=`, `>`, `>=` |
| `constant` | `0.0` |  | Constant to compare with |

*Direct feedthrough:* yes

---

## Logical Operator

`logic.logical` · Logic and Bit Operations

Boolean logic. Inputs are true when non-zero. The output is 1 (true) or 0 (false).

| operator | output is true when |
|---|---|
| AND | all inputs are true |
| OR | any input is true |
| NOT | the (single) input is false |
| XOR | an odd number of inputs is true |
| NAND | not all inputs are true |
| NOR | no input is true |

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `operator` | `'AND'` |  | Operation — one of `AND`, `OR`, `NOT`, `XOR`, `NAND`, `NOR` |
| `num_inputs` | `2` |  | Number of inputs (NOT has 1) |

*Direct feedthrough:* yes

---

## Bitwise Operator

`logic.bitwise` · Logic and Bit Operations

Bit by bit logic on unsigned integers (uint8, uint16, uint32), as in ECU code that packs flags into a byte.

![Bitwise operator](../images/blocks/bitwise.png)

With *use_mask* the input is combined with the constant *mask* (``0x0F``, ``0b1010`` or a number): AND keeps
the bits of the mask (``u & 0x0F``: the low four bits), OR sets them, XOR flips them. Without it, the inputs
are combined with each other. NOT flips every bit of its one input (``~u``, within the type: ``~0x0F`` is
``0xF0`` for a uint8). The output has the type of the inputs.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `operator` | `'AND'` |  | Operation — one of `AND`, `OR`, `XOR`, `NOT` |
| `use_mask` | `True` |  | Combine the input with the mask (else the inputs with each other) |
| `mask` | `255` |  | Bit mask (0x0F, 0b1010 or a number) |
| `num_inputs` | `2` |  | Number of inputs, without a mask |

*Direct feedthrough:* yes

---

## Shift Arithmetic

`logic.shift` · Logic and Bit Operations

Shifts the bits of an integer left or right, as ``u << n`` and ``u >> n`` in ECU code.

A shift left by *bits* multiplies by $2^n$ and drops the bits that leave the type (it wraps); a shift right
divides by $2^n$ rounding down, also for negative numbers (an arithmetic shift: ``-5 >> 1`` is −3). For
integer types up to 32 bits; the output has the type of the input.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `direction` | `'left'` |  | Shift left or right — one of `left`, `right` |
| `bits` | `1` |  | Number of bits n |

*Direct feedthrough:* yes

---
