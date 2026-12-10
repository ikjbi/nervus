"""New / open / save, and the recent-files list."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal

from nervus.core import Diagram, NervusError
from nervus.gui.controllers.editor_controller import EditorController
from nervus.gui.models.diagram_model import DiagramModel
from nervus.io import FILE_EXTENSION, load, save

MAX_RECENT = 10


class FileController(QObject):
    errorOccurred = Signal(str)
    recentFilesChanged = Signal(list)
    saved = Signal(object)  # Path

    def __init__(
        self,
        model: DiagramModel,
        editor: EditorController,
        settings: QSettings | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.editor = editor
        self.settings = settings or QSettings("Nervus", "Nervus")

    @property
    def is_modified(self) -> bool:
        return not self.editor.undo_stack.isClean()

    def new(self) -> None:
        self.model.set_diagram(Diagram("untitled"), None)
        self.editor.undo_stack.setClean()

    def open(self, path: str | Path) -> bool:
        p = Path(path)
        try:
            diagram = load(p)
        except (OSError, NervusError) as exc:
            self.errorOccurred.emit(f"Could not open {p.name}:\n{exc}")
            return False
        self._check_trust(diagram, p)
        self.model.set_diagram(diagram, p)
        self.editor.undo_stack.setClean()
        self._add_recent(p)
        return True

    trust: Callable[[Path, list[str]], bool] | None = None
    """Asks the user whether a model with code (Python Function blocks, FMUs) may run it:
    ``trust(path, block paths) -> bool``."""

    def _check_trust(self, diagram: Diagram, path: Path) -> None:
        """A model from a file runs its code (Python Function blocks, FMUs) only if the user trusts it (once per
        file; the examples that come with Nervus are trusted)."""
        from nervus.blocks.fmi import FMU
        from nervus.blocks.user import PythonFunction
        from nervus.examples import examples_dir

        blocks = [(name, b) for name, b in diagram.walk() if isinstance(b, PythonFunction | FMU)]
        if not blocks:
            return
        where = str(path.resolve())
        raw: Any = self.settings.value("trusted_models", []) or []
        trusted = [raw] if isinstance(raw, str) else [str(x) for x in raw]  # one entry comes back as a string
        try:
            ours = path.resolve().is_relative_to(examples_dir().resolve())
        except OSError:
            ours = False
        if ours or where in trusted:
            return
        if self.trust is not None and self.trust(path, [name for name, _b in blocks]):
            self.settings.setValue("trusted_models", [*trusted, where][-200:])
            return
        for _name, b in blocks:
            b.trusted = False

    def save(self) -> bool:
        """Save to the current path. Returns False if there is no path yet (the view should ask for one)."""
        if self.model.file_path is None:
            return False
        return self.save_as(self.model.file_path)

    def save_as(self, path: str | Path) -> bool:
        p = Path(path)
        if not p.suffix:
            p = p.with_suffix(FILE_EXTENSION)
        if self.model.root.name in ("", "untitled"):
            self.model.set_name(p.stem)
        try:
            p = save(self.model.root, p)
        except OSError as exc:
            self.errorOccurred.emit(f"Could not save {p.name}:\n{exc}")
            return False
        self.model.file_path = p
        self.editor.undo_stack.setClean()
        self._add_recent(p)
        self.saved.emit(p)
        return True

    # ------------------------------------------------------------------ other tools' files

    def import_simulink(self, path: str | Path) -> Diagram | None:
        """Read a Simulink .slx or .mdl model and show it as a new, unsaved model (``meta["simulink_report"]`` lists what
        was not translated)."""
        from nervus.simulink import read_model

        return self._import(read_model, path)

    def import_spice(self, path: str | Path) -> Diagram | None:
        """Read a SPICE netlist and show it as a new, unsaved model (``meta["spice_skipped"]``: elements left out)."""
        from nervus.spice import read_netlist

        return self._import(read_netlist, path)

    def _import(self, read: Callable[[str | Path], Diagram], path: str | Path) -> Diagram | None:
        try:
            diagram = read(path)
        except (OSError, NervusError) as exc:
            self.errorOccurred.emit(f"Cannot read {path}:\n{exc}")
            return None
        # Like opening a file, this replaces the whole model, so the undo history (edits of the previous model)
        # is reset on purpose: undoing past the import would edit a model that is no longer shown.
        self.model.set_diagram(diagram)
        return diagram

    def export_spice(self, path: str | Path) -> bool:
        """Write the circuit of the model as a SPICE netlist."""
        from nervus.spice import write_netlist

        try:
            write_netlist(self.model.root, path)
        except (OSError, NervusError) as exc:
            self.errorOccurred.emit(f"Could not write {Path(path).name}:\n{exc}")
            return False
        return True

    # ------------------------------------------------------------------ recent files

    def recent_files(self) -> list[Path]:
        raw = self.settings.value("recentFiles", [])
        items: list[str] = [raw] if isinstance(raw, str) else [str(x) for x in raw] if isinstance(raw, list) else []
        return [Path(x) for x in items if Path(x).exists()]

    def _add_recent(self, path: Path) -> None:
        files = [str(path.resolve())] + [str(p) for p in self.recent_files() if p.resolve() != path.resolve()]
        self.settings.setValue("recentFiles", files[:MAX_RECENT])
        self.recentFilesChanged.emit(self.recent_files())

    def clear_recent(self) -> None:
        self.settings.setValue("recentFiles", [])
        self.recentFilesChanged.emit([])
