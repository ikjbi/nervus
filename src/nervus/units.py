"""Units to show values in: km/h or mph, °C or °F, L/100 km or mpg, kPa, bar or psi.

A log keeps its own units; the Data Inspector shows each quantity in the unit chosen for it::

    convert(np.array([100.0]), "km/h", {"speed": "mph"})   # (array([62.137...]), "mph")
    quantity("℃")                                          # "temperature"

Only units Nervus knows are converted; others are shown as they are.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import numpy as np

from nervus.core.types import Array

_Fn = Callable[[Array], Array]


def _scale(k: float) -> tuple[_Fn, _Fn]:
    return (lambda v: v * k), (lambda v: v / k)


QUANTITIES: dict[str, dict[str, tuple[_Fn, _Fn]]] = {
    # quantity: {unit: (from the first unit, back to it)}; the first unit is the reference
    "speed": {"km/h": _scale(1.0), "mph": _scale(1 / 1.609344), "m/s": _scale(1 / 3.6), "kn": _scale(1 / 1.852)},
    "temperature": {
        "°C": _scale(1.0),
        "°F": ((lambda v: v * 9 / 5 + 32), (lambda v: (v - 32) * 5 / 9)),
        "K": ((lambda v: v + 273.15), (lambda v: v - 273.15)),
    },
    "distance": {"km": _scale(1.0), "mi": _scale(1 / 1.609344)},
    "consumption": {
        "L/100 km": _scale(1.0),
        "mpg (US)": ((lambda v: 235.214583 / v), (lambda v: 235.214583 / v)),
        "mpg (UK)": ((lambda v: 282.480936 / v), (lambda v: 282.480936 / v)),
        "km/L": ((lambda v: 100.0 / v), (lambda v: 100.0 / v)),
    },
    "pressure": {"kPa": _scale(1.0), "bar": _scale(0.01), "psi": _scale(1 / 6.894757)},
    "fuel rate": {"L/h": _scale(1.0), "gal/h (US)": _scale(1 / 3.785412)},
    "volume": {"L": _scale(1.0), "gal (US)": _scale(1 / 3.785412), "gal (UK)": _scale(1 / 4.54609)},
}
"""The quantities and the units each can be shown in."""

_ALIASES: dict[str, tuple[str, str]] = {}
for _q, _units in QUANTITIES.items():
    for _u in _units:
        _ALIASES[_u.lower()] = (_q, _u)
_ALIASES.update({a: ("speed", "km/h") for a in ("kmh", "kph", "km/hr", "kmph")})
_ALIASES.update({a: ("speed", "mph") for a in ("mi/h", "miles/h")})
_ALIASES.update({a: ("temperature", "°C") for a in ("℃", "degc", "deg c", "c", "° c", "grad c")})
_ALIASES.update({a: ("temperature", "°F") for a in ("℉", "degf", "deg f", "f")})
_ALIASES.update({a: ("consumption", "L/100 km") for a in ("l/100km", "l/100 km", "l/100")})
_ALIASES.update({a: ("consumption", "mpg (US)") for a in ("mpg",)})
_ALIASES.update({a: ("pressure", "kPa") for a in ("kpa",)})
_ALIASES.update({a: ("fuel rate", "L/h") for a in ("l/h", "l/hr", "lph")})
_ALIASES.update({a: ("distance", "km") for a in ("kilometers", "kilometres")})
_ALIASES.update({a: ("distance", "mi") for a in ("miles",)})

METRIC = {q: next(iter(u)) for q, u in QUANTITIES.items()}
"""The first unit of every quantity: km/h, °C, km, L/100 km, kPa, L/h, L."""
US = {"speed": "mph", "temperature": "°F", "distance": "mi", "consumption": "mpg (US)", "pressure": "psi",
      "fuel rate": "gal/h (US)", "volume": "gal (US)"}  # fmt: skip
UK = {**US, "consumption": "mpg (UK)", "temperature": "°C", "fuel rate": "L/h", "volume": "L"}


_EVERYDAY = set(METRIC.values()) | set(US.values()) | set(UK.values())
"""The units of everyday use that follow the preference (a value in m/s or K stays in it)."""


def quantity(unit: str) -> str | None:
    """The quantity a unit measures (``"km/h"`` → ``"speed"``), None for a unit Nervus does not convert."""
    found = _ALIASES.get(unit.strip().lower())
    return found[0] if found else None


def convert(values: Array, unit: str, preferred: Mapping[str, str]) -> tuple[Array, str]:
    """*values* in *unit* shown in the unit *preferred* for its quantity: the values and the unit to show."""
    found = _ALIASES.get(unit.strip().lower())
    if found is None:
        return values, unit
    q, canonical = found
    if canonical not in _EVERYDAY:  # m/s, K or km/L were chosen on purpose: they stay
        return values, unit
    target = preferred.get(q)
    if target is None or target == canonical or target not in QUANTITIES[q]:
        return values, unit
    to_ref = QUANTITIES[q][canonical][1]
    from_ref = QUANTITIES[q][target][0]
    with np.errstate(divide="ignore", invalid="ignore"):
        v = from_ref(to_ref(np.asarray(values, dtype=float)))
    if q == "consumption":  # 0 L/100 km (coasting) is no consumption: infinitely many mpg is not a value to plot
        v = np.where(np.isfinite(v), v, np.nan)
    return v, target
