"""One name for a value, whatever app or language logged it: *Fordonshastighet*, *Speed (OBD)* and
*Geschwindigkeit* all become *Vehicle speed*, so projects, computed signals and comparisons work on logs from any
scanner app::

    standard_name("Motor RPM", "rpm")          # "Engine speed"
    standard_name("Kylvätsketemperatur", "°C") # "Coolant temperature"

The names are matched whole (ignoring case, spaces, brackets and the unit in them), and only when the unit fits,
so *Speed (GPS)* stays apart from the speed the car reports.
"""

from __future__ import annotations

import re

STANDARD: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # standard name: (names in logs, in English, Swedish and German, as the common apps write them; units)
    "Vehicle speed": (("vehicle speed", "speed (obd)", "speed obd", "speed", "fordonshastighet", "hastighet",
                       "geschwindigkeit", "fahrzeuggeschwindigkeit", "vss"), ("km/h", "mph")),
    "Engine speed": (("engine rpm", "engine speed", "rpm", "motor rpm", "motorvarvtal", "varvtal", "motordrehzahl",
                      "drehzahl"), ("rpm", "1/min", "u/min")),
    "Coolant temperature": (("engine coolant temperature", "coolant temperature", "coolant", "coolant temp",
                             "kylvätsketemperatur", "kühlmitteltemperatur", "motortemperatur"), ("°c", "℃", "°f", "c")),
    "Intake air temperature": (("intake air temperature", "intake temperature", "iat", "insugningslufttemperatur",
                                "ansauglufttemperatur"), ("°c", "℃", "°f", "c")),
    "Engine load": (("engine load", "calculated engine load", "calculated load value", "load",
                     "beräknat värde för motorns belastning", "motorbelastning", "motorlast", "berechnete last"), ("%",)),
    "Throttle position": (("throttle position", "throttle", "throttle position(manifold)", "gasspjällsläge",
                           "drosselklappenstellung", "drosselklappe"), ("%",)),
    "Mass air flow": (("mass air flow", "maf", "maf air flow rate", "maf luftflöde", "luftmassenstrom"),
                      ("g/s", "g/sec")),
    "Manifold pressure": (("intake manifold pressure", "intake manifold absolute pressure", "map", "manifold pressure",
                           "insugningsrörets tryck", "saugrohrdruck", "ladedruck"), ("kpa", "psi", "bar")),
    "Fuel rate": (("engine fuel rate", "fuel rate", "fuel flow rate/hour", "beräknat momentant bränsleflöde",
                   "kraftstoffverbrauch pro stunde"), ("l/h", "l/hr")),
    "Fuel level": (("fuel level", "fuel tank level input", "bränslenivå", "tankinhalt", "kraftstofffüllstand"), ("%",)),
    "Battery voltage": (("control module voltage", "obd-modulspänning", "module voltage", "battery voltage",
                         "voltage (control module)", "batteriespannung", "steuergerätespannung"), ("v",)),
    "Timing advance": (("timing advance", "ignition timing", "tändförställning", "zündzeitpunkt"), ("°", "deg")),
    "Short-term fuel trim": (("short term fuel trim—bank 1", "short term fuel trim bank 1", "stft b1", "stft",
                              "kortsiktig bränsletrim bank 1"), ("%",)),
    "Long-term fuel trim": (("long term fuel trim—bank 1", "long term fuel trim bank 1", "ltft b1", "ltft",
                             "långsiktig bränsletrim bank 1"), ("%",)),
    "Ambient temperature": (("ambient air temperature", "ambient temperature", "omgivningstemperatur",
                             "außentemperatur", "umgebungstemperatur"), ("°c", "℃", "°f", "c")),
    "Oil temperature": (("engine oil temperature", "oil temperature", "oljetemperatur", "öltemperatur"),
                        ("°c", "℃", "°f", "c")),
}  # fmt: skip


def _key(name: str) -> str:
    text = re.sub(r"\[[^\]]*\]", "", name.lower())  # a unit in brackets
    return re.sub(r"\s+", " ", text.replace("_", " ")).strip()


_LOOKUP = {alias: std for std, (aliases, _units) in STANDARD.items() for alias in aliases}


def standard_name(name: str, unit: str = "") -> str | None:
    """The standard name of a logged value, if Nervus knows it (and its unit fits), else None."""
    std = _LOOKUP.get(_key(name))
    if std is None:
        return None
    units = STANDARD[std][1]
    if unit and unit.strip().lower() not in units:
        return None
    return std
