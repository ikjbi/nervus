"""Autosave: a copy of the unsaved changes every minute, offered back when Nervus closed without saving them (a
crash, a power cut, a laptop out of battery).

Each window writes its copy (``<id>.nervus``, with ``<id>.json``: which model, when) to the recovery folder and
holds ``<id>.lock`` while it is open. A copy whose lock is free belongs to a Nervus that is gone: that is the one to
offer at the next start. Saving the model, or discarding its changes, deletes the copy.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QLockFile, QObject, QSettings, QTimer

from nervus.io import FILE_EXTENSION, dumps, load

if TYPE_CHECKING:
    from nervus.core import Diagram
    from nervus.gui.controllers.file_controller import FileController

AUTOSAVE_MINUTES = "autosave/minutes"
"""Minutes between the copies (1 to 30; 0 turns autosave off). Default 1."""
AUTOSAVE_FOLDER = "autosave/folder"
"""Where the copies go (default: ``recovery`` in Nervus's application data folder)."""


def autosave_minutes(settings: QSettings | None) -> int:
    try:
        value = int(settings.value(AUTOSAVE_MINUTES, 1)) if settings is not None else 1  # type: ignore[call-overload]
    except (TypeError, ValueError):
        value = 1
    return min(max(value, 0), 30)


def recovery_folder(settings: QSettings | None = None) -> Path:
    from PySide6.QtCore import QStandardPaths

    chosen = str(settings.value(AUTOSAVE_FOLDER, "") or "") if settings is not None else ""
    if chosen:
        folder = Path(chosen)
    else:
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation) or str(Path.home())
        folder = Path(base) / "recovery"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@dataclass
class Recovered:
    """An autosaved copy left behind by a Nervus that closed without saving."""

    copy: Path
    original: Path | None
    """The model's file (None: a model that was never saved)."""
    title: str
    saved_at: float
    """When the copy was written (seconds since the epoch)."""

    @property
    def when(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.saved_at))

    def model(self) -> Diagram:
        """The model as it was autosaved; its relative file names are taken from the model's own folder."""
        return load(self.copy, as_path=self.original)

    def discard(self) -> None:
        for p in (self.copy, self.copy.with_suffix(".json")):
            p.unlink(missing_ok=True)


def left_behind(folder: Path) -> list[Recovered]:
    """The copies of Nervus windows that are gone (newest first). Copies of windows still open are not listed."""
    found: list[Recovered] = []
    for meta in folder.glob("*.json"):
        lock = QLockFile(str(meta.with_suffix(".lock")))
        lock.setStaleLockTime(0)  # stale only when its process is gone, however old
        if not lock.tryLock(0):
            continue  # that Nervus is still running
        lock.unlock()
        copy = meta.with_suffix(FILE_EXTENSION)
        try:
            info: dict[str, Any] = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        if not copy.exists() or not info:
            meta.unlink(missing_ok=True)
            copy.unlink(missing_ok=True)
            continue
        original = Path(info["original"]) if info.get("original") else None
        found.append(Recovered(copy, original, str(info.get("title", copy.stem)), float(info.get("saved_at", 0.0))))
    return sorted(found, key=lambda r: -r.saved_at)


class Autosave(QObject):
    """Writes the model of one window to the recovery folder while it has unsaved changes."""

    def __init__(self, files: FileController, settings: QSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.files = files
        self.settings = settings
        self.folder = recovery_folder(settings)
        name = uuid.uuid4().hex[:12]
        self.copy = self.folder / f"{name}{FILE_EXTENSION}"
        self._lock = QLockFile(str(self.folder / f"{name}.lock"))
        self._lock.setStaleLockTime(0)
        self._lock.tryLock(0)  # held while this window is open: its copy is not offered to another Nervus
        self._written = ""
        """A digest of the text last written (nothing is written when the model has not changed since)."""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.write_now)
        self.apply_settings()
        files.editor.undo_stack.cleanChanged.connect(self._clean_changed)
        files.model.diagramReset.connect(self._reset)

    def apply_settings(self) -> None:
        minutes = autosave_minutes(self.settings)
        if minutes:
            self.timer.start(minutes * 60_000)
        else:
            self.timer.stop()
            self.remove()

    def write_now(self) -> Path | None:
        """Write the copy if the model has changes not saved (and not in the last copy). Returns the copy's path,
        or None when there is nothing to keep."""
        if not self.files.is_modified:
            self.remove()
            return None
        model = self.files.model
        try:
            text = dumps(model.root)
        except Exception:  # an autosave must never break the editor
            return None
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
        if digest == self._written and self.copy.exists():
            return self.copy
        info = {"original": str(model.file_path.resolve()) if model.file_path else "", "title": model.title,
                "saved_at": time.time()}  # fmt: skip
        try:
            tmp = self.copy.with_name(self.copy.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.copy)
            self.copy.with_suffix(".json").write_text(json.dumps(info), encoding="utf-8")
        except OSError:
            return None
        self._written = digest
        return self.copy

    def remove(self) -> None:
        """Delete the copy (the model was saved, or its changes discarded)."""
        for p in (self.copy, self.copy.with_suffix(".json")):
            p.unlink(missing_ok=True)
        self._written = ""

    def finish(self) -> None:
        """The window closes normally: no copy is left behind."""
        self.timer.stop()
        self.remove()
        self._lock.unlock()

    def _clean_changed(self, clean: bool) -> None:
        if clean:
            self.remove()

    def _reset(self) -> None:
        if not self.files.model.keeping_history:  # another model: the copy was of the one before
            self.remove()
