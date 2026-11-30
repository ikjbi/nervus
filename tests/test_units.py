import numpy as np
import pytest

from nervus.units import METRIC, US, convert, quantity


def test_quantities_of_units() -> None:
    assert quantity("km/h") == "speed" and quantity("℃") == "temperature" and quantity("L/100km") == "consumption"
    assert quantity("rpm") is None


def test_conversions() -> None:
    v, u = convert(np.array([100.0]), "km/h", US)
    assert u == "mph" and v[0] == pytest.approx(62.137, abs=1e-3)
    v, u = convert(np.array([100.0, 0.0]), "℃", US)
    assert u == "°F" and list(v) == [212.0, 32.0]
    v, u = convert(np.array([5.0, 0.0]), "l/100km", US)  # 0 L/100 km (coasting) is no value in mpg
    assert u == "mpg (US)" and v[0] == pytest.approx(47.04, abs=0.01) and np.isnan(v[1])
    v, u = convert(np.array([101.325]), "kPa", {"pressure": "bar"})
    assert u == "bar" and v[0] == pytest.approx(1.01325)
    v, u = convert(np.array([3.0]), "rpm", US)  # not converted
    assert u == "rpm" and v[0] == 3.0
    v, u = convert(np.array([50.0]), "km/h", METRIC)
    assert u == "km/h" and v[0] == 50.0


def test_units_chosen_on_purpose_stay() -> None:
    v, u = convert(np.array([10.0]), "m/s", US)
    assert u == "m/s" and v[0] == 10.0
