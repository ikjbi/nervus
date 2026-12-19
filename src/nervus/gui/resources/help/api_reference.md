# Python API reference

Every public module and name of Nervus (see [Python API](python_api.md) for what *public* promises), made from the code's own documentation. `help(name)` in Python shows the whole of it.

## nervus

*Models: load, save, simulate; the main classes.* Nervus: open-source block-diagram modeling and simulation in Python.

### Block

`nervus.Block(name: str = '', **params: Any) -> None`

Base class for all blocks.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `condition_values`: The conditions at this step, one tuple per element of the decision (vector signals: one per element).
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `coverage_conditions`: For condition and MC/DC coverage: (operator, number of conditions) if the block combines several conditions into one decision (AND, OR, ...); ``None`` otherwise.
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `derivatives`
- `direct_feedthrough`: Whether outputs depend directly on inputs. Called after :meth:`configure`.
- `feedthrough_ports`: The input ports that ``outputs`` reads directly (all of them for a direct-feedthrough block). Override when only some ports feed through, e.g. an Integrator's initial-condition input but not its input.
- `file_path`: The file named by the parameter *param*: a relative path is relative to the model file's folder (if the file is there), else to the current folder.
- `in_port`
- `inherited_sample_time`: The rate this block inherits from the rates of its inputs, when its own is inherited (``None``: the usual rule: one rate is inherited, several make it continuous).
- `initial_continuous_state`
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `major_step`: Called at every major time step: return a new continuous state to make it jump (e.g. an integrator reset), or ``None``. The solver restarts from the new state. Also called for continuous blocks without a state, to keep what they need between steps (the input history of a Transport Delay).
- `num_inputs`
- `num_outputs`
- `out_port`
- `output_buses`: The bus on each output (``None``: not a bus), given the buses and widths of the inputs. Called with the widths until they settle. The default passes on the bus of the :attr:`BUS_THROUGH` inputs.
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `output_sample_time`: The rate that blocks fed by this one inherit, if it differs from this block's own rate (e.g. a Rate Transition from a slow to a fast task). ``None``: the block's resolved rate.
- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `param_source`: What the user wrote: the expression string if there is one, otherwise the value.
- `param_spec`
- `params_jsonable`: Parameters for saving: expressions are kept as written, values converted for JSON.
- `period`: The resolved sample period in seconds of a discrete block (valid during simulation).
- `physical_ports`: Physical ports as ``(name, domain)``, e.g. ``[("p", "electrical"), ("n", "electrical")]``. They are joined by links (:meth:`Diagram.link`) into physical networks; ordinary blocks have none.
- `quantization`: (rounding, overflow) used when the block's outputs are converted to their data type.
- `resolve`: Evaluate all parameter expressions with ``namespace`` (workspace variable values).
- `result_aliases`: Extra names under which this block's *input* signals appear in the simulation result, mapped to the input port index (used by To Workspace).
- `sample_time`: The sample time as declared (may be inherited, ``-1``).
- `set_param`: Set one parameter (a value or a workspace expression), validating it. The old value is kept if validation fails.
- `set_params`: Set several parameters together and validate once, so a combination that is only valid as a whole (a new list of groups and the group to play, say) can be set. All are kept as they were if validation fails.
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `suggestions`: Values to offer for a text parameter in the editor (e.g. the messages of a DBC file).
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `width_problem`: Why an output width could not be found (``None``: no particular reason); said when the widths settle with this block's still unknown.
- `workspace_names`: Workspace (or mask) variables the block reads by name, besides the names in its parameter expressions (e.g. a State Chart's ``param`` lines). The Model Advisor counts them as used.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Diagram

`nervus.Diagram(name: str = 'untitled') -> None`

A block diagram.

- `add`: Add ``block`` to the diagram and return it. A unique name is generated if none is given.
- `block`
- `blocks`
- `chain`: Connect output 0 of each block to input 0 of the next.
- `check`: Find structural problems without compiling the model (including inside subsystems).
- `connect`: Connect an output port to an input port.
- `connections`
- `disconnect`
- `driver`: The connection driving ``block``'s input ``in_port``, if any.
- `fanout`
- `link`: Join two physical ports, e.g. ``d.link((battery, "p"), (resistor, "p"))``. A port may be linked to several others: they all share one node.
- `links`
- `name_signal`: Give output ``port`` of ``block`` a signal name (bound to the data dictionary object of that name, if there is one); ``None`` or ``""`` removes the name.
- `namespace`: Variables visible to blocks in this diagram: the model workspace, plus the mask parameters of every enclosing masked subsystem (inner masks shadow outer names).
- `path`: ``""`` for the model, ``"sub/inner"`` for nested subsystems.
- `reconnect`: Put back a connection that was removed, as the same object (with its drawing data), so references to it stay valid, e.g. in an undo history. It is checked like a new connection.
- `relink`: Put back a link that was removed, as the same object (see :meth:`reconnect`).
- `remove`: Remove a block and every connection touching it. Returns the removed connections.
- `rename`
- `resolve_parameters`: Evaluate every block's parameter expressions with the workspace and masks (plus ``overrides``). Raises :class:`ModelError` naming the block on failure.
- `root`: The top-level diagram (the model) this diagram belongs to.
- `subsystems`
- `unique_name`: Return ``base`` or ``base1``, ``base2``, ... whichever is not taken yet.
- `unlink`
- `usages`: Where the workspace variable ``name`` is used, as ``(block path, what)`` pairs: block parameters, chart ``param`` declarations, mask variables, variant conditions and other workspace variables (path ``""`` for this diagram's workspace). Subsystems whose mask defines ``name`` themselves are skipped inside (they use their own variable).
- `walk`: All blocks in this diagram and in nested subsystems, with path names (``"sub/gain"``).
- `walk_namespaces`: Every block (with path) together with the namespace its parameters are evaluated in.

### ModelError

`nervus.ModelError`

The diagram is structurally invalid (bad connections, widths, sample times, ...).

### ParameterError

`nervus.ParameterError`

A block parameter has an invalid value.

### ParameterSet

`nervus.ParameterSet(name: str, values: dict[str, Any], description: str = '') -> None`

A named set of variable values, saved separately from the model (a "calibration").

- `from_workspace`
- `load`
- `save`

### SimResult

`nervus.SimResult(t: Array, signals: dict[str, Array], input_keys: dict[str, list[str]] = <factory>, aliases: dict[str, str] = <factory>, stats: SimStats | None = None, units: dict[str, str] = <factory>, start_of_day: float | None = None, sample_times: dict[str, Array] = <factory>) -> None`

Logged signals of a simulation run.

- `from_channels`: Measured values, each with its own time stamps, on one time base: the time stamps of the value with the most samples, or a fixed *raster* from the first to the last time stamp. The others are linearly interpolated (and held before their first and after their last sample).
- `inputs`: The signals driving each input of ``block`` (useful for Scope blocks).
- `load`
- `measured_times`: The times a logged value was really measured (None for a simulation, where every point is real).
- `names`: Friendly signal names: ``"block"`` for single-output blocks, ``"block:port"`` otherwise.
- `part`: The samples *first* … *last* − 1 as a result of their own (times from 0; a log's clock time and its measured sample times follow).
- `save`: Save to a compressed ``.nervres`` file (NumPy NPZ with the signal names and metadata).
- `signal`
- `to_csv`: Write all signals to a CSV file; vector signals get one column per element.
- `to_dataframe`: Return a :class:`pandas.DataFrame` indexed by time (requires pandas).
- `to_dict`
- `to_mat`: Save as a MATLAB ``.mat`` file: ``t`` plus one variable per signal (names made MATLAB-safe).
- `unit`: The unit of a measured signal, or ''.

### SimulationError

`nervus.SimulationError`

An error that occurred while the simulation was running.

### SimulationSettings

`nervus.SimulationSettings(t_start: float = 0.0, t_final: float = 10.0, solver: str = 'auto', step: float | None = None, max_step: float | None = None, rtol: float = 1e-06, atol: float = 1e-08, zero_crossing: bool = True, algebraic_loops: str = 'error', pacing: float = 0.0, mode: str = 'normal') -> None`

Time span and solver settings.

- `from_dict`
- `is_fixed_step`
- `method`
- `to_dict`
- `validate`

### Workspace

`nervus.Workspace(_vars: dict[str, Variable] = <factory>) -> None`

Ordered collection of variables. Behaves like a dict of name -> value.

- `add`
- `apply`: Set several variables at once (e.g. from a parameter set). Unknown names are an error unless ``create_missing``.
- `check_ranges`: Messages for variables whose value is outside [min, max].
- `copy`
- `from_list`
- `insert`: Add ``var`` at position ``index`` (used to undo a delete).
- `namespace`: Evaluate all variables (expressions may use variables defined before them).
- `rename`
- `replace`: Replace ``old_name`` by ``var`` (possibly renamed), keeping its position.
- `to_list`
- `values`: The raw stored values (numbers, lists or expression strings), by name.
- `variable`
- `variables`

### __version__

`nervus.__version__`: str

### compile_diagram

`nervus.compile_diagram(diagram: Diagram, params: dict[str, Any] | None = None, default_rate: SampleTime | None = None, algebraic_loops: str | None = None) -> CompiledModel`

Compile ``diagram``. Raises :class:`ModelError` describing the first problem found.

### load

`nervus.load(path: str | Path, as_path: str | Path | None = None) -> Diagram`

Open a model file. *as_path*: where the model belongs when *path* is a copy of it (a recovered autosave): relative file names in it (DBC files, model references) are taken from there, and it is the model's ``source_path``.

### save

`nervus.save(diagram: Diagram, path: str | Path) -> Path`

Save ``diagram`` to ``path`` (the ``.nervus`` extension is added if missing). Returns the path.

### simulate

`nervus.simulate(diagram: Diagram | CompiledModel, t_final: float | None = None, *, t_start: float | None = None, solver: str | None = None, step: float | None = None, max_step: float | None = None, rtol: float | None = None, atol: float | None = None, settings: SimulationSettings | None = None, params: dict[str, Any] | None = None, inputs: dict[str, Any] | None = None, coverage: Any = None, progress: Callable[[float], None] | None = None, should_stop: Callable[[], bool] | None = None, live: Callable[[SimResult], None] | None = None) -> SimResult`

Simulate ``diagram`` and return the logged signals.

## nervus.core

*Diagrams, blocks, the workspace, test cases, requirements, the data dictionary.* Core data model: blocks, ports, parameters, sample times and diagrams. Pure Python, no Qt.

### AlgebraicLoopError

`nervus.core.AlgebraicLoopError`

A cycle of direct-feedthrough blocks without any state to break it.

### Block

`nervus.core.Block(name: str = '', **params: Any) -> None`

Base class for all blocks.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `condition_values`: The conditions at this step, one tuple per element of the decision (vector signals: one per element).
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `coverage_conditions`: For condition and MC/DC coverage: (operator, number of conditions) if the block combines several conditions into one decision (AND, OR, ...); ``None`` otherwise.
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `derivatives`
- `direct_feedthrough`: Whether outputs depend directly on inputs. Called after :meth:`configure`.
- `feedthrough_ports`: The input ports that ``outputs`` reads directly (all of them for a direct-feedthrough block). Override when only some ports feed through, e.g. an Integrator's initial-condition input but not its input.
- `file_path`: The file named by the parameter *param*: a relative path is relative to the model file's folder (if the file is there), else to the current folder.
- `in_port`
- `inherited_sample_time`: The rate this block inherits from the rates of its inputs, when its own is inherited (``None``: the usual rule: one rate is inherited, several make it continuous).
- `initial_continuous_state`
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `major_step`: Called at every major time step: return a new continuous state to make it jump (e.g. an integrator reset), or ``None``. The solver restarts from the new state. Also called for continuous blocks without a state, to keep what they need between steps (the input history of a Transport Delay).
- `num_inputs`
- `num_outputs`
- `out_port`
- `output_buses`: The bus on each output (``None``: not a bus), given the buses and widths of the inputs. Called with the widths until they settle. The default passes on the bus of the :attr:`BUS_THROUGH` inputs.
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `output_sample_time`: The rate that blocks fed by this one inherit, if it differs from this block's own rate (e.g. a Rate Transition from a slow to a fast task). ``None``: the block's resolved rate.
- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `param_source`: What the user wrote: the expression string if there is one, otherwise the value.
- `param_spec`
- `params_jsonable`: Parameters for saving: expressions are kept as written, values converted for JSON.
- `period`: The resolved sample period in seconds of a discrete block (valid during simulation).
- `physical_ports`: Physical ports as ``(name, domain)``, e.g. ``[("p", "electrical"), ("n", "electrical")]``. They are joined by links (:meth:`Diagram.link`) into physical networks; ordinary blocks have none.
- `quantization`: (rounding, overflow) used when the block's outputs are converted to their data type.
- `resolve`: Evaluate all parameter expressions with ``namespace`` (workspace variable values).
- `result_aliases`: Extra names under which this block's *input* signals appear in the simulation result, mapped to the input port index (used by To Workspace).
- `sample_time`: The sample time as declared (may be inherited, ``-1``).
- `set_param`: Set one parameter (a value or a workspace expression), validating it. The old value is kept if validation fails.
- `set_params`: Set several parameters together and validate once, so a combination that is only valid as a whole (a new list of groups and the group to play, say) can be set. All are kept as they were if validation fails.
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `suggestions`: Values to offer for a text parameter in the editor (e.g. the messages of a DBC file).
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `width_problem`: Why an output width could not be found (``None``: no particular reason); said when the widths settle with this block's still unknown.
- `workspace_names`: Workspace (or mask) variables the block reads by name, besides the names in its parameter expressions (e.g. a State Chart's ``param`` lines). The Model Advisor counts them as used.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### CONSTANT

`nervus.core.CONSTANT`: SampleTime

### CONTINUOUS

`nervus.core.CONTINUOUS`: SampleTime

### Check

`nervus.core.Check(kind: str, signal: str, args: dict[str, Any] = <factory>) -> None`

One pass/fail criterion on a simulation result. See ``CHECK_KINDS`` for the kinds and their arguments.

- `describe`
- `from_dict`
- `to_dict`

### Connection

`nervus.core.Connection(src: Block, src_port: int, dst: Block, dst_port: int, meta: dict[str, Any] = <factory>) -> None`

A signal line from an output port to an input port.

### Diagram

`nervus.core.Diagram(name: str = 'untitled') -> None`

A block diagram.

- `add`: Add ``block`` to the diagram and return it. A unique name is generated if none is given.
- `block`
- `blocks`
- `chain`: Connect output 0 of each block to input 0 of the next.
- `check`: Find structural problems without compiling the model (including inside subsystems).
- `connect`: Connect an output port to an input port.
- `connections`
- `disconnect`
- `driver`: The connection driving ``block``'s input ``in_port``, if any.
- `fanout`
- `link`: Join two physical ports, e.g. ``d.link((battery, "p"), (resistor, "p"))``. A port may be linked to several others: they all share one node.
- `links`
- `name_signal`: Give output ``port`` of ``block`` a signal name (bound to the data dictionary object of that name, if there is one); ``None`` or ``""`` removes the name.
- `namespace`: Variables visible to blocks in this diagram: the model workspace, plus the mask parameters of every enclosing masked subsystem (inner masks shadow outer names).
- `path`: ``""`` for the model, ``"sub/inner"`` for nested subsystems.
- `reconnect`: Put back a connection that was removed, as the same object (with its drawing data), so references to it stay valid, e.g. in an undo history. It is checked like a new connection.
- `relink`: Put back a link that was removed, as the same object (see :meth:`reconnect`).
- `remove`: Remove a block and every connection touching it. Returns the removed connections.
- `rename`
- `resolve_parameters`: Evaluate every block's parameter expressions with the workspace and masks (plus ``overrides``). Raises :class:`ModelError` naming the block on failure.
- `root`: The top-level diagram (the model) this diagram belongs to.
- `subsystems`
- `unique_name`: Return ``base`` or ``base1``, ``base2``, ... whichever is not taken yet.
- `unlink`
- `usages`: Where the workspace variable ``name`` is used, as ``(block path, what)`` pairs: block parameters, chart ``param`` declarations, mask variables, variant conditions and other workspace variables (path ``""`` for this diagram's workspace). Subsystems whose mask defines ``name`` themselves are skipped inside (they use their own variable).
- `walk`: All blocks in this diagram and in nested subsystems, with path names (``"sub/gain"``).
- `walk_namespaces`: Every block (with path) together with the namespace its parameters are evaluated in.

### INHERITED

`nervus.core.INHERITED`: SampleTime

### InPort

`nervus.core.InPort(block: Block, index: int) -> None`

InPort(block: 'Block', index: 'int')

### Issue

`nervus.core.Issue(severity: Severity, message: str, blocks: tuple[str, ...] = ()) -> None`

A problem found by :meth:`Diagram.check`.

### Link

`nervus.core.Link(a: Block, a_port: str, b: Block, b_port: str, meta: dict[str, Any] = <factory>) -> None`

A physical connection between two ports of physical blocks (an electrical wire, a shaft, a heat path).

### ModelError

`nervus.core.ModelError`

The diagram is structurally invalid (bad connections, widths, sample times, ...).

### NervusError

`nervus.core.NervusError`

Base class for all Nervus errors.

### OutPort

`nervus.core.OutPort(block: Block, index: int) -> None`

OutPort(block: 'Block', index: 'int')

### Param

`nervus.core.Param(name: str, default: Any, kind: ParamKind = <ParamKind.FLOAT: float>, description: str = '', unit: str = '', choices: tuple[str, ...] = (), min: float | None = None, max: float | None = None, hint: str = '', symbols: tuple[str, ...] = (), pick_many: bool = False) -> None`

Declaration of one block parameter.

- `coerce`: Convert ``value`` to this parameter's type, raising :class:`ParameterError` if invalid.
- `help_text`: The description, what can be written (the hint, or the usual forms for this kind of parameter), the allowed range and the default: the help shown for the field in the Properties panel.

### ParamKind

`nervus.core.ParamKind`: FLOAT, INT, BOOL, ARRAY, CHOICE, STR, CODE, SAMPLE_TIME, DATATYPE

### ParameterError

`nervus.core.ParameterError`

A block parameter has an invalid value.

### ParameterSet

`nervus.core.ParameterSet(name: str, values: dict[str, Any], description: str = '') -> None`

A named set of variable values, saved separately from the model (a "calibration").

- `from_workspace`
- `load`
- `save`

### SampleTime

`nervus.core.SampleTime(period: float, offset: float = 0.0) -> None`

SampleTime(period: 'float', offset: 'float' = 0.0)

- `from_value`
- `is_constant`
- `is_continuous`
- `is_discrete`
- `is_inherited`

### Severity

`nervus.core.Severity`: ERROR, WARNING

### Signal

`nervus.core.Signal(time: Array, values: Array, interpolation: str = 'hold') -> None`

A signal defined by points ``(time[k], values[k])``.

- `breakpoints`
- `coerce`: Accept a Signal, a number/vector (constant), a ``(time, values)`` pair or a dict.
- `constant`
- `from_csv`: Load a signal from a CSV file whose first column is time. *column* is an index or header name.
- `from_dict`
- `ramps`: Piecewise linear through the points.
- `steps`: Piecewise constant: ``Signal.steps([(0, 5), (0.2, 60), (1.2, 20)])``.
- `to_dict`
- `width`

### SimulationError

`nervus.core.SimulationError`

An error that occurred while the simulation was running.

### SimulationSettings

`nervus.core.SimulationSettings(t_start: float = 0.0, t_final: float = 10.0, solver: str = 'auto', step: float | None = None, max_step: float | None = None, rtol: float = 1e-06, atol: float = 1e-08, zero_crossing: bool = True, algebraic_loops: str = 'error', pacing: float = 0.0, mode: str = 'normal') -> None`

Time span and solver settings.

- `from_dict`
- `is_fixed_step`
- `method`
- `to_dict`
- `validate`

### TestCase

`nervus.core.TestCase(name: str, description: str = '', inputs: dict[str, Signal] = <factory>, parameters: dict[str, Any] = <factory>, parameter_set: str = '', stop_time: float | None = None, checks: list[Check] = <factory>, requirements: list[str] = <factory>) -> None`

TestCase(name: 'str', description: 'str' = '', inputs: 'dict[str, Signal]' = <factory>, parameters: 'dict[str, Any]' = <factory>, parameter_set: 'str' = '', stop_time: 'float | None' = None, checks: 'list[Check]' = <factory>, requirements: 'list[str]' = <factory>)

- `from_dict`
- `to_dict`

### Variable

`nervus.core.Variable(name: str, value: Any, description: str = '', unit: str = '', min: float | None = None, max: float | None = None, data_type: str = 'double', calibratable: bool = True) -> None`

A workspace variable. ``value`` is a number, a (nested) list, or an expression string like ``"Kp/Ti"``.

- `display_value`
- `from_dict`
- `quantize`: ``value`` as the variable's data type can hold it (unchanged for ``double``).
- `to_dict`

### Workspace

`nervus.core.Workspace(_vars: dict[str, Variable] = <factory>) -> None`

Ordered collection of variables. Behaves like a dict of name -> value.

- `add`
- `apply`: Set several variables at once (e.g. from a parameter set). Unknown names are an error unless ``create_missing``.
- `check_ranges`: Messages for variables whose value is outside [min, max].
- `copy`
- `from_list`
- `insert`: Add ``var`` at position ``index`` (used to undo a delete).
- `namespace`: Evaluate all variables (expressions may use variables defined before them).
- `rename`
- `replace`: Replace ``old_name`` by ``var`` (possibly renamed), keeping its position.
- `to_list`
- `values`: The raw stored values (numbers, lists or expression strings), by name.
- `variable`
- `variables`

## nervus.blocks

*The block library.* The standard block library.

### Abs

`nervus.blocks.Abs(name: str = '', **params: Any) -> None`

Absolute value, ``|u|``.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### ActionSubsystem

`nervus.blocks.ActionSubsystem(name: str = '', system: Diagram | None = None, **params: Any) -> None`

A subsystem that runs only in the time steps when its **action** input is 1: connect it to an output of an If or Switch Case block. Otherwise it is a subsystem with an enable input (see Subsystem): when it does not run its outputs and states are held, or its states start again (*when_enabled* = ``reset``). A Merge passes on the output of whichever action subsystem ran.

### ActuatorModel

`nervus.blocks.ActuatorModel(name: str = '', **params: Any) -> None`

A real actuator between the ECU's command and the physical effect, sampled every *sample_time*: a delay of whole samples (driver stage, bus), a rate limit (it cannot move faster than *rate* per second) and the limits of its range. *fault* ``stuck`` freezes it at its position from *fault_time* (a sticking valve).

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### AdaptiveMap

`nervus.blocks.AdaptiveMap(name: str = '', **params: Any) -> None`

A 2-D map that **learns**, like an ECU's long-term fuel trim or knock adaptation per load/speed cell.

- `feedthrough_ports`: The input ports that ``outputs`` reads directly (all of them for a direct-feedthrough block). Override when only some ports feed through, e.g. an Integrator's initial-condition input but not its input.
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `weights`

### Alternator

`nervus.blocks.Alternator(name: str = '', **params: Any) -> None`

An alternator with its voltage regulator, driven by the engine through a belt:

- `measure`: The component's output signals (sensors).
- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### AngleSensor

`nervus.blocks.AngleSensor(name: str = '', **params: Any) -> None`

Measures the angle of a flange (the integral of its speed) as a signal, in rad. *phi0*: the angle at the start.

- `measure`: The component's output signals (sensors).
- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.

### Assertion

`nervus.blocks.Assertion(name: str = '', **params: Any) -> None`

Fails the simulation with an error if the input is zero (false) at a major time step.

- `check_major`

### BJT

`nervus.blocks.BJT(name: str = '', **params: object) -> None`

A bipolar transistor (Ebers-Moll transport model), NPN or PNP. Ports ``c`` (collector), ``b`` (base), ``e`` (emitter):

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Backlash

`nervus.blocks.Backlash(name: str = '', **params: object) -> None`

Play in a mechanism, like a gear train or a linkage: the output follows the input only once the input has taken up the play.

- `initial_discrete_state`
- `major_step`: Called at every major time step: return a new continuous state to make it jump (e.g. an integrator reset), or ``None``. The solver restarts from the new state. Also called for continuous blocks without a state, to keep what they need between steps (the input history of a Transport Delay).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Battery

`nervus.blocks.Battery(name: str = '', **params: Any) -> None`

A battery: open-circuit voltage from its state of charge, and an internal resistance:

- `measure`: The component's output signals (sensors).
- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Bias

`nervus.blocks.Bias(name: str = '', **params: Any) -> None`

Adds a constant: ``y = u + bias``.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### BitwiseOperator

`nervus.blocks.BitwiseOperator(name: str = '', **params: Any) -> None`

Bit by bit logic on unsigned integers (uint8, uint16, uint32), as in ECU code that packs flags into a byte.

- `num_inputs`
- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `outputs`

### BusCreator

`nervus.blocks.BusCreator(name: str = '', **params: Any) -> None`

Bundles its inputs into a **bus**: one line that carries several named signals.

- `element_names`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_buses`: The bus on each output (``None``: not a bus), given the buses and widths of the inputs. Called with the widths until they settle. The default passes on the bus of the :attr:`BUS_THROUGH` inputs.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### BusSelector

`nervus.blocks.BusSelector(name: str = '', **params: Any) -> None`

Takes signals out of a bus by name: one output per name in *elements*.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `element_names`
- `num_outputs`
- `output_buses`: The bus on each output (``None``: not a bus), given the buses and widths of the inputs. Called with the widths until they settle. The default passes on the bus of the :attr:`BUS_THROUGH` inputs.
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `slices`: (offset, width) of each output in the bus (valid after the model is compiled).
- `suggestions`: The names on the bus: the model is checked to find them (as far as it gets, if it has a problem).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `width_problem`: Why an output width could not be found (``None``: no particular reason); said when the widths settle with this block's still unknown.

### CanBusSetup

`nervus.blocks.CanBusSetup(name: str = '', **params: Any) -> None`

Settings of a simulated CAN bus, and its load: *bitrate* (125, 250, 500 kbit/s or 1 Mbit/s), and the output is the bus load (0..1) over the last *sample_time*. A CAN bus should stay below about 50-70 % load, so the lowest-priority messages still get through in time.

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: The bus's bit rates and its hardware, when the simulation starts (compiling has no side effects).
- `update`

### CanGateway

`nervus.blocks.CanGateway(name: str = '', **params: Any) -> None`

Forwards frames from one bus to another, like the central gateway between the powertrain and the body CAN. *ids*: the identifiers to route (e.g. ``0x100, 0x200``; empty = all). A frame is forwarded at the gateway's next task (*sample_time*), so routing adds up to one period of latency plus the transmission time on the second bus.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### CanPack

`nervus.blocks.CanPack(name: str = '', **params: Any) -> None`

Encodes a CAN frame: one input per signal (physical units), output = the data bytes (``uint8``; 8 for classic CAN, up to 64 for CAN FD).

- `num_inputs`
- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### CanReceive

`nervus.blocks.CanReceive(name: str = '', **params: Any) -> None`

Receives a CAN message from a simulated bus: one output per signal (physical units, the last frame received; with *payload* ``bytes`` one output with the 8 data bytes, e.g. for an E2E Check), then **new** (1 for the sample in which a new frame arrived) and **age** (seconds since the last frame; use it for a timeout monitor, e.g. with a Diagnostic Monitor for U-codes). Until the first frame the signals are 0 and the age counts from the start.

- `initial_discrete_state`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`

### CanRestBus

`nervus.blocks.CanRestBus(name: str = '', **params: Any) -> None`

Rest-bus simulation: sends every message of the ECUs (*nodes*) that are not modelled, at their cycle times from the DBC file, so the ECU under test sees a complete bus. Signal values default to 0 (or to the DBC's initial value); set others with *values*, e.g. ``CoolantTemp=90, VehicleSpeed=50``. *nodes* empty = every sender in the DBC file.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`

### CanTransmit

`nervus.blocks.CanTransmit(name: str = '', **params: Any) -> None`

Sends a CAN message on a simulated bus: one input per signal (physical units), packed with the DBC file (with *payload* ``bytes``: one input with the 8 data bytes, e.g. from CAN Pack and E2E Protect).

- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `sample_time`: The sample time as declared (may be inherited, ``-1``).
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`

### CanUnpack

`nervus.blocks.CanUnpack(name: str = '', **params: Any) -> None`

Decodes a CAN frame: the input is the frame's data bytes (a vector: 8 for classic CAN, up to 64 for CAN FD), and there is one output per signal, in physical units (``raw · factor + offset`` from the DBC file).

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### Capacitor

`nervus.blocks.Capacitor(name: str = '', **params: Any) -> None`

An ideal capacitor; its voltage is a state:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Chirp

`nervus.blocks.Chirp(name: str = '', **params: Any) -> None`

A sine whose frequency rises linearly with time: a frequency sweep, to see how a system answers at each frequency (a vibration test, measuring a frequency response).

- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Clock

`nervus.blocks.Clock(name: str = '', **params: Any) -> None`

Outputs the simulation time *t*.

- `outputs`

### CompareToConstant

`nervus.blocks.CompareToConstant(name: str = '', **params: Any) -> None`

Compares the input with a constant: ``y = (u OP constant)``, 1 when true, 0 when false.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `coverage_hits`
- `coverage_outcomes`
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### ConnectionPort

`nervus.blocks.ConnectionPort(name: str = '', **params: Any) -> None`

A physical port of the subsystem it is in: what is linked to it inside is linked to whatever is linked to the subsystem's port of the same name outside. Use it to put a motor, a battery or a heat path into a subsystem. The ports appear on the subsystem in the order of *port*; *domain* must match the links.

- `physical_ports`: Physical ports as ``(name, domain)``, e.g. ``[("p", "electrical"), ("n", "electrical")]``. They are joined by links (:meth:`Diagram.link`) into physical networks; ordinary blocks have none.

### Constant

`nervus.blocks.Constant(name: str = '', **params: Any) -> None`

Outputs a constant value (scalar or vector).

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### CoulombFriction

`nervus.blocks.CoulombFriction(name: str = '', **params: Any) -> None`

Coulomb and viscous friction: a constant force against the motion plus one that grows with the speed.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Counter

`nervus.blocks.Counter(name: str = '', **params: Any) -> None`

Counts samples while the input is non-zero (true).

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### CurrentSensor

`nervus.blocks.CurrentSensor(name: str = '', **params: Any) -> None`

Measures the current flowing through it from ``p`` to ``n`` as a signal. Put it in series, like an ammeter (ideal: no voltage across it).

- `measure`: The component's output signals (sensors).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### CurrentSource

`nervus.blocks.CurrentSource(name: str = '', **params: Any) -> None`

An ideal current source: the current *I* flows out of its ``p`` port into the circuit (and back in at ``n``). With *controlled* on, the current is the input signal.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### DCMotor

`nervus.blocks.DCMotor(name: str = '', **params: Any) -> None`

A permanent-magnet DC motor: electrical port ``p``/``n``, mechanical port ``shaft``:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DataStoreMemory

`nervus.blocks.DataStoreMemory(name: str = '', **params: Any) -> None`

A named variable that Data Store Read and Data Store Write blocks share, without lines: like a global variable in ECU code.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DataStoreRead

`nervus.blocks.DataStoreRead(name: str = '', **params: Any) -> None`

Outputs the value of the Data Store Memory with the same *store* name, as it was at the start of the time step.

- `outputs`

### DataStoreWrite

`nervus.blocks.DataStoreWrite(name: str = '', **params: Any) -> None`

Writes its input into the Data Store Memory with the same *store* name, at the end of the time step.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### DataTypeConversion

`nervus.blocks.DataTypeConversion(name: str = '', **params: Any) -> None`

Converts the input to another data type, e.g. a sensor value to ``int16`` or a controller output to fixed point.

- `outputs`

### DeadZone

`nervus.blocks.DeadZone(name: str = '', **params: Any) -> None`

Zero output inside the dead zone [*start*, *end*]; outside, the input shifted by the zone edge.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `coverage_hits`
- `coverage_outcomes`
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Debounce

`nervus.blocks.Debounce(name: str = '', **params: Any) -> None`

Debounces a boolean input: the output turns on only after the input has been true for *on_samples* consecutive samples, and off after it has been false for *off_samples* samples.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### Demux

`nervus.blocks.Demux(name: str = '', **params: Any) -> None`

Splits a vector signal into *num_outputs* equally sized parts.

- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### Derivative

`nervus.blocks.Derivative(name: str = '', **params: Any) -> None`

Approximate time derivative of the input.

- `derivatives`
- `initial_continuous_state`
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DiagnosticMonitor

`nervus.blocks.DiagnosticMonitor(name: str = '', **params: Any) -> None`

A diagnostic monitor with a trouble code (DTC), like the diagnostic event manager of an engine ECU.

- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Diode

`nervus.blocks.Diode(name: str = '', **params: object) -> None`

A piecewise-linear diode: conducts from ``p`` (anode) to ``n`` (cathode) when the voltage exceeds the forward voltage *Vf*:

- `mode_events`: Signals that cross zero where the component changes mode (for exact event location).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `update_mode`: For components with modes (diodes): adjust the mode to the solution; return True if it changed.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DiscreteFilter

`nervus.blocks.DiscreteFilter(name: str = '', **params: Any) -> None`

First-order low-pass filter, the workhorse for smoothing sensor signals in ECU software.

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### DiscreteIntegrator

`nervus.blocks.DiscreteIntegrator(name: str = '', **params: Any) -> None`

Discrete-time integrator (accumulator).

- `direct_feedthrough`: Whether outputs depend directly on inputs. Called after :meth:`configure`.
- `initial_discrete_state`: The accumulator, plus the previous reset input when there is an external reset.
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DiscretePID

`nervus.blocks.DiscretePID(name: str = '', **params: Any) -> None`

Discrete PID controller (parallel form), as it would run on an ECU every *sample_time* seconds.

- `coverage_hits`
- `coverage_outcomes`
- `initial_discrete_state`
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### DiscreteTransferFunction

`nervus.blocks.DiscreteTransferFunction(name: str = '', **params: Any) -> None`

Discrete SISO transfer function

- `matrices`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Display

`nervus.blocks.Display(name: str = '', **params: Any) -> None`

Shows the value of its input on the block: the latest value while the simulation runs, the last one after.

- `text`: The value as the block shows it.

### DriveCycle

`nervus.blocks.DriveCycle(name: str = '', **params: Any) -> None`

A standard drive cycle as a speed profile (the target for a driver model):

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### E2ECheck

`nervus.blocks.E2ECheck(name: str = '', **params: Any) -> None`

Checks a frame protected by E2E Protect. Inputs: the 8 data bytes and **new** (from CAN Receive). Outputs: the **status** and **valid** (1 = use the data).

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### E2EProtect

`nervus.blocks.E2EProtect(name: str = '', **params: Any) -> None`

Protects a frame AUTOSAR E2E style (like profile 1): writes an **alive counter** (0..14, one step per sample) into the low 4 bits of *counter_byte* and a **CRC-8** (SAE J1850) over the *data_id* and the other bytes into *crc_byte*. Put it between CAN Pack and CAN Transmit (leave those two bytes free in the DBC). The receiver checks it with E2E Check, which detects corrupted, repeated, lost and out-of-order frames. Can be generated as C code.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### EdgeDetect

`nervus.blocks.EdgeDetect(name: str = '', **params: Any) -> None`

Outputs 1 for one sample when the (boolean) input changes, otherwise 0.

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### ElectricalReference

`nervus.blocks.ElectricalReference(name: str = '', **params: Any) -> None`

Ground: the node it is linked to is at 0 V. Every circuit needs one.

### ElectricalSwitch

`nervus.blocks.ElectricalSwitch(name: str = '', **params: Any) -> None`

A switch controlled by a signal: closed (resistance *R_on*) while the input is ≥ 0.5, open (conductance *G_off*) otherwise. Use it for a relay, a transistor driven as a switch, or a fuse.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `mode_events`: Signals that cross zero where the component changes mode (for exact event location).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### FMU

`nervus.blocks.FMU(name: str = '', **params: Any) -> None`

Runs an **FMU** (Functional Mock-up Unit, FMI 2.0 co-simulation) from another tool: Simulink, Dymola, OpenModelica, SimulationX, AMESim, CANoe, or Nervus itself (``Code ▸ Export FMU``). The block's ports are the FMU's real-valued inputs and outputs, in the order of its model description.

- `configure`: Compiling reads the model description only: the FMU's code is loaded when a simulation starts.
- `description`
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `sample_time`: The sample time as declared (may be inherited, ``-1``).
- `start`: Load the FMU's compiled code and start an instance (a new one at every simulation).
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### FlowSensor

`nervus.blocks.FlowSensor(name: str = '', **params: Any) -> None`

Measures the flow through it from ``a`` to ``b`` as a signal, in L/min.

- `measure`: The component's output signals (sensors).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### FlowSource

`nervus.blocks.FlowSource(name: str = '', **params: Any) -> None`

A pump with a given flow from ``a`` (suction) to ``b`` (outlet), whatever the pressure: the parameter *Q* or the input signal (an electric fuel pump driven by the ECU).

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### From

`nervus.blocks.From(name: str = '', **params: Any) -> None`

Outputs the signal of the Goto block with the same *tag*.

- `outputs`
- `suggestions`: Values to offer for a text parameter in the editor (e.g. the messages of a DBC file).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### FromWorkspace

`nervus.blocks.FromWorkspace(name: str = '', **params: Any) -> None`

Plays back recorded data.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### FuelInjector

`nervus.blocks.FuelInjector(name: str = '', **params: Any) -> None`

A solenoid fuel injector: the needle opens when the coil current passes the pull-in current, so the injector opens a little after the ECU switches it on (the *opening delay*, which the ECU compensates with the battery voltage) and closes after the current has decayed. Outputs: needle lift (0..1) and fuel flow (lift × static flow, g/s). Typical port injector: R = 12 Ω, L = 10 mH, 3.5 g/s.

- `measure`: The component's output signals (sensors).

### Gain

`nervus.blocks.Gain(name: str = '', **params: Any) -> None`

Multiplies the input by a constant.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### GlowPlug

`nervus.blocks.GlowPlug(name: str = '', **params: Any) -> None`

A diesel glow plug: a heater whose resistance rises with its temperature, which limits its current as it heats up (self-regulating):

- `measure`: The component's output signals (sensors).
- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Goto

`nervus.blocks.Goto(name: str = '', **params: Any) -> None`

Sends its input to the From blocks with the same *tag*, without a line.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Ground

`nervus.blocks.Ground(name: str = '', **params: Any) -> None`

Outputs zero. Use it to connect an input you do not need, instead of leaving it unconnected.

- `outputs`

### HBridge

`nervus.blocks.HBridge(name: str = '', **params: Any) -> None`

An H-bridge driving a motor with PWM, as an average model: the output voltage is the duty cycle times the supply voltage, and the supply delivers the same power (no losses):

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### HeatFlowSensor

`nervus.blocks.HeatFlowSensor(name: str = '', **params: Any) -> None`

Measures the heat flowing through it from ``a`` to ``b`` as a signal, in W.

- `measure`: The component's output signals (sensors).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### HeatSource

`nervus.blocks.HeatSource(name: str = '', **params: Any) -> None`

Heat flowing into a port: the parameter *Q* or the input signal (e.g. a heater, or the losses of a component computed elsewhere).

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### HydraulicReference

`nervus.blocks.HydraulicReference(name: str = '', **params: Any) -> None`

The tank: the port linked to it is at 0 bar (ambient).

### HydraulicVolume

`nervus.blocks.HydraulicVolume(name: str = '', **params: Any) -> None`

A volume of fluid (a fuel rail, an accumulator, a hose): its pressure rises as fluid flows in,

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### IdealGear

`nervus.blocks.IdealGear(name: str = '', **params: Any) -> None`

A gear without losses or backlash, ratio *n* = ω_a / ω_b:

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### If

`nervus.blocks.If(name: str = '', **params: Any) -> None`

Takes one branch of an ``if`` / ``elseif`` / ``else``: outputs 1 on the port of the first condition that is true (or on *else*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

- `branch`
- `conditions`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `num_outputs`
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Inductor

`nervus.blocks.Inductor(name: str = '', **params: Any) -> None`

An ideal inductor; its current is a state:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Inertia

`nervus.blocks.Inertia(name: str = '', **params: Any) -> None`

A rotating mass; its speed is a state:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### InitialCondition

`nervus.blocks.InitialCondition(name: str = '', **params: Any) -> None`

Outputs *value* at the start of the simulation, then passes its input through:

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### Inport

`nervus.blocks.Inport(name: str = '', **params: Any) -> None`

An input port.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `sample_time`: The sample time as declared (may be inherited, ``-1``).

### IntegerDelay

`nervus.blocks.IntegerDelay(name: str = '', **params: Any) -> None`

Delays its input by *delay* samples: ``y[k] = u[k - N]``. The first N outputs are *initial*.

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### Integrator

`nervus.blocks.Integrator(name: str = '', **params: Any) -> None`

Integrates its input:

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `derivatives`
- `feedthrough_ports`: The input ports that ``outputs`` reads directly (all of them for a direct-feedthrough block). Override when only some ports feed through, e.g. an Integrator's initial-condition input but not its input.
- `initial_continuous_state`: The integrator state, plus the reset input at the last major step (derivative 0) with a reset.
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `major_step`: Called at every major time step: return a new continuous state to make it jump (e.g. an integrator reset), or ``None``. The solver restarts from the new state. Also called for continuous blocks without a state, to keep what they need between steps (the input history of a Transport Delay).
- `num_inputs`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Interpolation

`nervus.blocks.Interpolation(name: str = '', **params: Any) -> None`

Interpolates an n-D *table* (1 to 4 dimensions) at the index and fraction from Prelookup blocks.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### LogicalOperator

`nervus.blocks.LogicalOperator(name: str = '', **params: Any) -> None`

Boolean logic. Inputs are true when non-zero. The output is 1 (true) or 0 (false).

- `condition_values`: The conditions at this step, one tuple per element of the decision (vector signals: one per element).
- `coverage_conditions`: For condition and MC/DC coverage: (operator, number of conditions) if the block combines several conditions into one decision (AND, OR, ...); ``None`` otherwise.
- `coverage_hits`
- `coverage_outcomes`
- `num_inputs`
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Lookup1D

`nervus.blocks.Lookup1D(name: str = '', **params: Any) -> None`

1-D lookup table (a calibration *curve*): maps the input through a table of points.

- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Lookup2D

`nervus.blocks.Lookup2D(name: str = '', **params: Any) -> None`

2-D lookup table (a calibration *map*), e.g. ignition advance over engine speed and load.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### MOSFET

`nervus.blocks.MOSFET(name: str = '', **params: object) -> None`

A MOSFET (SPICE level 1, square law), N- or P-channel. Ports ``d`` (drain), ``g`` (gate), ``s`` (source); no current flows into the gate:

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### MathFunction

`nervus.blocks.MathFunction(name: str = '', **params: Any) -> None`

Applies a mathematical function elementwise.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Merge

`nervus.blocks.Merge(name: str = '', **params: Any) -> None`

Passes on the input from the action subsystem (or enabled subsystem) that ran in this time step; when none ran, the output of the one that ran last (before any has run, *initial*).

- `num_inputs`
- `outputs`

### MinMax

`nervus.blocks.MinMax(name: str = '', **params: Any) -> None`

Smallest or largest value.

- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### ModelReference

`nervus.blocks.ModelReference(name: str = '', system: Any = None, **params: Any) -> None`

Runs another model file as a block: a component (a controller, an engine model) that has its own file, tested on its own, and used in larger models.

- `reload`: Read the contents again from the model file. The values given to its parameters here are kept.
- `resolve_file`: The model file, a relative one taken from *base_dir* (default: the folder of the model this block is in).
- `sample_time`: Its own *sample_time*, or else the rate of the referenced model's In blocks (when they have one): the component runs as the task it was made for, as when its model runs on its own.
- `set_param`: Set one parameter (a value or a workspace expression), validating it. The old value is kept if validation fails.
- `set_params`: Set several parameters together and validate once, so a combination that is only valid as a whole (a new list of groups and the group to play, say) can be set. All are kept as they were if validation fails.

### MovingAverage

`nervus.blocks.MovingAverage(name: str = '', **params: Any) -> None`

Average of the last *length* samples (including the current one).

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### Mux

`nervus.blocks.Mux(name: str = '', **params: Any) -> None`

Combines its inputs into one vector signal, in port order.

- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### ObdResponder

`nervus.blocks.ObdResponder(name: str = '', **params: Any) -> None`

Makes the model answer OBD-II requests like a car's engine ECU, while the simulation runs.

- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### OpAmp

`nervus.blocks.OpAmp(name: str = '', **params: object) -> None`

An operational amplifier: high gain, and the output limited to its supply rails:

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Orifice

`nervus.blocks.Orifice(name: str = '', **params: Any) -> None`

A restriction with turbulent flow (an injector nozzle, a valve seat, a filter):

- `flow`: Flow and its derivative d q / d Δp.
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Outport

`nervus.blocks.Outport(name: str = '', **params: Any) -> None`

An output port. Inside a subsystem it is the subsystem's output number *port*; at the top level it is an external output of the model (logged in the results, and a field of the outputs struct in generated C).

- `outputs`
- `result_aliases`: A model output is available in the result under the name of its Out block (e.g. ``res["fuel"]``).

### PID

`nervus.blocks.PID(name: str = '', **params: Any) -> None`

Continuous PID controller (parallel form) with a filtered derivative:

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `coverage_hits`
- `coverage_outcomes`
- `derivatives`
- `initial_continuous_state`
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### PWM

`nervus.blocks.PWM(name: str = '', **params: Any) -> None`

Pulse-width modulation: a square wave whose on time follows the input, as an ECU drives a valve, an injector or a fan through a transistor.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Prelookup

`nervus.blocks.Prelookup(name: str = '', **params: Any) -> None`

Breakpoint search on its own: finds the interval index *k* and the fraction *f* of the input.

- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### PressureSensor

`nervus.blocks.PressureSensor(name: str = '', **params: Any) -> None`

Measures the pressure of a port (above the tank) as a signal, in bar.

- `measure`: The component's output signals (sensors).

### PressureSource

`nervus.blocks.PressureSource(name: str = '', **params: Any) -> None`

Holds port ``a`` at a pressure above the tank: the parameter *p* or the input signal.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### Product

`nervus.blocks.Product(name: str = '', **params: Any) -> None`

Multiplies and divides its inputs elementwise.

- `num_inputs`
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Pulse

`nervus.blocks.Pulse(name: str = '', **params: Any) -> None`

Square pulse train. High (*amplitude*) for *duty* percent of each *period*, otherwise 0. The first pulse starts at *delay*.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### PythonFunction

`nervus.blocks.PythonFunction(name: str = '', **params: Any) -> None`

Runs your own Python function, the equivalent of Simulink's MATLAB Function block.

- `num_inputs`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `validate_params`: Check the code without running it: opening a model must not run its code (it may come from anyone); the code runs when the block is first needed in a simulation.

### Quantizer

`nervus.blocks.Quantizer(name: str = '', **params: Any) -> None`

Rounds the input to a multiple of *interval*, like an ADC or a fixed-resolution sensor.

- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Ramp

`nervus.blocks.Ramp(name: str = '', **params: Any) -> None`

A ramp starting at *start_time*:

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `outputs`

### RandomNumber

`nervus.blocks.RandomNumber(name: str = '', **params: Any) -> None`

Random numbers, a new one at each sample: sensor noise, disturbances, Monte Carlo inputs.

- `first_state`: The generator's state before the first number: the seed spread over all 32 bits and stirred (small seeds would start with small numbers), never 0.
- `initial_discrete_state`
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### RateLimiter

`nervus.blocks.RateLimiter(name: str = '', **params: Any) -> None`

Limits how fast the signal may change, e.g. torque or throttle ramps for drivability.

- `coverage_hits`
- `coverage_outcomes`
- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### RateTransition

`nervus.blocks.RateTransition(name: str = '', **params: Any) -> None`

Passes a signal between two rates (two ECU tasks) in a way that is deterministic on an RTOS.

- `direct_feedthrough`: Whether outputs depend directly on inputs. Called after :meth:`configure`.
- `initial_discrete_state`
- `output_sample_time`: The rate that blocks fed by this one inherit, if it differs from this block's own rate (e.g. a Rate Transition from a slow to a fast task). ``None``: the block's resolved rate.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### RelationalOperator

`nervus.blocks.RelationalOperator(name: str = '', **params: Any) -> None`

Compares input 0 with input 1: ``y = (u0 OP u1)``, giving 1 when true and 0 when false.

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `coverage_hits`
- `coverage_outcomes`
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Relay

`nervus.blocks.Relay(name: str = '', **params: Any) -> None`

Switch with hysteresis: turns **on** when the input rises to *on_point* and **off** when it falls to *off_point*. In between it keeps its previous state.

- `coverage_hits`
- `coverage_outcomes`
- `initial_discrete_state`
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### RelayContact

`nervus.blocks.RelayContact(name: str = '', **params: Any) -> None`

A relay: a coil (``p``, ``n``) and a normally-open contact (``a``, ``b``) that closes while the armature is pulled in. Output: 1 while the contact is closed. For example the main relay, the fuel pump relay or a starter relay.

- `measure`: The component's output signals (sensors).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### ReliefValve

`nervus.blocks.ReliefValve(name: str = '', **params: Any) -> None`

A pressure relief (or pressure regulator) valve: closed below the cracking pressure, then opening in proportion to the overpressure, like the regulator of a returnless fuel system:

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### RepeatingSequence

`nervus.blocks.RepeatingSequence(name: str = '', **params: Any) -> None`

Repeats a sequence of points: a sawtooth, a triangle or a drive pattern.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Resistor

`nervus.blocks.Resistor(name: str = '', **params: Any) -> None`

An ideal resistor (Ohm's law):

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### RotationalDamper

`nervus.blocks.RotationalDamper(name: str = '', **params: Any) -> None`

Viscous friction between two flanges: $\tau = d\,(\omega_a - \omega_b)$. Link ``b`` to a Rotational Reference for bearing friction against the housing.

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### RotationalReference

`nervus.blocks.RotationalReference(name: str = '', **params: Any) -> None`

A fixed point: the port linked to it does not rotate (ω = 0), e.g. a housing.

### RotationalSpring

`nervus.blocks.RotationalSpring(name: str = '', **params: Any) -> None`

A torsion spring between two flanges; its torque is a state:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Saturation

`nervus.blocks.Saturation(name: str = '', **params: Any) -> None`

Limits the input to the range [*lower*, *upper*]:

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### Scope

`nervus.blocks.Scope(name: str = '', **params: Any) -> None`

Plots its input signals. In scripts, read the data with ``result.inputs("scope_name")``.

- `num_inputs`

### SemiconductorDiode

`nervus.blocks.SemiconductorDiode(name: str = '', **params: object) -> None`

A diode with the Shockley equation, like SPICE's diode model:

- `current`: Current and conductance at the junction voltage ``v``.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### SensorModel

`nervus.blocks.SensorModel(name: str = '', **params: Any) -> None`

A real sensor between the physical value and the ECU's input, sampled every *sample_time*:

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### ShiftArithmetic

`nervus.blocks.ShiftArithmetic(name: str = '', **params: Any) -> None`

Shifts the bits of an integer left or right, as ``u << n`` and ``u >> n`` in ECU code.

- `output_types`: Data types of the outputs (:class:`~nervus.core.datatypes.DataType`) given the input types (``None`` = not known yet). Called repeatedly until the types settle, like :meth:`output_widths`.
- `outputs`
- `quantization`: (rounding, overflow) used when the block's outputs are converted to their data type.

### SignalBuilder

`nervus.blocks.SignalBuilder(name: str = '', **params: Any) -> None`

Test signals drawn as lines: one output per signal, several **groups** (scenarios) to choose from.

- `active_group`
- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `groups`
- `num_outputs`
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `signal_names`
- `suggestions`: Values to offer for a text parameter in the editor (e.g. the messages of a DBC file).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Sine

`nervus.blocks.Sine(name: str = '', **params: Any) -> None`

Sine wave:

- `outputs`

### Solenoid

`nervus.blocks.Solenoid(name: str = '', **params: Any) -> None`

A solenoid (an actuator coil with an armature): the coil current builds up with τ = L/R; above the pull-in current the armature moves in, below the drop-out current it is released:

- `measure`: The component's output signals (sensors).

### SpeedSensor

`nervus.blocks.SpeedSensor(name: str = '', **params: Any) -> None`

Measures the angular velocity of a flange (against the reference) as a signal, in rad/s.

- `measure`: The component's output signals (sensors).

### SpeedSource

`nervus.blocks.SpeedSource(name: str = '', **params: Any) -> None`

Drives a flange at a given speed, whatever the torque: the parameter *w* or the input signal.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### StateChart

`nervus.blocks.StateChart(name: str = '', **params: Any) -> None`

A state machine (chart) for operating modes, sequences and fault handling, like Simulink's Stateflow.

- `active_state`: Number of the innermost active state (in the first parallel region), as the state output gives it.
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `coverage_decisions`: Guards with two or more conditions: (name, guard, number of conditions, evaluator) for MC/DC.
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `decision_values`: The guard conditions evaluated in the last coverage step.
- `initial_discrete_state`: No state is active yet: the first sample enters the initial states, with the inputs of that sample.
- `num_inputs`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `resolve`: Take the values of the chart's ``param`` names from the workspace (or an enclosing mask).
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `workspace_names`: Workspace (or mask) variables the block reads by name, besides the names in its parameter expressions (e.g. a State Chart's ``param`` lines). The Model Advisor counts them as used.

### StateSpace

`nervus.blocks.StateSpace(name: str = '', **params: Any) -> None`

Continuous linear state-space system

- `initial_state_param`
- `matrices`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Step

`nervus.blocks.Step(name: str = '', **params: Any) -> None`

Steps from *initial* to *final* at *time*.

- `breakpoints`: Times where the block's output is discontinuous (e.g. a step). Variable-step solvers stop exactly at these times instead of stepping over them.
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`

### StopSimulation

`nervus.blocks.StopSimulation(name: str = '', **params: Any) -> None`

Stops the simulation at the first major time step where the input is non-zero (true).

- `check_major`

### Subsystem

`nervus.blocks.Subsystem(name: str = '', system: Diagram | None = None, **params: Any) -> None`

A block that contains its own diagram. Double-click it in the editor to open it.

- `activate`: Make variant ``name`` the one that is simulated, edited and turned into code.
- `add_variant`: Add an implementation named ``name`` (a copy of the active one if ``system`` is None).
- `connection_ports`: The Connection Port blocks inside, in port order: the subsystem's physical ports.
- `enable_index`: Input index of the enable port (after the data inputs), or ``None``.
- `has_enable`
- `has_trigger`
- `has_variants`
- `inports`
- `is_masked`
- `num_inputs`
- `num_outputs`
- `outports`
- `outputs`
- `physical_ports`: Physical ports as ``(name, domain)``, e.g. ``[("p", "electrical"), ("n", "electrical")]``. They are joined by links (:meth:`Diagram.link`) into physical networks; ordinary blocks have none.
- `remove_variant`: Remove a variant. Removing the active one activates the first remaining variant.
- `resolve`: Evaluate all parameter expressions with ``namespace`` (workspace variable values).
- `select_variant`: Activate the variant whose condition is true with the workspace values in ``namespace``.
- `trigger_index`: Input index of the trigger port (the last input), or ``None``.
- `validate_ports`

### Sum

`nervus.blocks.Sum(name: str = '', **params: Any) -> None`

Adds and subtracts its inputs.

- `num_inputs`
- `outputs`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Switch

`nervus.blocks.Switch(name: str = '', **params: Any) -> None`

Passes input 0 when the control input (input 1) satisfies *criterion*, otherwise input 2:

- `compute_mode`: Which branch of a discontinuity the block is on (e.g. -1/0/+1 for lower/linear/upper of a saturation).
- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `coverage_hits`: The outcomes taken at this time step (called with the block's inputs, outputs and state).
- `coverage_outcomes`: All decision outcomes of this block for model coverage, e.g. ``["true", "false"]``. Empty if the block makes no decisions.
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `zero_crossings`: Signals whose sign changes exactly where the block's output (or derivative) is discontinuous, e.g. ``u - upper`` for a saturation. Variable-step solvers locate these events precisely. Return ``None`` (the default) if the block has none.

### SwitchCase

`nervus.blocks.SwitchCase(name: str = '', **params: Any) -> None`

Takes one branch of a ``switch``: outputs 1 on the port of the case that holds the input's value (or on *default*) and 0 on the others. Connect each output to the action input of an Action Subsystem.

- `branch`
- `cases`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_outputs`
- `output_names`: Names of the outputs, shown as port tooltips in the editor ("" = no name).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### TemperatureSensor

`nervus.blocks.TemperatureSensor(name: str = '', **params: Any) -> None`

Measures the temperature of a port as a signal, in °C.

- `measure`: The component's output signals (sensors).

### TemperatureSource

`nervus.blocks.TemperatureSource(name: str = '', **params: Any) -> None`

Holds a port at a temperature, whatever the heat flow: the ambient air, a coolant at a fixed temperature. The parameter *T* or the input signal.

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### Terminator

`nervus.blocks.Terminator(name: str = '', **params: Any) -> None`

Terminates an unused output, so the diagram has no unconnected-output warnings.

### ThermalMass

`nervus.blocks.ThermalMass(name: str = '', **params: Any) -> None`

A body that stores heat; its temperature is a state:

- `physical_states`: Initial values of the component's states.
- `rates`: Derivatives of the component's states.
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### ThermalResistance

`nervus.blocks.ThermalResistance(name: str = '', **params: Any) -> None`

Heat conduction or convection between two ports: $Q = (T_a - T_b) / R$, with $R = 1/(h A)$ for convection (heat transfer coefficient *h*, area *A*).

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### Thermistor

`nervus.blocks.Thermistor(name: str = '', **params: Any) -> None`

An NTC thermistor, the sensing element of coolant, intake-air, oil and battery temperature sensors. The input is its temperature in °C; the resistance falls with temperature (β model):

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `resistance`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### ToWorkspace

`nervus.blocks.ToWorkspace(name: str = '', **params: Any) -> None`

Saves its input in the simulation result under *variable*, so ``result[variable]`` returns it.

- `result_aliases`: Extra names under which this block's *input* signals appear in the simulation result, mapped to the input port index (used by To Workspace).
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### TorqueSensor

`nervus.blocks.TorqueSensor(name: str = '', **params: Any) -> None`

Measures the torque transmitted through it from ``a`` to ``b`` (a stiff shaft between the two).

- `measure`: The component's output signals (sensors).
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### TorqueSource

`nervus.blocks.TorqueSource(name: str = '', **params: Any) -> None`

A torque on a flange, against the reference: the parameter *tau*, or the input signal when *controlled* (e.g. a load torque, or an engine's torque).

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### TransferFunction

`nervus.blocks.TransferFunction(name: str = '', **params: Any) -> None`

Continuous SISO transfer function

- `matrices`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### TransportDelay

`nervus.blocks.TransportDelay(name: str = '', **params: object) -> None`

Delays the signal by a time: a pipe, a conveyor, a gas travelling from the engine to the lambda sensor.

- `initial_discrete_state`
- `major_step`: Called at every major time step: return a new continuous state to make it jump (e.g. an integrator reset), or ``None``. The solver restarts from the new state. Also called for continuous blocks without a state, to keep what they need between steps (the input history of a Transport Delay).
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `samples`: The delay in samples of the discrete sample time.
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### UnitDelay

`nervus.blocks.UnitDelay(name: str = '', **params: Any) -> None`

Delays its input by one sample period:

- `initial_discrete_state`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `update`

### VCCS

`nervus.blocks.VCCS(name: str = '', **params: Any) -> None`

A voltage-controlled current source (SPICE element G): the current $gm\,(v_{cp} - v_{cn})$ flows from ``p`` through the source to ``n``.

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### VCVS

`nervus.blocks.VCVS(name: str = '', **params: Any) -> None`

A voltage-controlled voltage source (SPICE element E): $v_p - v_n = gain\,(v_{cp} - v_{cn})$. No current flows into the control ports.

- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### VariableResistor

`nervus.blocks.VariableResistor(name: str = '', **params: Any) -> None`

A resistor whose resistance is the input signal (in Ω, at least *R_min*): a potentiometer, a sensor element, a contact that wears, or a fault (a few MΩ for an open circuit, a few mΩ for a short).

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.

### VoltageSensor

`nervus.blocks.VoltageSensor(name: str = '', **params: Any) -> None`

Measures the voltage $v_p - v_n$ as a signal (ideal: no current flows into it).

- `measure`: The component's output signals (sensors).

### VoltageSource

`nervus.blocks.VoltageSource(name: str = '', **params: Any) -> None`

An ideal voltage source: $v_p - v_n = V$. With *controlled* on, the voltage is the input signal (e.g. from a controller); otherwise it is the parameter *V* (a battery, a supply).

- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `num_inputs`
- `stamp`: Add the component's equations, for its states ``x`` and input signals ``u``.

### XcpSlave

`nervus.blocks.XcpSlave(name: str = '', **params: Any) -> None`

Makes the simulated ECU reachable for a calibration tool over **XCP on CAN** (INCA, CANape, or ``nervus.xcp.XcpMaster``): the inputs are **measurements** that the tool can read, the outputs are **calibration** values that the tool can change while the simulation runs (like the ECU's calibration RAM). Use the outputs where the model needs the tunable value, e.g. as the gain of a controller.

- `configure`: Called once before simulation with the resolved widths. Raise ``ValueError`` if they are invalid.
- `initial_discrete_state`
- `input_names`: Names of the inputs, shown as port tooltips in the editor ("" = no name).
- `memory`
- `num_inputs`
- `num_outputs`
- `output_widths`: Return the width of each output given the (possibly unknown) input widths.
- `outputs`
- `start`: Called when a simulation of the compiled model starts (not when it is only compiled: for the data type annotations, the advisor, linear analysis or code generation). Set up what lives outside the model here, e.g. a CAN bus and its hardware. Raise ``ValueError`` if it cannot be set up.
- `update`
- `validate_params`: Check parameter combinations. Raise :class:`ParameterError` if invalid.
- `write_a2l`: An A2L file describing this slave's memory and its CAN identifiers, for INCA/CANape or XcpMaster.

### ZeroOrderHold

`nervus.blocks.ZeroOrderHold(name: str = '', **params: Any) -> None`

Samples its input every *sample_time* seconds and holds the value until the next sample:

- `outputs`

### block_types

`nervus.blocks.block_types() -> dict[str, type[Block]]`

All registered block classes, keyed by ``type_id``.

### categories

`nervus.blocks.categories() -> dict[str, list[type[Block]]]`

Registered block classes grouped by category, for the library browser.

### create_block

`nervus.blocks.create_block(type_id: str, name: str = '', **params: Any) -> Block`



### get_block_class

`nervus.blocks.get_block_class(type_id: str) -> type[Block]`



### register

`nervus.blocks.register(cls: T) -> T`

Class decorator that adds a block class to the registry.

## nervus.io

*Model files.* Model file input/output.

### FILE_EXTENSION

`nervus.io.FILE_EXTENSION`: str

### SCHEMA_VERSION

`nervus.io.SCHEMA_VERSION`: int

### dumps

`nervus.io.dumps(diagram: Diagram) -> str`



### from_dict

`nervus.io.from_dict(data: dict[str, Any]) -> Diagram`



### load

`nervus.io.load(path: str | Path, as_path: str | Path | None = None) -> Diagram`

Open a model file. *as_path*: where the model belongs when *path* is a copy of it (a recovered autosave): relative file names in it (DBC files, model references) are taken from there, and it is the model's ``source_path``.

### loads

`nervus.io.loads(text: str) -> Diagram`



### save

`nervus.io.save(diagram: Diagram, path: str | Path) -> Path`

Save ``diagram`` to ``path`` (the ``.nervus`` extension is added if missing). Returns the path.

### to_dict

`nervus.io.to_dict(diagram: Diagram) -> dict[str, Any]`



## nervus.sim

*Simulation and its results.* Compilation and simulation of diagrams.

### CompiledModel

`nervus.sim.CompiledModel(diagram: Diagram, blocks: list[Block], names: list[str], origin: list[Block], inputs: list[list[tuple[int, int]]], in_widths: list[list[int]], out_widths: list[list[int]], feedthrough: list[bool], sample_times: list[SampleTime], kinds: list[Kind], rates: list[SampleTime], rate_index: list[int], xc_slices: list[slice], xc0: Array, xd0: list[Array], out_types: list[list[DataType]] = <factory>, enable: list[list[tuple[int, int]]] = <factory>, reset_on_enable: list[bool] = <factory>, trigger: list[list[tuple[int, int, str]]] = <factory>, loops: list[tuple[list[int], list[int]]] = <factory>, xd: list[Array] = <factory>, y: list[list[Array]] = <factory>, _validated: bool = False) -> None`

CompiledModel(diagram: 'Diagram', blocks: 'list[Block]', names: 'list[str]', origin: 'list[Block]', inputs: 'list[list[tuple[int, int]]]', in_widths: 'list[list[int]]', out_widths: 'list[list[int]]', feedthrough: 'list[bool]', sample_times: 'list[SampleTime]', kinds: 'list[Kind]', rates: 'list[SampleTime]', rate_index: 'list[int]', xc_slices: 'list[slice]', xc0: 'Array', xd0: 'list[Array]', out_types: 'list[list[DataType]]' = <factory>, enable: 'list[list[tuple[int, int]]]' = <factory>, reset_on_enable: 'list[bool]' = <factory>, trigger: 'list[list[tuple[int, int, str]]]' = <factory>, loops: 'list[tuple[list[int], list[int]]]' = <factory>, xd: 'list[Array]' = <factory>, y: 'list[list[Array]]' = <factory>, _validated: 'bool' = False)

- `apply_major_step`: Let blocks change their continuous state at a major step (e.g. an integrator reset).
- `breakpoints`
- `check_monitors`: Run Stop Simulation / Assertion blocks at a major step. Returns True if the run should stop.
- `collect_coverage`: Record outcomes at a major step (discrete blocks only when they executed).
- `derivatives`: dxc/dt for the whole model. Evaluates the outputs it needs first (with discrete outputs held): only the blocks that reach a continuous state (the others are computed at the major steps, where they are logged).
- `eval_outputs`: Compute block outputs at time ``t``.
- `has_gate_signals`: Some continuous block is enabled or triggered by a continuous signal.
- `has_zero_crossings`
- `index_of`
- `n_continuous_states`
- `probe_gates`: Read the continuous enable/trigger signals a tiny step ``probe`` after ``t``, so the next execution decides the gates by the side the signals move to (right after a zero crossing they sit on zero).
- `reset`: Set all states back to their initial values and clear the output buffers.
- `start`: A simulation starts: the blocks set up what lives outside the model (:meth:`Block.start`, e.g. the CAN buses). Compiling alone has no such side effects, so compiling for annotations or analysis while a simulation runs does not reset its buses.
- `start_coverage`: Register the decision outcomes of every block with a :class:`nervus.coverage.Coverage`.
- `update`: Advance the discrete states of every block that has a sample hit now.
- `zero_crossing_names`: Which block each zero-crossing signal belongs to (for messages).
- `zero_crossing_values`: All zero-crossing signals at (t, xc), with discrete outputs held. Infinite limits are ignored.

### SimResult

`nervus.sim.SimResult(t: Array, signals: dict[str, Array], input_keys: dict[str, list[str]] = <factory>, aliases: dict[str, str] = <factory>, stats: SimStats | None = None, units: dict[str, str] = <factory>, start_of_day: float | None = None, sample_times: dict[str, Array] = <factory>) -> None`

Logged signals of a simulation run.

- `from_channels`: Measured values, each with its own time stamps, on one time base: the time stamps of the value with the most samples, or a fixed *raster* from the first to the last time stamp. The others are linearly interpolated (and held before their first and after their last sample).
- `inputs`: The signals driving each input of ``block`` (useful for Scope blocks).
- `load`
- `measured_times`: The times a logged value was really measured (None for a simulation, where every point is real).
- `names`: Friendly signal names: ``"block"`` for single-output blocks, ``"block:port"`` otherwise.
- `part`: The samples *first* … *last* − 1 as a result of their own (times from 0; a log's clock time and its measured sample times follow).
- `save`: Save to a compressed ``.nervres`` file (NumPy NPZ with the signal names and metadata).
- `signal`
- `to_csv`: Write all signals to a CSV file; vector signals get one column per element.
- `to_dataframe`: Return a :class:`pandas.DataFrame` indexed by time (requires pandas).
- `to_dict`
- `to_mat`: Save as a MATLAB ``.mat`` file: ``t`` plus one variable per signal (names made MATLAB-safe).
- `unit`: The unit of a measured signal, or ''.

### SimStats

`nervus.sim.SimStats(solver: str, step: float | None, n_points: int, n_major_steps: int, wall_time: float, stopped_early: bool = False, zero_crossings: int = 0, warnings: list[str] | None = None) -> None`

SimStats(solver: 'str', step: 'float | None', n_points: 'int', n_major_steps: 'int', wall_time: 'float', stopped_early: 'bool' = False, zero_crossings: 'int' = 0, warnings: 'list[str] | None' = None)

### compile_diagram

`nervus.sim.compile_diagram(diagram: Diagram, params: dict[str, Any] | None = None, default_rate: SampleTime | None = None, algebraic_loops: str | None = None) -> CompiledModel`

Compile ``diagram``. Raises :class:`ModelError` describing the first problem found.

### simulate

`nervus.sim.simulate(diagram: Diagram | CompiledModel, t_final: float | None = None, *, t_start: float | None = None, solver: str | None = None, step: float | None = None, max_step: float | None = None, rtol: float | None = None, atol: float | None = None, settings: SimulationSettings | None = None, params: dict[str, Any] | None = None, inputs: dict[str, Any] | None = None, coverage: Any = None, progress: Callable[[float], None] | None = None, should_stop: Callable[[], bool] | None = None, live: Callable[[SimResult], None] | None = None) -> SimResult`

Simulate ``diagram`` and return the logged signals.

## nervus.testing

*Running test cases, suites and reports.* Run test cases and compare simulation results.

### CheckResult

`nervus.testing.CheckResult(check: Check, passed: bool, message: str) -> None`

CheckResult(check: 'Check', passed: 'bool', message: 'str')

### SUITE_EXTENSION

`nervus.testing.SUITE_EXTENSION`: str

### SUITE_FORMAT

`nervus.testing.SUITE_FORMAT`: str

### TestResult

`nervus.testing.TestResult(case: TestCase, passed: bool, checks: list[CheckResult] = <factory>, result: SimResult | None = None, error: str = '') -> None`

TestResult(case: 'TestCase', passed: 'bool', checks: 'list[CheckResult]' = <factory>, result: 'SimResult | None' = None, error: 'str' = '')

- `summary`

### compare_results

`nervus.testing.compare_results(a: SimResult, b: SimResult, signals: list[str] | None = None) -> dict[str, float]`

Largest absolute difference per signal, with ``b`` interpolated onto ``a``'s time points.

### evaluate_check

`nervus.testing.evaluate_check(check: Check, res: SimResult, base_dir: Path | None = None) -> CheckResult`



### html_report

`nervus.testing.html_report(results: list[TestResult], title: str = 'Test report', coverage: Any = None) -> str`

A self-contained HTML page with the result of every test case and check (and the coverage, if given).

### load_suite

`nervus.testing.load_suite(path: str | Path) -> list[TestCase]`

Load test cases saved with :func:`save_suite`.

### run_test

`nervus.testing.run_test(diagram: Diagram, case: TestCase, base_dir: str | Path | None = None, coverage: Any = None, should_stop: Callable[[], bool] | None = None) -> TestResult`

Run one test case on ``diagram``. Parameter overrides only apply to this run; the model is unchanged. *should_stop* is asked during the simulation (the Test Manager's Stop): a case stopped before its end fails with an error that says so, and its checks are not evaluated.

### run_tests

`nervus.testing.run_tests(diagram: Diagram, cases: list[TestCase] | None = None, base_dir: str | Path | None = None, coverage: Any = None) -> list[TestResult]`

Run the given test cases, or all test cases stored with the model. Pass a :class:`nervus.coverage.Coverage` to measure the model coverage of the whole suite.

### save_html_report

`nervus.testing.save_html_report(results: list[TestResult], path: str | Path, title: str = 'Test report', coverage: Any = None) -> Path`



### save_suite

`nervus.testing.save_suite(tests: list[TestCase], path: str | Path) -> Path`

Save test cases to a ``.nervtest`` file, e.g. to share a test suite between models or in review.

## nervus.sweep

*Parameter sweeps and Monte Carlo runs.* Parameter sweeps and Monte Carlo runs.

### STATISTICS

`nervus.sweep.STATISTICS`: dict

### SweepTable

`nervus.sweep.SweepTable(parameters: list[str], metrics: list[str], rows: list[dict[str, Any]] = <factory>) -> None`

The outcome of a sweep: one row per run.

- `column`
- `failed`
- `summary`
- `to_csv`

### grid_points

`nervus.sweep.grid_points(grid: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]`

Every combination of the values in ``grid`` (variable name -> values).

### metric

`nervus.sweep.metric(signal: str, statistic: str) -> Metric`

A metric that reduces one (scalar) signal of a run to a number, e.g. ``metric("lambda", "min")``.

### monte_carlo

`nervus.sweep.monte_carlo(diagram: Diagram, distributions: Mapping[str, tuple[Any, ...]], runs: int = 100, metrics: Mapping[str, Metric] | None = None, t_final: float | None = None, seed: int | None = None, keep_results: bool = False) -> SweepTable`

Simulate ``runs`` times with random workspace values.

### random_points

`nervus.sweep.random_points(distributions: Mapping[str, tuple[Any, ...]], runs: int, seed: int | None = None) -> list[dict[str, Any]]`

``runs`` random draws: ``("normal", mean, std)``, ``("uniform", low, high)`` or ``("choice", [values])``.

### run_points

`nervus.sweep.run_points(diagram: Diagram, points: Sequence[dict[str, Any]], metrics: Mapping[str, Metric] | None = None, t_final: float | None = None, keep_results: bool = False, on_result: Callable[[int, dict[str, Any], SimResult | None], None] | None = None, should_stop: Callable[[], bool] | None = None) -> SweepTable`

Simulate once per point (workspace values). ``on_result(k, row, result)`` is called after each run (the result is ``None`` if it failed); ``should_stop()`` ends the series early.

### sweep

`nervus.sweep.sweep(diagram: Diagram, grid: Mapping[str, Sequence[Any]], metrics: Mapping[str, Metric] | None = None, t_final: float | None = None, keep_results: bool = False) -> SweepTable`

Simulate every combination of the values in ``grid`` (workspace variable name -> values).

## nervus.analysis

*Linearisation, Bode, step response, PID tuning.* Linear analysis: linearize a model, find steady states, and compute frequency responses and margins.

### LinearModel

`nervus.analysis.LinearModel(A: Array, B: Array, C: Array, D: Array, inputs: list[str], outputs: list[str], states: list[str] = <factory>) -> None`

x' = A x + B u, y = C x + D u around an operating point.

- `bode`: (w [rad/s], magnitude [dB], phase [°]) with the phase unwrapped.
- `closed_loop`: T(s) = G / (1 + G): this model as the open loop of a unity negative feedback loop.
- `dc_gain`
- `default_frequencies`
- `frequency_response`
- `is_stable`
- `margins`: Stability margins of this model used as an **open loop** L(s) in a unity negative feedback loop.
- `nyquist`: Real and imaginary part of G(jω) for ω from -∞ to ∞ (the negative frequencies mirror the positive).
- `poles`
- `root_locus`: Closed-loop poles of the loop k·G(s) in negative feedback for each gain k: ``(gains, poles)`` with one row of poles per gain.
- `step_response`
- `transfer_function`: Numerator and denominator (descending powers of s) from one input to one output.
- `zeros`

### Margins

`nervus.analysis.Margins(gain_margin_db: float, phase_margin_deg: float, gain_crossover: float, phase_crossover: float) -> None`

Margins(gain_margin_db: 'float', phase_margin_deg: 'float', gain_crossover: 'float', phase_crossover: 'float')

### OperatingPoint

`nervus.analysis.OperatingPoint(x: Array, u: dict[str, float], residual: float) -> None`

OperatingPoint(x: 'Array', u: 'dict[str, float]', residual: 'float')

### PIDGains

`nervus.analysis.PIDGains(P: float, I: float, D: float, N: float, crossover: float, phase_margin: float, gain_margin_db: float) -> None`

Gains for a PID Controller block (parallel form), and what they achieve with the plant.

- `as_params`

### feedback

`nervus.analysis.feedback(num: Array, den: Array) -> tuple[Array, Array]`

Closed loop L / (1 + L) of an open loop L = num/den in unity negative feedback.

### linearize

`nervus.analysis.linearize(diagram: Diagram, x0: Array | None = None, u0: dict[str, Any] | None = None, t: float = 0.0, eps: float = 1e-06) -> LinearModel`

Linearize around the states ``x0`` (default: the initial states) and inputs ``u0`` (by In-block name; default: each In block's value), using central differences.

### minreal

`nervus.analysis.minreal(num: Array, den: Array, tol: float = 1e-06) -> tuple[Array, Array]`

Cancel poles and zeros that coincide (within ``tol``, relative): states that the input cannot move or the output cannot see (a battery's charge in a motor's speed loop), which would otherwise leave numerical poles near zero.

### phase_deg

`nervus.analysis.phase_deg(num: Array, den: Array, w: Array) -> Array`

Unwrapped phase [°] of num/den at the frequencies ``w`` (ascending, > 0), on the branch that starts at the low-frequency asymptote -90°·(poles - zeros at s = 0): an integrator is -90°, a double integrator -180° (not +180°, which is where ``np.angle`` would put it).

### pid_transfer

`nervus.analysis.pid_transfer(kp: float, ki: float, kd: float = 0.0, n: float = 100.0) -> tuple[Array, Array]`

C(s) = P + I/s + D·N·s/(s + N) (``kp``, ``ki``, ``kd``, ``n``), as numerator and denominator.

### plant_at

`nervus.analysis.plant_at(diagram: Diagram, block: str, t: float = 0.0, eps: float = 1e-06, u0: float | None = 0.0) -> LinearModel`

The plant a controller block sees: the loop is opened at the block's output, and the result is the transfer function G(s) from the controller output to the *negated* controller input, so that the loop is C(s)·G(s) in negative feedback (the input of a controller is usually the error r - y).

### root_locus

`nervus.analysis.root_locus(num: Array, den: Array, gains: Array | None = None) -> tuple[Array, npt.NDArray[np.complex128]]`

Roots of den(s) + k·num(s) for each gain k (sorted so each pole follows a continuous branch).

### tf_margins

`nervus.analysis.tf_margins(num: Array, den: Array) -> Margins`

Gain and phase margins of the open loop num/den in unity negative feedback. The phase margin is wrapped to (-180°, 180°] (for a stable open loop, negative means an unstable closed loop); the gain margin is taken where the phase first crosses -180° (± a multiple of 360°).

### trim

`nervus.analysis.trim(diagram: Diagram, u0: dict[str, Any] | None = None, x_guess: Array | None = None, t: float = 0.0) -> OperatingPoint`

Find continuous states where all derivatives are zero (a steady state) for constant inputs ``u0``.

### tune_pid

`nervus.analysis.tune_pid(plant: LinearModel, form: str = 'PI', phase_margin: float = 60.0, max_crossover: float | None = None, min_gain_margin_db: float = 6.0) -> PIDGains`

Tune a PI or PID controller for ``plant`` (as from :func:`plant_at`) by loop shaping.

## nervus.coverage

*Model coverage.* Model coverage: which decision outcomes of a model were exercised by simulations or test cases.

### BlockCoverage

`nervus.coverage.BlockCoverage(path: str, block_type: str, counts: dict[str, int]) -> None`

BlockCoverage(path: 'str', block_type: 'str', counts: 'dict[str, int]')

- `covered`
- `missed`
- `total`

### ConditionCoverage

`nervus.coverage.ConditionCoverage(path: str, operator: str, n: int, seen: dict[tuple[bool, ...], bool] = <factory>, evaluate: Any = None) -> None`

The evaluations of one decision with several conditions: which combinations occurred, and their results.

- `condition_outcomes`: (covered, total) for condition coverage: each condition true and false.
- `independent`: Condition ``i`` was shown to change the result on its own (a unique-cause pair was evaluated).
- `mcdc`
- `needed`: The evaluations that would show condition ``i`` independently (the cheapest pair: one already seen).
- `outcome`
- `record`

### Coverage

`nervus.coverage.Coverage(blocks: dict[str, BlockCoverage] = <factory>, runs: int = 0, conditions: dict[str, ConditionCoverage] = <factory>) -> None`

Coverage(blocks: 'dict[str, BlockCoverage]' = <factory>, runs: 'int' = 0, conditions: 'dict[str, ConditionCoverage]' = <factory>)

- `condition_percent`
- `covered`
- `hit`
- `mcdc_missing`: For each decision, the conditions not yet shown independent, with the evaluations a test needs.
- `mcdc_percent`
- `missed`
- `percent`
- `record_conditions`
- `register`
- `register_conditions`
- `save_html`
- `summary`
- `to_html`
- `total`

## nervus.library

*Component libraries.* Component libraries: reusable subsystems shared between models.

### LIBRARY_EXTENSION

`nervus.library.LIBRARY_EXTENSION`: str

### LibraryLink

`nervus.library.LibraryLink(library: str, component: str) -> None`

LibraryLink(library: 'str', component: 'str')

- `resolve`

### components

`nervus.library.components(library: Diagram) -> list[Any]`

The components of a library: its top-level subsystems, by name.

### instantiate

`nervus.library.instantiate(library: str | Path, component: str, base_dir: str | Path | None = None) -> Any`

A new linked subsystem: a copy of ``component`` from ``library``.

### linked_subsystems

`nervus.library.linked_subsystems(diagram: Diagram) -> list[tuple[str, Any]]`

(path, block) of every linked subsystem in the model (not looking inside linked ones).

### load_library

`nervus.library.load_library(path: str | Path) -> Diagram`

Load a library file (cached until the file changes).

### locked_by

`nervus.library.locked_by(diagram: Diagram | None) -> Any`

The linked subsystem or Model Reference that ``diagram`` is part of (its contents come from a library or a model file), or ``None``.

### refresh_links

`nervus.library.refresh_links(diagram: Diagram, base_dir: str | Path | None = None) -> list[str]`

Update every linked subsystem from its library. Returns warnings (e.g. a missing library), in which case the copy stored in the model is kept.

### save_to_library

`nervus.library.save_to_library(subsystem: Any, library: str | Path, name: str | None = None) -> Path`

Add ``subsystem`` to ``library`` as component ``name`` (default: its name), replacing a component with the same name. Creates the library file if needed. Returns the library path.

## nervus.interface

*The interface of a component: its ports, rates and parameters.* The interface of a component: what goes in, what comes out, at which rates, and which parameters it has, so a work group can agree on it (and review it) before the inside is built.

### Interface

`nervus.interface.Interface(name: str, inputs: list[Port] = <factory>, outputs: list[Port] = <factory>, parameters: list[Parameter] = <factory>, rates: list[str] = <factory>, tasks: list[tuple[str, str]] = <factory>, problem: str = '') -> None`

Interface(name: 'str', inputs: 'list[Port]' = <factory>, outputs: 'list[Port]' = <factory>, parameters: 'list[Parameter]' = <factory>, rates: 'list[str]' = <factory>, tasks: 'list[tuple[str, str]]' = <factory>, problem: 'str' = '')

- `markdown`

### Parameter

`nervus.interface.Parameter(name: str, value: str, unit: str, data_type: str, calibratable: bool, description: str) -> None`

Parameter(name: 'str', value: 'str', unit: 'str', data_type: 'str', calibratable: 'bool', description: 'str')

### Port

`nervus.interface.Port(port: int, name: str, width: str, data_type: str, rate: str, signal: str = '', unit: str = '', range: str = '', description: str = '') -> None`

Port(port: 'int', name: 'str', width: 'str', data_type: 'str', rate: 'str', signal: 'str' = '', unit: 'str' = '', range: 'str' = '', description: 'str' = '')

### UNKNOWN

`nervus.interface.UNKNOWN`: str

### interface

`nervus.interface.interface(target: Diagram | Block) -> Interface`

The interface of a model, a subsystem or a Model Reference.

## nervus.profiler

*The time of each block in a run.* Where a simulation spends its time: the time in each block and in each subsystem.

### BlockTime

`nervus.profiler.BlockTime(path: str, label: str, seconds: float, calls: int) -> None`

BlockTime(path: 'str', label: 'str', seconds: 'float', calls: 'int')

- `microseconds_per_call`

### Profile

`nervus.profiler.Profile(total_seconds: float, blocks: list[BlockTime] = <factory>) -> None`

Profile(total_seconds: 'float', blocks: 'list[BlockTime]' = <factory>)

- `block_seconds`
- `engine_seconds`: The time outside the blocks: the solver, logging, passing signals.
- `share`: *seconds* as a fraction of the whole run.
- `subsystems`: The time of each subsystem (the blocks inside it, at every depth), the slowest first.
- `table`: The slowest blocks as text.

### Profiler

`nervus.profiler.Profiler(model: CompiledModel) -> None`

Times the blocks of a compiled model while it runs (``with Profiler(model) as p: simulate(model)``).

- `result`
- `start`
- `stop`

### TYPE_CHECKING

`nervus.profiler.TYPE_CHECKING`: bool

### profile

`nervus.profiler.profile(diagram: Diagram, **simulate_args: Any) -> tuple[SimResult, Profile]`

Simulate *diagram* (with :func:`nervus.simulate`'s arguments) and measure where the time goes. The run is a normal one: an accelerated run is compiled C, with no blocks to time.

## nervus.templates

*Model templates to start from.* Model templates: a model to start from instead of an empty page (**File ▸ New from Template**).

### CHART

`nervus.templates.CHART`: str

### TEMPLATES

`nervus.templates.TEMPLATES`: list

### Template

`nervus.templates.Template(key: str, title: str, description: str, build: Callable[[], Diagram]) -> None`

Template(key: 'str', title: 'str', description: 'str', build: 'Callable[[], Diagram]')

### closed_loop

`nervus.templates.closed_loop() -> Diagram`

A discrete PID controller on a first-order plant with a dead time, the gains in the workspace.

### ecu_tasks

`nervus.templates.ecu_tasks() -> Diagram`

An ECU subsystem with a 10 ms and a 100 ms task, its calibration parameters in the workspace, driven by test signals. Generate C code for the subsystem *ecu*.

### new_from_template

`nervus.templates.new_from_template(key: str) -> Diagram`

A new model from a built-in template (*key*: one of :data:`TEMPLATES`).

### state_machine

`nervus.templates.state_machine() -> Diagram`

A State Chart (a fan switched by a temperature, with hysteresis) running every 10 ms; double-click it to edit its states and transitions.

### test_harness

`nervus.templates.test_harness() -> Diagram`

A component (a subsystem) between In and Out blocks, with test cases that drive the inputs and check the outputs: put your component inside, then Run All Tests (Test Manager).

### user_templates

`nervus.templates.user_templates(folder: str | Path) -> list[Path]`

The model files in a templates folder, by name.

## nervus.trace

*Tracing a signal through subsystems, Goto/From, buses and data stores.* Tracing a signal: where the signal on a line comes from and where it goes, through the blocks that only pass it on (the ports of subsystems, Goto and From, buses and data stores).

### End

`nervus.trace.End(path: str, port: int) -> None`

An end of the traced signal: a block's output (a source) or input (a destination), 0-based.

### Trace

`nervus.trace.Trace(sources: list[End] = <factory>, destinations: list[End] = <factory>, lines: list[Connection] = <factory>, through: list[str] = <factory>) -> None`

Trace(sources: 'list[End]' = <factory>, destinations: 'list[End]' = <factory>, lines: 'list[Connection]' = <factory>, through: 'list[str]' = <factory>)

- `blocks`: Every block on the way, the ends included.
- `has_line`
- `summary`

### block_path

`nervus.trace.block_path(block: Block) -> str`

The full path of a block (``"controller/pid"``), as in simulation results.

### trace_signal

`nervus.trace.trace_signal(line: Connection) -> Trace`

Trace the signal on *line* (a line of the model or of a subsystem in it).

## nervus.codegen

*C code generation.* C code generation for discrete-time models and subsystems, with software-in-the-loop testing.

### BlockCode

`nervus.codegen.BlockCode(outputs: list[str] = <factory>, update: list[str] = <factory>) -> None`

BlockCode(outputs: 'list[str]' = <factory>, update: 'list[str]' = <factory>)

### CodegenError

`nervus.codegen.CodegenError`

The model (or a block in it) cannot be turned into C code.

### Emitter

`nervus.codegen.Emitter(gen: CGenerator, index: int) -> None`

Helper handed to each block's code template.

- `at`: Element ``ix`` of a parameter array as a physical real_T value (scaled for fixed-point storage).
- `each`
- `named_param`: A workspace (or mask) variable used by name inside a block (e.g. a chart ``param``): a shared calibration field named after the variable, or a per-instance field for a mask parameter. Returns the C expression of its (physical) value.
- `p`: Element ``ix`` of a parameter (or the scalar), with scalar expansion.
- `param`: A parameter field; returns the C expression of the array. Read its elements with :meth:`at`.
- `period`
- `state`
- `u`
- `u_var`
- `w`
- `y`

### GeneratedCode

`nervus.codegen.GeneratedCode(name: str, files: dict[str, str], base_period: float, rates: list[float], inputs: list[tuple[str, int]], outputs: list[tuple[str, int]], params: dict[str, list[float]], model: CompiledModel, tasks: list[str] = <factory>, tunables: list[tuple[str, int, list[float], str, str]] = <factory>, integer_only: bool = False, extra_sources: list[str] = <factory>, io_types: dict[str, DataType] = <factory>) -> None`

GeneratedCode(name: 'str', files: 'dict[str, str]', base_period: 'float', rates: 'list[float]', inputs: 'list[tuple[str, int]]', outputs: 'list[tuple[str, int]]', params: 'dict[str, list[float]]', model: 'CompiledModel', tasks: 'list[str]' = <factory>, tunables: 'list[tuple[str, int, list[float], str, str]]' = <factory>, integer_only: 'bool' = False, extra_sources: 'list[str]' = <factory>, io_types: 'dict[str, DataType]' = <factory>)

- `c_files`: The files that belong in the ECU project (no SIL accessors, examples or report).
- `write`

### TEMPLATES

`nervus.codegen.TEMPLATES`: dict

### c_identifier

`nervus.codegen.c_identifier(name: str) -> str`

Turn a block path like ``ECU/throttle pi`` into a valid C identifier ``ECU_throttle_pi``. A name that C keeps for itself (``switch``, ``double``, ``NAN``, ``_Reserved``) gets a trailing or leading mark.

### generate_c

`nervus.codegen.generate_c(target: Diagram | Block, name: str | None = None, tasks: bool = False, integer_only: bool = False) -> GeneratedCode`

Generate C code for a model, or for a subsystem of a model.

### template

`nervus.codegen.template(*type_ids: str) -> Callable[[Template], Template]`

Register a C code template for one or more block types (also usable for custom blocks).

## nervus.circuit

*Electric circuits.* Circuit analyses in the spirit of SPICE: DC operating point and DC sweep.

### DcSweep

`nervus.circuit.DcSweep(values: Array, signals: dict[str, Array]) -> None`

DcSweep(values: 'Array', signals: 'dict[str, Array]')

### OperatingPointResult

`nervus.circuit.OperatingPointResult(nodes: dict[str, float] = <factory>, signals: dict[str, float] = <factory>, residual: float = 0.0) -> None`

Node voltages (and other across values) of every physical network at the steady state.

- `table`

### dc_sweep

`nervus.circuit.dc_sweep(diagram: Diagram, block: str, param: str, values: Sequence[float], measure: Sequence[str]) -> DcSweep`

Operating points while a parameter of one block (e.g. the voltage *V* of a source) steps through ``values``; ``measure`` names sensor signals or nodes. Like SPICE's ``.dc``. Each point is an independent operating point (the model is compiled again, so the Newton iteration does not start from the previous point): a circuit with several stable states (a latch, a Schmitt trigger) shows one of them, not a hysteresis loop.

### operating_point

`nervus.circuit.operating_point(diagram: Diagram, x_guess: Array | None = None) -> OperatingPointResult`

The DC operating point: the steady state where no state changes (capacitors carry no current, inductors have no voltage). Like SPICE's ``.op``.

## nervus.spice

*SPICE netlists.* Read and write SPICE netlists (``.cir``, ``.net``, ``.sp``), e.g. circuits exported from LTspice.

### SUFFIXES

`nervus.spice.SUFFIXES`: dict

### format_number

`nervus.spice.format_number(v: float) -> str`

The shortest SPICE spelling of ``v`` (``4.7k``, ``10u``).

### parse_number

`nervus.spice.parse_number(text: str, params: dict[str, float] | None = None) -> float`

A SPICE number: ``4.7k`` -> 4700, ``10uF`` -> 1e-5, ``1meg`` -> 1e6; ``{R1}`` -> a ``.param``.

### read_netlist

`nervus.spice.read_netlist(source: str | Path, name: str | None = None) -> Diagram`

Build a Nervus model from a SPICE netlist (a file path, or the netlist text itself).

### write_netlist

`nervus.spice.write_netlist(diagram: Diagram, path: str | Path | None = None) -> str`

The top level of ``diagram`` as a SPICE netlist (and written to ``path`` if given). Components without a SPICE equivalent (motors, batteries, switches, signal blocks) are listed as comments.

## nervus.cycles

*Drive cycles.* Standard drive cycles: the speed-over-time profiles of type approval tests.

### CYCLES

`nervus.cycles.CYCLES`: dict

### DATA

`nervus.cycles.DATA`: PosixPath

### ECE15

`nervus.cycles.ECE15`: list

### cycle_stats

`nervus.cycles.cycle_stats(name: str) -> dict[str, float]`

Duration, distance, maximum and average speed, and the share of standstill.

## nervus.obd

*OBD-II: adapters, the standard values, recording.* OBD-II: read live data from a car through its diagnostic port (read-only).

### ALL_BY_NUMBER

`nervus.obd.ALL_BY_NUMBER`: dict

### BY_NUMBER

`nervus.obd.BY_NUMBER`: dict

### DTC_LETTERS

`nervus.obd.DTC_LETTERS`: str

### Diagnosis

`nervus.obd.Diagnosis(readiness: Readiness | None, codes: dict[str, list[str]], freeze_code: str | None, freeze: dict[str, float], vin: str | None, ecus: dict[int, str] = <factory>, codes_by_ecu: dict[int, dict[str, list[str]]] = <factory>, tests: list[TestResult] = <factory>, o2_tests: list[O2Test] = <factory>) -> None`

What a scan of the car found: readiness, trouble codes, the freeze frame and the VIN.

### ECU_NAMES

`nervus.obd.ECU_NAMES`: dict

### Elm327

`nervus.obd.Elm327(transport: Transport) -> None`

Minimal ELM327 client: initialise, ask which PIDs the car supports, and read PIDs.

- `clear_codes`: Clear the stored and pending codes and the freeze frame (mode 04), of every emissions ECU. This also resets the readiness monitors: the car is *not ready* for an inspection until it has been driven enough (often several days). Permanent codes stay until the car itself finds the fault gone. True if the car confirmed it.
- `close`
- `command`: Send one command and return its reply. *expect* is the start of the right reply (``410C`` for ``010C``): after a reply that timed out, its late rest can come before this command's reply, and is then skipped.
- `ecus`: The ECUs that answer OBD-II requests, by the identifier they answer from (0x7E8 the engine, 0x7E9 the gearbox, …), with a name.
- `freeze_frame`: The value of ``pid`` stored when the first trouble code was set (mode 02).
- `freeze_frame_code`: The trouble code that stored the freeze frame (mode 02 PID 02), or None.
- `initialize`
- `monitor_tests`: The on-board monitoring test results (mode 06, CAN cars): every test the engine ran, with its limits and whether it passed (misfire counts per cylinder among them).
- `o2_tests`: The oxygen sensor test results (mode 05) of a car before CAN (about 1996-2007): threshold voltages and switch times of each sensor. CAN cars give these in mode 06 instead (an empty list here).
- `raw_answers`: What the adapter answers to each standard PID asked alone (every one the car reports, by default), as text: to see what a car really sends when a value looks wrong. Only mode 01, the live values, is asked: nothing that names the car (its VIN is mode 09) is in it.
- `read`
- `read_custom`: A manufacturer PID (mode 22 or 21, see :mod:`nervus.obd_custom`), from the ECU at its header.
- `read_identifier`: The data bytes of a manufacturer identifier (service 22: two bytes, 21: one), from the ECU at *header*; None if it does not answer or says no. Only these read services are sent.
- `read_many`: Several PIDs, up to six per request: CAN cars (ISO 15765-4) answer ``010C0D05`` with every value in one reply, so a sweep over many values is several times faster than one request per value. If the car does not answer such requests (older protocols answer only the first PID), every later call asks one PID at a time.
- `readiness`: The warning lamp, the number of codes and the emission monitors (mode 01 PID 01).
- `trouble_codes`: Diagnostic trouble codes: ``stored`` (mode 03, these light the MIL), ``pending`` (07, seen once but not confirmed) or ``permanent`` (0A, cannot be cleared by a tool); of every ECU, or of the one answering from *ecu* (0x7E9: the gearbox).
- `vin`

### FREEZE_PIDS

`nervus.obd.FREEZE_PIDS`: tuple

### MONITORS

`nervus.obd.MONITORS`: dict

### O2Test

`nervus.obd.O2Test(sensor: int, tid: int, what: str, value: float, unit: str) -> None`

O2Test(sensor: 'int', tid: 'int', what: 'str', value: 'float', unit: 'str')

### O2_SENSORS

`nervus.obd.O2_SENSORS`: dict

### O2_TESTS

`nervus.obd.O2_TESTS`: dict

### ObdClient

`nervus.obd.ObdClient(*args, **kwargs)`

What :func:`record` needs: :class:`Elm327` or :class:`nervus.obd_can.CanObd`.

- `read`

### ObdError

`nervus.obd.ObdError`

Common base class for all non-exit exceptions.

### PIDS

`nervus.obd.PIDS`: dict

### Pid

`nervus.obd.Pid(pid: int, name: str, description: str, unit: str, n_bytes: int, decode: Callable[[bytes], float], scale: float = 1.0, offset: float = 0.0, start: int = 0, width: int = 0, bit: int = -1) -> None`

Pid(pid: 'int', name: 'str', description: 'str', unit: 'str', n_bytes: 'int', decode: 'Callable[[bytes], float]', scale: 'float' = 1.0, offset: 'float' = 0.0, start: 'int' = 0, width: 'int' = 0, bit: 'int' = -1)

- `encode`: The data bytes for ``value`` (rounded, limited to what the bytes can hold): for a simulated ECU. A part of a PID with several values fills its own bytes (the others are 0), and its bit of the sensor-support byte at the start.
- `request`
- `value`: This value in the data bytes of its PID's answer; None if they do not hold it (too short, or the support byte says the car has no such sensor). See :func:`part_values`.

### RecordingInterruptedError

`nervus.obd.RecordingInterruptedError`

The link to the car failed during a recording; ``result`` holds what was recorded until then.

### SLOW_EVERY

`nervus.obd.SLOW_EVERY`: int

### SLOW_PIDS

`nervus.obd.SLOW_PIDS`: frozenset

### STANDARD_PIDS

`nervus.obd.STANDARD_PIDS`: tuple

### SerialTransport

`nervus.obd.SerialTransport(port: str, baudrate: int = 38400, timeout: float = 5.0) -> None`

A serial port (USB or Bluetooth SPP) to an ELM327; needs ``pyserial`` (``uv sync --all-extras``).

- `close`
- `discard`
- `read_until`
- `write`

### TYPE_CHECKING

`nervus.obd.TYPE_CHECKING`: bool

### TestResult

`nervus.obd.TestResult(mid: int, tid: int, uas: int, value: int, lo: int, hi: int) -> None`

One on-board test (mode 06): its raw value and limits (the unit and scaling are the *uas* id's).

- `name`
- `passed`

### Transport

`nervus.obd.Transport(*args, **kwargs)`

Base class for protocol classes.

- `read_until`
- `write`

### VIN_CHARACTERS

`nervus.obd.VIN_CHARACTERS`: frozenset

### answer_data

`nervus.obd.answer_data(text: str, mode: int, pid: int) -> bytes | None`

The data bytes of the answer to one PID, also when it is a CAN multi-frame message (an exhaust temperature's 9 bytes come in two frames); None for ``NO DATA``.

### decode_dtc

`nervus.obd.decode_dtc(two_bytes: bytes) -> str`

``b"3"`` -> ``"P0133"`` (SAE J2012: 2 bits letter, 2 bits digit, 3 hex digits).

### describe_dtc

`nervus.obd.describe_dtc(code: str) -> str`

The meaning of a trouble code (see :func:`nervus.dtc.describe`).

### diagnose

`nervus.obd.diagnose(client: Any) -> Diagnosis`

Read the readiness monitors, the trouble codes, the freeze frame and the VIN (only read requests).

### monitor_name

`nervus.obd.monitor_name(mid: int) -> str`



### parse_dtcs

`nervus.obd.parse_dtcs(text: str, mode: int = 3) -> list[str]`

Trouble codes in a reply to mode 03 (stored), 07 (pending) or 0A (permanent).

### parse_response

`nervus.obd.parse_response(text: str, mode: int, pid: int) -> bytes | None`

Data bytes of an ELM327 reply such as ``"41 0C 1A F8"`` (``None`` for ``NO DATA``).

### parse_tests

`nervus.obd.parse_tests(body: bytes) -> list[TestResult]`

The test records after ``46`` in a mode 06 answer: MID, TID, unit id, value, minimum, maximum.

### parse_vin

`nervus.obd.parse_vin(text: str) -> str | None`

The 17-character vehicle identification number in a reply to mode 09 PID 02.

### part_values

`nervus.obd.part_values(number: int, data: bytes) -> dict[str, float | None]`

The values of a PID of several (boost, exhaust temperatures …) in the data bytes of its answer, by name.

### record

`nervus.obd.record(elm: ObdClient, pids: Sequence[str], duration: float, interval: float = 0.0, clock: Callable[[], float] = <built-in function monotonic>, sleep: Callable[[float], None] = <built-in function sleep>, on_sample: Callable[[float, dict[str, float]], None] | None = None, should_stop: Callable[[], bool] | None = None, trigger: Trigger | None = None, custom: Sequence[CustomPid] = (), every: dict[str, int] | None = None, stream: str | Path | None = None, reconnect: Callable[[], ObdClient] | None = None, reconnect_for: float = 60.0, on_status: Callable[[str], None] | None = None, extra: Callable[[], dict[str, float]] | None = None, extra_units: dict[str, str] | None = None) -> SimResult`

Poll ``pids`` (names from :data:`PIDS`, or of the manufacturer PIDs in *custom*) for ``duration`` seconds into a result.

### supported_from_bitmask

`nervus.obd.supported_from_bitmask(base: int, data: bytes) -> set[int]`

PIDs announced as supported by a reply to PID 0x00, 0x20, 0x40, ... (4 bytes, MSB first).

### vin_from_bytes

`nervus.obd.vin_from_bytes(data: bytes) -> str | None`

The VIN in the data bytes of a mode 09 PID 02 reply after the header (fill bytes are dropped).

## nervus.obd_custom

*Manufacturer PIDs (.nervpid files).* Manufacturer PIDs: values a car's ECUs give beyond the standard OBD-II list (mode 22 and 21).

### CustomPid

`nervus.obd_custom.CustomPid(name: str, mode: int, pid: int, formula: str, unit: str = '', header: str = '', lo: float = 0.0, hi: float = 100.0, description: str = '') -> None`

One manufacturer (or any) PID: request ``mode`` + ``pid`` to the ECU at ``header``, value = ``formula``.

- `decode`: The value from the answer's data bytes (after the reply prefix); NaN if the formula needs more bytes.
- `from_dict`
- `pid_bytes`
- `reply_prefix`: The first bytes of a positive answer: ``62 13 10``.
- `request`: The request as the adapter sends it: ``221310``.
- `to_dict`

### MODES

`nervus.obd_custom.MODES`: tuple

### SUFFIX

`nervus.obd_custom.SUFFIX`: str

### byte_name

`nervus.obd_custom.byte_name(index: int) -> str`

The name of data byte *index* in a formula: 0 → ``A``, 26 → ``AA``, 52 → ``BA`` (see :func:`_byte_index`).

### bytes_needed

`nervus.obd_custom.bytes_needed(formula: str) -> int`

How many data bytes a formula reads (the highest byte name it uses, plus one).

### compile_formula

`nervus.obd_custom.compile_formula(formula: str) -> Callable[[bytes], float]`

A function of the data bytes for a formula such as ``(A*256+B)/10``. Raises ValueError if it is not one (only numbers, byte names, operators and the functions listed in the module docs are allowed).

### export_torque_csv

`nervus.obd_custom.export_torque_csv(pids: Iterable[CustomPid], path: str | Path) -> Path`

The PIDs as a Torque custom PID file (to load them in the app on a phone, too).

### import_torque_csv

`nervus.obd_custom.import_torque_csv(path: str | Path) -> list[CustomPid]`

The PIDs of a Torque custom PID file (``Name,ShortName,ModeAndPID,Equation,Min Value,Max Value,Units, Header``); the same columns are what many shared lists use. Lines that are not a mode 22, 21 or 01 PID are skipped; names are made unique.

### load_pids

`nervus.obd_custom.load_pids(path: str | Path) -> list[CustomPid]`

PIDs from a ``.nervpid`` file, or a Torque CSV file (by its suffix).

### parse_reply

`nervus.obd_custom.parse_reply(text: str, pid: CustomPid) -> bytes | None`

The data bytes after ``62 13 10`` in an adapter's reply (one frame or several, from any ECU that answered); None for no answer or a negative one (``7F 22 31``: not supported).

### save_pids

`nervus.obd_custom.save_pids(pids: Iterable[CustomPid], path: str | Path) -> Path`



## nervus.pid_discovery

*Finding a car's manufacturer PIDs.* Finding a car's manufacturer PIDs: which identifiers its ECUs answer, and what their bytes mean.

### Drive

`nervus.pid_discovery.Drive(frames: list[tuple[float, int, bool, bytes]] = <factory>, references: dict[str, tuple[np.ndarray, np.ndarray, str]] = <factory>, found: dict[int, Found] = <factory>) -> None`

Answers recorded over time (as frames: time, key, False, data) with the standard values beside them.

### ECUS

`nervus.pid_discovery.ECUS`: dict

### Found

`nervus.pid_discovery.Found(service: int, identifier: int, header: str, data: bytes) -> None`

An identifier an ECU answered, with the data bytes of its first answer.

- `key`: One number for the identifier, the service and the ECU (to sort answers by, as CAN identifiers are).
- `label`
- `request`

### MIN_R2

`nervus.pid_discovery.MIN_R2`: float

### RANGES

`nervus.pid_discovery.RANGES`: dict

### SERVICES

`nervus.pid_discovery.SERVICES`: dict

### Suggestion

`nervus.pid_discovery.Suggestion(found: Found, reference: str, unit: str, fit: Fit, steady: bool = False) -> None`

A field of an answer that follows a standard value: what it probably is, and its formula.

- `custom_pid`: The manufacturer PID this suggests.
- `describe`
- `field_text`: Which bytes: ``byte 1``, ``bytes 0-1 Motorola``.
- `formula`: The formula in the manufacturer-PID language: ``(A*256+B)*0.25-40``.

### changes

`nervus.pid_discovery.changes(drive: Drive, quiet: tuple[float, float], action: tuple[float, float]) -> list[tuple[Found, Candidate]]`

The bits that changed while you did something (*action*) but not while nothing happened (*quiet*): a gear, a switch, the A/C. Times are seconds from the start of the drive.

### match

`nervus.pid_discovery.match(drive: Drive, min_r2: float = 0.98) -> list[Suggestion]`

For each answer, the standard values one of its fields follows (R² at least *min_r2*), the best first. A reference that did not change during the drive (speed when parked) proves nothing and is skipped.

### record_drive

`nervus.pid_discovery.record_drive(client: Any, found: Sequence[Found], standard: Sequence[Any], duration: float, clock: Callable[[], float] = <built-in function monotonic>, sleep: Callable[[float], None] = <built-in function sleep>, interval: float = 0.0, should_stop: Callable[[], bool] | None = None, on_sweep: Callable[[float], None] | None = None, settle: int = 5, slow_every: int = 10) -> Drive`

Read every identifier in *found* and the standard PIDs (:class:`nervus.obd.Pid`) again and again for *duration* seconds (0: until *should_stop*); drive, idle, warm up, shift meanwhile, so the values change.

### scan

`nervus.pid_discovery.scan(client: Any, header: str = '7E0', service: int = 34, ranges: Iterable[tuple[int, int]] | None = None, progress: Callable[[float, int], None] | None = None, should_stop: Callable[[], bool] | None = None) -> list[Found]`

The identifiers the ECU at *header* answers with *service* (22 or 21) in *ranges* (default: the common ones, or every local identifier for 21). *progress(fraction, found so far)* hears about it.

## nervus.car_file

*Car profiles (.nervcar): PIDs, CAN messages and the car in one file.* A car profile in one file (``.nervcar``): everything known about one car (or one make, one truck).

### CarFile

`nervus.car_file.CarFile(name: str, make: str = '', model: str = '', years: str = '', engine: str = '', notes: str = '', pids: list[CustomPid] = <factory>, dbc: str = '', car: CarProfile = <factory>, sources: dict[str, str] = <factory>, path: Path | None = None) -> None`

CarFile(name: 'str', make: 'str' = '', model: 'str' = '', years: 'str' = '', engine: 'str' = '', notes: 'str' = '', pids: 'list[CustomPid]' = <factory>, dbc: 'str' = '', car: 'CarProfile' = <factory>, sources: 'dict[str, str]' = <factory>, path: 'Path | None' = None)

- `add_dbc`: Add the messages and signals of a DBC text (the Reverse tab's) to the profile's: new messages whole, new signals of known messages into them. Returns how many signals were added.
- `add_pids`: Add (or replace, by name) manufacturer PIDs; returns how many.
- `dbc_file`: The DBC text as a file to open with DBC tools (in a temporary folder); None if there is none.
- `from_dict`
- `load`
- `merge`: Add another profile's PIDs (by name, theirs win), and its DBC if this one has none.
- `save`
- `set_dbc`: The DBC file's text (from the CAN Monitor's Reverse tab or a file).
- `signals`: The CAN signals in the DBC text.
- `summary`
- `to_dict`

### FORMAT

`nervus.car_file.FORMAT`: str

### SUFFIX

`nervus.car_file.SUFFIX`: str

## nervus.car

*The car's fuel, engine size and mass: fuel and power estimates.* A car's profile (fuel, engine size, mass, tank, fuel price) and what it lets Nervus work out from OBD-II values: the fuel used when the car reports no fuel rate, from the air flow (MAF) or from the manifold pressure, engine speed and intake temperature (*speed-density*), as Torque does, and the power at the wheels from the speed::

### AFR

`nervus.car.AFR`: dict

### CarProfile

`nervus.car.CarProfile(name: str = 'My car', fuel: str = 'petrol', displacement: float = 1.6, volumetric_efficiency: float = 0.85, mass: float = 1400.0, tank: float = 50.0, price: float = 0.0, drag_area: float = 0.65, rolling: float = 0.012) -> None`

CarProfile(name: 'str' = 'My car', fuel: 'str' = 'petrol', displacement: 'float' = 1.6, volumetric_efficiency: 'float' = 0.85, mass: 'float' = 1400.0, tank: 'float' = 50.0, price: 'float' = 0.0, drag_area: 'float' = 0.65, rolling: 'float' = 0.012)

- `from_dict`
- `load`
- `save`
- `to_dict`

### DENSITY

`nervus.car.DENSITY`: dict

### R_AIR

`nervus.car.R_AIR`: float

### estimate_fuel

`nervus.car.estimate_fuel(values: dict[str, np.ndarray], car: CarProfile) -> tuple[np.ndarray | None, str]`

The fuel rate (L/h) of a recording by its OBD names (``maf``, or ``map``, ``rpm`` and ``intake_temp``; and ``lambda_cmd`` if read), and how it was found; None (and why) if it cannot be.

### estimate_power

`nervus.car.estimate_power(t: np.ndarray, speed_kmh: np.ndarray, car: CarProfile) -> np.ndarray`

The power at the wheels (kW) from the speed, with the car's mass, drag area and rolling resistance (see :func:`nervus.inspector_project.wheel_power`; on a level road, within some 10 %). Negative while braking.

### fuel_from_maf

`nervus.car.fuel_from_maf(maf_gs: np.ndarray, fuel: str = 'petrol', lambda_: np.ndarray | float = 1.0) -> np.ndarray`

The fuel rate (L/h) from the air flow (g/s) at the given lambda (1 for a petrol engine in closed loop).

### maf_from_map

`nervus.car.maf_from_map(map_kpa: np.ndarray, rpm: np.ndarray, intake_c: np.ndarray, displacement: float, volumetric_efficiency: float = 0.85) -> np.ndarray`

The air flow (g/s) of a four-stroke engine from the manifold pressure (kPa), engine speed (rpm) and intake temperature (°C): the air's density times the volume the cylinders draw in.

## nervus.obd_link

*Connections to OBD adapters (serial, Bluetooth LE, WiFi).* Wireless links to an ELM327 adapter: Bluetooth Low Energy and WiFi.

### BleDevice

`nervus.obd_link.BleDevice(name: str, address: str, rssi: int | None = None) -> None`

BleDevice(name: 'str', address: 'str', rssi: 'int | None' = None)

- `looks_like_obd`

### BleTransport

`nervus.obd_link.BleTransport(device: str, timeout: float = 5.0, scan_time: float = 5.0, client_factory: Callable[[Any], Any] | None = None) -> None`

An ELM327 over Bluetooth Low Energy. The commands are written to one characteristic and the replies come as notifications of another; bleak's asyncio runs in a thread of its own, so this looks like a serial port.

- `close`
- `discard`
- `read_until`
- `write`

### LinkError

`nervus.obd_link.LinkError`

The adapter could not be found or reached.

### MACOS_ACCESS_HELP

`nervus.obd_link.MACOS_ACCESS_HELP`: str

### OBD_NAMES

`nervus.obd_link.OBD_NAMES`: tuple

### TcpTransport

`nervus.obd_link.TcpTransport(host: str = '192.168.0.10', port: int = 35000, timeout: float = 5.0) -> None`

An ELM327 over WiFi (or any TCP connection: ``ser2net``, the simulated ECU's ``--tcp``).

- `close`
- `discard`: Drop input that is waiting (a reply that came after its time-out), so the next reply is the right one.
- `parse`: ``'192.168.0.10'``, ``'192.168.0.10:35000'`` or ``''`` (the usual address).
- `read_until`
- `write`

### WIFI_HOST

`nervus.obd_link.WIFI_HOST`: str

### WIFI_PORT

`nervus.obd_link.WIFI_PORT`: int

### check_bluetooth_access

`nervus.obd_link.check_bluetooth_access() -> None`

On macOS, find out in a separate process whether Bluetooth may be used: macOS ends a program that uses Bluetooth without permission at once (SIGABRT), which no error handling can catch. Raises :class:`LinkError` with what to do; the standalone application has the permission and is not checked.

### describe

`nervus.obd_link.describe(devices: Sequence[BleDevice]) -> str`



### open_transport

`nervus.obd_link.open_transport(port: str | None = None, ble: str | None = None, wifi: str | None = None) -> Any`

The link to an ELM327: a serial port, a Bluetooth LE device (name or address) or a WiFi address.

### pick_characteristics

`nervus.obd_link.pick_characteristics(services: Iterable[Any]) -> tuple[Any, Any]`

The characteristics to read from (notify) and write to, among a device's GATT *services* (bleak's, or anything with ``uuid`` and ``characteristics``, which have ``uuid`` and ``properties``).

### scan_ble

`nervus.obd_link.scan_ble(timeout: float = 5.0) -> list[BleDevice]`

Bluetooth LE devices nearby, OBD adapters first (by their names), then by signal strength.

## nervus.obd_can

*OBD-II over a CAN interface.* OBD-II over CAN (ISO 15765-4) with ``python-can``: no ELM327 needed.

### CanObd

`nervus.obd_can.CanObd(bus: Any = None, interface: str = 'socketcan', channel: str | None = None, bitrate: int = 500000, timeout: float = 1.0) -> None`

OBD-II client over CAN (ISO 15765-4, 11-bit, 500 kbit/s): the same reads as :class:`nervus.obd.Elm327`.

- `close`
- `freeze_frame`
- `freeze_frame_code`: The trouble code that stored the freeze frame (mode 02 PID 02), or None.
- `initialize`
- `read`
- `read_custom`: A manufacturer PID (see :mod:`nervus.obd_custom`), from the ECU at its header (11-bit only).
- `read_identifier`: The data bytes of a manufacturer identifier (service 22 or 21) from the ECU at *header* (11-bit).
- `readiness`: The warning lamp, the number of codes and the emission monitors (mode 01 PID 01).
- `request`: Send one OBD request (e.g. ``b"\x01\x0c"``) and return the engine ECU's reply bytes, or ``None``; with *to* (an ECU's request identifier, 0x7E0 … 0x7E7), to that ECU, which answers from *to* + 8. A late answer to an earlier request is never taken for this one: frames waiting on the bus are dropped first, and an answer must repeat the PID that was asked for (modes 01, 02 and 09).
- `trouble_codes`
- `vin`

### ECU_REQUEST_ID

`nervus.obd_can.ECU_REQUEST_ID`: int

### ECU_RESPONSE_ID

`nervus.obd_can.ECU_RESPONSE_ID`: int

### FUNCTIONAL_ID

`nervus.obd_can.FUNCTIONAL_ID`: int

### PAD

`nervus.obd_can.PAD`: int

### segment

`nervus.obd_can.segment(payload: bytes) -> list[bytes]`

ISO-TP frames (without padding) for ``payload``: one single frame, or a first frame and consecutive frames.

### serve_can

`nervus.obd_can.serve_can(sim: SimulatedEcu, interface: str = 'virtual', channel: str | None = None, bitrate: int = 500000, bus: Any = None) -> Callable[[], None]`

Answer OBD requests from 0x7DF / 0x7E0 on a CAN bus with ``sim``, from 0x7E8, in a background thread. Returns a function that stops serving.

## nervus.obd_sim

*A simulated car that answers OBD-II.* A simulated car ECU that answers OBD-II requests, so diagnostic tools can be tested without a car.

### ALL_BY_NUMBER

`nervus.obd_sim.ALL_BY_NUMBER`: dict

### BY_NUMBER

`nervus.obd_sim.BY_NUMBER`: dict

### CONFIRMED

`nervus.obd_sim.CONFIRMED`: int

### NOT_COMPLETED_SINCE_CLEAR

`nervus.obd_sim.NOT_COMPLETED_SINCE_CLEAR`: int

### PENDING

`nervus.obd_sim.PENDING`: int

### PIDS

`nervus.obd_sim.PIDS`: dict

### SimulatedEcu

`nervus.obd_sim.SimulatedEcu(values: Mapping[str, float] | None = None, dtcs: Mapping[str, int] | None = None, vin: str = 'NERVUS0SIMULATED0') -> None`

An engine ECU as seen through the OBD port. Thread-safe: a simulation can update it while a tool reads.

- `elm327`: The reply of an ELM327 adapter (without the ``>`` prompt) to one command line.
- `read_until`
- `request`: Answer one OBD request (service bytes without length or headers); ``None``: no answer (NO DATA).
- `update`
- `write`

### WARNING_INDICATOR

`nervus.obd_sim.WARNING_INDICATOR`: int

### ecu

`nervus.obd_sim.ecu(name: str = 'ecu') -> SimulatedEcu`

The simulated ECU named ``name`` (created on first use); OBD Responder blocks publish into it.

### encode_dtc

`nervus.obd_sim.encode_dtc(code: str) -> bytes`

``"P0133"`` -> ``b"\x01\x33"`` (the inverse of :func:`nervus.obd.decode_dtc`).

### serve_pty

`nervus.obd_sim.serve_pty(sim: SimulatedEcu) -> tuple[str, threading.Thread]`

Offer ``sim`` as an ELM327 on a pseudo-terminal (macOS/Linux). Returns the device path (give it to the OBD program as its serial port) and the serving thread (a daemon: it ends with the program).

### serve_tcp

`nervus.obd_sim.serve_tcp(sim: SimulatedEcu, port: int = 0, host: str = '127.0.0.1') -> tuple[int, Callable[[], None]]`

Offer ``sim`` as a WiFi ELM327 adapter: a TCP server on *port* (0: any free port). Returns the port and a function that stops the server. One client at a time, like a real adapter.

## nervus.can

*DBC files, packing and unpacking.* CAN messages: read DBC files and pack/unpack signals bit-exactly.

### CanMessage

`nervus.can.CanMessage(name: str, frame_id: int, length: int, signals: tuple[CanSignal, ...], comment: str = '', sender: str = '', cycle_time: float | None = None, is_fd: bool = False, is_extended: bool = False) -> None`

CanMessage(name: 'str', frame_id: 'int', length: 'int', signals: 'tuple[CanSignal, ...]', comment: 'str' = '', sender: 'str' = '', cycle_time: 'float | None' = None, is_fd: 'bool' = False, is_extended: 'bool' = False)

- `multiplexer`
- `signal`

### CanSignal

`nervus.can.CanSignal(name: str, start: int, length: int, little_endian: bool, signed: bool, factor: float, offset: float, minimum: float | None = None, maximum: float | None = None, unit: str = '', comment: str = '', mux_ids: tuple[int, ...] | None = None, is_multiplexer: bool = False, choices: tuple[tuple[int, str], ...] = (), initial: float = 0.0) -> None`

CanSignal(name: 'str', start: 'int', length: 'int', little_endian: 'bool', signed: 'bool', factor: 'float', offset: 'float', minimum: 'float | None' = None, maximum: 'float | None' = None, unit: 'str' = '', comment: 'str' = '', mux_ids: 'tuple[int, ...] | None' = None, is_multiplexer: 'bool' = False, choices: 'tuple[tuple[int, str], ...]' = (), initial: 'float' = 0.0)

- `bits`: DBC bit numbers (8·byte + bit) of the signal, from its LSB to its MSB.
- `label`: The value-table name of a raw value, or ''.
- `mask`
- `segments`: The signal as runs of bits inside single bytes: (byte, first bit in the byte, number of bits, position of the run in the raw value). Generated C code uses the same runs.

### FD_LENGTHS

`nervus.can.FD_LENGTHS`: tuple

### dbc_text

`nervus.can.dbc_text(messages: Iterable[CanMessage], node: str = 'ECU') -> str`

Messages as a DBC file: their signals (with multiplexing, units, limits and value tables), comments and cycle times. :func:`load_dbc` reads it back the same.

### dbc_variables

`nervus.can.dbc_variables(path: str | Path, signals: bool = True, value_tables: bool = True) -> list[Any]`

Workspace variables from a DBC file:

### load_dbc

`nervus.can.load_dbc(path: str | Path) -> dict[str, CanMessage]`

Messages of a DBC file, by name (also CAN FD frames and multiplexed signals).

### pack

`nervus.can.pack(message: CanMessage, values: dict[str, float]) -> Array`

The frame's data bytes (as floats 0..255) with the given physical signal values (missing signals: their initial value). Multiplexed signals are only written when the multiplexer value selects them.

### present

`nervus.can.present(sig: CanSignal, mux_value: int | None) -> bool`

Whether a signal is in the frame for this multiplexer value (always for plain signals).

### raw_value

`nervus.can.raw_value(sig: CanSignal, value: float) -> int`

The raw integer for a physical value: rounded (half away from zero) and saturated to the bit field.

### unpack

`nervus.can.unpack(sig: CanSignal, data: Array) -> float`

Physical value of ``sig`` from the frame's data bytes.

### unpack_raw

`nervus.can.unpack_raw(sig: CanSignal, data: Array) -> int`

The raw (unsigned bit field) value of ``sig``, e.g. for its value table.

### write_dbc

`nervus.can.write_dbc(messages: Iterable[CanMessage], path: str | Path, node: str = 'ECU') -> Path`



## nervus.canbus

*Simulated CAN buses.* A simulated CAN bus: arbitration, bit timing, bus load, fault injection and a frame trace.

### CanBus

`nervus.canbus.CanBus(name: str, bitrate: float = 500000.0, data_bitrate: float = 2000000.0, trace: list[Frame] = <factory>, hardware: Any = None, _queue: list[_Pending] = <factory>, _seq: int = 0, _busy_until: float = 0.0, _last_t: float = -1.0, _delivered: dict[int, list[Frame]] = <factory>, _faults: dict[int, dict[str, Any]] = <factory>) -> None`

CanBus(name: 'str', bitrate: 'float' = 500000.0, data_bitrate: 'float' = 2000000.0, trace: 'list[Frame]' = <factory>, hardware: 'Any' = None, _queue: 'list[_Pending]' = <factory>, _seq: 'int' = 0, _busy_until: 'float' = 0.0, _last_t: 'float' = -1.0, _delivered: 'dict[int, list[Frame]]' = <factory>, _faults: 'dict[int, dict[str, Any]]' = <factory>)

- `connect_hardware`: Back the bus with a real CAN interface through python-can (``socketcan``, ``pcan``, ``kvaser``, ``vector``, ``virtual``, ...).
- `delivered_between`: Frames completely received in (t0, t1], in order (for gateways).
- `disconnect_hardware`
- `latency`: For each frame of ``can_id``: the time from being queued until it was received.
- `load`: Share of the time between ``t0`` and ``t1`` the bus was busy (0..1).
- `receive`: The latest frame with ``can_id`` completely received by time ``t``.
- `reset`
- `send`: Queue a frame at time ``t`` (from a CAN Transmit block). *extended*: a 29-bit identifier (by default for identifiers above 0x7FF).
- `set_fault`: Inject a fault for one identifier: ``drop`` (probability 0..1 of losing a frame), ``delay`` (extra seconds before the frame is queued), ``off`` (True: the sender is bus-off and sends nothing), ``corrupt`` (probability 0..1 that a data bit is flipped: a fault that the CAN CRC does not catch, e.g. in a gateway's memory or the sender's software, but an E2E check does).
- `write_asc`: The trace as a Vector ASC log (readable by CANalyzer, CANoe, python-can, SavvyCAN, ...).
- `write_blf`: The trace as a Vector BLF binary log (needs python-can).

### Frame

`nervus.canbus.Frame(can_id: int, data: bytes, queued: float, start: float, end: float, sender: str = '', lost: bool = False, fd: bool = False, extended: bool = False) -> None`

A frame on the bus: when the sender queued it, when it went on the wire and when it was received.

### bus

`nervus.canbus.bus(name: str = 'can0') -> CanBus`

The simulated bus called ``name`` (created on first use).

### crc15

`nervus.canbus.crc15(bits: list[int]) -> int`

The CAN CRC-15 (polynomial 0x4599) of a bit sequence.

### crc8_j1850

`nervus.canbus.crc8_j1850(data: bytes, crc: int = 255) -> int`

CRC-8 SAE J1850 (polynomial 0x1D), the CRC of AUTOSAR E2E profile 1, before the final XOR.

### default_settings

`nervus.canbus.default_settings() -> None`

Every bus back to its default bit rates, as a simulation starts: the model's CAN Bus Setup blocks then set its own. (A real interface stays connected.)

### e2e_crc

`nervus.canbus.e2e_crc(data: bytes, data_id: int, crc_byte: int = 0) -> int`

The E2E CRC of a frame: over the 16-bit data ID (low byte first) and every byte except the CRC byte.

### fd_frame_time

`nervus.canbus.fd_frame_time(can_id: int, data: bytes, bitrate: float, data_bitrate: float) -> float`

Duration [s] of a CAN FD frame with bit-rate switching: the arbitration (identifier) and the end of frame at the nominal *bitrate*, the control field, data and CRC at *data_bitrate*. Stuff bits are counted in the identifier and data, plus the fixed stuff bits of the CRC field.

### frame_bits

`nervus.canbus.frame_bits(can_id: int, data: bytes, extended: bool | None = None) -> int`

Number of bits of a data frame on the wire, including stuff bits and the 3-bit inter-frame space: a standard (11-bit) frame, or an extended (29-bit) one (*extended*; by default for identifiers above 0x7FF).

## nervus.can_monitor

*Monitoring, recording and replaying a real bus.* A CAN bus monitor: what is on a real bus, frame by frame and per identifier, decoded with a DBC file.

### BusMonitor

`nervus.can_monitor.BusMonitor(dbc: Mapping[str, CanMessage] | None = None, bitrate: int = 500000, trace_size: int = 5000) -> None`

The state of a bus from the frames it carried (thread-safe: a reader thread can feed it).

- `clear`
- `decode`: The DBC signals of a frame: name → (value, unit, value-table text).
- `feed`: One frame (or an error frame) seen on the bus at time *t* (seconds).
- `load`: The bus load over the last second, 0 … 1 (an estimate: bit stuffing is not counted).
- `rate`: Frames per second over the last second.
- `rows`: The identifiers seen, in order (standard ones first), those *keep* accepts.
- `set_dbc`: Decode with these messages (by identifier); signals named ``Message.Signal`` where a name repeats.
- `signal_name`
- `signals`: Every DBC signal (name, unit), for choosing what to plot.
- `watch`: Keep a history of these signals (for plots); others keep only their latest value.

### ErrorState

`nervus.can_monitor.ErrorState(state: str = 'active', tx: int | None = None, rx: int | None = None, last: str = '') -> None`

The controller's error state, as error frames report it (SocketCAN, and interfaces that send the same).

- `text`

### FrameStats

`nervus.can_monitor.FrameStats(can_id: int, extended: bool, name: str = '', count: int = 0, first: float = 0.0, last: float = 0.0, data: bytes = b'', changed: list[float] = <factory>, cycle: float | None = None, direction: str = 'rx') -> None`

One identifier on the bus.

- `label`

### HISTORY

`nervus.can_monitor.HISTORY`: int

### IsoTp

`nervus.can_monitor.IsoTp() -> None`

Joins diagnostic messages split over several CAN frames (ISO 15765-2), per identifier.

- `feed`: (what the frame is, the whole message when it is complete).

### RECORD_SUFFIXES

`nervus.can_monitor.RECORD_SUFFIXES`: tuple

### SERVICES

`nervus.can_monitor.SERVICES`: dict

### TRACE

`nervus.can_monitor.TRACE`: int

### Transmit

`nervus.can_monitor.Transmit(can_id: int, data: bytes, extended: bool = False, period: float = 0.0, message: str = '', values: dict[str, float] = <factory>) -> None`

A frame to send: once, or every *period* seconds.

- `frame`

### bus_state

`nervus.can_monitor.bus_state(bus: Any) -> str | None`

The state the interface reports (``active``, ``passive`` or ``bus off``), or None if it cannot.

### describe_frame

`nervus.can_monitor.describe_frame(can_id: int, data: bytes, isotp: IsoTp) -> str`

The meaning of a diagnostic frame (OBD-II, UDS, KWP2000 on 7DF and 7E0-7EF), or ''.

### describe_payload

`nervus.can_monitor.describe_payload(payload: bytes) -> str`

A diagnostic message's meaning: ``read data F190 (VIN)``, ``answer: engine speed = 2000 rpm``.

### frame_bits

`nervus.can_monitor.frame_bits(n_bytes: int, extended: bool) -> int`

The bits of a classic CAN frame on the wire without bit stuffing (for the bus load estimate).

### parse_data

`nervus.can_monitor.parse_data(text: str) -> bytes`

Data bytes written as hex: ``01 02 0A``, ``01020A`` or ``01-02-0A`` (at most 64, CAN FD).

### parse_filter

`nervus.can_monitor.parse_filter(text: str) -> Callable[[int], bool]`

A filter of identifiers: ``7E8-7EF, 100, 18DAF1*`` shows those; ``!200`` or ``!300-3FF`` hides those; empty shows everything. Hex, as the identifiers are shown.

### read_error_frame

`nervus.can_monitor.read_error_frame(can_id: int, data: bytes, state: ErrorState | None = None) -> ErrorState`

The error state after an error frame: the class bits of its identifier, the controller's state in byte 1 and the counters in bytes 6 and 7 (the SocketCAN layout).

### replay

`nervus.can_monitor.replay(bus: Any, path: str | Path, stop: threading.Event, speed: float = 1.0, on_frame: Callable[[Any], None] | None = None) -> int`

Send the frames of a log (BLF, ASC, TRC, candump .log, python-can CSV) onto *bus* with their timing (*speed* × real time) until the end or *stop*. Returns the number of frames sent.

## nervus.can_elm

*An OBD adapter as a CAN listener.* An ELM327 (or OBDLink) adapter as a CAN bus listener: its *monitor all* mode (``AT MA``) prints every frame on the car's OBD-port CAN, so the CAN Monitor and the Reverse tab work with the adapter a car owner already has::

### CAN_PROTOCOLS

`nervus.can_elm.CAN_PROTOCOLS`: dict

### ElmBus

`nervus.can_elm.ElmBus(transport: Any, bitrate: int | None = 500000, extended: bool = False, filter_id: int | None = None, mask: int | None = None, ask: Sequence[int] = (), ask_every: float = 1.0, **kwargs: Any) -> None`

A python-can bus (receive only) on an ELM327's monitor mode (see the module docs).

- `detect`: The car's CAN bit rate and identifier length: the adapter searches its protocols with one OBD request (``0100``, which every scan tool sends) and says which answered (``AT DPN``).
- `send`: Transmit a message to the CAN bus.
- `shutdown`: Called to carry out any interface specific cleanup required in shutting down a bus.

### PROTOCOLS

`nervus.can_elm.PROTOCOLS`: dict

### parse_line

`nervus.can_elm.parse_line(line: str) -> tuple[int, bool, bytes] | None`

A frame from a monitor line such as ``7E8 03 41 0D 32 00 00 00 00`` (spaces optional), or None.

## nervus.can_reverse

*Finding a car's messages (reverse engineering).* Reverse engineering a CAN bus without a DBC file: which bits change, which follow an action, which follow a value.

### Candidate

`nervus.can_reverse.Candidate(can_id: int, extended: bool, bit: int, changes: int, busy_neighbours: bool = False) -> None`

A bit that changed in the action but not while it was quiet.

- `label`

### Fit

`nervus.can_reverse.Fit(can_id: int, extended: bool, start: int, length: int, little_endian: bool, signed: bool, factor: float, offset: float, r2: float, bit: int = 0) -> None`

A field of a frame that follows a reference: value = raw · factor + offset.

- `dbc_start`: The start bit as a DBC file writes it (Intel: the LSB; Motorola: the MSB).
- `switch`: A one-bit signal (0 off, 1 on) from a bit that *find_action* found.

### FoundSignal

`nervus.can_reverse.FoundSignal(name: str, fit: Fit, unit: str = '') -> None`

A signal to write into a DBC file.

### bit_activity

`nervus.can_reverse.bit_activity(frames: Iterable[Frame]) -> dict[tuple[int, bool], np.ndarray]`

For each identifier, how many times each bit changed (bit 8·byte + bit, LSB first).

### example_capture

`nervus.can_reverse.example_capture() -> list[Frame]`

A made-up car: 0x0C9 carries engine speed (16 bits Motorola at byte 1, 0.25 rpm), a counter in byte 7; 0x3E9 has the brake switch (byte 2 bit 4), pressed from 6 to 8 s; and OBD answers of engine speed.

### find_action

`nervus.can_reverse.find_action(frames: Sequence[Frame], quiet: tuple[float, float], action: tuple[float, float]) -> list[Candidate]`

The bits that never changed during *quiet* (t0, t1) but changed during *action* (t0, t1). Switch-like bits come first: those whose neighbours were quiet too (not part of a changing number), the fewest changes first (a lamp switch changes a bit twice).

### fit_signal

`nervus.can_reverse.fit_signal(frames: Sequence[Frame], can_id: int, ref_t: np.ndarray, ref_v: np.ndarray, extended: bool = False, top: int = 5) -> list[Fit]`

The fields of identifier *can_id* that follow the reference (*ref_t*, *ref_v*) best (a straight-line fit of the reference on each field: at the frames' times, or at the reference's own times when it is sparse, as OBD answers are), the best first.

### obd_references

`nervus.can_reverse.obd_references(frames: Sequence[Frame]) -> dict[str, tuple[np.ndarray, np.ndarray, str]]`

The OBD-II answers in a capture (a scan tool or Nervus asking the car while the capture ran), as references for :func:`fit_signal`: {name: (times, values, unit)}.

### read_frames

`nervus.can_reverse.read_frames(path: str | Path, limit: int | None = None) -> list[Frame]`

The frames of a CAN log (BLF, ASC, TRC, candump .log, python-can CSV) as (time, id, extended, data); at most *limit* of them, if given.

### write_dbc

`nervus.can_reverse.write_dbc(signals: Sequence[FoundSignal], path: str | Path, lengths: dict[tuple[int, bool], int] | None = None) -> Path`

The found signals as a DBC file: one message per identifier (``MSG_0C9``), its signals with their scale.

## nervus.practice_car

*The made-up car of the sniffing tutorial.* A made-up car on a simulated CAN bus, to learn sniffing on before trying a real one (the *Sniffing a car's CAN bus* tutorial).

### CHANNEL

`nervus.practice_car.CHANNEL`: str

### IDLE

`nervus.practice_car.IDLE`: float

### PracticeCar

`nervus.practice_car.PracticeCar(pedal: float = 0.0, brake: bool = False, cruise_main: bool = False, cruise_active: bool = False, set_speed: float = 0.0, low_beam: bool = False, seat_heat: int = 0, speed: float = 0.0, t: float = 0.0, odometer: float = 12345.6, _k: int = 0, _rng: Any = <factory>) -> None`

The car's state, what the driver does, and the frames its ECUs send (:meth:`frames`).

- `cruise_set`: SET: hold the speed now (above 30 km/h, with the main switch on).
- `cruise_switch`: The main switch on the steering wheel: on (ready) or off.
- `frames`: What is sent in this 10 ms tick: (identifier, data).
- `gear`
- `press_brake`
- `rpm`
- `seat_button`
- `step`

### PracticeCarRunner

`nervus.practice_car.PracticeCarRunner(car: PracticeCar | None = None, channel: str = 'nervus_practice_car') -> None`

Drives a :class:`PracticeCar` in real time and sends its frames on the ``virtual`` bus *channel*.

- `stop`

### RATIOS

`nervus.practice_car.RATIOS`: tuple

### UP

`nervus.practice_car.UP`: tuple

## nervus.j1939

*J1939 (trucks and machines).* J1939 (trucks, buses, tractors, boats and machines): the parts of a 29-bit identifier, the transport protocol that carries messages longer than 8 bytes (BAM broadcasts and RTS/CTS connections), and the DM1 trouble codes::

### ABORT

`nervus.j1939.ABORT`: int

### BAM

`nervus.j1939.BAM`: int

### CTS

`nervus.j1939.CTS`: int

### DM1

`nervus.j1939.DM1`: int

### DM2

`nervus.j1939.DM2`: int

### Dm1

`nervus.j1939.Dm1(lamps: dict[str, bool], codes: list[Dm1Code]) -> None`

Dm1(lamps: 'dict[str, bool]', codes: 'list[Dm1Code]')

### Dm1Code

`nervus.j1939.Dm1Code(spn: int, fmi: int, occurrences: int) -> None`

Dm1Code(spn: 'int', fmi: 'int', occurrences: 'int')

### EOM_ACK

`nervus.j1939.EOM_ACK`: int

### FMI

`nervus.j1939.FMI`: dict

### GLOBAL

`nervus.j1939.GLOBAL`: int

### Identifier

`nervus.j1939.Identifier(priority: int, pgn: int, source: int, destination: int) -> None`

Identifier(priority: 'int', pgn: 'int', source: 'int', destination: 'int')

### J1939

`nervus.j1939.J1939() -> None`

Joins transport-protocol messages (BAM and RTS/CTS) per sender; single frames pass straight through.

- `describe`: What a frame is, for the CAN Monitor's trace (and the message, once joined).
- `feed`

### Message

`nervus.j1939.Message(pgn: int, source: int, destination: int, data: bytes) -> None`

Message(pgn: 'int', source: 'int', destination: 'int', data: 'bytes')

### PGN_NAMES

`nervus.j1939.PGN_NAMES`: dict

### REQUEST

`nervus.j1939.REQUEST`: int

### RTS

`nervus.j1939.RTS`: int

### TP_CM

`nervus.j1939.TP_CM`: int

### TP_DT

`nervus.j1939.TP_DT`: int

### dm1_bytes

`nervus.j1939.dm1_bytes(codes: list[Dm1Code], amber: bool = False, malfunction: bool = False) -> bytes`

A DM1 message (for a simulated ECU).

### frames

`nervus.j1939.frames(pgn: int, data: bytes, source: int, destination: int = 255) -> list[tuple[int, bytes]]`

The frames of a message: one frame up to 8 bytes, else a BAM announcement and its packets (identifier, data). Sent 50 ms apart, as BAM asks.

### make_id

`nervus.j1939.make_id(pgn: int, source: int, destination: int = 255, priority: int = 6) -> int`



### parse_dm1

`nervus.j1939.parse_dm1(data: bytes) -> Dm1`

The lamps and the trouble codes of a DM1 (or DM2) message.

### pgn_name

`nervus.j1939.pgn_name(pgn: int) -> str`



### request

`nervus.j1939.request(bus: Any, pgn: int, source: int = 249, destination: int = 255) -> None`

Ask for a parameter group (e.g. DM2, or the VIN: 0xFEEC); the answer comes as a normal message.

### send_bam

`nervus.j1939.send_bam(bus: Any, pgn: int, data: bytes, source: int, gap: float = 0.05) -> None`



### split_id

`nervus.j1939.split_id(can_id: int) -> Identifier`

The priority, PGN, source and destination address of a 29-bit J1939 identifier.

## nervus.lin

*LIN.* LIN: the slow single-wire bus of a car's body electronics (windows, mirrors, seats, wipers, rain and light sensors). One master asks, by a schedule, for each frame; the node that publishes the frame answers with its data. The frames and their signals are described in an **LDF file** (LIN Description File, LIN 2.x), as a DBC file describes a CAN bus::

### DIAGNOSTIC_IDS

`nervus.lin.DIAGNOSTIC_IDS`: tuple

### Encoding

`nervus.lin.Encoding(name: str, physical: list[tuple[int, int, float, float, str]] = <factory>, logical: dict[int, str] = <factory>) -> None`

How raw values read: physical ranges (``raw * scale + offset`` in a unit) and logical values (texts).

- `raw`
- `text`
- `unit`
- `value`

### Frame

`nervus.lin.Frame(name: str, frame_id: int, publisher: str, length: int, signals: list[tuple[int, Signal]]) -> None`

Frame(name: 'str', frame_id: 'int', publisher: 'str', length: 'int', signals: 'list[tuple[int, Signal]]')

- `decode`: The physical value of each signal (the raw value where it has no physical encoding).
- `encode`: The frame's data: *values* (physical, or a logical value's text) and the other signals' initial values.
- `unpack`: The raw value of each signal (least significant bit first).

### Ldf

`nervus.lin.Ldf(protocol: str = '', bitrate: float = 19200.0, master: str = '', time_base: float = 0.005, slaves: list[str] = <factory>, signals: dict[str, Signal] = <factory>, frames: dict[str, Frame] = <factory>, schedules: dict[str, list[tuple[str, float]]] = <factory>, encodings: dict[str, Encoding] = <factory>) -> None`

Ldf(protocol: 'str' = '', bitrate: 'float' = 19200.0, master: 'str' = '', time_base: 'float' = 0.005, slaves: 'list[str]' = <factory>, signals: 'dict[str, Signal]' = <factory>, frames: 'dict[str, Frame]' = <factory>, schedules: 'dict[str, list[tuple[str, float]]]' = <factory>, encodings: 'dict[str, Encoding]' = <factory>)

- `enhanced`: Whether the frames use the enhanced checksum (LIN 2.x).
- `frame_by_id`

### LinError

`nervus.lin.LinError`

Base class for all Nervus errors.

### LinFrame

`nervus.lin.LinFrame(t: float, frame_id: int, data: bytes, checksum: int | None = None) -> None`

LinFrame(t: 'float', frame_id: 'int', data: 'bytes', checksum: 'int | None' = None)

- `valid`

### Signal

`nervus.lin.Signal(name: str, size: int, init: int, publisher: str, subscribers: list[str], encoding: Encoding | None = None) -> None`

Signal(name: 'str', size: 'int', init: 'int', publisher: 'str', subscribers: 'list[str]', encoding: 'Encoding | None' = None)

- `unit`

### check_schedule

`nervus.lin.check_schedule(ldf: Ldf, table: str | None = None) -> list[str]`

What is wrong with a schedule table (the first if *table* is not given): slots shorter than their frame may take, slots that are not a multiple of the master's time base, frames the LDF does not have.

### checksum

`nervus.lin.checksum(frame_id: int, data: bytes, enhanced: bool = True) -> int`

The checksum byte: the inverted sum with carry of the data (classic) or of the protected identifier and the data (enhanced; never for the diagnostic frames).

### decode

`nervus.lin.decode(ldf: Ldf, frames: Sequence[LinFrame]) -> dict[str, tuple[np.ndarray, np.ndarray, str]]`

Every signal in *frames*: name -> (times, values, unit). Frames with a wrong checksum, and identifiers the LDF file does not have, are left out; ``decode.errors`` counts the checksum errors.

### frame_time

`nervus.lin.frame_time(n_bytes: int, bitrate: float) -> tuple[float, float]`

(nominal, longest allowed) seconds of a frame with *n_bytes* of data: a 34-bit header and 10 bits per data and checksum byte; a frame may take 40 % longer than nominal.

### is_frame_log

`nervus.lin.is_frame_log(path: str | Path) -> bool`

Whether a CSV file is a log of bus frames (its header has ``id`` and ``data`` columns).

### load_ldf

`nervus.lin.load_ldf(path: str | Path) -> Ldf`

An LDF file (see the module docs).

### parse_ldf

`nervus.lin.parse_ldf(text: str) -> Ldf`

An LDF file's text (see the module docs). Sporadic and event-triggered frames, node attributes and diagnostic addresses are read past.

### protected_id

`nervus.lin.protected_id(frame_id: int) -> int`

The identifier with its parity bits, as the master sends it: P0 = ID0^ID1^ID2^ID4, P1 = ¬(ID1^ID3^ID4^ID5).

### read_frames

`nervus.lin.read_frames(path: str | Path) -> list[LinFrame]`

The frames of a CSV log with the columns ``time``, ``id`` and ``data`` (and perhaps ``checksum``).

### read_lin_log

`nervus.lin.read_lin_log(path: str | Path, ldf: str | Path | Ldf) -> dict[str, tuple[np.ndarray, np.ndarray, str]]`

The signals of a CSV log of LIN frames, decoded with an LDF file (see :func:`decode`).

### simulate

`nervus.lin.simulate(ldf: Ldf, seconds: float, values: Mapping[str, float | str | Callable[[float], Any]] | None = None, table: str | None = None) -> list[LinFrame]`

The frames on the bus while the master runs a schedule table (the first if *table* is not given) for *seconds*: each publisher answers with its signals' *values* (a number, a logical value's text, or a function of the time), the initial values for the rest.

### write_frames

`nervus.lin.write_frames(frames: Sequence[LinFrame], path: str | Path) -> Path`

Frames as a CSV log that :func:`read_frames` reads.

## nervus.someip

*SOME/IP.* SOME/IP: the service-oriented messages of a car's Ethernet (ECUs offer *services*; others call their *methods* and subscribe to their *events*), read from a network capture (Wireshark's ``.pcap`` or ``.pcapng``)::

### MESSAGE_TYPES

`nervus.someip.MESSAGE_TYPES`: dict

### Message

`nervus.someip.Message(t: float, src: str, dst: str, transport: str, service: int, method: int, client: int, session: int, interface_version: int, message_type: int, return_code: int, payload: bytes) -> None`

Message(t: 'float', src: 'str', dst: 'str', transport: 'str', service: 'int', method: 'int', client: 'int', session: 'int', interface_version: 'int', message_type: 'int', return_code: 'int', payload: 'bytes')

- `is_event`
- `key`

### RETURN_CODES

`nervus.someip.RETURN_CODES`: dict

### SD_METHOD

`nervus.someip.SD_METHOD`: int

### SD_SERVICE

`nervus.someip.SD_SERVICE`: int

### SD_TYPES

`nervus.someip.SD_TYPES`: dict

### SdEntry

`nervus.someip.SdEntry(t: float, sender: str, kind: str, service: int, instance: int, major: int, ttl: int, eventgroup: int | None = None, endpoints: list[str] = <factory>) -> None`

SdEntry(t: 'float', sender: 'str', kind: 'str', service: 'int', instance: 'int', major: 'int', ttl: 'int', eventgroup: 'int | None' = None, endpoints: 'list[str]' = <factory>)

### SomeIpError

`nervus.someip.SomeIpError`

Base class for all Nervus errors.

### TYPES

`nervus.someip.TYPES`: dict

### decode

`nervus.someip.decode(messages: Sequence[Message], layout: Mapping[str, Sequence[tuple[str, int, str, float, str]]]) -> dict[str, tuple[np.ndarray, np.ndarray, str]]`

Values from the payloads, by *layout*: ``"0xSSSS.0xMMMM"`` -> (name, byte offset, type, scale, unit) (see the module docs). Returns name -> (times, values, unit), as the Data Inspector reads logs.

### message_bytes

`nervus.someip.message_bytes(service: int, method: int, payload: bytes, message_type: int = 2, client: int = 0, session: int = 1, interface_version: int = 1, return_code: int = 0) -> bytes`

A SOME/IP message as it goes on the wire.

### parse_messages

`nervus.someip.parse_messages(t: float, src: str, dst: str, transport: str, payload: bytes) -> list[Message]`

The SOME/IP messages in one UDP datagram or TCP segment (none if it does not look like SOME/IP).

### read_capture

`nervus.someip.read_capture(path: str | Path) -> list[Message]`

Every SOME/IP message in a capture (see the module docs), in time order.

### sd_entries

`nervus.someip.sd_entries(messages: Sequence[Message]) -> list[SdEntry]`

The service discovery entries in *messages*: offers, finds and subscriptions, in time order.

### summary

`nervus.someip.summary(messages: Sequence[Message]) -> str`

A table of the services' methods and events: how many messages, how often, from where, how large.

### write_pcap

`nervus.someip.write_pcap(path: str | Path, datagrams: Sequence[tuple[float, str, str, bytes]]) -> Path`

A pcap file of UDP datagrams over Ethernet and IPv4: (time, ``address:port`` from, to, payload).

## nervus.uds

*UDS diagnostics.* Diagnostics over UDS (ISO 14229) on CAN (ISO-TP, ISO 15765-2): what a workshop tester does with an ECU.

### ADJUST

`nervus.uds.ADJUST`: int

### CHECK_DEPENDENCIES

`nervus.uds.CHECK_DEPENDENCIES`: int

### CHECK_MEMORY

`nervus.uds.CHECK_MEMORY`: int

### CLEAR_DTC

`nervus.uds.CLEAR_DTC`: int

### CanTransport

`nervus.uds.CanTransport(bus: Any, tx_id: int = 2016, rx_id: int = 2024, padding: int = 204) -> None`

UDS on CAN with ISO-TP: requests of any length (first frame, flow control, consecutive frames), and answers of any length. *tx_id* is where the tester sends (physical addressing, e.g. 0x7E0 for the engine ECU); *rx_id* where the ECU answers (0x7E8). Frames are padded with 0xCC to 8 bytes.

- `request`

### DEFAULT

`nervus.uds.DEFAULT`: int

### DIDS

`nervus.uds.DIDS`: dict

### DirectTransport

`nervus.uds.DirectTransport(server: UdsServer) -> None`

A :class:`UdsServer` in the same process (tests, examples).

- `request`

### Dtc

`nervus.uds.Dtc(raw: int, status: int) -> None`

A trouble code: 3 bytes (the SAE J2012 code and a failure type) and its status byte.

- `code`: ``P0171-00``: the code as a scan tool shows it, with the failure type byte.
- `flags`

### ECU_RESET

`nervus.uds.ECU_RESET`: int

### ERASE_MEMORY

`nervus.uds.ERASE_MEMORY`: int

### EXTENDED

`nervus.uds.EXTENDED`: int

### FREEZE

`nervus.uds.FREEZE`: int

### IO_CONTROL

`nervus.uds.IO_CONTROL`: int

### IO_PARAMETERS

`nervus.uds.IO_PARAMETERS`: dict

### NRC

`nervus.uds.NRC`: dict

### PROGRAMMING

`nervus.uds.PROGRAMMING`: int

### READ_DID

`nervus.uds.READ_DID`: int

### READ_DTC

`nervus.uds.READ_DTC`: int

### READ_MEMORY

`nervus.uds.READ_MEMORY`: int

### REQUEST_DOWNLOAD

`nervus.uds.REQUEST_DOWNLOAD`: int

### RESET_TO_DEFAULT

`nervus.uds.RESET_TO_DEFAULT`: int

### RETURN_CONTROL

`nervus.uds.RETURN_CONTROL`: int

### ROUTINE_CONTROL

`nervus.uds.ROUTINE_CONTROL`: int

### SECURITY_ACCESS

`nervus.uds.SECURITY_ACCESS`: int

### SESSIONS

`nervus.uds.SESSIONS`: dict

### SESSION_CONTROL

`nervus.uds.SESSION_CONTROL`: int

### STATUS_BITS

`nervus.uds.STATUS_BITS`: tuple

### TESTER_PRESENT

`nervus.uds.TESTER_PRESENT`: int

### TRANSFER_DATA

`nervus.uds.TRANSFER_DATA`: int

### TRANSFER_EXIT

`nervus.uds.TRANSFER_EXIT`: int

### Transport

`nervus.uds.Transport(*args, **kwargs)`

Base class for protocol classes.

- `request`

### UdsClient

`nervus.uds.UdsClient(transport: Transport, timeout: float = 1.0, pending_timeout: float = 5.0) -> None`

A UDS tester: each method sends one service and returns the answer's data (or raises :class:`UdsError`). A *response pending* answer (NRC 0x78) is waited for, up to *pending_timeout* seconds.

- `clear_dtcs`: Clear the trouble codes (every group: 0xFFFFFF).
- `dtc_count`
- `dtcs`: The trouble codes whose status has any bit of *mask* (0xFF: every stored code; 0x08: confirmed).
- `flash`: Program a memory image (:class:`nervus.datasets.MemoryImage`, e.g. from a HEX or S-record file) into the ECU through its bootloader: the programming session, security access (*level*), and for every segment: erase, request download, transfer the data in blocks, exit, and check (CRC-32); then the dependency check and a reset. ``progress(bytes sent, bytes in all)``. Returns the (address, length) of the segments written. Raises :class:`UdsError` at the first refusal (nothing more is sent).
- `io_control`: Input/output control of an actuator or input (*did*): :data:`ADJUST` sets it to *state*, :data:`FREEZE` holds it, :data:`RESET_TO_DEFAULT` and :data:`RETURN_CONTROL` give it back. Returns the state the ECU reports. Usually needs the extended session and security access, and the car standing.
- `read_did`: Read data by identifier (``0xF190``: the VIN).
- `read_memory`: Read memory by address (service 0x23), in pieces of *chunk* bytes: what a bootloader may allow in the extended or programming session, to back up the software before it is overwritten.
- `request`: Send a request; the positive answer (its first byte is the service + 0x40).
- `reset`: Reset the ECU (1: hard reset, 3: soft reset).
- `routine`: Start (1), stop (2) or ask the result of (3) a routine; its answer data.
- `session`: Change the diagnostic session; the ECU's timing (P2, P2* in seconds).
- `snapshot`: The snapshot records (freeze frames) of a trouble code: [(record number, {data identifier: bytes})]. The OBD-II identifiers (0xF400-0xF4FF) are cut by their known length; an unknown identifier takes the rest of its record (its length is in the ECU's ODX description).
- `tester_present`
- `unlock`: Security access: ask for a seed (odd *level*), send ``seed_key(seed)``. A seed of zeros means the level is already unlocked.
- `vin`
- `write_did`

### UdsError

`nervus.uds.UdsError`

A negative response from the ECU (``code`` is the NRC), or no response.

### UdsServer

`nervus.uds.UdsServer(ecu: Any = None, dids: dict[int, bytes | Callable[[], bytes]] = <factory>, writable: set[int] = <factory>, routines: dict[int, Callable[[bytes], bytes]] = <factory>, outputs: dict[int, bytes] = <factory>, controlled: dict[int, bytes] = <factory>, seed_key: Callable[[bytes], bytes] | None = None, session: int = 1, unlocked: bool = False, resets: int = 0, flash_memory: Any = None, block_size: int = 1026, _seed: bytes = b'', _attempts: int = 0, _download: list[int] = <factory>, _last: tuple[int, int] | None = None) -> None`

A simulated ECU that answers UDS. Trouble codes and OBD values come from *ecu* (a :class:`nervus.obd_sim.SimulatedEcu`, as an OBD Responder block fills it); *dids* are further data identifiers (bytes, or a function returning bytes); *writable* the ones a tester may write (in the extended session, after security access if *seed_key* is given); *routines* routine identifier -> function(data) -> result bytes. Clearing codes and routines need the extended session.

- `handle`

### WRITE_DID

`nervus.uds.WRITE_DID`: int

### receive_isotp

`nervus.uds.receive_isotp(bus: Any, rx_id: int, fc_id: int, timeout: float, send: Callable[[int, bytes], None]) -> bytes | None`

One ISO-TP message from *rx_id* (None after *timeout*); the flow control frame goes to *fc_id*.

### send_isotp

`nervus.uds.send_isotp(bus: Any, tx_id: int, fc_id: int, payload: bytes, send: Callable[[int, bytes], None], timeout: float = 1.0) -> None`

Send an ISO-TP message: a single frame, or a first frame and consecutive frames as the receiver's flow control allows (block size, minimum separation time).

### serve_can

`nervus.uds.serve_can(server: UdsServer, bus: Any, rx_id: int = 2016, tx_id: int = 2024, functional_id: int = 2015) -> Callable[[], None]`

Answer UDS requests on a python-can bus in a thread (physical requests on *rx_id* and functional ones on *functional_id*, answers on *tx_id*). Returns a function that stops it.

### snapshot_values

`nervus.uds.snapshot_values(values: dict[int, bytes]) -> dict[str, tuple[float, str]]`

The OBD-II values of a snapshot record, decoded: {"rpm": (2100.0, "rpm"), ...}.

## nervus.kwp

*KWP2000 diagnostics.* KWP2000 (ISO 14230): the diagnostics of ECUs from before UDS (roughly 1998 to 2010), on CAN or the K-line.

### KwpClient

`nervus.kwp.KwpClient(transport: Transport, timeout: float = 1.0, pending_timeout: float = 5.0) -> None`

A KWP2000 tester with the methods of :class:`nervus.uds.UdsClient` (see the module docs).

- `clear_dtcs`
- `dtcs`: The trouble codes (every stored one; *mask* is ignored: KWP2000 asks by status group).
- `flash`
- `read_did`: ``0xF1xx``: ECU identification ``1A xx`` (F190 the VIN, F187 the part number, …); ``0x00``-``0xFF``: a local identifier (``21 xx``).
- `request`
- `reset`
- `session`: Start a diagnostic session: DEFAULT, PROGRAMMING, EXTENDED (or a KWP2000 code such as 0x89).
- `tester_present`
- `unlock`
- `vin`
- `write_did`

### KwpDtc

`nervus.kwp.KwpDtc(raw: int, status: int) -> None`

A KWP2000 trouble code: two bytes (as SAE J2012) and its status.

- `code`
- `flags`

### KwpServer

`nervus.kwp.KwpServer(ecu: Any = None, identification: dict[int, bytes] = <factory>, local: dict[int, bytes] = <factory>, session: int = 129) -> None`

A simulated KWP2000 ECU: the trouble codes of *ecu* (a :class:`nervus.obd_sim.SimulatedEcu`), its VIN, and *identification* (``1A`` options) and *local* (``21`` identifiers) data.

- `handle`

### NRC

`nervus.kwp.NRC`: dict

## nervus.doip

*Diagnostics over IP.* DoIP (ISO 13400): UDS over Ethernet, as newer cars speak it through their diagnostic Ethernet port (an "ENET" cable from the OBD connector to the computer)::

### ALIVE_REQUEST

`nervus.doip.ALIVE_REQUEST`: int

### ALIVE_RESPONSE

`nervus.doip.ALIVE_RESPONSE`: int

### DIAGNOSTIC

`nervus.doip.DIAGNOSTIC`: int

### DIAGNOSTIC_ACK

`nervus.doip.DIAGNOSTIC_ACK`: int

### DIAGNOSTIC_NACK

`nervus.doip.DIAGNOSTIC_NACK`: int

### DoipServer

`nervus.doip.DoipServer(server: UdsServer, vin: str = 'NERVUS0SIMULATED', address: int = 4097, host: str = '127.0.0.1', port: int = 13400, tls_cert: str = '', tls_key: str = '', tls_ca: str = '', tls_port: int = 3496, tls_only: bool = False) -> None`

A DoIP entity in front of a :class:`UdsServer`: answers vehicle identification on UDP and diagnostics on TCP. ``port=0`` picks a free port (see :attr:`port`).

- `announcement`
- `close`

### DoipTransport

`nervus.doip.DoipTransport(host: str, target: int = 4097, tester: int = 3584, port: int | None = None, timeout: float = 2.0, activation: int = 0, tls: TlsOptions | None = None) -> None`

UDS over DoIP: a TCP connection to *host*, routing activated for *tester*, requests to *target*. With *tls*, over TLS (port 3496 unless *port* is given).

- `close`
- `receive`: The next UDS answer from the target (alive checks are answered on the way).
- `request`
- `send`

### GENERIC_NACK

`nervus.doip.GENERIC_NACK`: int

### NACK_CODES

`nervus.doip.NACK_CODES`: dict

### PORT

`nervus.doip.PORT`: int

### ROUTING_CODES

`nervus.doip.ROUTING_CODES`: dict

### ROUTING_REQUEST

`nervus.doip.ROUTING_REQUEST`: int

### ROUTING_RESPONSE

`nervus.doip.ROUTING_RESPONSE`: int

### TLS_PORT

`nervus.doip.TLS_PORT`: int

### TlsOptions

`nervus.doip.TlsOptions(ca: str = '', cert: str = '', key: str = '', verify: bool = True, alpn: list[str] = <factory>) -> None`

How to connect over TLS: *ca* the vehicle maker's CA certificates (PEM) the vehicle's certificate must be signed by; *cert* and *key* the tester's own certificate and key, for vehicles that ask for one. *verify* False accepts any certificate (a test bench only: anyone could pose as the vehicle).

- `client_context`: The TLS settings. The vehicle's certificate is checked against *ca* only, never the public CAs of the system (any web site's certificate would pass as the vehicle's); without *ca*, *verify* must be False.

### VEHICLE_ANNOUNCEMENT

`nervus.doip.VEHICLE_ANNOUNCEMENT`: int

### VEHICLE_ID_REQUEST

`nervus.doip.VEHICLE_ID_REQUEST`: int

### VERSION

`nervus.doip.VERSION`: int

### Vehicle

`nervus.doip.Vehicle(ip: str, vin: str, address: int, eid: str, gid: str) -> None`

A DoIP entity that answered a vehicle identification request.

### discover

`nervus.doip.discover(timeout: float = 1.0, broadcast: str = '255.255.255.255', port: int = 13400) -> list[Vehicle]`

Every DoIP entity that answers a vehicle identification request (UDP broadcast) within *timeout*.

### message

`nervus.doip.message(kind: int, payload: bytes = b'', version: int = 2) -> bytes`

A DoIP message: the 8-byte header (version, its inverse, payload type, length) and the payload.

### parse_announcement

`nervus.doip.parse_announcement(ip: str, payload: bytes) -> Vehicle`



### parse_header

`nervus.doip.parse_header(header: bytes) -> tuple[int, int]`

(payload type, payload length) of a header; raises UdsError if it is not DoIP.

### tls_description

`nervus.doip.tls_description(sock: Any) -> str`

What a TLS connection is: ``TLSv1.3, TLS_AES_256_GCM_SHA384, vehicle certificate "CN=…"``.

## nervus.kline

*The K-line.* The K-line: KWP2000 (ISO 14230) over the single diagnostic wire of cars from before CAN (roughly 1996 to 2008), through a "KKL" or "VAG-COM" USB cable (an FTDI serial port that switches the K-line; not an ELM327)::

### BAUD

`nervus.kline.BAUD`: int

### KLineTransport

`nervus.kline.KLineTransport(port: str | Any, target: int = 1, source: int = 241, init: str = 'fast', timeout: float = 1.0, byte_gap: float = 0.0) -> None`

KWP2000 on the K-line through a serial port (*port*: its name, or an open pyserial-like object), to the ECU at *target* (0x01 or 0x10 for an engine on many cars; the ECU's address, which the maker chose). *init*: ``"fast"`` or ``"slow"`` (5 baud); :attr:`key_bytes` are what the ECU said it speaks.

- `close`
- `fast_init`: The line low for 25 ms and high for 25 ms, then *StartCommunication*; returns the key bytes.
- `receive`: The next answer for the tester (after *response pending*, say).
- `request`: Send a KWP2000 request; the ECU's answer (from *target* to the tester), or None.
- `slow_init`: The ECU's address at 5 baud (start bit, 8 bits, stop bit; 200 ms each), the ECU's 0x55 and two key bytes, the second inverted back, and the ECU's address inverted; returns the key bytes.

### START_COMMUNICATION

`nervus.kline.START_COMMUNICATION`: int

### SimulatedKLine

`nervus.kline.SimulatedKLine(server: Any, address: int = 1, key_bytes: bytes = b'\xef\x8f') -> None`

A K-line cable with a simulated ECU on it (a :class:`nervus.kwp.KwpServer`, say) at *address*, in place of a serial port: it echoes what is sent, wakes up on a fast or a slow init and answers in KWP2000 messages. For trying the K-line without a car: ``KLineTransport(SimulatedKLine(KwpServer(...)))``.

- `break_condition`
- `close`
- `read`
- `reset_input_buffer`
- `write`

### TESTER

`nervus.kline.TESTER`: int

### checksum

`nervus.kline.checksum(data: bytes) -> int`

The sum of the bytes, kept to 8 bits (ISO 14230-2).

### frame

`nervus.kline.frame(target: int, source: int, data: bytes, functional: bool = False) -> bytes`

A message with its header: format byte (addressing and length, or a length byte after the addresses for more than 63 bytes), target, source, the data and the checksum.

### parse

`nervus.kline.parse(message: bytes) -> tuple[int, int, bytes]`

(target, source, data) of a message; raises UdsError if it is broken.

## nervus.flashing

*Flashing an ECU safely.* Flashing with a way back: the software that was in the ECU is kept, and every flash is logged.

### FlashHistory

`nervus.flashing.FlashHistory(folder: str | Path) -> None`

A folder with the backups and images of earlier flashes and their log (``flash-log.csv``).

- `entries`
- `keep`: Keep a copy of an image (as Intel HEX) in the history.
- `last_good`: The image of the last flash of this ECU that worked (kept in the history), if any. None for an ECU that did not say who it is (:data:`UNKNOWN_ECU`): any unidentified ECU could have been flashed under that name.
- `log`

### FlashResult

`nervus.flashing.FlashResult(ok: bool, message: str, before: dict[str, str] = <factory>, after: dict[str, str] = <factory>, backup: Path | None = None, restored: bool = False) -> None`

FlashResult(ok: 'bool', message: 'str', before: 'dict[str, str]' = <factory>, after: 'dict[str, str]' = <factory>, backup: 'Path | None' = None, restored: 'bool' = False)

### UdsError

`nervus.flashing.UdsError`

A negative response from the ECU (``code`` is the NRC), or no response.

### flash_safely

`nervus.flashing.flash_safely(client: Any, image: Any, history: FlashHistory | None = None, seed_key: Callable[[bytes], bytes] | None = None, level: int = 17, progress: Callable[[int, int], None] | None = None, restore: bool = True, name: str = 'image') -> FlashResult`

Flash *image* with a backup, a log and a way back (see the module docs).

### identification

`nervus.flashing.identification(client: Any) -> dict[str, str]`

The ECU's identification data it answers (part number, software number and version, …).

### image_crc

`nervus.flashing.image_crc(image: Any) -> str`

A CRC-32 over the image's segments (address and data), to tell images apart in the log.

## nervus.xcp

*XCP measurement and calibration.* XCP on CAN: live measurement and calibration (ASAM MCD-1 XCP), the protocol of INCA and CANape.

### A2lObject

`nervus.xcp.A2lObject(name: str, address: int, datatype: str, count: int = 1, kind: str = 'MEASUREMENT', unit: str = '') -> None`

A2lObject(name: 'str', address: 'int', datatype: 'str', count: 'int' = 1, kind: 'str' = 'MEASUREMENT', unit: 'str' = '')

- `size`

### ALLOC_DAQ

`nervus.xcp.ALLOC_DAQ`: int

### ALLOC_ODT

`nervus.xcp.ALLOC_ODT`: int

### ALLOC_ODT_ENTRY

`nervus.xcp.ALLOC_ODT_ENTRY`: int

### BUILD_CHECKSUM

`nervus.xcp.BUILD_CHECKSUM`: int

### CLEAR_DAQ_REQ

`nervus.xcp.CLEAR_DAQ_REQ`: int

### CONNECT

`nervus.xcp.CONNECT`: int

### CRC_32

`nervus.xcp.CRC_32`: int

### CanTransport

`nervus.xcp.CanTransport(bus: Any, request_id: int = 2032, response_id: int = 2033, fd: bool = False, extended: bool | None = None) -> None`

XCP on CAN (and CAN FD: ``fd=True``, packets up to 64 bytes) through python-can: requests with ``request_id``, answers and DAQ packets on ``response_id``.

- `receive`: DAQ packets received so far (waiting up to *timeout* for the first).
- `request`
- `send`

### DIRECTION_STIM

`nervus.xcp.DIRECTION_STIM`: int

### DISCONNECT

`nervus.xcp.DISCONNECT`: int

### DOWNLOAD

`nervus.xcp.DOWNLOAD`: int

### DaqSignal

`nervus.xcp.DaqSignal(name: str, address: int, size: int, decode: Callable[[bytes], float], encode: Callable[[float], bytes] | None = None) -> None`

A value in a DAQ list: where it is and how to decode it.

### DirectTransport

`nervus.xcp.DirectTransport(server: XcpServer) -> None`

Calls a server in the same process (for tests and examples). :meth:`event` runs the server's DAQ.

- `event`
- `receive`
- `request`
- `send`

### ERR

`nervus.xcp.ERR`: int

### ERRORS

`nervus.xcp.ERRORS`: dict

### ERR_ACCESS_DENIED

`nervus.xcp.ERR_ACCESS_DENIED`: int

### ERR_ACCESS_LOCKED

`nervus.xcp.ERR_ACCESS_LOCKED`: int

### ERR_CMD_UNKNOWN

`nervus.xcp.ERR_CMD_UNKNOWN`: int

### ERR_DAQ_ACTIVE

`nervus.xcp.ERR_DAQ_ACTIVE`: int

### ERR_GENERIC

`nervus.xcp.ERR_GENERIC`: int

### ERR_MEMORY_OVERFLOW

`nervus.xcp.ERR_MEMORY_OVERFLOW`: int

### ERR_OUT_OF_RANGE

`nervus.xcp.ERR_OUT_OF_RANGE`: int

### ERR_PAGE_NOT_VALID

`nervus.xcp.ERR_PAGE_NOT_VALID`: int

### ERR_PGM_ACTIVE

`nervus.xcp.ERR_PGM_ACTIVE`: int

### ERR_SEQUENCE

`nervus.xcp.ERR_SEQUENCE`: int

### ERR_VERIFY

`nervus.xcp.ERR_VERIFY`: int

### ERR_WRITE_PROTECTED

`nervus.xcp.ERR_WRITE_PROTECTED`: int

### FREE_DAQ

`nervus.xcp.FREE_DAQ`: int

### GET_CAL_PAGE

`nervus.xcp.GET_CAL_PAGE`: int

### GET_DAQ_PROCESSOR_INFO

`nervus.xcp.GET_DAQ_PROCESSOR_INFO`: int

### GET_SEED

`nervus.xcp.GET_SEED`: int

### GET_STATUS

`nervus.xcp.GET_STATUS`: int

### MAX_CTO

`nervus.xcp.MAX_CTO`: int

### Memory

`nervus.xcp.Memory(regions: list[Region] | None = None) -> None`

The slave's address space as a list of regions.

- `read`
- `write`

### OK

`nervus.xcp.OK`: int

### PROGRAM

`nervus.xcp.PROGRAM`: int

### PROGRAM_CLEAR

`nervus.xcp.PROGRAM_CLEAR`: int

### PROGRAM_MAX

`nervus.xcp.PROGRAM_MAX`: int

### PROGRAM_RESET

`nervus.xcp.PROGRAM_RESET`: int

### PROGRAM_START

`nervus.xcp.PROGRAM_START`: int

### REFERENCE_PAGE

`nervus.xcp.REFERENCE_PAGE`: int

### RESOURCE_CAL_PAG

`nervus.xcp.RESOURCE_CAL_PAG`: int

### RESOURCE_DAQ

`nervus.xcp.RESOURCE_DAQ`: int

### RESOURCE_PGM

`nervus.xcp.RESOURCE_PGM`: int

### RESOURCE_STIM

`nervus.xcp.RESOURCE_STIM`: int

### Region

`nervus.xcp.Region(address: int, size: int, read: Callable[[], bytes], write: Callable[[int, bytes], None] | None = None) -> None`

A block of slave memory: ``size`` bytes at ``address``, read with ``read()`` and (if writable) written with ``write(offset, data)``.

### SESSION_DAQ_RUNNING

`nervus.xcp.SESSION_DAQ_RUNNING`: int

### SESSION_RESUME

`nervus.xcp.SESSION_RESUME`: int

### SET_CAL_PAGE

`nervus.xcp.SET_CAL_PAGE`: int

### SET_DAQ_LIST_MODE

`nervus.xcp.SET_DAQ_LIST_MODE`: int

### SET_DAQ_PTR

`nervus.xcp.SET_DAQ_PTR`: int

### SET_MTA

`nervus.xcp.SET_MTA`: int

### SET_REQUEST

`nervus.xcp.SET_REQUEST`: int

### SHORT_DOWNLOAD

`nervus.xcp.SHORT_DOWNLOAD`: int

### SHORT_UPLOAD

`nervus.xcp.SHORT_UPLOAD`: int

### START_STOP_DAQ_LIST

`nervus.xcp.START_STOP_DAQ_LIST`: int

### START_STOP_SYNCH

`nervus.xcp.START_STOP_SYNCH`: int

### STORE_DAQ_REQ_RESUME

`nervus.xcp.STORE_DAQ_REQ_RESUME`: int

### TcpTransport

`nervus.xcp.TcpTransport(host: str, port: int = 5555) -> None`

XCP on TCP/IP.

- `close`

### Transport

`nervus.xcp.Transport(*args, **kwargs)`

Base class for protocol classes.

- `request`
- `send`: A packet that is not answered (a STIM packet).

### UNLOCK

`nervus.xcp.UNLOCK`: int

### UPLOAD

`nervus.xcp.UPLOAD`: int

### UdpTransport

`nervus.xcp.UdpTransport(host: str, port: int = 5555) -> None`

XCP on UDP/IP (the ECU's address and port, often 5555).

- `close`

### WORKING_PAGE

`nervus.xcp.WORKING_PAGE`: int

### WRITE_DAQ

`nervus.xcp.WRITE_DAQ`: int

### XcpError

`nervus.xcp.XcpError`

The slave answered with an error, or did not answer.

### XcpMaster

`nervus.xcp.XcpMaster(transport: Transport, a2l: str | Path | dict[str, A2lObject] | None = None, timeout: float = 0.1) -> None`

A calibration tool in Python: connect, then read and write memory, or variables by A2L name.

- `checksum`: The ECU's checksum over *size* bytes from *address* (BUILD_CHECKSUM): (its type, the value). Type 9 is CRC-32 (``zlib.crc32`` of the same bytes).
- `clear_resume`: Forget the DAQ lists stored for resume.
- `connect`
- `disconnect`
- `download`: Write ``data`` at ``address`` (in pieces of up to MAX_CTO - 2 bytes).
- `page`
- `program`: Flash *segments* ``(address, data)`` into the ECU (XCP PGM): PROGRAM_START, then for each segment PROGRAM_CLEAR, PROGRAM in pieces and a check of the ECU's checksum (BUILD_CHECKSUM, any standard type: see :func:`checksum_of`), then PROGRAM_RESET (the ECU starts again with them). Unlock with :meth:`unlock` (``RESOURCE_PGM``) first if the ECU asks. Returns each segment's (address, CRC-32 of the image); raises :class:`XcpError` if a check fails, or if the ECU's checksum is its own kind that cannot be checked (the ECU stays in programming, to try again). *verify* False skips the check.
- `read`: The value of a measurement or characteristic from the A2L file.
- `read_daq`: The DAQ values received since the last call: name -> [(time [s], value), ...]. The time is the slave's time stamp, else the time of arrival.
- `resume`: Connect to an ECU that measures by resume and read its packets again: True if it runs the session of *plan* (from :meth:`store_resume`), then :meth:`read_daq` reads them; False if it does not.
- `set_page`: Switch the ECU and the tool to the working (0) or the reference page (1), all segments.
- `start_daq`: Ask the slave to send these values at every cycle of *event* (names from the A2L file, or :class:`DaqSignal`), or every *prescaler*-th cycle. Read them with :meth:`read_daq`.
- `start_daq_lists`: Several DAQ lists at once, each ``(signals, event, prescaler)``: fast values every cycle and slow ones every 10th or 100th, say, so the slow ones do not take room in every packet. :meth:`read_daq` reads them all; each list's first packet carries the slave's time stamp.
- `status`
- `stim`: Send values of the STIM list (see :meth:`start_daq_lists`): the slave writes them at its next event. Signals of the list not given keep the last value sent (0 at first). Returns the packets sent.
- `stop_daq`
- `store_resume`: Store the running DAQ lists in the ECU for resume (SET_REQUEST): after a restart it measures them by itself, before a master connects. Returns what the master needs to read them again with :meth:`resume` (keep it in a file): the session id and each packet's signals.
- `unlock`: Unlock protected resources: ask for a seed, send ``seed_key(seed)``. The function comes from the ECU supplier: a Python function, or its library (:func:`nervus.seedkey.load_seed_key`), which is told the resource as its level (the XCP key interface's *privilege*).
- `upload`: Read ``n`` bytes from ``address`` (in pieces of up to MAX_CTO - 1 bytes).
- `write`: Calibrate: write a characteristic (scalar or array).

### XcpServer

`nervus.xcp.XcpServer(memory: Memory, seed_key: Callable[[bytes], bytes] | None = None, cal_regions: list[tuple[int, int]] | None = None, max_cto: int = 8, max_dto: int | None = None, flash_regions: list[tuple[int, int]] | None = None) -> None`

The slave's protocol handler: :meth:`handle` takes a request packet and returns the answer packet; :meth:`event` returns the DAQ packets (DTOs) to send when an event (a task cycle) happens.

- `event`: The DTO packets of the running DAQ lists on this event channel: PID, a 4-byte time stamp in microseconds (first ODT, if enabled), then the values.
- `handle`
- `restart`: The ECU starts again (power on, or after programming): no master is connected, protection is back, and the DAQ lists stored for resume start sending by themselves.
- `set_page`: Switch the calibration memory to the working page (0) or the reference page (1).

### checksum_of

`nervus.xcp.checksum_of(kind: int, data: bytes, byte_order: str = 'little') -> int | None`

The BUILD_CHECKSUM value of *data* for the checksum type *kind* (ASAM XCP: 1-6 the ADD types, byte, word or double word elements added into a byte, word or double word; 7 CRC-16; 8 CRC-16 CCITT; 9 CRC-32), or None for a type it cannot compute (0xFF: the ECU's own) or a size that is not a whole number of elements.

### read_a2l

`nervus.xcp.read_a2l(path: str | Path) -> dict[str, A2lObject]`

The measurements and characteristics of an A2L file with their address and data type (a subset of ASAM MCD-2 MC: enough for the files Nervus writes and simple ECU files).

### serve_can

`nervus.xcp.serve_can(server: XcpServer, bus: Any, request_id: int = 2032, response_id: int = 2033, stop: threading.Event | None = None, fd: bool = False) -> threading.Thread`

Answer requests on a python-can bus in a thread (until *stop* is set). DAQ packets are sent by :meth:`XcpServer.event` through the returned thread's ``send_dtos(packets)``.

### serve_udp

`nervus.xcp.serve_udp(server: XcpServer, port: int = 5555, host: str = '127.0.0.1', stop: threading.Event | None = None) -> threading.Thread`

Answer XCP-on-UDP requests in a thread. DAQ packets go to the last master that sent a request, through the returned thread's ``send_dtos(packets)``.

## nervus.ccp

*CCP measurement and calibration.* CCP (CAN Calibration Protocol 2.1), the predecessor of XCP that many ECUs from before about 2010 speak: read and write memory through a command object (CRO) and its answers (DTO) on two CAN identifiers::

### CONNECT

`nervus.ccp.CONNECT`: int

### CcpError

`nervus.ccp.CcpError`

Base class for all Nervus errors.

### CcpMaster

`nervus.ccp.CcpMaster(bus: Any, cro_id: int = 2032, dto_id: int = 2033, station: int = 0, timeout: float = 0.5, byte_order: str = 'big', extended: bool | None = None) -> None`

A CCP master on a python-can bus. Addresses are in the ECU's byte order (*byte_order*: ``big`` for Motorola, ``little`` for Intel, as the A2L file's CCP section says).

- `connect`
- `disconnect`
- `download`: Write *data* at *address* (5 bytes per command after setting the memory pointer).
- `read_daq`: The DAQ values received since the last call: name -> [(time [s], value), ...].
- `set_page`
- `start_daq_lists`: Several DAQ lists, each ``(signals, event channel, prescaler)`` with :class:`nervus.xcp.DaqSignal` values: CCP list *k* gets the k-th; its values are packed into packets (ODTs) of 7 bytes, each written as elements of 1, 2 or 4 bytes. CCP has no time stamps: a value's time is when its packet arrived. Raises ValueError (measure by polling) when a list does not fit in what the ECU offers.
- `stop_daq`
- `unlock`: Unlock calibration (and DAQ) with the supplier's seed-and-key function.
- `upload`: Read *n* bytes from *address* (5 at a time).

### CcpSlave

`nervus.ccp.CcpSlave(bus: Any, memory: Any, cro_id: int = 2032, dto_id: int = 2033, station: int = 0, seed_key: Callable[[bytes], bytes] | None = None, byte_order: str = 'big') -> None`

A simulated CCP ECU on a python-can bus: *memory* (anything with ``read(address, n)`` and ``write(address, data)``, such as a :class:`nervus.datasets.MemoryImage`), protected by *seed_key* if given.

- `close`

### DISCONNECT

`nervus.ccp.DISCONNECT`: int

### DNLOAD

`nervus.ccp.DNLOAD`: int

### ERRORS

`nervus.ccp.ERRORS`: dict

### EXCHANGE_ID

`nervus.ccp.EXCHANGE_ID`: int

### GET_CCP_VERSION

`nervus.ccp.GET_CCP_VERSION`: int

### GET_DAQ_SIZE

`nervus.ccp.GET_DAQ_SIZE`: int

### GET_SEED

`nervus.ccp.GET_SEED`: int

### RESOURCE_CAL

`nervus.ccp.RESOURCE_CAL`: int

### RESOURCE_DAQ

`nervus.ccp.RESOURCE_DAQ`: int

### RESOURCE_PGM

`nervus.ccp.RESOURCE_PGM`: int

### SET_DAQ_PTR

`nervus.ccp.SET_DAQ_PTR`: int

### SET_MTA

`nervus.ccp.SET_MTA`: int

### SHORT_UP

`nervus.ccp.SHORT_UP`: int

### START_STOP

`nervus.ccp.START_STOP`: int

### START_STOP_ALL

`nervus.ccp.START_STOP_ALL`: int

### UNLOCK

`nervus.ccp.UNLOCK`: int

### UPLOAD

`nervus.ccp.UPLOAD`: int

### WRITE_DAQ

`nervus.ccp.WRITE_DAQ`: int

## nervus.a2l

*A2L files.* A2L files of any ECU (ASAM MCD-2 MC): what a calibration tool needs to measure and calibrate it.

### A2lError

`nervus.a2l.A2lError`

Base class for all Nervus errors.

### A2lFile

`nervus.a2l.A2lFile(name: str = '', byte_order: str = 'MSB_LAST', alignments: dict[str, int] = <factory>, measurements: dict[str, Measurement] = <factory>, characteristics: dict[str, Characteristic] = <factory>, axis_pts: dict[str, AxisPts] = <factory>, compu_methods: dict[str, CompuMethod] = <factory>, record_layouts: dict[str, RecordLayout] = <factory>, memory_segments: list[MemorySegment] = <factory>, xcp_can: XcpOnCan | None = None, xcp_ip: list[XcpOnIp] = <factory>, epk: str = '', epk_address: int | None = None, variant_criteria: dict[str, list[str]] = <factory>, variant_selectors: dict[str, str] = <factory>, variant_characteristics: dict[str, tuple[list[str], list[int]]] = <factory>, variant_forbidden: list[dict[str, str]] = <factory>) -> None`

A2lFile(name: 'str' = '', byte_order: 'str' = 'MSB_LAST', alignments: 'dict[str, int]' = <factory>, measurements: 'dict[str, Measurement]' = <factory>, characteristics: 'dict[str, Characteristic]' = <factory>, axis_pts: 'dict[str, AxisPts]' = <factory>, compu_methods: 'dict[str, CompuMethod]' = <factory>, record_layouts: 'dict[str, RecordLayout]' = <factory>, memory_segments: 'list[MemorySegment]' = <factory>, xcp_can: 'XcpOnCan | None' = None, xcp_ip: 'list[XcpOnIp]' = <factory>, epk: 'str' = '', epk_address: 'int | None' = None, variant_criteria: 'dict[str, list[str]]' = <factory>, variant_selectors: 'dict[str, str]' = <factory>, variant_characteristics: 'dict[str, tuple[list[str], list[int]]]' = <factory>, variant_forbidden: 'list[dict[str, str]]' = <factory>)

- `alignment`
- `choose_variant`: Put the variant characteristics at their addresses for *chosen*; the names of those that moved.
- `compu`
- `format`
- `record_layout`
- `unit`
- `variant_address`: The address of a characteristic for the chosen value of each criterion (*chosen*: criterion -> value). The addresses are listed for the combinations in order, the last criterion changing fastest, without the forbidden ones.
- `virtual_value`: A VIRTUAL measurement's value from its inputs (*value_of(name)* gives each input's physical value).
- `writable`: Whether a memory range lies in a calibration (DATA) segment; True if the file lists no segments.

### Axis

`nervus.a2l.Axis(attribute: str, input_quantity: str, conversion: str, max_points: int, lower: float, upper: float, fixed: list[float] | None = None, reference: str = '') -> None`

An axis of a CURVE or MAP.

### AxisPts

`nervus.a2l.AxisPts(name: str, description: str, address: int, input_quantity: str, deposit: str, conversion: str, max_points: int, lower: float, upper: float, byte_order: str | None = None) -> None`

AxisPts(name: 'str', description: 'str', address: 'int', input_quantity: 'str', deposit: 'str', conversion: 'str', max_points: 'int', lower: 'float', upper: 'float', byte_order: 'str | None' = None)

- `decode`
- `size`

### Characteristic

`nervus.a2l.Characteristic(name: str, description: str, type: str, address: int, deposit: str, conversion: str, lower: float, upper: float, axes: list[Axis] = <factory>, count: int = 1, byte_order: str | None = None, bit_mask: int | None = None, extended_limits: tuple[float, float] | None = None, unit: str = '') -> None`

Characteristic(name: 'str', description: 'str', type: 'str', address: 'int', deposit: 'str', conversion: 'str', lower: 'float', upper: 'float', axes: 'list[Axis]' = <factory>, count: 'int' = 1, byte_order: 'str | None' = None, bit_mask: 'int | None' = None, extended_limits: 'tuple[float, float] | None' = None, unit: 'str' = '')

- `counts_from`: The number of points of each axis: from the record (NO_AXIS_PTS_*), else the maximum.
- `decode`: Physical values: ``{"values": [...] (a list of rows for a MAP: values[x][y]), "axes": [[x...], [y...]]}``. *com_axes* gives the points of COM_AXIS axes (read from their AXIS_PTS objects).
- `encode`: The record with new physical function values (the axes stay; a MAP's values as values[x][y]). *raw* is the current record (read before), so axis points and other items are kept.
- `shape`
- `size`

### CompuMethod

`nervus.a2l.CompuMethod(name: str, kind: str = 'IDENTICAL', format: str = '', unit: str = '', coeffs: tuple[float, ...] = (), table: list[tuple[float, float]] = <factory>, labels: dict[int, str] = <factory>, ranges: list[tuple[float, float, str]] = <factory>, default_text: str = '', formula: str = '', formula_inv: str = '') -> None`

CompuMethod(name: 'str', kind: 'str' = 'IDENTICAL', format: 'str' = '', unit: 'str' = '', coeffs: 'tuple[float, ...]' = (), table: 'list[tuple[float, float]]' = <factory>, labels: 'dict[int, str]' = <factory>, ranges: 'list[tuple[float, float, str]]' = <factory>, default_text: 'str' = '', formula: 'str' = '', formula_inv: 'str' = '')

- `label`
- `to_physical`
- `to_raw`

### DATATYPES

`nervus.a2l.DATATYPES`: dict

### IDENTICAL

`nervus.a2l.IDENTICAL`: CompuMethod

### Measurement

`nervus.a2l.Measurement(name: str, description: str, datatype: str, conversion: str, lower: float, upper: float, address: int = 0, count: int = 1, byte_order: str | None = None, bit_mask: int | None = None, unit: str = '', virtual: list[str] = <factory>) -> None`

Measurement(name: 'str', description: 'str', datatype: 'str', conversion: 'str', lower: 'float', upper: 'float', address: 'int' = 0, count: 'int' = 1, byte_order: 'str | None' = None, bit_mask: 'int | None' = None, unit: 'str' = '', virtual: 'list[str]' = <factory>)

- `decode`
- `size`

### MemorySegment

`nervus.a2l.MemorySegment(name: str, kind: str, memory: str, address: int, size: int) -> None`

MemorySegment(name: 'str', kind: 'str', memory: 'str', address: 'int', size: 'int')

### Node

`nervus.a2l.Node(tag: str, args: list[str] = <factory>, children: list[Node] = <factory>) -> None`

A ``/begin TAG ... /end TAG`` block: its tokens (strings unquoted) and the blocks inside.

- `all`
- `first`
- `keyword`: The *n* tokens after a keyword among the block's own tokens (not in its children).
- `walk`

### RecordLayout

`nervus.a2l.RecordLayout(name: str, items: list[tuple[int, str, str, list[str]]] = <factory>, alignment: dict[str, int] = <factory>, static: bool = False) -> None`

RecordLayout(name: 'str', items: 'list[tuple[int, str, str, list[str]]]' = <factory>, alignment: 'dict[str, int]' = <factory>, static: 'bool' = False)

- `fnc_type`
- `item`

### XcpOnCan

`nervus.a2l.XcpOnCan(request_id: int, response_id: int, baudrate: int | None = None, fd: bool = False) -> None`

XcpOnCan(request_id: 'int', response_id: 'int', baudrate: 'int | None' = None, fd: 'bool' = False)

### XcpOnIp

`nervus.a2l.XcpOnIp(protocol: str, port: int, host: str = '') -> None`

XcpOnIp(protocol: 'str', port: 'int', host: 'str' = '')

### load_a2l

`nervus.a2l.load_a2l(path: str | Path) -> A2lFile`

Read an A2L file (see the module docs).

### parse

`nervus.a2l.parse(text: str) -> Node`

The block tree of an A2L file.

### parse_a2l

`nervus.a2l.parse_a2l(text: str) -> A2lFile`



## nervus.datasets

*Calibration data sets: HEX, S-records, DCM, CDF.* Calibration data sets: memory images (Intel HEX, Motorola S-records) and calibration files (DAMOS DCM, ASAM CDF).

### Applied

`nervus.datasets.Applied(written: list[str] = <factory>, unknown: list[str] = <factory>, outside: list[str] = <factory>, failed: list[tuple[str, str]] = <factory>, axes_kept: list[str] = <factory>) -> None`

What :func:`apply` did.

### BIN_SUFFIXES

`nervus.datasets.BIN_SUFFIXES`: tuple

### CDF_SUFFIXES

`nervus.datasets.CDF_SUFFIXES`: tuple

### DataSetError

`nervus.datasets.DataSetError`

Base class for all Nervus errors.

### Difference

`nervus.datasets.Difference(name: str, what: str, max_delta: float = 0.0, changed: int = 0) -> None`

How a characteristic differs between two data sets.

### HEX_SUFFIXES

`nervus.datasets.HEX_SUFFIXES`: tuple

### MAX_BIN_GAP

`nervus.datasets.MAX_BIN_GAP`: int

### MemoryImage

`nervus.datasets.MemoryImage(segments: Iterable[tuple[int, bytes]] = (), start: int | None = None) -> None`

Memory as a set of contiguous segments (address -> bytes), read from and written to HEX and S-record files.

- `covers`
- `differences`: The address ranges (start, length) whose bytes differ between two images (also where only one has data).
- `from_hex`: An Intel HEX file (records 00 data, 01 end, 02/04 extended addresses, 03/05 start addresses).
- `from_srec`: Motorola S-records (S1/S2/S3 data, S7/S8/S9 start address; S0, S5 and S6 are skipped).
- `load`: A HEX or S-record file, or a raw binary (``.bin``, ``.ori``, ``.rom``) at the address *base* (the start of the ECU's flash: see :func:`bin_base`).
- `read`
- `save`
- `segments`
- `size`
- `to_bin`: The image as raw bytes from *base* (default: its lowest address, as a flash read-out starts at the flash's first byte), gaps filled with *fill* as erased flash. Raises :class:`DataSetError` if that needs more than :data:`MAX_BIN_GAP` bytes of filler or *base* is above the image's start.
- `to_hex`: The image as Intel HEX (extended linear addresses for memory above 64 KiB).
- `to_srec`: The image as S-records: S1, S2 or S3 by the highest address, with a count and a start record.
- `write`: Write *data* at *address*. Without *extend*, only memory the image already has can be written (an image of an ECU's flash is not made bigger by a calibration).

### MemoryLike

`nervus.datasets.MemoryLike(*args, **kwargs)`

Memory that a data set is read from and written to: a :class:`MemoryImage`, or an ECU over XCP.

- `read`
- `write`

### SREC_SUFFIXES

`nervus.datasets.SREC_SUFFIXES`: tuple

### Value

`nervus.datasets.Value(kind: str, values: Any, axes: list[list[float]] = <factory>, unit: str = '', axis_units: list[str] = <factory>, description: str = '', text: str | None = None) -> None`

A characteristic's calibration: *values* (a number, a list, a list of rows ``values[x][y]`` for a MAP, or a text) and the points of its axes.

- `flat`: Every number of the values, in one list.

### apply

`nervus.datasets.apply(image: MemoryLike, a2l: Any, data: DataSet, names: Iterable[str] | None = None) -> Applied`

Write a data set (or only *names*) into a memory image. A characteristic with any value outside the limits of the A2L file is not written; nor is one outside a calibration (DATA) memory segment.

### bin_base

`nervus.datasets.bin_base(a2l: Any) -> int`

Where a raw binary of the ECU's flash starts: the lowest FLASH (or ROM) segment of the A2L file, else 0.

### cdf_text

`nervus.datasets.cdf_text(data: DataSet, name: str = 'nervus') -> str`

A data set as an ASAM CDF 2.0 file.

### compare

`nervus.datasets.compare(a: DataSet, b: DataSet, tolerance: float = 0.0) -> list[Difference]`

The characteristics that differ between two data sets (values differing by more than *tolerance*).

### dcm_text

`nervus.datasets.dcm_text(data: DataSet, comment: str = 'written by Nervus') -> str`

A data set as the text of a DCM file (DAMOS, version 2).

### from_image

`nervus.datasets.from_image(image: MemoryLike, a2l: Any, names: Iterable[str] | None = None) -> DataSet`

The data set in a memory image: every characteristic (and axis-points object) of the A2L file that the image has the memory of (or only *names*).

### load_data

`nervus.datasets.load_data(path: str | Path, a2l: Any = None) -> DataSet`

A data set from a DCM or CDF file, or from a memory image (HEX, S-records) with its A2L file.

### merge

`nervus.datasets.merge(base: DataSet, other: DataSet, names: Iterable[str] | None = None) -> DataSet`

*base* with the characteristics of *other* (all, or only *names*) taken over.

### parse_cdf

`nervus.datasets.parse_cdf(xml: str | bytes) -> DataSet`



### parse_dcm

`nervus.datasets.parse_dcm(text: str) -> DataSet`



### read_cdf

`nervus.datasets.read_cdf(path: str | Path) -> DataSet`

An ASAM CDF 2.0 file (``.cdfx``, XML): VALUE (also a text: a verbal value), VAL_BLK, CURVE, MAP, ASCII and axis points (COM_AXIS, CURVE_AXIS, RES_AXIS).

### read_data_file

`nervus.datasets.read_data_file(path: str | Path) -> DataSet`

A DCM or CDF data set, by its suffix.

### read_dcm

`nervus.datasets.read_dcm(path: str | Path) -> DataSet`

A DAMOS DCM file (version 2): FESTWERT (a value, or TEXT for a verbal one), FESTWERTEBLOCK, KENNLINIE / FESTKENNLINIE / GRUPPENKENNLINIE, KENNFELD / FESTKENNFELD / GRUPPENKENNFELD, STUETZSTELLENVERTEILUNG and TEXTSTRING.

### write_cdf

`nervus.datasets.write_cdf(data: DataSet, path: str | Path, name: str = 'nervus') -> Path`



### write_data_file

`nervus.datasets.write_data_file(data: DataSet, path: str | Path, comment: str = 'written by Nervus') -> Path`

A data set as DCM or CDF, by the suffix of *path*.

### write_dcm

`nervus.datasets.write_dcm(data: DataSet, path: str | Path, comment: str = 'written by Nervus') -> Path`



## nervus.cal_history

*The history of a calibration: who changed what, when and why.* The history of a calibration: who changed which value, when, from what to what, and why.

### Change

`nervus.cal_history.Change(name: str, old: Any, new: Any, who: str = '', why: str = '', source: str = '', cell: str = '', ecu: str = '', time: float = <factory>) -> None`

One write of one characteristic.

- `summary`: The change on one line: what, from, to.
- `when`

### ChangeHistory

`nervus.cal_history.ChangeHistory(path: str | Path | None = None) -> None`

The changes of a calibration, kept in a file (appended to, never rewritten) and in memory.

- `as_comment`: The history (of *names*, or all) as lines for a data set file's comment, newest last.
- `for_a2l`: The history of the calibrations of one ECU software (its A2L file), in *folder*.
- `of`: The changes of one characteristic, oldest first.
- `record`: Add a change (and write it to the file at once).
- `since`
- `state_before`: What to write to go back to just before *change*: for every characteristic changed from then on, its values before its first change from then on.

### DEFAULT_FOLDER

`nervus.cal_history.DEFAULT_FOLDER`: PosixPath

### SUFFIX

`nervus.cal_history.SUFFIX`: str

### who_am_i

`nervus.cal_history.who_am_i() -> str`

The user's name for the history: the computer's user name (Preferences can set another).

## nervus.mdf

*MDF4 measurement files.* ASAM MDF4 (``.mf4``) files: the measurement format of INCA, CANape, vehicle loggers and test benches.

### LAZY_BYTES

`nervus.mdf.LAZY_BYTES`: int

### LazyChannels

`nervus.mdf.LazyChannels(names: Iterable[str], load: Callable[[str], Any]) -> None`

A mapping of names to arrays that reads an array the first time it is looked up. Listing the names, and ``in``, read nothing.

- `get`: D.get(k[,d]) -> D[k] if k in D, else d. d defaults to None.
- `read`: How many of the arrays were read so far.

### mdf_channels

`nervus.mdf.mdf_channels(path: str | Path) -> dict[str, str]`

The channel names in a file, with their units (time channels left out). Names that occur in several groups get the group number: ``CRC@1``, ``CRC@4`` (these names also work with :func:`read_mdf`).

### open_mdf

`nervus.mdf.open_mdf(path: str | Path) -> SimResult`

A file as a :class:`SimResult` whose channels are read when first used (see the module docs). The time base is that of the group with the most samples; the file stays open while the result is used.

### read_mdf

`nervus.mdf.read_mdf(path: str | Path, channels: Iterable[str] | None = None, raster: float | None = None) -> SimResult`

Read channels (all numeric ones if ``None``) into a :class:`SimResult` on one time base (see the module docs). Each channel is a signal named like the channel in :func:`mdf_channels` (``CRC@1`` for a name that occurs in several groups). A whole file of :data:`LAZY_BYTES` or more is opened lazily (:func:`open_mdf`).

### write_mdf

`nervus.mdf.write_mdf(result: SimResult, path: str | Path, names: Iterable[str] | None = None, units: dict[str, str] | None = None, comment: str = 'Nervus simulation') -> Path`

Write signals of a result to an MDF 4.10 file (all on the result's time base). Vector signals become one channel per element, ``name[k]``. Returns the path.

## nervus.logs

*Vehicle logs: CSV, CAN logs, GPS.* Vehicle logs: CSV files from OBD-II scanner apps and data loggers, and raw CAN logs.

### CAN_LOG_SUFFIXES

`nervus.logs.CAN_LOG_SUFFIXES`: tuple

### is_can_log

`nervus.logs.is_can_log(path: str | Path) -> bool`

Whether a file is a CAN log by its name (python-can's ``.csv`` CAN logs are recognised by content).

### log_channels

`nervus.logs.log_channels(path: str | Path, dbc: str | Path | None = None) -> dict[str, str]`

The values in a log with their units.

### read_can_channels

`nervus.logs.read_can_channels(path: str | Path, dbc: str | Path | None = None) -> Channels`

The signals in a CAN log: decoded with a DBC file, or the OBD-II answers in it (see the module docs).

### read_csv_channels

`nervus.logs.read_csv_channels(path: str | Path) -> Channels`

The values of a scanner app's or logger's CSV file, each with its own time stamps (see the module docs).

### read_log

`nervus.logs.read_log(path: str | Path, channels: Iterable[str] | None = None, raster: float | None = None, dbc: str | Path | None = None, gaps: bool = False) -> SimResult`

Read a vehicle log (see the module docs) into a :class:`SimResult` on one time base. *channels* limits it to some values (names as in :func:`log_channels`). With *gaps* (as the Data Inspector reads logs), a value is NaN where it was not logged (before its first and after its last sample, and in long gaps) instead of held or interpolated across: right for looking at a log, but a model driven by the log needs values everywhere.

### table_channels

`nervus.logs.table_channels(rows: list[list[str]], name: str = 'the table') -> Channels`

The values of a table of text cells (a CSV file's, or a spreadsheet's), as :func:`read_csv_channels`.

## nervus.inspector_project

*Data Inspector projects.* Data Inspector projects (``.nervplot``): how a set of logs and results is looked at.

### AIR_DENSITY

`nervus.inspector_project.AIR_DENSITY`: float

### AXES

`nervus.inspector_project.AXES`: tuple

### Bookmark

`nervus.inspector_project.Bookmark(name: str, start: float, end: float, plots: list[list[str]] | None = None, note: str = '') -> None`

A saved view to come back to: a time range and, if kept, the signals of each plot.

### Derived

`nervus.inspector_project.Derived(name: str, expression: str, unit: str = '') -> None`

A computed signal: an expression of other signals (see :func:`evaluate`).

### FUNCTIONS

`nervus.inspector_project.FUNCTIONS`: tuple

### FoundGear

`nervus.inspector_project.FoundGear(ratio: float, gear: int, share: float, speed: float) -> None`

A gear found in drives by :func:`find_gear_ratios`.

### InspectorProject

`nervus.inspector_project.InspectorProject(sources: list[Source] = <factory>, shown_runs: list[str] = <factory>, renames: dict[str, dict[str, str]] = <factory>, plots: list[Plot] = <factory>, xlabel: str = '', difference: bool = False, lines: list[RefLine] = <factory>, zones: list[Zone] = <factory>, styles: dict[str, Style] = <factory>, derived: list[Derived] = <factory>, xrange: tuple[float, float] | None = None, offsets: dict[str, float] = <factory>, video: dict[str, Any] = <factory>, bookmarks: list[Bookmark] = <factory>) -> None`

InspectorProject(sources: 'list[Source]' = <factory>, shown_runs: 'list[str]' = <factory>, renames: 'dict[str, dict[str, str]]' = <factory>, plots: 'list[Plot]' = <factory>, xlabel: 'str' = '', difference: 'bool' = False, lines: 'list[RefLine]' = <factory>, zones: 'list[Zone]' = <factory>, styles: 'dict[str, Style]' = <factory>, derived: 'list[Derived]' = <factory>, xrange: 'tuple[float, float] | None' = None, offsets: 'dict[str, float]' = <factory>, video: 'dict[str, Any]' = <factory>, bookmarks: 'list[Bookmark]' = <factory>)

- `add_line`: A line in plot *plot*, or in every plot (``None``).
- `add_signal`: Show *signal* in plot *plot* (moved there if another plot showed it); ``len(plots)``: a new plot.
- `add_zone`: A zone in plot *plot*, or in every plot (``None``).
- `derived_named`
- `from_dict`
- `group`: One plot per group of shown signals with the same *key* (their unit, say). A plot's lines, zones and notes go to the plot of its first signal; a group that is exactly an old plot keeps its title and range.
- `load`
- `move_plot`: Move a plot up or down in the list; returns where it is now.
- `one_plot`: Every shown signal in one plot (the first plot's title and labels stay, every plot's lines, zones and notes go with it).
- `original_name`
- `plot_of`
- `remove_item`: Remove a line, zone or note wherever it is.
- `remove_signal`: Hide *signal*; a plot left empty by it is removed (one plot always stays).
- `rename`: Show *original* (a name in the run's file) as *new*; the plots and its style follow.
- `reset_names`: Show the names of the files again (of one run, or of all).
- `save`
- `shown_name`
- `shown_signals`
- `split`: One plot per shown signal. A plot's own lines, zones and notes go to the plot of its first signal; those of every plot stay in every plot.
- `to_dict`

### LINE_STYLES

`nervus.inspector_project.LINE_STYLES`: tuple

### MAX_SIZE

`nervus.inspector_project.MAX_SIZE`: float

### MIN_SIZE

`nervus.inspector_project.MIN_SIZE`: float

### Note

`nervus.inspector_project.Note(x: float, y: float, text: str) -> None`

A text in a plot, at a time and a value (``braked hard here``).

### OPERATING_STATS

`nervus.inspector_project.OPERATING_STATS`: tuple

### Performance

`nervus.inspector_project.Performance(what: str, start: float, end: float, value: float, unit: str) -> None`

A timed run from a drive: what, from when to when, and the result.

### Plot

`nervus.inspector_project.Plot(signals: list[str] = <factory>, title: str = '', ylabel: str = '', ymin: float | None = None, ymax: float | None = None, lines: list[RefLine] = <factory>, zones: list[Zone] = <factory>, notes: list[Note] = <factory>, x_signal: str = '', normalized: bool = False, log_y: bool = False, histogram: int = 0, spectrum: bool = False, xy_mode: str = 'line', color_by: str = '', xy_bins: int = 20, right: list[str] = <factory>, axes: str = 'shared', size: float = 1.0) -> None`

One plot: the signals it shows (by their shown names), its title, its y-axis label and range, and the lines, zones and notes of this plot only. With *x_signal*, the signals are drawn against that signal instead of time (engine speed against vehicle speed shows the gears).

- `over_time`: Drawn against time (not against another signal, not a histogram).

### RefLine

`nervus.inspector_project.RefLine(vertical: bool, value: float, label: str = '', style: str = 'dash', color: str = '', width: float = 1.5) -> None`

A horizontal line at a value (a limit, a target) or a vertical line at a time (an event).

### SUFFIX

`nervus.inspector_project.SUFFIX`: str

### Source

`nervus.inspector_project.Source(label: str, path: str, dbc: str | None = None) -> None`

A file a run was loaded from (a log, a result or a measurement) and the run's label.

### Style

`nervus.inspector_project.Style(color: str = '', width: float = 2.0, line: str = 'solid', markers: bool = False) -> None`

How a signal is drawn (every run of it). Empty colour: the next colour of the theme.

### USAGE

`nervus.inspector_project.USAGE`: dict

### VERSION

`nervus.inspector_project.VERSION`: int

### Zone

`nervus.inspector_project.Zone(vertical: bool, start: float, end: float, label: str = '', color: str = '', opacity: float = 0.15) -> None`

A highlighted range: of time (*vertical*: a band across the plot from *start* to *end* seconds, e.g. a gear, a test phase) or of values (a horizontal band: the normal range of a temperature, say).

### amplitude_spectrum

`nervus.inspector_project.amplitude_spectrum(t: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]`

The amplitude of each frequency in a signal (an FFT with a Hann window, the mean removed): (frequencies in Hz, amplitudes in the signal's unit). Uneven samples are put on even ones first; gaps are left out.

### between_samples

`nervus.inspector_project.between_samples(t: np.ndarray, y: np.ndarray, gap: float = 30.0) -> np.ndarray`

A signal at every time stamp of *t*, drawn straight between its own samples: a log samples each signal at its own times (NaN in between), so two signals seldom have a value at the same moment. NaN before its first sample, after its last, and inside a gap of more than *gap* seconds (nothing is made up there).

### binned_mean

`nervus.inspector_project.binned_mean(x: np.ndarray, y: np.ndarray, bins: int = 20) -> tuple[np.ndarray, np.ndarray, np.ndarray]`

The mean of *y* in *bins* equal ranges of *x*: (centres, means, samples per range). Ranges without samples give NaN; samples where x or y is NaN are left out.

### clashes

`nervus.inspector_project.clashes(names: Iterable[str], changes: dict[str, str]) -> list[str]`

Shown names that two signals of one run would share after *changes*.

### drive_signals

`nervus.inspector_project.drive_signals(names: Iterable[str], unit: Callable[[str], str]) -> tuple[str | None, str | None]`

The engine speed and the vehicle speed among a log's signals (None: not found), by their units: ``rpm`` (not a scaled ``x1000`` copy) and ``km/h`` (the car's own speed before the GPS's, and not an average).

### estimate_gears

`nervus.inspector_project.estimate_gears(rpm: np.ndarray, speed: np.ndarray, gears: int | Sequence[float] | None = None, speeds: Sequence[float] | None = None) -> np.ndarray`

The gear at every sample, from engine speed and vehicle speed alone: in a gear their ratio is constant, so the gears are the ratios the car drives at most (the peaks of the ratio's distribution, weighted by how often each occurs). 1 is the highest ratio (the lowest gear); NaN where no gear is engaged clearly (standing still, the clutch slipping, changing gear).

### evaluate

`nervus.inspector_project.evaluate(expression: str, t: np.ndarray, signal: Callable[[str], np.ndarray | None]) -> np.ndarray`

The values of a computed signal at the time stamps *t*. ``signal(name)`` gives the values of another signal (on *t*), or None if there is none. Arithmetic (``+ - * / ** %``), comparisons (1 or 0), ``t`` (the time), ``pi``, ``e``, ``nan`` (no value) and the functions in :data:`FUNCTIONS` are allowed; ``smooth(x, seconds)``, ``lowpass(x, tau)``, ``ddt(x)``, ``integral(x)``, ``seconds(cond)``, ``sample(x, period)``, ``delay(x, s)`` and ``percentile(x, p)`` work along the time; ``interp(x, [xs], [ys])`` and ``lookup(x, "table.csv")`` are look-up tables. Raises ``ValueError``.

### expression_names

`nervus.inspector_project.expression_names(expression: str) -> list[str]`

The signal names an expression uses (``{Engine RPM} / speed`` -> ['Engine RPM', 'speed']).

### expression_unit

`nervus.inspector_project.expression_unit(expression: str, unit_of: Callable[[str], str]) -> tuple[str, list[str]]`

The unit of a computed signal, from the units of the signals it uses (*unit_of(name)*), and warnings (values of different units added or compared). Each signal's unit is taken as one symbol: ``km/h`` times ``s`` is ``km/h·s``, ``ddt`` divides by ``s``, ``integral`` multiplies by it, comparisons give no unit.

### find_gear_ratios

`nervus.inspector_project.find_gear_ratios(drives: Iterable[tuple[np.ndarray, np.ndarray]], gears: int = 6, speeds: Sequence[float] | None = None) -> list[FoundGear]`

The gears of a car, from drives of it: (engine speed, vehicle speed in km/h) of each. All drives are taken together, so a gear one drive hardly used is still found. The gears are numbered as :func:`estimate_gears` does; give the result to ``gear()`` as the car's ratios (``gear({rpm}, {speed}, [125, 69, 41, ...])``) and every drive is numbered the same.

### hold_gear

`nervus.inspector_project.hold_gear(t: np.ndarray, gear: np.ndarray, speed: np.ndarray, seconds: float = 5.0) -> np.ndarray`

*gear* (from :func:`estimate_gears`) held at its last value for up to *seconds* where it is unclear while the car moves (a gear change, the clutch, engine speed and vehicle speed logged at slightly different moments), so a plot of it is one line. Standing still (5 km/h or less) and longer unclear stretches stay empty.

### lap_passes

`nervus.inspector_project.lap_passes(t: np.ndarray, lat: np.ndarray, lon: np.ndarray, lat0: float, lon0: float, radius: float = 25.0, min_lap: float = 20.0) -> list[int]`

The samples where the car passes a point (a start and finish line): in each visit within *radius* metres of (*lat0*, *lon0*), the sample nearest to it. Visits closer in time than *min_lap* seconds to the last pass count as the same pass (waiting at the line, GPS noise).

### nice_breakpoints

`nervus.inspector_project.nice_breakpoints(values: np.ndarray, n: int = 8) -> list[float]`

About *n* round breakpoints over the range of *values* (800, 1600, 2400, … for engine speed).

### operating_map

`nervus.inspector_project.operating_map(t: np.ndarray, x: np.ndarray, y: np.ndarray, z: np.ndarray | None, xb: list[float], yb: list[float], stat: str = 'mean') -> tuple[np.ndarray, np.ndarray]`

A table over the operating points of a log, like a calibration map: rows at the breakpoints *xb* of *x* (engine speed, say), columns at *yb* of *y* (load). Each sample belongs to the cell of its nearest breakpoints and counts for the time until the next sample. Returns (values, seconds per cell); a cell no sample reached is NaN. *stat* is one of :data:`OPERATING_STATS` (``mean``, ``min`` and ``max`` need *z*).

### order_map

`nervus.inspector_project.order_map(t: np.ndarray, y: np.ndarray, rpm: np.ndarray, max_order: float = 12.0, order_step: float = 0.5, window: float = 0.5, rpm_step: float = 100.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]`

Order analysis of a run-up: how strongly a signal (a vibration, a sound) shakes at each engine order, at each engine speed. The signal is cut into pieces of *window* seconds (half overlapping); in each, the amplitude at order k is the spectrum's peak at k × the piece's mean engine speed / 60 Hz. The pieces are averaged in engine speed bands of *rpm_step*. Returns (the bands' engine speeds, the orders, amplitudes[band, order]; NaN where no piece fell).

### performance

`nervus.inspector_project.performance(t: np.ndarray, speed_kmh: np.ndarray, mass: float | None = None) -> list[Performance]`

The best acceleration and braking runs in a drive (from its vehicle speed in km/h): 0–100 km/h, 80–120 km/h, the quarter mile (402 m) from a standstill with its speed at the end, 100–0 km/h braking (time and distance), and the strongest acceleration and braking (g). A run counts from the last moment below its start speed.

### read_table

`nervus.inspector_project.read_table(path: str) -> tuple[np.ndarray, np.ndarray]`

The first two numeric columns of a CSV file (a header line is skipped; ``,`` ``;`` or tab between values, a decimal comma with ``;``).

### replace_names

`nervus.inspector_project.replace_names(names: Iterable[str], find: str, replace: str, regex: bool = False, match_case: bool = False) -> dict[str, str]`

Search and replace in signal names: {name: new name} for the names that change. With *regex*, *find* is a regular expression and *replace* may use ``\1`` for its groups. Raises ``re.error`` for a bad expression.

### split_trips

`nervus.inspector_project.split_trips(t: np.ndarray, speed: np.ndarray | None = None, gap: float = 60.0, standstill: float = 300.0) -> list[tuple[int, int]]`

Where a long log splits into trips: at gaps of more than *gap* seconds (the ignition was off), and in the middle of standstills (speed below 1) longer than *standstill* seconds. Returns (first, last + 1) sample indices of each trip with at least two samples.

### stretches

`nervus.inspector_project.stretches(t: np.ndarray, condition: np.ndarray, min_duration: float = 0.0) -> list[tuple[float, float]]`

The stretches of time in which *condition* (an array of 1/0, True/False; NaN counts as false) holds, as (start, end) pairs, leaving out those shorter than *min_duration* seconds: ``{Speed} > 50`` gives the times the car was faster than 50 km/h.

### time_histogram

`nervus.inspector_project.time_histogram(t: np.ndarray, y: np.ndarray, bins: int = 30, lo: float | None = None, hi: float | None = None) -> tuple[np.ndarray, np.ndarray]`

How many seconds a signal spent in each of *bins* equal ranges of its values: (bin edges, seconds). Each sample counts for the time until the next one (the last for the usual interval), so a value logged unevenly still gets the right time; samples that are NaN (not logged) count for nothing.

### typical_gear_speeds

`nervus.inspector_project.typical_gear_speeds(gears: int) -> np.ndarray`

The speed (km/h) each of *gears* forward gears is usually driven at: from 10 km/h in 1st to 90 km/h in the top gear, the same step from gear to gear (a driver changes up at much the same engine speed).

### wheel_power

`nervus.inspector_project.wheel_power(t: np.ndarray, speed_kmh: np.ndarray, mass: float = 1400.0, cda: float = 0.65, rolling: float = 0.012, smooth: float = 1.0) -> np.ndarray`

The power at the wheels, in kW, estimated from the speed alone: what accelerates the car's *mass* (kg, with the driver) and overcomes the rolling resistance (coefficient *rolling*) and the air (drag area *cda*, Cd × frontal area in m²). The acceleration comes from the speed smoothed over *smooth* seconds; on a level road and without wind, it is within some 10 %: compare runs of the same car rather than with the brochure.

## nervus.dashboard

*Dashboards.* Dashboards: live displays of measured values, as round gauges, bars, numbers, lamps and state texts.

### ALARM

`nervus.dashboard.ALARM`: str

### Dashboard

`nervus.dashboard.Dashboard(title: str = 'Dashboard', instruments: list[Instrument] = <factory>, columns: int = 3) -> None`

Dashboard(title: 'str' = 'Dashboard', instruments: 'list[Instrument]' = <factory>, columns: 'int' = 3)

- `from_dict`
- `load`
- `save`
- `signals`
- `to_dict`

### Instrument

`nervus.dashboard.Instrument(signal: str, kind: str = 'gauge', title: str = '', unit: str = '', lo: float = 0.0, hi: float = 100.0, warn: float | None = None, alarm: float | None = None, decimals: int = 0, states: dict[int, str] = <factory>) -> None`

One signal on a dashboard.

- `fraction`: Where *value* is between *lo* (0) and *hi* (1), limited to that.
- `from_dict`
- `label`
- `level`: ``normal``, ``warning`` or ``alarm``. Limits above the warning count upward (a hot engine); when the alarm is lower than the warning, they count downward (low oil pressure, a low battery).
- `text`: The value as shown: a number with *decimals* (a state: its text), ``–`` without a value.
- `to_dict`

### KINDS

`nervus.dashboard.KINDS`: tuple

### KIND_NAMES

`nervus.dashboard.KIND_NAMES`: dict

### NORMAL

`nervus.dashboard.NORMAL`: str

### SUFFIX

`nervus.dashboard.SUFFIX`: str

### WARNING

`nervus.dashboard.WARNING`: str

### suggest

`nervus.dashboard.suggest(name: str, unit: str = '', lo: float | None = None, hi: float | None = None) -> Instrument`

A fitting instrument for a signal: a gauge for engine and vehicle speed, a bar for percentages and temperatures, a number otherwise; *lo* and *hi* (an A2L measurement's limits) win over the typical range.

### suggest_dashboard

`nervus.dashboard.suggest_dashboard(signals: Iterable[tuple[str, str]], title: str = 'Dashboard') -> Dashboard`

A dashboard with a suggested instrument for each (name, unit).

## nervus.experiment

*Calibration experiments.* Experiments: a measurement and calibration session saved as a file (``.nervexp``, JSON), to open it again.

### Experiment

`nervus.experiment.Experiment(target: str = 'Virtual ECU of this model', subsystem: str = '', address: str = '', a2l: str = '', seed_key: str = '', measurements: list[str] = <factory>, characteristic: str = '', dashboard: Dashboard = <factory>, trigger: Trigger = <factory>, rates: dict[str, int] = <factory>) -> None`

Experiment(target: 'str' = 'Virtual ECU of this model', subsystem: 'str' = '', address: 'str' = '', a2l: 'str' = '', seed_key: 'str' = '', measurements: 'list[str]' = <factory>, characteristic: 'str' = '', dashboard: 'Dashboard' = <factory>, trigger: 'Trigger' = <factory>, rates: 'dict[str, int]' = <factory>)

- `from_dict`
- `load`
- `save`
- `to_dict`

### SUFFIX

`nervus.experiment.SUFFIX`: str

### read_lab

`nervus.experiment.read_lab(path: str | Path) -> tuple[list[str], list[str]]`

The measurements and characteristics of a label list (``.lab``). Lines without a section heading count as characteristics, as older tools wrote them; ``;`` starts a comment.

### write_lab

`nervus.experiment.write_lab(path: str | Path, measurements: list[str], characteristics: list[str]) -> Path`

A label list (``.lab``, as INCA and CANape read it): the measurements under ``[RAM-Variablen]``, the characteristics under ``[Label]``.

## nervus.triggers

*Recording triggers.* Recording triggers: start and stop a recording when a condition on the measured values holds.

### DONE

`nervus.triggers.DONE`: str

### RECORDING

`nervus.triggers.RECORDING`: str

### STOPPING

`nervus.triggers.STOPPING`: str

### Trigger

`nervus.triggers.Trigger(start: str = '', stop: str = '', before: float = 0.0, after: float = 0.0) -> None`

When to record. Empty conditions: start at once, stop only with Stop or the duration.

- `active`
- `check`: Raise ``ValueError`` if a condition is not an expression of *names* (the recorded signals).
- `describe`
- `from_dict`
- `to_dict`

### TriggerGate

`nervus.triggers.TriggerGate(trigger: Trigger | None = None) -> None`

Applies a :class:`Trigger` to samples as they arrive: says which to keep and when the recording is done.

- `done`
- `feed`: One sample at time *t*: the samples to keep now, as (time, item) pairs (*item* defaults to *values*).
- `finish`: Stop now (the Stop button, or the duration is over).
- `waiting`

### WAITING

`nervus.triggers.WAITING`: str

### holds

`nervus.triggers.holds(condition: str, t: float, values: Mapping[str, float]) -> bool`

Whether *condition* is true (nonzero, not NaN) for one sample. A value not measured yet is NaN, so a comparison with it is false (names are checked when the recording starts: :meth:`Trigger.check`).

## nervus.deprecation

*Keeping old names working while they are replaced.* Keeping old names working while they are replaced: the deprecation rules of Nervus's public API.

### deprecated

`nervus.deprecation.deprecated(new: T, old_name: str, since: str, remove_in: str) -> T`

*new* (a function or class) under its old name, warning on every use.

### moved

`nervus.deprecation.moved(names: dict[str, tuple[str, str, str, str]]) -> Callable[[str], Any]`

A module ``__getattr__`` for attributes that moved or were renamed: {old name: (module, new name, since, removed in)}. The old name still gives the new object, with a warning.
