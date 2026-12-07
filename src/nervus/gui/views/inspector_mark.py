"""The map's *Mark where* without writing an expression: conditions picked from the run's signals."""

from __future__ import annotations

import html
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

OPERATORS = {"<": "<", "≤": "<=", "=": "==", "≥": ">=", ">": ">", "≠": "!="}
"""What the dialog shows -> what the expression says."""
MEASURES = ("its value", "its change per second")


@dataclass
class Condition:
    """One line of the dialog: a signal (or its change per second), a comparison and a number."""

    signal: str
    op: str = ">"
    value: float = 0.0
    change: bool = False

    def expression(self) -> str:
        name = "{" + self.signal + "}"
        return f"{f'ddt({name})' if self.change else name} {OPERATORS[self.op]} {self.value:g}"


def mark_expression(conditions: list[Condition], any_of: bool = False) -> str:
    """The *Mark where* expression of the conditions: all of them true (``and``), or any (``or``)."""
    parts = [c.expression() for c in conditions]
    if len(parts) == 1:
        return parts[0]
    return f" {'or' if any_of else 'and'} ".join(f"({p})" for p in parts)


def parse_number(text: str) -> float | None:
    """A number as typed, with a decimal point or comma (None: not a number)."""
    try:
        v = float(text.strip().replace(",", ".").replace("−", "-"))
    except ValueError:
        return None
    return v if math.isfinite(v) else None


class _Row(QWidget):
    def __init__(self, dialog: MarkDialog, condition: Condition | None) -> None:
        super().__init__()
        self.dialog = dialog
        self.signal = QComboBox()
        self.signal.addItems(dialog.names)
        self.signal.setMinimumContentsLength(14)
        self.measure = QComboBox()
        self.measure.addItems(MEASURES)
        self.measure.setToolTip("Its change per second finds hard braking (speed falling faster than 8 km/h a "
                                "second) or the revs shooting up")  # fmt: skip
        self.op = QComboBox()
        self.op.addItems(list(OPERATORS))
        self.value = QLineEdit()
        self.value.setMaximumWidth(110)
        self.unit = QLabel()
        self.unit.setObjectName("muted")
        self.remove = QToolButton()
        self.remove.setText("×")
        self.remove.setToolTip("Remove this condition")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for w in (self.signal, self.measure, self.op, self.value, self.unit, self.remove):
            layout.addWidget(w, 1 if w is self.signal else 0)
        if condition is not None:
            self.signal.setCurrentText(condition.signal)
            self.measure.setCurrentIndex(int(condition.change))
            self.op.setCurrentText(condition.op)
            self.value.setText(f"{condition.value:g}")
        self.signal.currentIndexChanged.connect(self._signal_changed)
        self.measure.currentIndexChanged.connect(self._signal_changed)
        self.op.currentIndexChanged.connect(dialog.update_preview)
        self.value.textChanged.connect(dialog.update_preview)
        self.remove.clicked.connect(lambda: dialog.remove_row(self))
        self._signal_changed()

    def _signal_changed(self) -> None:
        """The unit beside the number, and the range the signal had in the run as a hint."""
        name, change = self.signal.currentText(), self.measure.currentIndex() == 1
        unit = self.dialog.map.unit(name)
        self.unit.setText(f"{unit}/s" if change and unit else ("1/s" if change else unit))
        values = self.dialog.map.values(name)
        hint = ""
        if values is not None:
            v = np.asarray(values, dtype=float)
            if change:
                t = np.asarray(self.dialog.map.run_time(), dtype=float)
                if len(t) == len(v) and len(v) > 1:
                    with np.errstate(all="ignore"):
                        v = np.gradient(v, t)
            v = v[np.isfinite(v)]
            if v.size:
                hint = f"{np.min(v):.3g} to {np.max(v):.3g}"
        self.value.setPlaceholderText(hint)
        self.value.setToolTip(f"In this run: {hint}" if hint else "")
        self.dialog.update_preview()

    def condition(self) -> Condition | None:
        value = parse_number(self.value.text())
        if value is None or not self.signal.currentText():
            return None
        return Condition(self.signal.currentText(), self.op.currentText(), value, self.measure.currentIndex() == 1)


class MarkDialog(QDialog):
    """Conditions on the run's signals (pick a signal, a comparison and a number) that make the map's *Mark where*
    expression, with how many places each choice finds."""

    def __init__(self, map_window: Any, conditions: list[Condition] | None = None, any_of: bool = False) -> None:
        super().__init__(map_window)
        self.map = map_window
        self.setWindowTitle("Mark where")
        self.resize(640, 260)
        self.names: list[str] = list(map_window.signal_names())
        self.rows: list[_Row] = []
        intro = QLabel("Mark the places on the route where these hold (where each stretch begins). For hard braking: "
                       "a speed, <i>its change per second</i>, &lt; −8.")  # fmt: skip
        intro.setWordWrap(True)
        self.join = QComboBox()
        self.join.addItems(["All of these", "Any of these"])
        self.join.setCurrentIndex(int(any_of))
        self.join.currentIndexChanged.connect(self.update_preview)
        self.rows_box = QVBoxLayout()
        add = QPushButton("Add a condition")
        add.clicked.connect(lambda: self.add_row())
        self.preview = QLabel(" ")
        self.preview.setWordWrap(True)
        self.preview.setObjectName("muted")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.join)
        layout.addLayout(self.rows_box)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(self.preview)
        layout.addStretch(1)
        layout.addWidget(self.buttons)
        for c in conditions or [None]:  # type: ignore[list-item]
            self.add_row(c)

    def add_row(self, condition: Condition | None = None) -> _Row:
        row = _Row(self, condition)
        self.rows.append(row)
        self.rows_box.addWidget(row)
        self._update_join()
        self.update_preview()
        return row

    def remove_row(self, row: _Row) -> None:
        if len(self.rows) > 1:
            self.rows.remove(row)
            row.deleteLater()
            self._update_join()
            self.update_preview()

    def _update_join(self) -> None:
        self.join.setVisible(len(self.rows) > 1)
        for r in self.rows:
            r.remove.setEnabled(len(self.rows) > 1)

    def conditions(self) -> list[Condition] | None:
        """The conditions, or None while a number is missing."""
        found = [r.condition() for r in getattr(self, "rows", [])]
        return None if not found or any(c is None for c in found) else [c for c in found if c is not None]

    def any_of(self) -> bool:
        return self.join.currentIndex() == 1

    def expression(self) -> str:
        conditions = self.conditions()
        return mark_expression(conditions, self.any_of()) if conditions else ""

    def update_preview(self) -> None:
        if not hasattr(self, "buttons"):
            return  # still being built
        text = self.expression()
        if not text:
            self.preview.setText("Type a number for each condition.")
        else:
            try:
                n = self.map.count_marks(text)
                self.preview.setText(f"{n} place{'s' if n != 1 else ''} in this run.  <code>{html.escape(text)}</code>")
            except ValueError as exc:
                self.preview.setText(str(exc))
                text = ""
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(text))
