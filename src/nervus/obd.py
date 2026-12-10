"""OBD-II: read live data from a car through its diagnostic port (read-only).

Every petrol car since 2001 (EU) / 1996 (US) and diesel since 2004 has an OBD-II port. With an **ELM327**
adapter (USB, Bluetooth, Bluetooth LE or WiFi, see :mod:`nervus.obd_link`) you can read standard values such as engine speed, coolant temperature
or throttle position, defined by SAE J1979 as *mode 01 PIDs*. This module decodes those PIDs, talks to an
ELM327, and records a drive into a Nervus result file that you can plot in the Data Inspector or replay as a
test input::

    uv run python -m nervus.obd pids                                    # list the known PIDs
    uv run python -m nervus.obd record --port /dev/tty.usbserial-1110 \\
        --pids rpm,speed,coolant_temp,throttle --duration 120 --out drive.nervres

Nervus also reads **trouble codes** (stored, pending and permanent), the freeze frame and the VIN::

    uv run python -m nervus.obd dtc --port /dev/tty.usbserial-1110
    uv run python -m nervus.obd dtc --ble vLinker                      # Bluetooth LE, by name
    uv run python -m nervus.obd dtc --wifi 192.168.0.10:35000          # WiFi

Manufacturer PIDs (mode 22 and 21: the gear, the oil temperature, …) are read with definitions such as Torque's,
see :mod:`nervus.obd_custom`; ``record --custom my_car.nervpid --pids rpm,oil_temp``.

Nervus sends *read* requests (modes 01, 02, 03, 06, 07, 09, 0A, and 21 and 22 for manufacturer PIDs). The one
exception is :meth:`Elm327.clear_codes` (mode 04), only when asked for: it also resets the emissions readiness
monitors. Nervus never writes to or reprograms the car's ECUs over OBD-II.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import numpy as np

from nervus.core.errors import install_hint
from nervus.sim.result import SimResult, SimStats

if TYPE_CHECKING:
    from nervus.dtc import Readiness
    from nervus.obd_custom import CustomPid
    from nervus.triggers import Trigger


@dataclass(frozen=True)
class Pid:
    pid: int
    name: str
    description: str
    unit: str
    n_bytes: int
    decode: Callable[[bytes], float]
    scale: float = 1.0
    """Physical value = raw · scale + offset (raw: the data bytes as one unsigned number); used to encode."""
    offset: float = 0.0
    start: int = 0
    """For a PID that holds several values (boost: the target and the actual), where this one starts in its data
    bytes; *n_bytes* is the length of the whole answer, *width* that of this value."""
    width: int = 0
    """Bytes of this value (0: all *n_bytes*)."""
    bit: int = -1
    """For a value of a PID that starts with a sensor-support byte (``start`` ≥ 1): the bit of that byte that says
    whether the car has this sensor (-1: no support byte)."""

    @property
    def request(self) -> str:
        return f"01{self.pid:02X}"

    def encode(self, value: float) -> bytes:
        """The data bytes for ``value`` (rounded, limited to what the bytes can hold): for a simulated ECU. A part
        of a PID with several values fills its own bytes (the others are 0), and its bit of the sensor-support
        byte at the start."""
        width = self.width or self.n_bytes
        top = 256**width - 1
        raw = round((float(value) - self.offset) / self.scale) if np.isfinite(value) else 0
        out = bytearray(self.n_bytes)
        if self.start:
            out[0] = 1 << max(self.bit, 0)
        out[self.start : self.start + width] = int(min(max(raw, 0), top)).to_bytes(width, "big")
        return bytes(out)

    def value(self, data: bytes) -> float | None:
        """This value in the data bytes of its PID's answer; None if they do not hold it (too short, or the
        support byte says the car has no such sensor). See :func:`part_values`."""
        if self.bit >= 0:
            return part_values(self.pid, data).get(self.name)
        return float(self.decode(data[: self.n_bytes])) if len(data) >= self.n_bytes else None


def _a(d: bytes) -> int:
    return d[0]


def _ab(d: bytes) -> int:
    return 256 * d[0] + d[1]


def _linear(pid: int, name: str, description: str, unit: str, n: int, scale: float, offset: float = 0.0,
            start: int = 0, width: int = 0, signed: bool = False, bit: int = -1) -> Pid:  # fmt: skip
    """A PID whose value is (raw · scale + offset), raw being its ``n`` data bytes; or, for a PID of several
    values, the *width* bytes from *start* of its ``n``."""
    w = width or n

    def decode(d: bytes) -> float:
        return int.from_bytes(d[start : start + w], "big", signed=signed) * scale + offset

    return Pid(pid, name, description, unit, n, decode, scale, offset, start, width, bit)


def _parts(pid: int, n: int, *values: tuple[str, str, str, int, int, float, float]) -> tuple[Pid, ...]:
    """The values of a PID that holds several: (name, description, unit, start, width, scale, offset) each. Its
    first byte says which sensors the car has: bit 0 the first value, bit 1 the second …"""
    return tuple(
        _linear(pid, nm, d, u, n, sc, off, st, w, bit=k) for k, (nm, d, u, st, w, sc, off) in enumerate(values)
    )


_PCT, _TRIM = 100 / 255, 100 / 128
_O2 = tuple(f"bank {1 + k // 4} sensor {1 + k % 4}" for k in range(8))


# fmt: off
STANDARD_PIDS: tuple[Pid, ...] = (
    # SAE J1979 / ISO 15031-5, mode 01: every PID with a physical value (status bit fields are left out). Which
    # of them a car answers, it says itself (PIDs 00, 20, 40 …): the recorder offers only those.
    _linear(0x04, "engine_load", "Calculated engine load", "%", 1, _PCT),
    _linear(0x05, "coolant_temp", "Engine coolant temperature", "°C", 1, 1.0, -40.0),
    _linear(0x06, "stft_b1", "Short-term fuel trim, bank 1", "%", 1, _TRIM, -100.0),
    _linear(0x07, "ltft_b1", "Long-term fuel trim, bank 1", "%", 1, _TRIM, -100.0),
    _linear(0x08, "stft_b2", "Short-term fuel trim, bank 2", "%", 1, _TRIM, -100.0),
    _linear(0x09, "ltft_b2", "Long-term fuel trim, bank 2", "%", 1, _TRIM, -100.0),
    _linear(0x0A, "fuel_pressure", "Fuel pressure (gauge)", "kPa", 1, 3.0),
    _linear(0x0B, "map", "Intake manifold absolute pressure", "kPa", 1, 1.0),
    _linear(0x0C, "rpm", "Engine speed", "rpm", 2, 0.25),
    _linear(0x0D, "speed", "Vehicle speed", "km/h", 1, 1.0),
    _linear(0x0E, "timing_advance", "Ignition timing advance before TDC", "°", 1, 0.5, -64.0),
    _linear(0x0F, "intake_temp", "Intake air temperature", "°C", 1, 1.0, -40.0),
    _linear(0x10, "maf", "Mass air flow", "g/s", 2, 0.01),
    _linear(0x11, "throttle", "Throttle position", "%", 1, _PCT),
    _linear(0x14, "o2_b1s1", "Oxygen sensor voltage, bank 1 sensor 1", "V", 2, 0.005, 0.0, 0, 1),
    *(
        _linear(0x14 + k, f"o2_b{1 + k // 4}s{1 + k % 4}", f"Oxygen sensor voltage, {_O2[k]}", "V", 2, 0.005, 0.0, 0, 1)
        for k in range(1, 8)
    ),
    _linear(0x1F, "run_time", "Time since engine start", "s", 2, 1.0),
    _linear(0x21, "distance_mil", "Distance driven with the check-engine lamp on", "km", 2, 1.0),
    _linear(0x22, "fuel_rail_pressure_vac", "Fuel rail pressure (relative to manifold vacuum)", "kPa", 2, 0.079),
    _linear(0x23, "fuel_rail_pressure", "Fuel rail pressure (gauge; diesel and direct injection)", "kPa", 2, 10.0),
    *(
        _linear(
            0x24 + k, f"lambda_o2s{k + 1}", f"Wide-band oxygen sensor {k + 1}: lambda", "-", 4, 2 / 65536, 0.0, 0, 2
        )
        for k in range(8)
    ),
    _linear(0x2C, "egr_cmd", "Commanded EGR (exhaust gas recirculation)", "%", 1, _PCT),
    _linear(0x2D, "egr_error", "EGR error (actual against commanded)", "%", 1, _TRIM, -100.0),
    _linear(0x2E, "evap_purge_cmd", "Commanded evaporative purge", "%", 1, _PCT),
    _linear(0x2F, "fuel_level", "Fuel tank level", "%", 1, _PCT),
    _linear(0x30, "warmups_cleared", "Warm-ups since the trouble codes were cleared", "", 1, 1.0),
    _linear(0x31, "distance_cleared", "Distance since the trouble codes were cleared", "km", 2, 1.0),
    _linear(0x32, "evap_pressure", "Evaporative system vapour pressure", "Pa", 2, 0.25, signed=True),
    _linear(0x33, "baro", "Barometric pressure", "kPa", 1, 1.0),
    *(
        p
        for k in range(8)
        for p in _parts(
            0x34 + k,
            4,
            (
                f"lambda_o2s{k + 1}_c",
                f"Wide-band oxygen sensor {k + 1} (current type): lambda",
                "-",
                0,
                2,
                2 / 65536,
                0.0,
            ),
            (f"o2s{k + 1}_current", f"Wide-band oxygen sensor {k + 1}: pump current", "mA", 2, 2, 1 / 256, -128.0),
        )
    ),
    _linear(0x3C, "cat_temp_b1s1", "Catalyst temperature, bank 1 sensor 1", "°C", 2, 0.1, -40.0),
    _linear(0x3D, "cat_temp_b2s1", "Catalyst temperature, bank 2 sensor 1", "°C", 2, 0.1, -40.0),
    _linear(0x3E, "cat_temp_b1s2", "Catalyst temperature, bank 1 sensor 2", "°C", 2, 0.1, -40.0),
    _linear(0x3F, "cat_temp_b2s2", "Catalyst temperature, bank 2 sensor 2", "°C", 2, 0.1, -40.0),
    _linear(0x42, "module_voltage", "Control module voltage", "V", 2, 0.001),
    _linear(0x43, "absolute_load", "Absolute load value", "%", 2, _PCT),
    _linear(0x44, "lambda_cmd", "Commanded air-fuel equivalence ratio (lambda)", "-", 2, 2 / 65536),
    _linear(0x45, "rel_throttle", "Relative throttle position", "%", 1, _PCT),
    _linear(0x46, "ambient_temp", "Ambient air temperature", "°C", 1, 1.0, -40.0),
    _linear(0x47, "throttle_b", "Absolute throttle position B", "%", 1, _PCT),
    _linear(0x48, "throttle_c", "Absolute throttle position C", "%", 1, _PCT),
    _linear(0x49, "pedal_d", "Accelerator pedal position D", "%", 1, _PCT),
    _linear(0x4A, "pedal_e", "Accelerator pedal position E", "%", 1, _PCT),
    _linear(0x4B, "pedal_f", "Accelerator pedal position F", "%", 1, _PCT),
    _linear(0x4C, "throttle_cmd", "Commanded throttle actuator", "%", 1, _PCT),
    _linear(0x4D, "time_mil", "Time run with the check-engine lamp on", "min", 2, 1.0),
    _linear(0x4E, "time_cleared", "Time since the trouble codes were cleared", "min", 2, 1.0),
    _linear(0x52, "ethanol", "Ethanol fuel share", "%", 1, _PCT),
    _linear(0x53, "evap_abs_pressure", "Absolute evaporative system vapour pressure", "kPa", 2, 0.005),
    _linear(0x54, "evap_pressure_wide", "Evaporative system vapour pressure (wide range)", "Pa", 2, 1.0, signed=True),
    *(
        p
        for k, b in enumerate(("1", "2"))
        for p in _parts(
            0x55 + 2 * k,
            2,
            (f"st_o2_trim_b{b}", f"Short-term secondary oxygen sensor trim, bank {b}", "%", 0, 1, _TRIM, -100.0),
            (
                f"st_o2_trim_b{int(b) + 2}",
                f"Short-term secondary oxygen sensor trim, bank {int(b) + 2}",
                "%",
                1,
                1,
                _TRIM,
                -100.0,
            ),
        )
    ),
    *(
        p
        for k, b in enumerate(("1", "2"))
        for p in _parts(
            0x56 + 2 * k,
            2,
            (f"lt_o2_trim_b{b}", f"Long-term secondary oxygen sensor trim, bank {b}", "%", 0, 1, _TRIM, -100.0),
            (
                f"lt_o2_trim_b{int(b) + 2}",
                f"Long-term secondary oxygen sensor trim, bank {int(b) + 2}",
                "%",
                1,
                1,
                _TRIM,
                -100.0,
            ),
        )
    ),
    _linear(0x59, "fuel_rail_abs", "Fuel rail absolute pressure", "kPa", 2, 10.0),
    _linear(0x5A, "rel_pedal", "Relative accelerator pedal position", "%", 1, _PCT),
    _linear(0x5B, "hybrid_battery", "Hybrid battery pack remaining life", "%", 1, _PCT),
    _linear(0x5C, "oil_temp", "Engine oil temperature", "°C", 1, 1.0, -40.0),
    _linear(0x5D, "injection_timing", "Fuel injection timing", "°", 2, 1 / 128, -210.0),
    _linear(0x5E, "fuel_rate", "Engine fuel rate", "L/h", 2, 0.05),
    _linear(0x61, "torque_demand", "Driver's demand engine torque", "%", 1, 1.0, -125.0),
    _linear(0x62, "torque_actual", "Actual engine torque", "%", 1, 1.0, -125.0),
    _linear(0x63, "torque_reference", "Engine reference torque (100 % of the two above)", "N·m", 2, 1.0),
    *_parts(
        0x66,
        5,
        ("maf_a", "Mass air flow sensor A", "g/s", 1, 2, 1 / 32, 0.0),
        ("maf_b", "Mass air flow sensor B", "g/s", 3, 2, 1 / 32, 0.0),
    ),
    *_parts(
        0x67,
        3,
        ("coolant_temp_1", "Engine coolant temperature, sensor 1", "°C", 1, 1, 1.0, -40.0),
        ("coolant_temp_2", "Engine coolant temperature, sensor 2", "°C", 2, 1, 1.0, -40.0),
    ),
    *_parts(
        0x68,
        7,
        ("intake_temp_1", "Intake air temperature, bank 1 sensor 1", "°C", 1, 1, 1.0, -40.0),
        ("intake_temp_2", "Intake air temperature, bank 1 sensor 2", "°C", 2, 1, 1.0, -40.0),
    ),
    *_parts(
        0x69,
        7,
        ("egr_a_cmd", "Commanded EGR A duty cycle or position", "%", 1, 1, _PCT, 0.0),
        ("egr_a", "Actual EGR A duty cycle or position", "%", 2, 1, _PCT, 0.0),
        ("egr_a_error", "EGR A error", "%", 3, 1, _TRIM, -100.0),
    ),
    *_parts(
        0x6A,
        5,
        ("intake_air_cmd", "Commanded diesel intake air flow A (throttle)", "%", 1, 1, _PCT, 0.0),
        ("intake_air", "Relative diesel intake air flow A position", "%", 2, 1, _PCT, 0.0),
    ),
    *_parts(
        0x6B,
        5,
        ("egr_temp_b1s1", "EGR temperature, bank 1 sensor 1", "°C", 1, 1, 1.0, -40.0),
        ("egr_temp_b1s2", "EGR temperature, bank 1 sensor 2", "°C", 2, 1, 1.0, -40.0),
    ),
    *_parts(
        0x6C,
        5,
        ("throttle_a_cmd", "Commanded throttle actuator A", "%", 1, 1, _PCT, 0.0),
        ("throttle_a", "Relative throttle A position", "%", 2, 1, _PCT, 0.0),
    ),
    *_parts(
        0x6F,
        3,
        ("compressor_inlet_a", "Turbocharger compressor inlet pressure, sensor A", "kPa", 1, 1, 1.0, 0.0),
        ("compressor_inlet_b", "Turbocharger compressor inlet pressure, sensor B", "kPa", 2, 1, 1.0, 0.0),
    ),
    *_parts(
        0x70,
        10,
        ("boost_cmd", "Commanded boost pressure A (absolute)", "kPa", 1, 2, 0.03125, 0.0),
        ("boost", "Boost pressure sensor A (absolute)", "kPa", 3, 2, 0.03125, 0.0),
    ),
    *_parts(
        0x71,
        6,
        ("vgt_cmd", "Commanded variable geometry turbo A position", "%", 1, 1, _PCT, 0.0),
        ("vgt", "Variable geometry turbo A position", "%", 2, 1, _PCT, 0.0),
    ),
    *_parts(
        0x72,
        5,
        ("wastegate_cmd", "Commanded wastegate A", "%", 1, 1, _PCT, 0.0),
        ("wastegate", "Wastegate A position", "%", 2, 1, _PCT, 0.0),
    ),
    *_parts(
        0x73,
        5,
        ("exhaust_pressure_b1", "Exhaust pressure, bank 1", "kPa", 1, 2, 0.01, 0.0),
        ("exhaust_pressure_b2", "Exhaust pressure, bank 2", "kPa", 3, 2, 0.01, 0.0),
    ),
    *_parts(
        0x74,
        5,
        ("turbo_rpm_a", "Turbocharger A speed", "rpm", 1, 2, 10.0, 0.0),
        ("turbo_rpm_b", "Turbocharger B speed", "rpm", 3, 2, 10.0, 0.0),
    ),
    *_parts(
        0x77,
        5,
        ("charge_air_temp_b1s1", "Charge air cooler temperature, bank 1 sensor 1", "°C", 1, 1, 1.0, -40.0),
        ("charge_air_temp_b1s2", "Charge air cooler temperature, bank 1 sensor 2", "°C", 2, 1, 1.0, -40.0),
    ),
    *(
        p
        for k, b in enumerate(("1", "2"))
        for p in _parts(
            0x78 + k,
            9,
            *(
                (f"egt_b{b}s{s}", f"Exhaust gas temperature, bank {b} sensor {s}", "°C", 1 + 2 * (s - 1), 2, 0.1, -40.0)
                for s in range(1, 5)
            ),
        )
    ),
    *(
        p
        for k, b in enumerate(("1", "2"))
        for p in _parts(
            0x7A + k,
            7,
            (f"dpf_dp_b{b}", f"Diesel particulate filter differential pressure, bank {b}", "kPa", 1, 2, 0.01, 0.0),
            (f"dpf_inlet_pressure_b{b}", f"Diesel particulate filter inlet pressure, bank {b}", "kPa", 3, 2, 0.01, 0.0),
            (
                f"dpf_outlet_pressure_b{b}",
                f"Diesel particulate filter outlet pressure, bank {b}",
                "kPa",
                5,
                2,
                0.01,
                0.0,
            ),
        )
    ),
    *_parts(
        0x7C,
        9,
        ("dpf_temp_in_b1", "Diesel particulate filter inlet temperature, bank 1", "°C", 1, 2, 0.1, -40.0),
        ("dpf_temp_out_b1", "Diesel particulate filter outlet temperature, bank 1", "°C", 3, 2, 0.1, -40.0),
    ),
    *_parts(
        0x7F,
        13,
        ("engine_run_time", "Total engine run time", "s", 1, 4, 1.0, 0.0),
        ("engine_idle_time", "Total engine idle run time", "s", 5, 4, 1.0, 0.0),
    ),
    *_parts(
        0x83,
        9,
        ("nox_b1s1", "NOx sensor concentration, bank 1 sensor 1", "ppm", 1, 2, 1.0, 0.0),
        ("nox_b1s2", "NOx sensor concentration, bank 1 sensor 2", "ppm", 3, 2, 1.0, 0.0),
    ),
    *_parts(
        0x87,
        5,
        ("map_a", "Intake manifold absolute pressure, sensor A", "kPa", 1, 2, 1 / 32, 0.0),
        ("map_b", "Intake manifold absolute pressure, sensor B", "kPa", 3, 2, 1 / 32, 0.0),
    ),
    _linear(0x8E, "friction_torque", "Engine friction torque", "%", 1, 1.0, -125.0),
    _linear(0xA2, "cylinder_fuel_rate", "Cylinder fuel rate", "mg/stroke", 2, 1 / 32),
    _linear(0xA6, "odometer", "Odometer", "km", 4, 0.1),
)
# fmt: on
PIDS: dict[str, Pid] = {p.name: p for p in STANDARD_PIDS}
"""The standard values Nervus can ask a car for and decode, by name."""
BY_NUMBER = {p.pid: p for p in reversed(STANDARD_PIDS)}
"""The (first) value of each PID number."""
ALL_BY_NUMBER: dict[int, list[Pid]] = {}
"""Every value of each PID number (several for boost, exhaust temperatures …)."""
for _p in STANDARD_PIDS:
    ALL_BY_NUMBER.setdefault(_p.pid, []).append(_p)


def part_values(number: int, data: bytes) -> dict[str, float | None]:
    """The values of a PID of several (boost, exhaust temperatures …) in the data bytes of its answer, by name.

    The first byte says which sensors the car has; a value whose bit is not set is None. A full answer has every
    value in its place. Some cars (Kia, Hyundai) answer shorter: the support byte, then only the sensors that are
    there, one after another. Both are read; what an answer is too short for is None. A short answer whose
    support byte is 0 but that holds data anyway (a 2016 Kia Ceed: ``66 00 01 7D``, the MAF) has its values in
    order, as far as its bytes go.
    """
    parts = ALL_BY_NUMBER.get(number, [])
    if not data or not parts:
        return {p.name: None for p in parts}
    have = data[0]
    full = len(data) >= parts[0].n_bytes
    if not full and have == 0 and len(data) > 1:  # no sensor announced, yet some bytes: every one, in order
        have = 0xFF
    out: dict[str, float | None] = {}
    k = 1
    for p in parts:
        w = p.width or p.n_bytes
        if not have >> p.bit & 1:
            out[p.name] = None
            continue
        if full:
            out[p.name] = float(p.decode(data[: p.n_bytes]))
        elif k + w <= len(data):
            placed = bytearray(p.n_bytes)
            placed[p.start : p.start + w] = data[k : k + w]
            out[p.name] = float(p.decode(bytes(placed)))
        else:
            out[p.name] = None
        k += w
    return out


class ObdError(Exception):
    pass


class RecordingInterruptedError(ObdError):
    """The link to the car failed during a recording; ``result`` holds what was recorded until then."""

    def __init__(self, message: str, result: SimResult) -> None:
        super().__init__(message)
        self.result = result


def parse_response(text: str, mode: int, pid: int) -> bytes | None:
    """Data bytes of an ELM327 reply such as ``"41 0C 1A F8"`` (``None`` for ``NO DATA``).

    Handles echo, spaces or no spaces, ``SEARCHING...``, several lines and several ECUs answering (the first
    matching answer is used).
    """
    want = f"{0x40 + mode:02X}{pid:02X}"
    for line in text.replace("\r", "\n").split("\n"):
        compact = line.strip().replace(" ", "").upper()
        if not compact or compact.startswith(("SEARCHING", ">")):
            continue
        if "NODATA" in compact or "ERROR" in compact or "UNABLETOCONNECT" in compact:
            return None
        k = compact.find(want)
        if k >= 0:
            hexdata = compact[k + len(want) :]
            try:
                return bytes.fromhex(hexdata[: (len(hexdata) // 2) * 2])
            except ValueError:
                continue
    return None


def answer_data(text: str, mode: int, pid: int) -> bytes | None:
    """The data bytes of the answer to one PID, also when it is a CAN multi-frame message (an exhaust
    temperature's 9 bytes come in two frames); None for ``NO DATA``."""
    head = bytes([0x40 + mode, pid])
    for r in _responses(text):
        if r[:2] == head:
            return r[2:]
    return parse_response(text, mode, pid)


def supported_from_bitmask(base: int, data: bytes) -> set[int]:
    """PIDs announced as supported by a reply to PID 0x00, 0x20, 0x40, ... (4 bytes, MSB first)."""
    bits = int.from_bytes(data[:4], "big")
    return {base + k + 1 for k in range(32) if bits & (1 << (31 - k))}


# ---------------------------------------------------------------------------- trouble codes, VIN

DTC_LETTERS = "PCBU"  # powertrain, chassis, body, network


def decode_dtc(two_bytes: bytes) -> str:
    """``b"\x01\x33"`` -> ``"P0133"`` (SAE J2012: 2 bits letter, 2 bits digit, 3 hex digits)."""
    a, b = two_bytes[0], two_bytes[1]
    return f"{DTC_LETTERS[a >> 6]}{(a >> 4) & 0x3}{a & 0xF:X}{b >> 4:X}{b & 0xF:X}"


def describe_dtc(code: str) -> str:
    """The meaning of a trouble code (see :func:`nervus.dtc.describe`)."""
    from nervus.dtc import describe

    return describe(code)


def _responses(text: str) -> list[bytes]:
    """The data bytes of each response in an ELM327 reply (headers off).

    A response is one line, or a CAN multi-frame message: a byte-count line (``014``) followed by numbered frames
    (``0: 49 02 01 ...``, ``1: ...``). Those are joined and cut to the byte count, which drops the padding of the
    last frame. Several ECUs answering give several responses.
    """
    out: list[bytes] = []
    multi: bytearray | None = None
    count: int | None = None

    def flush() -> None:
        nonlocal multi, count
        if multi is not None:
            out.append(bytes(multi[:count] if count is not None else multi))
        multi, count = None, None

    for line in text.replace("\r", "\n").split("\n"):
        line = line.strip().upper()
        if not line or line.startswith(("SEARCHING", ">")) or "NO DATA" in line:
            continue
        compact = line.replace(" ", "")
        if len(line) >= 2 and line[1] == ":" and line[0] in "0123456789ABCDEF":  # a numbered CAN frame
            try:
                data = bytes.fromhex(compact[2 : 2 + ((len(compact) - 2) // 2) * 2])
            except ValueError:
                continue
            # frame 0 again: another ECU's message, unless the index wrapped (F -> 0) in a long message
            if multi is None or (line[0] == "0" and len(multi) > 0 and (count is None or len(multi) >= count)):
                flush()
                multi = bytearray()
            multi += data
            continue
        flush()
        if len(compact) <= 3:  # the byte count of the multi-frame message that follows (or an echo such as "03")
            try:
                count = int(compact, 16)
            except ValueError:
                count = None
            multi = bytearray() if count is not None else None
            continue
        try:
            out.append(bytes.fromhex(compact[: (len(compact) // 2) * 2]))
        except ValueError:
            continue
    flush()
    return [r for r in out if r]


def parse_dtcs(text: str, mode: int = 3) -> list[str]:
    """Trouble codes in a reply to mode 03 (stored), 07 (pending) or 0A (permanent).

    Non-CAN cars answer ``43 01 33 00 00 00 00`` (three codes per line, padded with 0000); CAN cars add the
    number of codes: ``43 02 01 33 04 20`` (with long lists as a multi-frame message). The codes of every ECU
    that answers are returned, in the order of the replies.
    """
    head = 0x40 + mode
    codes: list[str] = []
    for r in _responses(text):
        if r[0] != head:
            continue
        # CAN: header, count, two bytes per code (an even length); non-CAN: header and three codes (7 bytes)
        body = r[2 : 2 + 2 * r[1]] if len(r) % 2 == 0 else r[1:]
        for k in range(0, len(body) - 1, 2):
            if body[k : k + 2] != b"\x00\x00":
                codes.append(decode_dtc(body[k : k + 2]))
    return codes


VIN_CHARACTERS = frozenset(b"0123456789ABCDEFGHJKLMNPRSTUVWXYZ")
"""The characters of a VIN (ISO 3779): digits and capital letters except I, O and Q."""


def vin_from_bytes(data: bytes) -> str | None:
    """The VIN in the data bytes of a mode 09 PID 02 reply after the header (fill bytes are dropped)."""
    chars = bytes(c for c in data if c in VIN_CHARACTERS).decode("ascii")
    return chars[-17:] if len(chars) >= 17 else None


def parse_vin(text: str) -> str | None:
    """The 17-character vehicle identification number in a reply to mode 09 PID 02.

    CAN cars send one multi-frame message ``49 02 01`` + 17 characters; non-CAN cars five lines
    ``49 02 nn`` + 4 bytes (the first one starting with three fill bytes)."""
    parts = sorted((r[2], r[3:]) for r in _responses(text) if len(r) >= 3 and r[:2] == b"\x49\x02")
    if not parts:
        return None
    if len(parts) == 1 or parts[0][0] != 1 or len(parts[0][1]) >= 17:  # CAN: one message with every character
        return vin_from_bytes(parts[0][1])
    return vin_from_bytes(b"".join(data for _n, data in parts))


def _frames(size: int) -> int:
    """The CAN frames of an answer of *size* bytes: one up to 7, else a first frame (6) and followers (7 each)."""
    return 1 if size <= 7 else 1 + -(-(size - 6) // 7)


def _multi_values(text: str, pids: Sequence[Pid]) -> dict[str, float]:
    """The values in a reply to a request of several PIDs: ``41 0C 1A F8 0D 32 05 7B`` (also as a multi-frame
    message). Each PID is followed by its data bytes; the first answer of a PID wins (other ECUs may answer
    too)."""
    by_pid: dict[int, list[Pid]] = {}
    for p in pids:
        by_pid.setdefault(p.pid, []).append(p)
    out: dict[str, float] = {}
    for r in _responses(text):
        if not r or r[0] != 0x41:
            continue
        k = 1
        while k < len(r):
            specs = by_pid.get(r[k])
            if not specs or k + 1 + specs[0].n_bytes > len(r):
                break  # a PID that was not asked for: its length is unknown
            n = specs[0].n_bytes
            for spec in specs:  # each value of the PID
                out.setdefault(spec.name, float(spec.decode(r[k + 1 : k + 1 + n])))
            k += 1 + n
    return out


class Transport(Protocol):
    def write(self, data: bytes) -> object: ...

    def read_until(self, expected: bytes) -> bytes: ...


class SerialTransport:
    """A serial port (USB or Bluetooth SPP) to an ELM327; needs ``pyserial`` (``uv sync --all-extras``)."""

    def __init__(self, port: str, baudrate: int = 38400, timeout: float = 5.0) -> None:
        try:
            import serial
        except ImportError as exc:
            raise ObdError(f"talking to an ELM327 needs pyserial: {install_hint('obd')}") from exc
        self.port = serial.Serial(port, baudrate=baudrate, timeout=timeout)

    def write(self, data: bytes) -> object:
        return self.port.write(data)

    def read_until(self, expected: bytes) -> bytes:
        return bytes(self.port.read_until(expected))

    def discard(self) -> None:
        self.port.reset_input_buffer()

    def close(self) -> None:
        self.port.close()


class Elm327:
    """Minimal ELM327 client: initialise, ask which PIDs the car supports, and read PIDs."""

    def __init__(self, transport: Transport) -> None:
        self.t = transport
        self.supported: set[int] = set()
        self._behind = False
        self._multi: bool | None = None
        """Whether the car answers several PIDs in one request (None: not tried yet)."""
        self._header = ""
        """The CAN identifier requests go to, if set for a manufacturer PID ("": the adapter's usual one)."""
        self.adapter = ""
        """What the adapter says it is (``ATI``: ``ELM327 v1.5``)."""
        self.stn = ""
        """The STN chip of an OBDLink adapter (``STI``: ``STN2120 v5.6.19``); "" for other adapters."""
        self.empty: set[str] = set()
        """The values of PIDs of sensors that the car announces but answers without (``41 70 00``: no boost
        sensor), found by :meth:`initialize`: lists of values leave them out."""
        self.response_count = False
        """Whether requests end with the number of answers to wait for (``010C1``): the adapter then returns as
        soon as the one ECU has answered, instead of waiting for others that never come. Set by
        :meth:`initialize` for STN adapters on a car with one answering ECU; true ELM327s (v1.3 and later)
        understand it too, but many clones do not, so it is not set for them."""

    def command(self, cmd: str, expect: str | None = None, patience: int = 0) -> str:
        """Send one command and return its reply. *expect* is the start of the right reply (``410C`` for
        ``010C``): after a reply that timed out, its late rest can come before this command's reply, and is
        then skipped."""
        discard = getattr(self.t, "discard", None)
        if callable(discard):  # the late rest of a reply that timed out would be read as this command's reply
            discard()
        self.t.write((cmd + "\r").encode("ascii"))
        behind = self._behind
        text = self._read()
        if behind and expect is not None and expect not in text.replace(" ", "").upper():
            text = self._read()
        for _ in range(patience):  # still searching for the car's protocol: wait for the rest of the answer
            if not self._behind:
                break
            text = (text + "\n" + self._read()).strip()
        return text

    def _read(self) -> str:
        raw = self.t.read_until(b">")
        self._behind = not raw.rstrip().endswith(b">")  # timed out: the rest may still come
        return raw.decode("ascii", errors="replace").replace(">", "").strip()

    def initialize(self) -> set[int]:
        # reset, no echo, adaptive timing (the adapter learns how fast the car answers), auto protocol
        for cmd in ("ATZ", "ATE0", "ATL0", "ATS1", "ATH0", "ATAT2", "ATSP0"):
            self.command(cmd)
        self.adapter = self.command("ATI")
        sti = self.command("STI")  # only OBDLink (STN) adapters know ST commands; others answer "?"
        self.stn = sti if "STN" in sti.upper() else ""
        self.supported = set()
        self.response_count = False
        base = 0
        while True:
            # the first request makes the adapter search the car's protocol (SEARCHING...), which can take 10 s
            text = self.command(f"01{base:02X}", f"41{base:02X}", 3 if base == 0 else 0)
            if base == 0:
                answers = len(_responses(text))
                self.response_count = bool(self.stn) and answers == 1
            data = parse_response(text, 1, base)
            if data is None or len(data) < 4:
                break
            found = supported_from_bitmask(base, data)
            self.supported |= found
            if base + 0x20 not in found:
                break
            base += 0x20
        if not self.supported:
            raise ObdError("no answer from the car: is the ignition on and the adapter connected?")
        self.empty = self._empty_sensors()
        return self.supported

    def _empty_sensors(self) -> set[str]:
        """Ask each announced PID of sensors once: the values its answer does not hold (many cars announce PIDs
        such as boost or the exhaust temperatures and answer them with only a support byte of 0)."""
        empty: set[str] = set()
        for number in sorted(self.supported):
            parts = ALL_BY_NUMBER.get(number, [])
            if not parts or parts[0].bit < 0:
                continue
            data = answer_data(self.command(f"01{number:02X}", f"41{number:02X}"), 1, number)
            if data is not None:  # no answer at all (a timeout) says nothing: keep them
                empty |= {name for name, v in part_values(number, data).items() if v is None}
        return empty

    def _set_header(self, header: str) -> None:
        """Send the next requests to *header* (an ECU's CAN identifier); "" back to every emissions ECU."""
        if header.upper() == self._header:
            return
        if header:
            self.command(f"ATSH{header}")
        else:  # back to the functional address of the protocol the last header was for
            self.command("ATSH7DF" if len(self._header) == 3 else "ATSH18DB33F1")
        self._header = header.upper()

    def read_custom(self, pid: CustomPid) -> float | None:
        """A manufacturer PID (mode 22 or 21, see :mod:`nervus.obd_custom`), from the ECU at its header."""
        from nervus.obd_custom import bytes_needed, parse_reply

        self._set_header(pid.header)
        data = parse_reply(self.command(pid.request, pid.reply_prefix.hex().upper()), pid)
        if data is None or len(data) < bytes_needed(pid.formula):
            return None
        value = pid.decode(data)
        return None if np.isnan(value) else value

    def read_identifier(self, service: int, identifier: int, header: str = "7E0") -> bytes | None:
        """The data bytes of a manufacturer identifier (service 22: two bytes, 21: one), from the ECU at *header*;
        None if it does not answer or says no. Only these read services are sent."""
        from nervus.obd_custom import CustomPid, parse_reply

        probe = CustomPid("probe", service, identifier, "A", header=header)
        self._set_header(header)
        return parse_reply(self.command(probe.request, probe.reply_prefix.hex().upper()), probe)

    def read(self, pid: Pid) -> float | None:
        self._set_header("")
        return self._read_number(pid.pid, [pid])[pid.name]

    def _read_number(self, number: int, parts: Sequence[Pid]) -> dict[str, float | None]:
        """The values of one PID, asked alone."""
        request = f"01{number:02X}"
        if self.response_count and parts[0].bit < 0:  # (a PID of sensors can answer shorter: no frame count)
            request += str(_frames(2 + parts[0].n_bytes))
        data = answer_data(self.command(request, f"41{number:02X}"), 1, number)
        return {p.name: None if data is None else p.value(data) for p in parts}

    def raw_answers(self, numbers: Sequence[int] | None = None) -> str:
        """What the adapter answers to each standard PID asked alone (every one the car reports, by default), as
        text: to see what a car really sends when a value looks wrong. Only mode 01, the live values, is asked:
        nothing that names the car (its VIN is mode 09) is in it."""
        self._set_header("")
        adapter = self.adapter.strip().splitlines()[-1] if self.adapter.strip() else "?"
        lines = [f"Adapter: {adapter}"]
        for n in sorted(self.supported if numbers is None else numbers):
            reply = self.command(f"01{n:02X}", f"41{n:02X}")
            lines.append(f"01{n:02X} -> " + " | ".join(r.strip() for r in reply.splitlines() if r.strip()))
        return "\n".join(lines)

    MULTI = 6
    """PIDs per request in :meth:`read_many` (what CAN cars answer at most)."""

    def read_many(self, pids: Sequence[Pid]) -> dict[str, float | None]:
        """Several PIDs, up to six per request: CAN cars (ISO 15765-4) answer ``010C0D05`` with every value in one
        reply, so a sweep over many values is several times faster than one request per value. If the car does not
        answer such requests (older protocols answer only the first PID), every later call asks one PID at a time.
        """
        out: dict[str, float | None] = {}
        self._set_header("")
        numbers = list(dict.fromkeys(p.pid for p in pids))  # a PID of several values is asked once
        # A PID of sensors (support byte first) is asked alone: some cars answer it shorter than the standard
        # says, and in a request of several PIDs the next PID's number would then be read as its data.
        alone = [n for n in numbers if self._multi is False or any(p.bit >= 0 for p in pids if p.pid == n)]
        for n in alone:
            out.update(self._read_number(n, [p for p in pids if p.pid == n]))
        numbers = [n for n in numbers if n not in alone]
        if len(numbers) == 1:
            out.update(self._read_number(numbers[0], [p for p in pids if p.pid == numbers[0]]))
            return out
        for k in range(0, len(numbers), self.MULTI):
            asked = numbers[k : k + self.MULTI]
            group = [p for p in pids if p.pid in asked]
            first = [next(p for p in group if p.pid == n) for n in asked]
            request = "01" + "".join(f"{n:02X}" for n in asked)
            if self.response_count:  # the CAN frames of the one answer: 1, or a first frame and its followers
                size = 1 + sum(1 + p.n_bytes for p in first)
                request += str(_frames(size))
            found = _multi_values(self.command(request, "41"), group)
            if self._multi is None:  # the first time: does the car answer every PID in one reply?
                self._multi = len(found) == len(group) or len({p.pid for p in group if p.name in found}) > 1
                if not self._multi:
                    for n in numbers:
                        out.update(self._read_number(n, [p for p in pids if p.pid == n]))
                    return out
            for p in group:
                out[p.name] = found.get(p.name)
        return out

    def ecus(self) -> dict[int, str]:
        """The ECUs that answer OBD-II requests, by the identifier they answer from (0x7E8 the engine, 0x7E9 the
        gearbox, …), with a name."""
        self._set_header("")
        self.command("ATH1")
        try:
            text = self.command("0100", "41")
        finally:
            self.command("ATH0")
        found: dict[int, str] = {}
        for line in text.replace("\r", "\n").split("\n"):
            parts = line.strip().upper().split()
            if len(parts) < 4 and len(line.strip()) >= 7 and " " not in line.strip():
                compact = line.strip().upper()  # spaces off: 7E8064100...
                parts = [compact[:3], *[compact[k : k + 2] for k in range(3, len(compact), 2)]]
            if len(parts) >= 3 and len(parts[0]) in (3, 8):
                try:
                    rid = int(parts[0], 16)
                    data = [int(x, 16) for x in parts[1:]]
                except ValueError:
                    continue
                if 0x41 in data[:3]:
                    found[rid] = ECU_NAMES.get(rid & 0x7FF if len(parts[0]) == 3 else rid & 0xFF, f"ECU {parts[0]}")
        return dict(sorted(found.items()))

    def trouble_codes(self, kind: str = "stored", ecu: int | None = None) -> list[str]:
        """Diagnostic trouble codes: ``stored`` (mode 03, these light the MIL), ``pending`` (07, seen once but
        not confirmed) or ``permanent`` (0A, cannot be cleared by a tool); of every ECU, or of the one answering
        from *ecu* (0x7E9: the gearbox)."""
        mode = {"stored": 3, "pending": 7, "permanent": 0x0A}[kind]
        self._set_header("" if ecu is None else f"{ecu - 8:03X}")
        return parse_dtcs(self.command(f"{mode:02X}", f"{0x40 + mode:02X}"), mode)

    def freeze_frame(self, pid: Pid, frame: int = 0) -> float | None:
        """The value of ``pid`` stored when the first trouble code was set (mode 02)."""
        self._set_header("")
        data = parse_response(self.command(f"02{pid.pid:02X}{frame:02X}", f"42{pid.pid:02X}"), 2, pid.pid)
        if data is None or len(data) < pid.n_bytes + 1:
            return None
        return float(pid.decode(data[1 : 1 + pid.n_bytes]))  # the first byte is the frame number

    def vin(self) -> str | None:
        self._set_header("")
        return parse_vin(self.command("0902", "4902"))

    def clear_codes(self) -> bool:
        """Clear the stored and pending codes and the freeze frame (mode 04), of every emissions ECU. This also
        resets the readiness monitors: the car is *not ready* for an inspection until it has been driven enough
        (often several days). Permanent codes stay until the car itself finds the fault gone. True if the car
        confirmed it."""
        self._set_header("")
        text = self.command("04", "44")
        return "44" in text.replace(" ", "").upper()

    def monitor_tests(self) -> list[TestResult]:
        """The on-board monitoring test results (mode 06, CAN cars): every test the engine ran, with its
        limits and whether it passed (misfire counts per cylinder among them)."""
        self._set_header("")
        mids: set[int] = set()
        base = 0
        while True:
            data = parse_response(self.command(f"06{base:02X}", f"46{base:02X}"), 6, base)
            if data is None or len(data) < 4:
                break
            found = supported_from_bitmask(base, data)
            mids |= found
            if base + 0x20 not in found:
                break
            base += 0x20
        out: list[TestResult] = []
        for mid in sorted(m for m in mids if m % 0x20):
            for r in _responses(self.command(f"06{mid:02X}", f"46{mid:02X}")):
                if r[:1] == b"\x46":
                    out += parse_tests(r[1:])
        return out

    def o2_tests(self) -> list[O2Test]:
        """The oxygen sensor test results (mode 05) of a car before CAN (about 1996-2007): threshold voltages and
        switch times of each sensor. CAN cars give these in mode 06 instead (an empty list here)."""
        self._set_header("")
        out: list[O2Test] = []
        for sensor in O2_SENSORS:
            data = parse_response(self.command(f"0500{sensor:02X}", "4500"), 5, 0)
            if data is None or len(data) < 5:
                continue
            tids = supported_from_bitmask(0, data[1:5])
            for tid in sorted(t for t in tids if t in O2_TESTS):
                reply = parse_response(self.command(f"05{tid:02X}{sensor:02X}", f"45{tid:02X}"), 5, tid)
                if reply is not None and len(reply) >= 2:
                    name, scale, unit = O2_TESTS[tid]
                    out.append(O2Test(sensor, tid, name, reply[1] * scale, unit))
        return out

    def readiness(self) -> Readiness | None:
        """The warning lamp, the number of codes and the emission monitors (mode 01 PID 01)."""
        from nervus.dtc import readiness

        self._set_header("")
        data = parse_response(self.command("0101", "4101"), 1, 1)
        return readiness(data) if data is not None and len(data) >= 4 else None

    def freeze_frame_code(self, frame: int = 0) -> str | None:
        """The trouble code that stored the freeze frame (mode 02 PID 02), or None."""
        self._set_header("")
        data = parse_response(self.command(f"0202{frame:02X}", "4202"), 2, 2)
        if data is None or len(data) < 3 or data[1:3] == b"\x00\x00":
            return None
        return decode_dtc(data[1:3])

    def close(self) -> None:
        close = getattr(self.t, "close", None)
        if callable(close):
            close()


FREEZE_PIDS = ("rpm", "speed", "coolant_temp", "engine_load", "stft_b1", "ltft_b1", "map", "intake_temp",
               "throttle", "maf", "run_time")  # fmt: skip
"""The values read from the freeze frame (those the car supports)."""


@dataclass
class Diagnosis:
    """What a scan of the car found: readiness, trouble codes, the freeze frame and the VIN."""

    readiness: Readiness | None
    codes: dict[str, list[str]]
    """``stored``, ``pending`` and ``permanent`` codes."""
    freeze_code: str | None
    freeze: dict[str, float]
    vin: str | None
    ecus: dict[int, str] = field(default_factory=dict)
    """The ECUs that answered (by the identifier they answer from), with a name."""
    codes_by_ecu: dict[int, dict[str, list[str]]] = field(default_factory=dict)
    """With more than one ECU: each one's codes."""
    tests: list[TestResult] = field(default_factory=list)
    """The on-board test results (mode 06), if the car reports them."""
    o2_tests: list[O2Test] = field(default_factory=list)
    """The oxygen sensor tests (mode 05) of a car before CAN."""


def diagnose(client: Any) -> Diagnosis:
    """Read the readiness monitors, the trouble codes, the freeze frame and the VIN (only read requests)."""
    ready = client.readiness() if callable(getattr(client, "readiness", None)) else None
    codes = {kind: client.trouble_codes(kind) for kind in ("stored", "pending", "permanent")}
    code = client.freeze_frame_code() if callable(getattr(client, "freeze_frame_code", None)) else None
    freeze: dict[str, float] = {}
    if code is not None or any(codes.values()):
        for name in FREEZE_PIDS:
            spec = PIDS[name]
            if client.supported and spec.pid not in client.supported:
                continue
            v = client.freeze_frame(spec)
            if v is not None:
                freeze[name] = v
    ecus: dict[int, str] = {}
    by_ecu: dict[int, dict[str, list[str]]] = {}
    if callable(getattr(client, "ecus", None)):
        try:
            ecus = client.ecus()
        except Exception:  # the adapter does not show headers: one list for the car
            ecus = {}
        if len(ecus) > 1:
            for rid in ecus:
                by_ecu[rid] = {kind: client.trouble_codes(kind, rid) for kind in ("stored", "pending", "permanent")}
    tests: list[TestResult] = []
    if callable(getattr(client, "monitor_tests", None)):
        try:
            tests = client.monitor_tests()
        except Exception:  # not every car (or protocol) has mode 06
            tests = []
    o2: list[O2Test] = []
    if not tests and callable(getattr(client, "o2_tests", None)):  # a car before CAN: mode 05 instead
        try:
            o2 = client.o2_tests()
        except Exception:  # not every car has mode 05 either
            o2 = []
    return Diagnosis(ready, codes, code, freeze, client.vin(), ecus, by_ecu, tests, o2)


O2_SENSORS = {0x01: "bank 1 sensor 1", 0x02: "bank 1 sensor 2", 0x03: "bank 1 sensor 3", 0x04: "bank 1 sensor 4",
              0x10: "bank 2 sensor 1", 0x20: "bank 2 sensor 2", 0x40: "bank 2 sensor 3", 0x80: "bank 2 sensor 4"}  # fmt: skip
"""The oxygen sensors of mode 05, by their number (a bit each)."""
O2_TESTS = {0x01: ("rich to lean threshold voltage", 0.005, "V"), 0x02: ("lean to rich threshold voltage", 0.005, "V"),
            0x03: ("low voltage for the switch time", 0.005, "V"), 0x04: ("high voltage for the switch time", 0.005, "V"),
            0x05: ("rich to lean switch time", 0.004, "s"), 0x06: ("lean to rich switch time", 0.004, "s"),
            0x07: ("lowest voltage in the test", 0.005, "V"), 0x08: ("highest voltage in the test", 0.005, "V"),
            0x09: ("time between transitions", 0.04, "s")}  # fmt: skip
"""Mode 05 tests: id -> (what, scale of the byte, unit)."""


@dataclass
class O2Test:
    sensor: int
    tid: int
    what: str
    value: float
    unit: str

    def __str__(self) -> str:
        return f"O2 {O2_SENSORS.get(self.sensor, hex(self.sensor))}: {self.what} = {self.value:.3g} {self.unit}"


ECU_NAMES = {0x7E8: "Engine (ECM)", 0x7E9: "Transmission (TCM)", 0x7EA: "Hybrid / other", 0x10: "Engine (ECM)",
             0x18: "Transmission (TCM)"}  # fmt: skip
"""Usual names of the ECUs by the identifier they answer from (11-bit; 29-bit by their address)."""

MONITORS = {0x01: "O2 sensor bank 1 sensor 1", 0x02: "O2 sensor bank 1 sensor 2", 0x03: "O2 sensor bank 1 sensor 3",
            0x05: "O2 sensor bank 2 sensor 1", 0x06: "O2 sensor bank 2 sensor 2", 0x21: "Catalyst bank 1",
            0x22: "Catalyst bank 2", 0x31: "EGR", 0x35: "VVT bank 1", 0x39: "EVAP (cap off)", 0x3A: "EVAP (0.090\")",
            0x3B: "EVAP (0.040\")", 0x3C: "EVAP (0.020\")", 0x3D: "Purge flow", 0x41: "O2 heater bank 1 sensor 1",
            0x42: "O2 heater bank 1 sensor 2", 0x61: "Heated catalyst bank 1", 0x71: "Secondary air", 0x81: "Fuel system bank 1",
            0x82: "Fuel system bank 2", 0x85: "Boost pressure bank 1", 0x90: "NOx aftertreatment", 0x98: "NOx sensor bank 1",
            0xA1: "Misfire (all cylinders)", 0xB0: "PM filter bank 1"}  # fmt: skip
"""Monitor ids of mode 06 (SAE J1979 appendix D); 0xA2 … 0xAD are the misfire monitors of cylinders 1 … 12."""


def monitor_name(mid: int) -> str:
    if 0xA2 <= mid <= 0xAD:
        return f"Misfire cylinder {mid - 0xA1}"
    return MONITORS.get(mid, f"Monitor {mid:02X}")


@dataclass
class TestResult:
    """One on-board test (mode 06): its raw value and limits (the unit and scaling are the *uas* id's)."""

    mid: int
    tid: int
    uas: int
    value: int
    lo: int
    hi: int

    @property
    def passed(self) -> bool:
        return self.lo <= self.value <= self.hi

    @property
    def name(self) -> str:
        if 0xA1 <= self.mid <= 0xAD and self.tid in (0x0B, 0x0C):
            which = "last 10 drives (average)" if self.tid == 0x0B else "this or the last drive"
            return f"{monitor_name(self.mid)}: misfires, {which}"
        return f"{monitor_name(self.mid)}, test {self.tid:02X}"


def parse_tests(body: bytes) -> list[TestResult]:
    """The test records after ``46`` in a mode 06 answer: MID, TID, unit id, value, minimum, maximum."""
    out = []
    for k in range(0, len(body) - 8, 9):
        r = body[k : k + 9]
        out.append(TestResult(r[0], r[1], r[2], int.from_bytes(r[3:5], "big"), int.from_bytes(r[5:7], "big"),
                              int.from_bytes(r[7:9], "big")))  # fmt: skip
    return out


class ObdClient(Protocol):
    """What :func:`record` needs: :class:`Elm327` or :class:`nervus.obd_can.CanObd`."""

    supported: set[int]

    def read(self, pid: Pid) -> float | None: ...


SLOW_PIDS = frozenset({"coolant_temp", "intake_temp", "ambient_temp", "oil_temp", "fuel_level", "baro",
                       "module_voltage", "run_time"})  # fmt: skip
"""Values that change slowly: read every :data:`SLOW_EVERY` sweeps when ``record(..., slow_less_often=True)``."""
SLOW_EVERY = 10


def record(
    elm: ObdClient,
    pids: Sequence[str],
    duration: float,
    interval: float = 0.0,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    on_sample: Callable[[float, dict[str, float]], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    trigger: Trigger | None = None,
    custom: Sequence[CustomPid] = (),
    every: dict[str, int] | None = None,
    stream: str | Path | None = None,
    reconnect: Callable[[], ObdClient] | None = None,
    reconnect_for: float = 60.0,
    on_status: Callable[[str], None] | None = None,
    extra: Callable[[], dict[str, float]] | None = None,
    extra_units: dict[str, str] | None = None,
) -> SimResult:
    """Poll ``pids`` (names from :data:`PIDS`, or of the manufacturer PIDs in *custom*) for ``duration`` seconds
    into a result.

    Each signal is named after its PID (``rpm``, ``speed``, ...). Missing answers are stored as NaN. The time
    axis is the time each sweep over all PIDs started. ``duration`` 0 records until ``should_stop()`` is true.
    With a *trigger* (see :mod:`nervus.triggers`), only the samples from its start (and its seconds before) to
    its stop are kept, and ``duration`` counts from the start; ``on_sample`` still sees every sample. The
    result's ``start_of_day`` is the clock time of its t = 0.

    *every* reads a PID only every n-th sweep (``{"coolant_temp": 10}``), so the fast ones are read more often;
    between its readings a value keeps its last one, and the result's ``sample_times`` say when it was really
    read. *stream* writes every kept sample to a CSV file as it comes (flushed), so a crash or a dropped link
    loses nothing. With *reconnect* (a function that opens the link again), a link that fails is opened again
    for up to *reconnect_for* seconds and the recording goes on, with a gap; *on_status* hears about it.
    *extra* gives further values at every sweep (a GPS position: :meth:`nervus.gps.GpsReader.values`), recorded
    under the names of *extra_units* with those units.
    """
    from datetime import datetime

    from nervus.triggers import TriggerGate

    gate = TriggerGate(trigger)
    if trigger is not None:
        trigger.check(pids)
    wall = datetime.now()
    wall_day = wall.hour * 3600 + wall.minute * 60 + wall.second + wall.microsecond / 1e6
    by_name = {c.name: c for c in custom}
    unknown = [p for p in pids if p not in PIDS and p not in by_name]
    if unknown:
        raise ObdError(f"unknown PIDs: {', '.join(unknown)}")
    standard = [PIDS[p] for p in pids if p not in by_name]
    own = [by_name[p] for p in pids if p in by_name]
    chosen: list[Any] = [by_name[p] if p in by_name else PIDS[p] for p in pids]
    from types import SimpleNamespace

    added = [SimpleNamespace(name=n, unit=u) for n, u in (extra_units or {}).items()] if extra is not None else []
    chosen += added
    unsupported = [p.name for p in standard if elm.supported and p.pid not in elm.supported]
    if unsupported:
        raise ObdError(f"the car does not report: {', '.join(unsupported)}")
    if own and not callable(getattr(elm, "read_custom", None)):
        raise ObdError("this connection cannot read manufacturer PIDs")
    rate = {p.name: max(1, int((every or {}).get(p.name, 1))) for p in chosen}
    t0 = clock()
    times: list[float] = []
    rows: list[list[float]] = []
    masks: list[list[bool]] = []
    last = {p.name: np.nan for p in chosen}
    shift: list[float] = []  # the time of the first kept sample, when a trigger started the recording
    out = None
    if stream is not None:
        out = Path(stream).open("w", encoding="utf-8", newline="")  # noqa: SIM115 (closed on every way out)
        out.write("time [s]," + ",".join(f"{p.name} [{p.unit}]" if p.unit else p.name for p in chosen) + "\n")
        out.flush()

    def keep(at: float, row: list[float], mask: list[bool]) -> None:
        if not times and gate.trigger.start.strip():
            shift.append(at)
        times.append(at)
        rows.append(row)
        masks.append(mask)
        if out is not None:
            x = at - (shift[0] if shift else 0.0)
            out.write(f"{x:.4f}," + ",".join("" if not np.isfinite(v) else f"{v:.6g}" for v in row) + "\n")
            out.flush()

    def result() -> SimResult:
        nonlocal wall_day
        if shift:  # triggered: t = 0 at its first kept sample
            first = shift[0]
            times[:] = [x - first for x in times]
            wall_day += first
            shift.clear()
        data = np.array(rows, dtype=float).reshape(len(times), len(chosen))
        measured = np.array(masks, dtype=bool).reshape(len(times), len(chosen))
        tt = np.array(times)
        signals = {f"{p.name}:0": data[:, k : k + 1] for k, p in enumerate(chosen)}
        units = {f"{p.name}:0": p.unit for p in chosen}
        sampled = {f"{p.name}:0": tt[measured[:, k]] for k, p in enumerate(chosen)} if any(
            r > 1 for r in rate.values()) else {}  # fmt: skip
        stats = SimStats("obd", None, len(times), len(times), float(times[-1]) if times else 0.0)
        return SimResult(tt, signals, {}, {}, stats, units=units, start_of_day=wall_day % 86400,
                         sample_times=sampled)  # fmt: skip

    def sweep(n: int) -> tuple[dict[str, float], list[bool]]:
        due_std = [p for p in standard if n % rate[p.name] == 0]
        due_own = [c for c in own if n % rate[c.name] == 0]
        many = getattr(elm, "read_many", None)
        read = (many(due_std) if callable(many) else {p.name: elm.read(p) for p in due_std}) if due_std else {}
        if due_own:
            read_custom = elm.read_custom  # type: ignore[attr-defined]
            read = {**read, **{c.name: read_custom(c) for c in due_own}}
        if added:
            got_extra = extra() if extra is not None else {}
            read = {**read, **{a.name: (None if not np.isfinite(got_extra.get(a.name, np.nan))
                                        else got_extra[a.name]) for a in added}}  # fmt: skip
        mask = []
        for p in chosen:
            got = read.get(p.name) if p.name in read else None
            fresh = p.name in read and got is not None
            if p.name in read:
                last[p.name] = np.nan if got is None else float(got)
            mask.append(fresh)
        return dict(last), mask

    n = 0
    try:
        while True:
            now = clock() - t0
            begun = 0.0 if gate.started is None else gate.started
            if (duration > 0 and gate.started is not None and now - begun > duration) or (
                should_stop is not None and should_stop()
            ):
                break
            try:
                values, mask = sweep(n)
            except Exception as exc:  # the link failed: open it again, if we may
                if reconnect is None:
                    raise
                if on_status is not None:
                    on_status(f"the link failed ({exc}); reconnecting…")
                deadline = clock() + reconnect_for
                while True:
                    if should_stop is not None and should_stop():
                        raise
                    try:
                        elm = reconnect()
                        if not elm.supported:
                            elm.initialize()  # type: ignore[attr-defined]
                        break
                    except Exception:  # still gone: try again until the deadline
                        if clock() > deadline:
                            raise exc from None
                        sleep(1.0)
                if on_status is not None:
                    on_status("reconnected: recording again")
                n = 0
                continue
            n += 1
            for at, (row, m) in gate.feed(now, values, ([values[p.name] for p in chosen], mask)):
                keep(at, row, m)
            if on_sample is not None:
                on_sample(now, values)
            if gate.done:
                break
            if interval > 0:
                sleep(max(0.0, interval - (clock() - t0 - now)))
    except Exception as exc:  # the adapter went away (engine off, out of range): keep what was recorded
        if out is not None:
            out.close()
        if not times:
            raise
        raise RecordingInterruptedError(f"the recording stopped after {len(times)} samples: {exc}", result()) from exc
    if out is not None:
        out.close()
    return result()


def _simulate(args: argparse.Namespace) -> int:
    """``python -m nervus.obd simulate``: the model's OBD Responder answers on a pty (and optionally CAN)."""
    from nervus import load, simulate
    from nervus.obd_sim import ecu, serve_pty

    model = load(args.model)
    names = sorted({str(b.params["ecu"]) for _p, b in model.walk() if b.type_id == "diagnostics.obd_responder"})
    if not names:
        raise ObdError(f"{args.model} has no OBD Responder block")
    stops = []
    for name in names:
        sim = ecu(name)
        if not args.no_pty:
            path, _thread = serve_pty(sim)
            print(f"ECU {name!r}: ELM327 on {path}  (e.g. python -m nervus.obd dtc --port {path})")
        if args.tcp is not None:
            from nervus.obd_sim import serve_tcp

            port, stop = serve_tcp(sim, args.tcp)
            stops.append(stop)
            print(f"ECU {name!r}: ELM327 on TCP port {port}  (e.g. python -m nervus.obd dtc --wifi 127.0.0.1:{port})")
        if args.can_interface:
            from nervus.obd_can import serve_can

            stops.append(serve_can(sim, args.can_interface, args.can_channel))
            print(f"ECU {name!r}: answering OBD requests on CAN ({args.can_interface} {args.can_channel or ''})")
    if not args.fast:
        model.settings.pacing = 1.0
    print(f"simulating {args.duration or model.settings.t_final:g} s{'' if args.fast else ' in real time'} ...")
    try:
        simulate(model, args.duration)
    finally:
        for stop in stops:
            stop()
    print("done")
    return 0


def _main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m nervus.obd", description="Read live data from a car (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pids", help="list the PIDs Nervus can decode")
    sc = sub.add_parser("scan", help="list Bluetooth LE devices nearby (OBD adapters first)")
    sc.add_argument("--time", type=float, default=5.0, help="seconds to scan")
    sp = sub.add_parser("supported", help="ask the car which PIDs it supports")
    dp = sub.add_parser("dtc", help="read trouble codes (stored, pending, permanent), freeze frame and VIN")
    rp = sub.add_parser("record", help="record PIDs to a .nervres or .csv file")
    for reader in (sp, dp, rp):
        reader.add_argument("--port", help="serial port of an ELM327 adapter (USB or classic Bluetooth)")
        reader.add_argument("--ble", metavar="NAME_OR_ADDRESS", help="a Bluetooth LE adapter (see the scan command)")
        reader.add_argument(
            "--wifi", metavar="HOST[:PORT]", nargs="?", const="", help="a WiFi adapter (default 192.168.0.10:35000)"
        )
        reader.add_argument("--can-interface", help="use a CAN interface instead (socketcan, pcan, kvaser, ...)")
        reader.add_argument("--can-channel", help="CAN channel, e.g. can0 or PCAN_USBBUS1")
    rp.add_argument("--pids", default="rpm,speed,coolant_temp,throttle,engine_load")
    rp.add_argument("--duration", type=float, default=60.0)
    rp.add_argument("--interval", type=float, default=0.0, help="seconds between sweeps (0 = as fast as possible)")
    rp.add_argument("--out", default="drive.nervres")
    rp.add_argument("--custom", metavar="FILE", help="manufacturer PIDs (.nervpid, or a Torque custom PID .csv); "
                    "give their names in --pids")  # fmt: skip
    sp = sub.add_parser("simulate", help="run a model with an OBD Responder as a simulated car (ELM327 on a pty)")
    sp.add_argument("model", help="a .nervus model with an OBD Responder block")
    sp.add_argument("--duration", type=float, default=None, help="seconds to simulate (default: the stop time)")
    sp.add_argument("--fast", action="store_true", help="as fast as possible instead of in real time")
    sp.add_argument("--no-pty", action="store_true", help="do not open a serial port (e.g. only CAN)")
    sp.add_argument("--tcp", type=int, default=None, metavar="PORT", help="also answer over TCP, like a WiFi adapter")
    sp.add_argument("--can-interface", default=None, help="also answer on a CAN bus: socketcan, pcan, virtual, ...")
    sp.add_argument("--can-channel", default=None, help="CAN channel, e.g. can0")
    args = ap.parse_args(argv)
    try:
        return _run(ap, args)
    except (ObdError, OSError) as exc:  # the adapter, the link or the car: the reason, without a traceback
        print(f"error: {exc}")
        return 1


def _run(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.cmd == "simulate":
        return _simulate(args)
    if args.cmd == "scan":
        from nervus.obd_link import describe, scan_ble

        print(describe(scan_ble(args.time)))
        return 0
    if args.cmd == "pids":
        for p in PIDS.values():
            print(f"{p.name:16s} 01{p.pid:02X}  {p.unit:6s} {p.description}")
        return 0
    elm: Any
    if args.can_interface:
        from nervus.obd_can import CanObd

        elm = CanObd(interface=args.can_interface, channel=args.can_channel)
    elif args.port or args.ble is not None or args.wifi is not None:
        from nervus.obd_link import open_transport

        elm = Elm327(open_transport(args.port, args.ble, args.wifi))
    else:
        ap.error("give --port, --ble or --wifi (an ELM327 adapter) or --can-interface")
    supported = elm.initialize()
    if args.cmd == "dtc":
        print(f"VIN: {elm.vin() or 'not reported'}")
        for kind in ("stored", "pending", "permanent"):
            codes = elm.trouble_codes(kind)
            print(f"{kind} trouble codes: {len(codes) or 'none'}")
            for code in codes:
                print(f"  {code}  {describe_dtc(code)}")
        frame = {name: elm.freeze_frame(PIDS[name]) for name in ("rpm", "speed", "coolant_temp", "engine_load")}
        if any(v is not None for v in frame.values()):
            print("freeze frame: " + ", ".join(f"{k}={v:g}" for k, v in frame.items() if v is not None))
        return 0
    if args.cmd == "supported":
        for n in sorted(supported):
            known = BY_NUMBER.get(n)
            print(f"01{n:02X}  {known.name if known else '(not decoded by Nervus)'}")
        return 0
    names = [p.strip() for p in args.pids.split(",") if p.strip()]
    custom = []
    if args.custom:
        from nervus.obd_custom import load_pids

        try:
            custom = load_pids(args.custom)
        except ValueError as exc:
            raise ObdError(str(exc)) from exc
    res = record(
        elm,
        names,
        args.duration,
        args.interval,
        on_sample=lambda t, v: print(f"{t:7.2f} s  " + "  ".join(f"{k}={x:.1f}" for k, x in v.items())),
        custom=custom,
    )
    if args.out.endswith(".csv"):
        res.to_csv(args.out)
    else:
        res.save(args.out)
    print(f"saved {len(res.t)} samples to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
