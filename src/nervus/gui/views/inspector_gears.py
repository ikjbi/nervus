"""Measure a car's gear ratios from the drives in the Data Inspector, so ``gear()`` numbers every drive the same
way: the ratios found in all the runs together, each with the gear it most likely is, for the user to check."""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from nervus.inspector_project import FoundGear, drive_signals, find_gear_ratios


def ratio_list(found: list[tuple[int, float]], gears: int) -> list[float]:
    """The car's ratio in each gear, 1st first, for ``gear()``: 0 for a gear not found. *found*: (gear, ratio)."""
    out = [0.0] * gears
    for gear, ratio in found:
        if 1 <= gear <= gears:
            out[gear - 1] = ratio
    return out


def ratios_text(ratios: list[float]) -> str:
    return "[" + ", ".join(f"{r:g}" for r in ratios) + "]"


class GearRatiosDialog(QDialog):
    """The gears found in every run of the Data Inspector, with the gear number each most likely is: change a
    number where you know better (*3rd at 50 km/h is about 2050 rpm*), and OK gives the ratios to ``gear()``."""

    COLUMNS = ("Gear", "rpm per km/h", "rpm at 50 km/h", "Usual speed", "Share of driving")

    def __init__(self, inspector: Any, gears: int = 6) -> None:
        super().__init__(inspector)
        self.inspector = inspector
        self.setWindowTitle("Measure the gear ratios")
        self.resize(620, 420)
        self.drives = self._drives()
        intro = QLabel(
            "In a gear, engine speed and vehicle speed keep the same ratio. These are the ratios found in "
            f"<b>{len(self.drives)} run{'s' if len(self.drives) != 1 else ''}</b> of the list, together. Check "
            "the gear numbers: at a speed you know, which gear were you in, and at what engine speed? A gear "
            "you never held long enough is not found (often 1st): it stays out."
        )
        intro.setWordWrap(True)
        self.gears = QSpinBox()
        self.gears.setRange(1, 10)
        self.gears.setValue(gears)
        self.gears.setSuffix(" forward gears")
        self.gears.valueChanged.connect(self.measure)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.note = QLabel(" ")
        self.note.setWordWrap(True)
        self.note.setObjectName("muted")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        top = QHBoxLayout()
        top.addWidget(QLabel("The car has"))
        top.addWidget(self.gears)
        top.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        self.found: list[FoundGear] = []
        self.measure()

    def _drives(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """(engine speed, vehicle speed in km/h) of every run that has both, between their own samples."""
        insp, out = self.inspector, []
        for run in insp.sim.runs:

            def unit(name: str, run: Any = run) -> str:
                return str(insp.unit(run, name, raw=True))

            rpm, speed = drive_signals(insp.shown_names(run), unit)
            if rpm and speed:
                a, b = insp._between_samples(run, rpm), insp._between_samples(run, speed)
                if a is not None and b is not None:
                    out.append((a, b))
        return out

    def measure(self) -> None:
        n = self.gears.value()
        self.found = find_gear_ratios(self.drives, n)
        self.table.setRowCount(len(self.found))
        for row, g in enumerate(self.found):
            box = QComboBox()
            box.addItems([str(k) for k in range(1, n + 1)])
            box.setCurrentIndex(min(g.gear, n) - 1)
            box.currentIndexChanged.connect(self.check)
            self.table.setCellWidget(row, 0, box)
            for col, text in enumerate((f"{g.ratio:g}", f"{g.ratio * 50:.0f}", f"{g.speed:.0f} km/h",
                                        f"{100 * g.share:.0f} %"), start=1):  # fmt: skip
                self.table.setItem(row, col, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.check()

    def chosen(self) -> list[tuple[int, float]]:
        """(gear, ratio) of each row as the user numbered it."""
        boxes = [self.table.cellWidget(row, 0) for row in range(len(self.found))]
        return [(box.currentIndex() + 1 if isinstance(box, QComboBox) else g.gear, g.ratio)
                for box, g in zip(boxes, self.found, strict=True)]  # fmt: skip

    def ratios(self) -> list[float]:
        return ratio_list(self.chosen(), self.gears.value())

    def check(self) -> bool:
        problem = ""
        numbers = [gear for gear, _r in self.chosen()]
        ratios = [r for _g, r in sorted(self.chosen())]
        if not self.drives:
            problem = "No run has both an engine speed (rpm) and a vehicle speed (km/h)."
        elif not self.found:
            problem = "Too little driving to find the gears: load a few drives into the list."
        elif len(set(numbers)) < len(numbers):
            problem = "Two ratios have the same gear number."
        elif ratios != sorted(ratios, reverse=True):
            problem = "A higher gear needs a lower ratio (fewer revs at the same speed): check the numbers."
        self.note.setText(problem or f"gear(…, {ratios_text(self.ratios())}) (0: a gear not found)")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not problem)
        return not problem
