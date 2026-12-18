# Component libraries

A **component library** is a set of reusable subsystems shared between models, for example an engine
model, a sensor model with filtering and diagnostics, or a standard PI controller from your team. Fix a
component once in its library, and every model that uses it gets the fix the next time it is opened.

A library is an ordinary model file with the extension **`.nervlib`**. Each subsystem at its top level is
one **component**. Components are usually [masked](subsystems.md#masks-reusable-components-with-parameters),
so each use can have its own parameter values.

![A library in the Library panel, and a linked copy of one of its components](images/library-linked.png)

## Create a library

1. Build a subsystem in any model, and give it a mask with its parameters.
2. Select it and choose **Edit → Save Subsystem to Library…**. Pick an existing `.nervlib` file or type a
   new name.

The subsystem is added to the library (replacing a component with the same name), and the subsystem in
your model becomes a **linked** copy of it. The library also appears in the Library panel, marked 📚.

## Use a component

Drag a component from its 📚 library in the Library panel onto the canvas, or double-click it. To show
another library in the panel, use **File → Add Component Library…**. The panel remembers your libraries.

A linked subsystem has a **dashed outline**. Its Properties show which library it comes from, and its mask
parameters, which you set per instance.

| You can | You cannot (edit the library instead) |
|---|---|
| set the mask parameter values of each instance | add, remove or change blocks inside it |
| open it and look inside | change its mask definition or its variants |
| connect it like any block | |

**Break Link** in the Properties panel turns a linked copy into an ordinary subsystem that you can change
freely. It no longer receives updates from the library.

## Change a component

Open the `.nervlib` file with **File → Open** (or right-click the library in the Library panel → *Open
Library for Editing*), change the component, and save. Models that use it are updated:

- when they are opened, or
- right away with **File → Update Library Links**.

Each instance keeps its own mask values, as long as the library still has a parameter with that name. New
mask parameters get their default value from the library.

## Where the library is stored

The model stores the path of the library **relative to the model file**, so a project folder with models
and libraries can be moved or shared as a whole (for example in git). It also stores a copy of each linked
subsystem, so the model still opens and simulates when the library is missing. You then get a warning in
the Diagnostics panel.

## Example: two engines from one component

`examples/engine_library.py` builds `examples/library/engine_parts.nervlib` with two masked components: a
**mean-value engine** (throttle body, intake manifold, cylinders, torque and crankshaft) and a **throttle
actuator**. `examples/engine_comparison.nervus` uses each component twice, to compare a 1.6 l and a 2.0 l
engine with the same throttle steps. Only the mask values differ: `displacement` and the inertia `J`.

![Two linked engines and their actuators](images/engine-comparison.png)

Inside, the component uses its mask parameters like workspace variables: the Gain `1 / J`, and the
*parameters* of its Python Function blocks (`[eta_vol, displacement]`, read as `p[0]`, `p[1]` in the code):

![Inside the mean-value engine component](images/engine-component.png)

![Engine speed of both engines](images/blocks/engine_comparison.png)

At the same throttle opening the larger engine runs *slower*: the throttle limits how much air gets in, and
the larger engine has more friction. Open the library, change the friction model in `net_torque`, save, and
reopen the comparison model: both engines use the new model.

```bash
uv run python examples/engine_library.py
```

## Model references: a model file as a block

A library holds many small components in one file. A **Model Reference** runs a whole other model file as a
block: a component big enough to be a model of its own, with its own test cases, perhaps made by someone else
(a controller, an engine model). **Library → Ports & Subsystems → Model Reference**, then choose its
*model_file* with **…**.

![Two Model Reference blocks run the same model file, each with its own value of K](images/blocks/model_reference.png)

- The referenced model's top-level **In** and **Out** blocks become the block's ports, in their *port* order.
- Its **model workspace** variables become the block's parameters, shown in the Properties panel: each Model
  Reference block can give them its own values; the others keep the model's.
- When the referenced model's In blocks have a sample time (all the same, e.g. 10 ms), the block runs at that
  rate, as a task, just as when the model runs on its own. A *sample_time* of the block's own wins.
- The contents are read from the file when your model is opened, when *model_file* changes and with **File ▸
  Update Library Links**. Double-click to look inside; to change it, open its model. A copy is saved in your
  model, used when the file is missing (you are told).
- The path is relative to your model's folder, so the two files can move together.
- In the simulation and in the generated C code it is a subsystem: it can have an enable or trigger input too.
- A model that refers to itself (also through other models) is an error. Simulink's Model blocks are imported
  as Model References to `<name>.nervus`: import the referenced `.slx` too and save it next to the model.

## The interface of a component

Before a component is built, the people who use it and the people who build it agree on its **interface**: what
goes in, what comes out, at which rates, and which parameters can be calibrated. **Code ▸ Interface…** (or
right-click a subsystem or a Model Reference ▸ *Interface…*) shows it for the selected component, or for the whole
model when nothing is selected:

- the **inputs** and **outputs**, by port: their width, data type and rate (an input without a rate of its own
  shows the rate it is read at), and the data dictionary signal on the line, with its unit, range and description;
- the **parameters**: a Model Reference's model workspace, a masked subsystem's mask, or else the model's
  variables used inside, with their value, unit, type and whether they are calibratable;
- the **rates** it runs at, and its tasks (the subsystems inside with a rate of their own).

**Copy as Markdown** and **Save as Markdown…** give the same as tables, to paste into a review, a ticket or the
component's documentation. A component that cannot be checked yet (an input of a block not connected) still shows
its ports and parameters, with the widths, types and rates unknown. From Python:
`print(nervus.interface.interface(model.block("controller")).markdown())`.

## In Python

```python
from nervus.library import instantiate, refresh_links, save_to_library

save_to_library(engine, "parts.nervlib")  # add or replace the component "engine"
e1 = model.add(instantiate("parts.nervlib", "engine"), name="engine_front")
e1.mask["displacement"] = 2.0e-3  # per-instance value
refresh_links(model)  # update after the library changed
```
