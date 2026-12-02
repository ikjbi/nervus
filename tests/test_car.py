import numpy as np
import pytest

from nervus.car import CarProfile, estimate_fuel, fuel_from_maf, maf_from_map


def test_fuel_from_the_air() -> None:
    # 10 g/s of air at lambda 1: 10 / 14.7 g/s of petrol = 0.68 g/s = 3.29 L/h
    assert fuel_from_maf(np.array([10.0]))[0] == pytest.approx(10 / 14.7 / 745 * 3600)
    # a 1.4 L engine at 2000 rpm, 40 kPa, 30 °C, VE 0.85: 0.46 kg/m³ x 0.0198 m³/s ≈ 9.1 g/s
    assert maf_from_map(np.array([40.0]), np.array([2000.0]), np.array([30.0]), 1.4)[0] == pytest.approx(9.1, abs=0.1)
    car = CarProfile("Golf", "petrol", 1.4)
    rate, how = estimate_fuel({"maf": np.array([10.0])}, car)
    assert rate is not None and "MAF" in how
    rate, how = estimate_fuel(
        {"map": np.array([40.0]), "rpm": np.array([2000.0]), "intake_temp": np.array([30.0])}, car
    )
    assert rate is not None and "1.4 L" in how
    assert estimate_fuel({"rpm": np.array([1.0])}, car)[0] is None
    assert estimate_fuel({"maf": np.array([1.0])}, CarProfile(fuel="diesel"))[0] is None


def test_profile_files_and_computed_signals(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.inspector_project import evaluate

    car = CarProfile("Volvo", "e85", 2.0, price=14.5)
    assert CarProfile.load(car.save(tmp_path / "volvo")) == car
    t = np.arange(3.0)
    out = evaluate("fuel_from_maf({maf})", t, lambda n: np.array([10.0, 20.0, 30.0]) if n == "maf" else None)
    assert out[0] == pytest.approx(10 / 14.7 / 745 * 3600)
    air = evaluate("maf_from_map({map}, {rpm}, {iat}, 1.4)", t, lambda n: {"map": np.full(3, 40.0),
                   "rpm": np.full(3, 2000.0), "iat": np.full(3, 30.0)}.get(n))  # fmt: skip
    assert air[0] == pytest.approx(9.1, abs=0.1)


def test_power_from_the_profile() -> None:
    import numpy as np

    from nervus.car import CarProfile, estimate_power

    t = np.linspace(0, 10, 101)
    speed = 10.0 * t  # 0 to 100 km/h in 10 s
    light, heavy = CarProfile(mass=1000.0), CarProfile(mass=2000.0)
    p_light, p_heavy = estimate_power(t, speed, light), estimate_power(t, speed, heavy)
    assert p_heavy[50] > 1.8 * p_light[50] > 0  # the acceleration dominates
    old = CarProfile.from_dict({"name": "Old", "mass": 1200})  # a profile saved before drag_area existed
    assert old.drag_area == 0.65 and old.rolling == 0.012
