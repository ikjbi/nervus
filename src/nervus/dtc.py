"""Diagnostic trouble codes and readiness monitors (SAE J2012 and J1979), for reading a car's OBD-II port.

:func:`describe` gives the meaning of a generic code (``P0302`` → *Cylinder 2 misfire detected*): the common
generic codes are listed, and families such as the misfires, injectors, ignition coils and oxygen sensors are
read by their pattern (cylinder, bank, sensor). Manufacturer codes (``P1xxx``, ``B1xxx``, …) mean something
different for every make; they are named as such.

:func:`readiness` decodes mode 01 PID 01: the warning lamp (MIL), how many codes are stored, and which emission
monitors have run since the codes were last cleared. An inspection usually needs the lamp off and the monitors
complete (in many places one incomplete monitor is allowed, two from 1996-2000 in the US)::

    r = readiness(bytes([0x00, 0x07, 0x65, 0x04]))
    r.ready_for_inspection()      # (True, "the lamp is off and all monitors but 1 are complete (EVAP system); ...")
"""

from __future__ import annotations

from dataclasses import dataclass, field

GENERIC: dict[str, str] = {
    "P0010": "Camshaft position actuator circuit (bank 1)",
    "P0011": "Camshaft position timing over-advanced or system performance (bank 1)",
    "P0012": "Camshaft position timing over-retarded (bank 1)",
    "P0016": "Crankshaft/camshaft position correlation (bank 1 sensor A)",
    "P0017": "Crankshaft/camshaft position correlation (bank 1 sensor B)",
    "P0020": "Camshaft position actuator circuit (bank 2)",
    "P0021": "Camshaft position timing over-advanced or system performance (bank 2)",
    "P0030": "HO2S heater control circuit (bank 1 sensor 1)",
    "P0036": "HO2S heater control circuit (bank 1 sensor 2)",
    "P0087": "Fuel rail/system pressure too low",
    "P0088": "Fuel rail/system pressure too high",
    "P0100": "Mass or volume air flow circuit",
    "P0101": "Mass or volume air flow circuit range/performance",
    "P0102": "Mass or volume air flow circuit low input",
    "P0103": "Mass or volume air flow circuit high input",
    "P0105": "Manifold absolute pressure/barometric pressure circuit",
    "P0106": "Manifold absolute pressure/barometric pressure circuit range/performance",
    "P0107": "Manifold absolute pressure/barometric pressure circuit low input",
    "P0108": "Manifold absolute pressure/barometric pressure circuit high input",
    "P0110": "Intake air temperature sensor circuit",
    "P0111": "Intake air temperature sensor circuit range/performance",
    "P0112": "Intake air temperature sensor circuit low input",
    "P0113": "Intake air temperature sensor circuit high input",
    "P0115": "Engine coolant temperature circuit",
    "P0116": "Engine coolant temperature circuit range/performance",
    "P0117": "Engine coolant temperature circuit low input",
    "P0118": "Engine coolant temperature circuit high input",
    "P0120": "Throttle/pedal position sensor A circuit",
    "P0121": "Throttle/pedal position sensor A circuit range/performance",
    "P0122": "Throttle/pedal position sensor A circuit low input",
    "P0123": "Throttle/pedal position sensor A circuit high input",
    "P0125": "Insufficient coolant temperature for closed loop fuel control",
    "P0128": "Coolant thermostat (coolant temperature below thermostat regulating temperature)",
    "P0171": "System too lean (bank 1)",
    "P0172": "System too rich (bank 1)",
    "P0174": "System too lean (bank 2)",
    "P0175": "System too rich (bank 2)",
    "P0201": "Injector circuit/open, cylinder 1",
    "P0217": "Engine overtemperature condition",
    "P0234": "Turbocharger/supercharger overboost condition",
    "P0299": "Turbocharger/supercharger underboost",
    "P0300": "Random/multiple cylinder misfire detected",
    "P0325": "Knock sensor 1 circuit (bank 1 or single sensor)",
    "P0326": "Knock sensor 1 circuit range/performance (bank 1 or single sensor)",
    "P0327": "Knock sensor 1 circuit low input (bank 1 or single sensor)",
    "P0328": "Knock sensor 1 circuit high input (bank 1 or single sensor)",
    "P0330": "Knock sensor 2 circuit (bank 2)",
    "P0335": "Crankshaft position sensor A circuit",
    "P0336": "Crankshaft position sensor A circuit range/performance",
    "P0340": "Camshaft position sensor A circuit (bank 1 or single sensor)",
    "P0341": "Camshaft position sensor A circuit range/performance (bank 1 or single sensor)",
    "P0380": "Glow plug/heater circuit A",
    "P0400": "Exhaust gas recirculation flow",
    "P0401": "Exhaust gas recirculation flow insufficient detected",
    "P0402": "Exhaust gas recirculation flow excessive detected",
    "P0403": "Exhaust gas recirculation control circuit",
    "P0404": "Exhaust gas recirculation control circuit range/performance",
    "P0405": "Exhaust gas recirculation sensor A circuit low",
    "P0410": "Secondary air injection system",
    "P0420": "Catalyst system efficiency below threshold (bank 1)",
    "P0421": "Warm up catalyst efficiency below threshold (bank 1)",
    "P0430": "Catalyst system efficiency below threshold (bank 2)",
    "P0440": "Evaporative emission system",
    "P0441": "Evaporative emission system incorrect purge flow",
    "P0442": "Evaporative emission system leak detected (small leak)",
    "P0443": "Evaporative emission system purge control valve circuit",
    "P0446": "Evaporative emission system vent control circuit",
    "P0455": "Evaporative emission system leak detected (large leak)",
    "P0456": "Evaporative emission system leak detected (very small leak)",
    "P0457": "Evaporative emission system leak detected (fuel cap loose/off)",
    "P0460": "Fuel level sensor A circuit",
    "P0480": "Fan 1 control circuit",
    "P0500": "Vehicle speed sensor A",
    "P0501": "Vehicle speed sensor A range/performance",
    "P0505": "Idle air control system",
    "P0506": "Idle air control system RPM lower than expected",
    "P0507": "Idle air control system RPM higher than expected",
    "P0520": "Engine oil pressure sensor/switch circuit",
    "P0530": "A/C refrigerant pressure sensor A circuit",
    "P0560": "System voltage",
    "P0562": "System voltage low",
    "P0563": "System voltage high",
    "P0571": "Brake switch A circuit",
    "P0600": "Serial communication link",
    "P0601": "Internal control module memory check sum error",
    "P0602": "Control module programming error",
    "P0603": "Internal control module keep alive memory (KAM) error",
    "P0604": "Internal control module random access memory (RAM) error",
    "P0605": "Internal control module read only memory (ROM) error",
    "P0606": "Control module processor",
    "P0700": "Transmission control system (MIL request)",
    "P0705": "Transmission range sensor A circuit (PRNDL input)",
    "P0715": "Input/turbine speed sensor A circuit",
    "P0720": "Output speed sensor circuit",
    "P0725": "Engine speed input circuit",
    "P0730": "Incorrect gear ratio",
    "P0740": "Torque converter clutch solenoid circuit/open",
    "P0741": "Torque converter clutch solenoid circuit performance/stuck off",
    "P0750": "Shift solenoid A",
    "P0755": "Shift solenoid B",
    "P2002": "Diesel particulate filter efficiency below threshold (bank 1)",
    "P2096": "Post catalyst fuel trim system too lean (bank 1)",
    "P2097": "Post catalyst fuel trim system too rich (bank 1)",
    "P2135": "Throttle/pedal position sensor/switch A/B voltage correlation",
    "P2138": "Throttle/pedal position sensor/switch D/E voltage correlation",
    "P2187": "System too lean at idle (bank 1)",
    "P2188": "System too rich at idle (bank 1)",
    "P2195": "O2 sensor signal biased/stuck lean (bank 1 sensor 1)",
    "P2196": "O2 sensor signal biased/stuck rich (bank 1 sensor 1)",
    "P242F": "Diesel particulate filter restriction - ash accumulation",
    "P2463": "Diesel particulate filter restriction - soot accumulation",
    "U0001": "High speed CAN communication bus",
    "U0073": "Control module communication bus A off",
    "U0100": "Lost communication with ECM/PCM A",
    "U0101": "Lost communication with TCM",
    "U0121": "Lost communication with anti-lock brake system (ABS) control module",
    "U0140": "Lost communication with body control module",
    "U0151": "Lost communication with restraints control module",
    "U0155": "Lost communication with instrument panel cluster (IPC) control module",
}
"""The meanings of common generic codes (SAE J2012); see :func:`describe` for the families read by pattern."""

