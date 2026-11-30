import pytest

from nervus.dtc import describe, readiness
from nervus.obd import Elm327
from nervus.obd_sim import CONFIRMED, SimulatedEcu


def test_meanings() -> None:
    assert describe("P0302") == "Cylinder 2 misfire detected"
    assert describe("P0208") == "Injector circuit/open, cylinder 8"
    assert describe("P0351") == "Ignition coil A primary/secondary circuit (cylinder 1)"
    assert describe("P0133") == "O2 sensor circuit slow response (bank 1 sensor 1)"
    assert describe("P0141") == "O2 sensor heater circuit (bank 1 sensor 2)"
    assert describe("P0157") == "O2 sensor circuit low voltage (bank 2 sensor 2)"
    assert describe("p0420") == "Catalyst system efficiency below threshold (bank 1)"
    assert describe("U0100") == "Lost communication with ECM/PCM A"
    assert describe("P1234") == "manufacturer-specific powertrain code"
    assert describe("X1") == "not a trouble code"


def test_readiness() -> None:
    # petrol: misfire, fuel and components supported and complete; catalyst, EVAP, O2, O2 heater supported,
    # EVAP not complete; lamp off, no codes
    r = readiness(bytes([0x00, 0x07, 0x65, 0x04]))
    assert not r.mil and r.codes == 0 and not r.diesel
    assert [m.name for m in r.monitors] == ["Misfire", "Fuel system", "Components", "Catalyst", "EVAP system",
                                            "Oxygen sensor", "Oxygen sensor heater"]  # fmt: skip
    assert r.incomplete() == ["EVAP system"]
    assert r.ready_for_inspection() == (True, "the lamp is off and the monitors are complete (1 monitor not "
                                              "complete: EVAP system)")  # fmt: skip
    assert not r.ready_for_inspection(0)[0]
    lamp = readiness(bytes([0x82, 0x07, 0x65, 0x00]))
    assert lamp.mil and lamp.codes == 2 and "warning lamp" in lamp.ready_for_inspection()[1]
    diesel = readiness(bytes([0x00, 0x0F, 0xC0, 0x40]))
    assert diesel.diesel and [m.name for m in diesel.monitors][-2:] == ["PM filter", "EGR and/or VVT system"]
    assert diesel.incomplete() == ["PM filter"]
    with pytest.raises(ValueError):
        readiness(b"\x00")


def test_from_a_simulated_car() -> None:
    car = SimulatedEcu({"rpm": 2000.0, "speed": 50.0}, {"P0171": CONFIRMED})
    car.freeze = {"rpm": 3100.0}
    elm = Elm327(car)
    elm.initialize()
    r = elm.readiness()
    assert r is not None and r.mil is False and r.codes == 1
    assert elm.freeze_frame_code() == "P0171"
    from nervus.obd import PIDS

    assert elm.freeze_frame(PIDS["rpm"]) == 3100.0 and elm.freeze_frame(PIDS["speed"]) == 50.0
