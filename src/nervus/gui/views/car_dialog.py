"""The car's profile: fuel, engine size and the like (see :mod:`nervus.car`)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

from nervus.car import AFR, CarProfile


def _spin(lo: float, hi: float, value: float, decimals: int, suffix: str) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setValue(value)
    s.setSuffix(suffix)
    return s


class CarDialog(QDialog):
    def __init__(self, car: CarProfile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Car")
        self.name = QLineEdit(car.name)
        self.fuel = QComboBox()
        self.fuel.addItems(list(AFR))
        self.fuel.setCurrentText(car.fuel)
        self.displacement = _spin(0.1, 10.0, car.displacement, 2, " L")
        self.ve = _spin(0.5, 1.2, car.volumetric_efficiency, 2, "")
        self.ve.setToolTip("How well the cylinders fill (0.85 for most engines without a turbo); only used without "
                           "a MAF sensor")  # fmt: skip
        self.mass = _spin(300.0, 40000.0, car.mass, 0, " kg")
        self.tank = _spin(5.0, 1000.0, car.tank, 0, " L")
        self.price = _spin(0.0, 1000.0, car.price, 2, " per L")
        self.drag_area = _spin(0.1, 10.0, car.drag_area, 2, " m²")
        self.drag_area.setToolTip("The drag coefficient times the frontal area (0.6–0.7 for a car, 0.8–1.0 for an "
                                  "SUV or van); for the power at the wheels")  # fmt: skip
        self.rolling = _spin(0.001, 0.1, car.rolling, 3, "")
        self.rolling.setToolTip("The tyres' rolling resistance coefficient (0.010–0.015 on asphalt)")
        form = QFormLayout(self)
        for label, w in (("Name", self.name), ("Fuel", self.fuel), ("Engine size", self.displacement),
                         ("Volumetric efficiency", self.ve), ("Mass", self.mass), ("Tank", self.tank),
                         ("Fuel price", self.price), ("Drag area (Cd × A)", self.drag_area),
                         ("Rolling resistance", self.rolling)):  # fmt: skip
            form.addRow(label, w)
        note = QLabel("Without a fuel rate from the car, the fuel used is worked out from the air flow (petrol, E85, "
                      "LPG); a diesel needs its fuel rate. With the speed, the power at the wheels is worked out from "
                      "the mass, the drag area and the rolling resistance.")  # fmt: skip
        note.setWordWrap(True)
        note.setObjectName("muted")
        form.addRow(note)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def profile(self) -> CarProfile:
        return CarProfile(self.name.text().strip() or "My car", self.fuel.currentText(), self.displacement.value(),
                          self.ve.value(), self.mass.value(), self.tank.value(), self.price.value(),
                          self.drag_area.value(), self.rolling.value())  # fmt: skip
