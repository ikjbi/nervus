"""Model Reference: another model file used as a block, so a component has one file and one owner."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from nervus.blocks.ports import Subsystem
from nervus.blocks.registry import register
from nervus.core.errors import ModelError, NervusError, ParameterError
from nervus.core.params import Param, ParamKind
from nervus.core.sample_time import SampleTime

MODEL_EXTENSION = ".nervus"
_LOADING = threading.local()
"""The model files being loaded into references right now (a model that refers to itself is an error)."""


@register
class ModelReference(Subsystem):
    """Runs another model file as a block: a component (a controller, an engine model) that has its own file,
    tested on its own, and used in larger models.

    ![A model reference](figures/model_reference.png)

    The referenced model's top-level In and Out blocks are the block's ports, in their *port* order. Its model
    workspace variables become this block's parameters: each Model Reference block can give them its own values
    (the others keep the model's). The contents are read again from the file when the model is opened, when
    *model_file* changes and with **Edit ▸ Update Library Links**; they are edited in the referenced model itself
    (double-click to look inside). In the simulation and the generated C code it is a subsystem; it can have a
    sample time, an enable or a trigger input like one. When the referenced model's In blocks have a sample time
    (all the same), the block runs at that rate, as a task, unless it has a *sample_time* of its own.
    """

    type_id = "ports.model_reference"
    label = "Model Reference"
    PARAMS = (  # type: ignore[assignment]
        Param("model_file", "", ParamKind.STR, "The model file (.nervus) it runs",
              hint="A .nervus file, relative to this model's folder (or a full path). Its In and Out blocks become "
              "the ports, its model workspace variables the parameters of this block."),
        *Subsystem.PARAMS,
    )  # fmt: skip

    def __init__(self, name: str = "", system: Any = None, **params: Any) -> None:
        super().__init__(name, system=system, **params)
        self.loaded_from: Path | None = None
        """The file the contents were last read from."""

    def resolve_file(self, base_dir: str | Path | None = None) -> Path:
        """The model file, a relative one taken from *base_dir* (default: the folder of the model this block is
        in)."""
        text = str(self.params["model_file"]).strip().replace("\\", "/")
        if not text:
            raise ParameterError("model_file is empty: choose the model file to run")
        p = Path(text)
        if not p.suffix:
            p = p.with_suffix(MODEL_EXTENSION)
        if not p.is_absolute():
            if base_dir is None:
                root = self.diagram.root if self.diagram is not None else None
                source = getattr(root, "source_path", None)
                base_dir = Path(source).parent if source else Path.cwd()
            p = Path(base_dir) / p
        return p.resolve()

    def reload(self, base_dir: str | Path | None = None) -> None:
        """Read the contents again from the model file. The values given to its parameters here are kept."""
        from nervus.core.workspace import Workspace
        from nervus.io.model_file import load, system_from_dict, system_to_dict

        path = self.resolve_file(base_dir)
        if not path.exists():
            raise ModelError(f"{self.name}: the model file {path} does not exist")
        loading: set[Path] = getattr(_LOADING, "files", set())
        if path in loading:
            raise ModelError(f"{self.name}: {path.name} refers to itself (through model references)")
        _LOADING.files = loading | {path}
        try:
            model = load(path)
        except (NervusError, OSError) as exc:
            raise ModelError(f"{self.name}: cannot read {path.name}: {exc}") from exc
        finally:
            _LOADING.files = loading
        circular = [w for w in model.link_warnings if "refers to itself" in w]
        if circular:
            raise ModelError(f"{self.name}: {circular[0].split('; ')[0]}")
        system = system_from_dict(system_to_dict(model), self.name)
        values = {v.name: v.value for v in self.mask.variables}
        self.system = system
        system.parent = self
        self.mask = Workspace.from_list(model.workspace.to_list())
        for name, value in values.items():
            if name in self.mask:
                self.mask[name] = value
        self.mask_description = f"Runs the model {path.name}."
        self.mask_icon = path.stem
        self.loaded_from = path

    def sample_time(self) -> SampleTime:
        """Its own *sample_time*, or else the rate of the referenced model's In blocks (when they have one): the
        component runs as the task it was made for, as when its model runs on its own."""
        own = super().sample_time()
        if not own.is_inherited:
            return own
        rates = {SampleTime.from_value(b.params["sample_time"]) for b in self.inports()}
        discrete = {r for r in rates if r.is_discrete}
        return discrete.pop() if len(discrete) == 1 and len(rates) == 1 else own

    def set_param(self, name: str, value: Any) -> None:
        old = self.params.get(name)
        super().set_param(name, value)
        if name == "model_file" and self.params[name] != old and str(self.params[name]).strip():
            try:
                self.reload()
            except ModelError as exc:
                self.params[name] = old
                raise ParameterError(str(exc)) from exc

    def set_params(self, values: dict[str, Any]) -> None:
        if "model_file" not in values:
            super().set_params(values)
            return
        rest = {k: v for k, v in values.items() if k != "model_file"}
        if rest:
            super().set_params(rest)
        self.set_param("model_file", values["model_file"])


def model_references(diagram: Any) -> list[tuple[str, ModelReference]]:
    """(path, block) of every Model Reference in the model (not looking inside them: their contents are their
    model's)."""
    out: list[tuple[str, ModelReference]] = []
    for b in diagram.blocks:
        if isinstance(b, ModelReference):
            out.append((b.name, b))
        elif getattr(b, "system", None) is not None:
            out += [(f"{b.name}/{p}", x) for p, x in model_references(b.system)]
    return out
