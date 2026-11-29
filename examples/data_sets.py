"""Calibration data sets: an ECU's flash image (Intel HEX), its calibration by name (a DCM file), a tuned
calibration compared with it and written back into the image.

``examples/data/ecu_calibration.a2l`` describes a small engine ECU: an idle speed, the gear assumed at start (a
verbal value: P, N or D), a fan duty curve over the coolant temperature, and an ignition map over engine speed
and load. This script

1. builds the ECU's flash image with the factory calibration, as the compiler would, and saves it as
   ``ecu_calibration.hex`` (Intel HEX);
2. reads the calibration from the image by name, with the A2L file, and saves it as ``ecu_calibration.dcm``:
   the file INCA and CANape exchange calibrations in;
3. makes a tuned data set (a higher idle speed, the fan earlier, one more degree of advance at part load), and
   lists what differs from the factory one;
4. writes the tuned data set into the image (each value only if it is within the limits of the A2L file) and
   saves the result as ``ecu_tuned.s19`` (Motorola S-records), ready to flash.

The same from the command line: ``uv run python -m nervus.datasets read|compare|write ...`` (see the docs page
*Measurement and calibration ▸ Data sets*). Run ``uv run python examples/data_sets.py``; the files go to
``examples/data/``.
"""

from __future__ import annotations

import copy
import struct
from pathlib import Path

from nervus.a2l import load_a2l
from nervus.datasets import MemoryImage, Value, apply, compare, from_image, read_dcm, write_dcm

DATA = Path(__file__).parent / "data"
A2L = DATA / "ecu_calibration.a2l"
BASE = 0x80000


def factory_image() -> MemoryImage:
    """The flash image with the factory calibration (Intel byte order, as the A2L file says)."""
    mem = bytearray(0x400)
    struct.pack_into("<H", mem, 0x00, 800)  # idle_rpm: 800 rpm
    mem[0x02] = 2  # gear_default: D
    # fan_duty: 4 points; axis raw = degC + 40; values raw = % * 2
    mem[0x10] = 4
    mem[0x11:0x15] = bytes(t + 40 for t in (80, 90, 100, 110))
    mem[0x15:0x19] = bytes(int(p * 2) for p in (0, 30, 70, 100))
    # spark_advance: 4 engine speeds x 3 loads; values raw = (deg + 20) * 4, stored column by column
    mem[0x20], mem[0x21] = 4, 3
    struct.pack_into("<4H", mem, 0x22, 1000, 2000, 4000, 6000)
    mem[0x2A:0x2D] = bytes(int(p * 2) for p in (20, 60, 100))
    advance = [[30, 22, 14], [34, 28, 18], [38, 32, 22], [40, 34, 24]]  # [speed][load], degrees
    mem[0x2D:0x39] = bytes(int((a + 20) * 4) for row in advance for a in row)
    return MemoryImage([(BASE, bytes(mem))], start=None)


def tuned(factory: dict[str, Value]) -> dict[str, Value]:
    data = copy.deepcopy(factory)
    data["idle_rpm"].values = 850.0
    data["fan_duty"].values = [10.0, 40.0, 80.0, 100.0]
    data["spark_advance"].values[1][1] += 1.0  # 2000 rpm, 60 % load
    return data


def main() -> dict[str, object]:
    a2l = load_a2l(A2L)
    image = factory_image()
    image.save(DATA / "ecu_calibration.hex")
    factory = from_image(MemoryImage.load(DATA / "ecu_calibration.hex"), a2l)
    write_dcm(factory, DATA / "ecu_calibration.dcm", "factory calibration of the example ECU")
    better = tuned(read_dcm(DATA / "ecu_calibration.dcm"))
    differences = compare(factory, better)
    result = apply(image, a2l, better, [d.name for d in differences])  # only what changed
    image.save(DATA / "ecu_tuned.s19")
    check = from_image(MemoryImage.load(DATA / "ecu_tuned.s19"), a2l)
    return {"factory": factory, "differences": differences, "written": result.written, "check": check}


if __name__ == "__main__":
    out = main()
    factory = out["factory"]
    assert isinstance(factory, dict)
    for name, v in factory.items():
        print(f"{v.kind:6s} {name:14s} {v.text or v.values} {v.unit}")
    print("tuned vs factory:")
    for d in out["differences"]:  # type: ignore[attr-defined]
        print("  ", d)
    print(f"written into ecu_tuned.s19: {', '.join(out['written'])}")  # type: ignore[arg-type]
