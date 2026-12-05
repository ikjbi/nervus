"""The history of a calibration: who changed which value, when, from what to what, and why.

Every write the Calibration window makes to an ECU is one :class:`Change` in a :class:`ChangeHistory`, a text file
of one JSON object per line (``.calhistory``), kept for each A2L file (the ECU's software) in
``~/Documents/Nervus/calibration`` unless another file is chosen. Nothing is ever removed from it: going back to an
earlier state is new changes that write the old values again, so the file says that too.

    history = ChangeHistory("ecu.calhistory")
    history.record("idle_rpm", old=800, new=850, who="anna", why="idle too low when cold", source="editor")
    for change in history.of("idle_rpm"):
        print(change)            # 2026-12-05 18:02  anna  idle_rpm: 800 → 850  (idle too low when cold)
    history.state_before(change) # every characteristic's values before that change: to go back to

A saved data set (DCM, CDF) carries the history of its characteristics in its comment (:meth:`as_comment`).
"""

from __future__ import annotations

import getpass
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SUFFIX = ".calhistory"
DEFAULT_FOLDER = Path("~/Documents/Nervus/calibration")


def who_am_i() -> str:
    """The user's name for the history: the computer's user name (Preferences can set another)."""
    try:
        return getpass.getuser()
    except Exception:  # no user name (a container): still record the change
        return "unknown"


def _short(values: Any) -> str:
    """Values for one line: a number, a few of a list, or the shape of a map."""
    if isinstance(values, list):
        flat = [v for row in values for v in (row if isinstance(row, list) else [row])]
        if values and isinstance(values[0], list):
            return f"map {len(values)}×{len(values[0])}"
        if len(flat) == 1:  # a single value
            return f"{flat[0]:.6g}"
        if len(flat) > 4:
            return f"[{', '.join(f'{v:.6g}' for v in flat[:3])}, … {len(flat)} values]"
        return "[" + ", ".join(f"{v:.6g}" for v in flat) + "]"
    if isinstance(values, float | int):
        return f"{values:.6g}"
    return str(values)


@dataclass
class Change:
    """One write of one characteristic."""

    name: str
    """The characteristic (as in the A2L file)."""
    old: Any
    """Its values before: a number, a list, the rows of a map, or a text."""
    new: Any
    """Its values after."""
    who: str = ""
    why: str = ""
    source: str = ""
    """Where it came from: ``editor``, ``data set tuned.dcm``, ``script``, ``undo``, ``back to …``."""
    cell: str = ""
    """The cell for a change of one value of a curve or map (``[2][3]``); empty: the whole characteristic."""
    ecu: str = ""
    """The ECU (its A2L file's name or its connection), for a history that holds several."""
    time: float = field(default_factory=time.time)

    @property
    def when(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.time))

    def summary(self) -> str:
        """The change on one line: what, from, to."""
        if self.cell and isinstance(self.old, list) and isinstance(self.new, list):
            return f"{self.name}{self.cell}: {self._cell(self.old)} → {self._cell(self.new)}"
        return f"{self.name}: {_short(self.old)} → {_short(self.new)}"

    def _cell(self, values: list[Any]) -> str:
        try:
            indices = [int(k) for k in self.cell.strip("[]").split("][")]
            v: Any = values
            for k in indices:
                v = v[k]
            return f"{v:.6g}"
        except (ValueError, IndexError, TypeError):
            return "?"

    def __str__(self) -> str:
        why = f"  ({self.why})" if self.why else ""
        return f"{self.when}  {self.who}  {self.summary()}{why}"


class ChangeHistory:
    """The changes of a calibration, kept in a file (appended to, never rewritten) and in memory."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path).expanduser() if path is not None else None
        self.changes: list[Change] = []
        if self.path is not None and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    data = json.loads(line)
                    self.changes.append(Change(**{k: v for k, v in data.items() if k in Change.__dataclass_fields__}))

    @classmethod
    def for_a2l(cls, a2l_path: str | Path, folder: str | Path = DEFAULT_FOLDER) -> ChangeHistory:
        """The history of the calibrations of one ECU software (its A2L file), in *folder*."""
        return cls(Path(folder).expanduser() / (Path(a2l_path).stem + SUFFIX))

    def record(self, name: str, old: Any, new: Any, who: str | None = None, why: str = "", source: str = "",
               cell: str = "", ecu: str = "") -> Change:  # fmt: skip
        """Add a change (and write it to the file at once)."""
        change = Change(name, _plain(old), _plain(new), who if who is not None else who_am_i(), why, source, cell, ecu)
        self.changes.append(change)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(change), ensure_ascii=False) + "\n")
        return change

    def of(self, name: str) -> list[Change]:
        """The changes of one characteristic, oldest first."""
        return [c for c in self.changes if c.name == name]

    def since(self, t: float) -> list[Change]:
        return [c for c in self.changes if c.time >= t]

    def state_before(self, change: Change) -> dict[str, Any]:
        """What to write to go back to just before *change*: for every characteristic changed from then on, its
        values before its first change from then on."""
        k = self.changes.index(change)
        out: dict[str, Any] = {}
        for c in self.changes[k:]:
            out.setdefault(c.name, c.old)
        return out

    def as_comment(self, names: set[str] | None = None, last: int = 200) -> str:
        """The history (of *names*, or all) as lines for a data set file's comment, newest last."""
        changes = [c for c in self.changes if names is None or c.name in names][-last:]
        if not changes:
            return ""
        return "Changes:\n" + "\n".join(str(c) for c in changes)

    def __len__(self) -> int:
        return len(self.changes)

    def __iter__(self) -> Any:
        return iter(self.changes)


def _plain(values: Any) -> Any:
    """Values as JSON can keep them (numbers, lists, text)."""
    if hasattr(values, "tolist"):
        return values.tolist()
    if isinstance(values, tuple):
        return [_plain(v) for v in values]
    if isinstance(values, list):
        return [_plain(v) for v in values]
    return values


__all__ = ["DEFAULT_FOLDER", "SUFFIX", "Change", "ChangeHistory", "who_am_i"]