_O2_KINDS = {0: "circuit", 1: "circuit low voltage", 2: "circuit high voltage", 3: "circuit slow response",
             4: "circuit no activity detected", 5: "heater circuit"}  # fmt: skip


def _family(code: str) -> str | None:
    """The generic codes that come in numbered families: misfires, injectors, coils, oxygen sensors."""
    if code[0] != "P" or not code[1:].isdigit():
        return None
    n = int(code[1:])
    if 301 <= n <= 312:
        return f"Cylinder {n - 300} misfire detected"
    if 201 <= n <= 212:
        return f"Injector circuit/open, cylinder {n - 200}"
    if 351 <= n <= 362:
        return f"Ignition coil {chr(ord('A') + n - 351)} primary/secondary circuit (cylinder {n - 350})"
    if 130 <= n <= 147 or 150 <= n <= 167:  # oxygen sensors: 6 codes per sensor; bank 2 from P0150
        bank, k = (1, n - 130) if n < 150 else (2, n - 150)
        return f"O2 sensor {_O2_KINDS[k % 6]} (bank {bank} sensor {k // 6 + 1})"
    if n == 148:
        return "Fuel delivery error"
    if n == 149:
        return "Fuel timing error"
    return None


def describe(code: str) -> str:
    """The meaning of a trouble code: a known generic code, a code of a numbered family, or its category
    (SAE J2012: P0, P2 and P34-P39 are generic; for B, C and U only 0 is; 1 and 2 belong to the maker)."""
    code = code.strip().upper()
    if len(code) != 5 or code[0] not in "PCBU":
        return "not a trouble code"
    if code in GENERIC:
        return GENERIC[code]
    found = _family(code)
    if found:
        return found
    system = {"P": "powertrain", "C": "chassis", "B": "body", "U": "network"}[code[0]]
    generic = code[1] == "0" or (code[0] == "P" and (code[1] == "2" or (code[1] == "3" and code[2] in "456789")))
    return f"{'generic (SAE)' if generic else 'manufacturer-specific'} {system} code"


