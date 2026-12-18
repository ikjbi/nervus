# Math Operations

## Gain

`math.gain` · Math Operations

Multiplies the input by a constant.

![The three ways a Gain multiplies its input](../images/blocks/gain_modes.png)

With *multiplication* = ``elementwise`` each element is multiplied by the matching gain element (a scalar
gain multiplies every element). With ``matrix`` the output is the matrix product of the gain matrix *K* and
the input vector:

$$ y_i = k_i\,u_i \qquad\qquad y = K\,u $$

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `gain` | `1.0` |  | Gain value (scalar, vector or matrix) |
| `multiplication` | `'elementwise'` |  | Multiplication — one of `elementwise`, `matrix` |
| `output_type` | `'inherit'` |  | Output data type: inherit, double, single, boolean, int8…uint32, fixdt(signed, bits, fraction) |

*Direct feedthrough:* yes

---

## Sum

`math.sum` · Math Operations

Adds and subtracts its inputs.

![signs = "+-+"](../images/blocks/sum_signs.png)

*signs* holds one ``+`` or ``-`` per input, e.g. ``"+-"`` gives ``u0 - u1``. ``|`` characters are ignored
(for spacing, as in Simulink).

$$ y = \sum_i s_i\,u_i, \quad s_i \in \{+1, -1\} $$

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `signs` | `'++'` |  | One + or - per input |
| `output_type` | `'inherit'` |  | Output data type: inherit, double, single, boolean, int8…uint32, fixdt(signed, bits, fraction) |

*Direct feedthrough:* yes

---

## Product

`math.product` · Math Operations

Multiplies and divides its inputs elementwise.

*ops* holds one ``*`` or ``/`` per input, e.g. ``"*/"`` gives ``u0 / u1``.

$$ y = \prod_i u_i^{\,p_i}, \quad p_i \in \{+1, -1\} $$

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `ops` | `'**'` |  | One * or / per input |
| `output_type` | `'inherit'` |  | Output data type: inherit, double, single, boolean, int8…uint32, fixdt(signed, bits, fraction) |

*Direct feedthrough:* yes

---

## Abs

`math.abs` · Math Operations

Absolute value, ``|u|``.

*Direct feedthrough:* yes

---

## Math Function

`math.function` · Math Operations

Applies a mathematical function elementwise.

- one input: ``exp``, ``log``, ``log10``, ``sqrt``, ``square``, ``reciprocal``; the trigonometric ``sin``,
  ``cos``, ``tan``, ``asin``, ``acos``, ``atan``, ``sinh``, ``cosh``, ``tanh`` (angles in radians); ``sign``
  (−1, 0 or 1); and the rounding ``floor``, ``ceil``, ``round`` (to the nearest, a half to the even one) and
  ``fix`` (towards zero);
- two inputs, $y = f(u_1, u_2)$: ``atan2`` (the angle of the point $(u_2, u_1)$, −π to π), ``hypot``
  ($\sqrt{u_1^2 + u_2^2}$), ``pow`` ($u_1^{u_2}$), ``mod`` (the remainder with the sign of $u_2$, as MATLAB's
  ``mod``) and ``rem`` (with the sign of $u_1$, as C's ``fmod``). ``mod`` and ``rem`` by 0 give $u_1$.

Simulink's Trigonometric Function, Rounding Function and Sign blocks are this block.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `function` | `'exp'` |  | Function — one of `exp`, `log`, `log10`, `sqrt`, `square`, `reciprocal`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `sinh`, `cosh`, `tanh`, `sign`, `floor`, `ceil`, `round`, `fix`, `atan2`, `hypot`, `pow`, `mod`, `rem` |

*Direct feedthrough:* yes

---

## MinMax

`math.minmax` · Math Operations

Smallest or largest value.

With one input: the min/max over the elements of the input vector (scalar output). With several inputs:
elementwise min/max across the inputs.

$$ y = \min(u_0, u_1, \dots) \quad  ext{or} \quad y = \max(u_0, u_1, \dots) $$

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `function` | `'min'` |  | min or max — one of `min`, `max` |
| `num_inputs` | `2` |  | Number of inputs |

*Direct feedthrough:* yes

---

## Bias

`math.bias` · Math Operations

Adds a constant: ``y = u + bias``.

### Parameters

| Name | Default | Unit | Description |
|---|---|---|---|
| `bias` | `0.0` |  | Value added to the input |
| `output_type` | `'inherit'` |  | Output data type: inherit, double, single, boolean, int8…uint32, fixdt(signed, bits, fraction) |

*Direct feedthrough:* yes

---
