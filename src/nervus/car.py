"""A car's profile (fuel, engine size, mass, tank, fuel price) and what it lets Nervus work out from OBD-II values:
the fuel used when the car reports no fuel rate, from the air flow (MAF) or from the manifold pressure, engine
speed and intake temperature (*speed-density*), as Torque does, and the power at the wheels from the speed::

    car = CarProfile("Golf", "petrol", displacement=1.4)
    fuel_from_maf(np.array([10.0]))                                  # ≈ 3.3 L/h at 10 g/s of air
    maf_from_map(np.array([40.0]), np.array([2000.0]), np.array([30.0]), 1.4)   # ≈ 10 g/s
    estimate_power(t, speed_kmh, car)                                # kW at the wheels

A petrol engine burns about 14.7 g of air per g of fuel (lambda 1) almost all the time, so the air flow gives the
fuel well. A diesel runs lean by a varying amount, so its fuel cannot be found from the air: it needs the car's
fuel rate (PID 5E) or a manufacturer PID.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

AFR = {"petrol": 14.7, "e85": 9.8, "lpg": 15.5, "diesel": 14.5}
"""Grams of air per gram of fuel at lambda 1."""
DENSITY = {"petrol": 745.0, "e85": 785.0, "lpg": 540.0, "diesel": 832.0}
"""Grams per litre."""
R_AIR = 287.05
"""J/(kg·K)."""


@dataclass
class CarProfile:
    name: str = "My car"
    fuel: str = "petrol"
    """petrol, diesel, e85 or lpg."""
    displacement: float = 1.6
    """Litres (for the fuel from the manifold pressure when there is no MAF sensor)."""
    volumetric_efficiency: float = 0.85
    mass: float = 1400.0
    """kg, with the driver."""
    tank: float = 50.0
    """Litres."""
    price: float = 0.0
    """Per litre, in your currency (0: no cost shown)."""
    drag_area: float = 0.65
    """Cd × frontal area, m² (0.6–0.7 for a car, 0.8–1.0 for an SUV or van), for the power at the wheels."""
    rolling: float = 0.012
    """The tyres' rolling resistance coefficient (0.010–0.015 on asphalt)."""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> CarProfile:
        fields = cls.__dataclass_fields__
        return cls(**{k: type(getattr(cls(), k))(v) for k, v in d.items() if k in fields})

    def save(self, path: str | Path) -> Path:
        p = Path(path).with_suffix(".nervcar")
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return p

    @classmethod
    def load(cls, path: str | Path) -> CarProfile:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def maf_from_map(map_kpa: np.ndarray, rpm: np.ndarray, intake_c: np.ndarray, displacement: float,
                 volumetric_efficiency: float = 0.85) -> np.ndarray:  # fmt: skip
    """The air flow (g/s) of a four-stroke engine from the manifold pressure (kPa), engine speed (rpm) and intake
    temperature (°C): the air's density times the volume the cylinders draw in."""
    density = np.asarray(map_kpa, float) * 1000 / (R_AIR * (np.asarray(intake_c, float) + 273.15))  # kg/m³
    volume = displacement / 1000 * np.asarray(rpm, float) / 120 * volumetric_efficiency  # m³/s
    return density * volume * 1000


def fuel_from_maf(maf_gs: np.ndarray, fuel: str = "petrol", lambda_: np.ndarray | float = 1.0) -> np.ndarray:
    """The fuel rate (L/h) from the air flow (g/s) at the given lambda (1 for a petrol engine in closed loop)."""
    if fuel not in AFR:
        raise ValueError(f"unknown fuel {fuel!r}; one of {', '.join(AFR)}")
    return np.asarray(maf_gs, float) / (AFR[fuel] * np.asarray(lambda_, float)) / DENSITY[fuel] * 3600


def estimate_fuel(values: dict[str, np.ndarray], car: CarProfile) -> tuple[np.ndarray | None, str]:
    """The fuel rate (L/h) of a recording by its OBD names (``maf``, or ``map``, ``rpm`` and ``intake_temp``; and
    ``lambda_cmd`` if read), and how it was found; None (and why) if it cannot be."""
    if car.fuel == "diesel":
        return None, "a diesel's fuel cannot be found from its air: read the fuel rate (PID 5E) instead"
    lam = values.get("lambda_cmd")
    lam_used = np.where(np.isfinite(lam) & (lam > 0.5), lam, 1.0) if lam is not None else 1.0
    if "maf" in values:
        return fuel_from_maf(values["maf"], car.fuel, lam_used), "from the air flow (MAF)"
    if all(k in values for k in ("map", "rpm", "intake_temp")):
        maf = maf_from_map(values["map"], values["rpm"], values["intake_temp"], car.displacement,
                           car.volumetric_efficiency)  # fmt: skip
        return fuel_from_maf(maf, car.fuel, lam_used), (
            f"from the manifold pressure, engine speed and intake temperature ({car.displacement:g} L engine)"
        )
    return None, "needs the air flow (maf), or the manifold pressure, engine speed and intake temperature"


def estimate_power(t: np.ndarray, speed_kmh: np.ndarray, car: CarProfile) -> np.ndarray:
    """The power at the wheels (kW) from the speed, with the car's mass, drag area and rolling resistance (see
    :func:`nervus.inspector_project.wheel_power`; on a level road, within some 10 %). Negative while braking."""
    from nervus.inspector_project import wheel_power

    return wheel_power(t, speed_kmh, car.mass, car.drag_area, car.rolling)