# ---------------------------------------------------------------------------------------------- readiness

CONTINUOUS = ("Misfire", "Fuel system", "Components")
SPARK = ("Catalyst", "Heated catalyst", "EVAP system", "Secondary air system", "A/C refrigerant",
         "Oxygen sensor", "Oxygen sensor heater", "EGR system")  # fmt: skip
"""The non-continuous monitors of a petrol engine (mode 01 PID 01 bytes C and D, bit 0 first)."""
COMPRESSION = ("NMHC catalyst", "NOx/SCR aftertreatment", "", "Boost pressure", "", "Exhaust gas sensor",
               "PM filter", "EGR and/or VVT system")  # fmt: skip
"""The non-continuous monitors of a diesel engine."""


@dataclass
class Monitor:
    name: str
    complete: bool
    continuous: bool = False


@dataclass
class Readiness:
    """Mode 01 PID 01: the lamp, the number of codes and the monitors the engine has."""

    mil: bool
    codes: int
    diesel: bool
    monitors: list[Monitor] = field(default_factory=list)
    """Only the monitors the engine supports."""

    def incomplete(self) -> list[str]:
        return [m.name for m in self.monitors if not m.complete]

    def ready_for_inspection(self, allowed_incomplete: int = 1) -> tuple[bool, str]:
        """Whether an emissions inspection would likely pass the OBD part: the lamp off and at most
        *allowed_incomplete* monitors not complete (rules differ by country and model year: check yours)."""
        problems = []
        if self.mil:
            problems.append("the warning lamp (MIL) is on")
        missing = self.incomplete()
        if len(missing) > allowed_incomplete:
            problems.append(f"{len(missing)} monitors not complete: {', '.join(missing)}")
        if problems:
            return False, "; ".join(problems)
        if missing:
            n = len(missing)
            return True, (f"the lamp is off and all monitors but {n} are complete ({', '.join(missing)}); "
                          f"{'one is' if n == 1 else f'{n} are'} usually allowed")  # fmt: skip
        return True, "the lamp is off and the monitors are complete"


def readiness(data: bytes) -> Readiness:
    """Decode the four data bytes of mode 01 PID 01 (SAE J1979)."""
    if len(data) < 4:
        raise ValueError("mode 01 PID 01 has four data bytes")
    a, b, c, d = data[0], data[1], data[2], data[3]
    diesel = bool(b & 0x08)
    monitors = [Monitor(name, not (b >> (4 + k)) & 1, True) for k, name in enumerate(CONTINUOUS) if (b >> k) & 1]
    names = COMPRESSION if diesel else SPARK
    for k, name in enumerate(names):
        if name and (c >> k) & 1:
            monitors.append(Monitor(name, not (d >> k) & 1))
    return Readiness(bool(a & 0x80), a & 0x7F, diesel, monitors)
