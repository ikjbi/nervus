import shutil

import numpy as np
import pytest

from nervus.drives import scan, write_csv
from nervus.examples import examples_dir
from nervus.sim import SimResult


def test_a_folder_of_drives(tmp_path) -> None:  # type: ignore[no-untyped-def]
    shutil.copy(examples_dir() / "data" / "obd_scanner_log.csv", tmp_path / "a.csv")
    t = np.arange(0, 3600.0, 1.0)
    res = SimResult(t, {"Fordonshastighet:0": np.full((len(t), 1), 60.0),
                        "Beräknat momentant bränsleflöde:0": np.full((len(t), 1), 3.6),
                        "Kylvätsketemperatur:0": np.full((len(t), 1), 90.0)},
                    units={"Fordonshastighet:0": "km/h", "Beräknat momentant bränsleflöde:0": "L/h",
                           "Kylvätsketemperatur:0": "°C"})  # fmt: skip
    res.save(tmp_path / "b.nervres")
    (tmp_path / "notes.csv").write_text("just text\nnothing numeric\n")
    drives = scan(tmp_path, extra=["Coolant temperature"])
    by_name = {d.path.name: d for d in drives}
    b = by_name["b.nervres"]
    assert b.distance_km == pytest.approx(60.0, rel=1e-3) and b.consumption == pytest.approx(6.0, rel=1e-2)
    assert b.extra["Coolant temperature max"] == 90.0  # found by its standard name
    a = by_name["a.csv"]
    assert a.distance_km > 1 and a.top_speed == pytest.approx(90)
    assert by_name["notes.csv"].error
    out = write_csv(drives, tmp_path / "drives.csv")
    lines = out.read_text().splitlines()
    assert lines[0].startswith("date,file,duration") and "Coolant temperature max" in lines[0] and len(lines) == 4


def test_computed_signals_and_months(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import os
    from datetime import datetime

    from nervus.drives import monthly

    t = np.arange(0, 600.0, 1.0)
    for k, (month, speed) in enumerate([(9, 50.0), (9, 100.0), (10, 80.0)]):
        res = SimResult(t, {"Vehicle speed": np.full((len(t), 1), speed),
                            "Fuel rate": np.full((len(t), 1), speed / 10)},
                        units={"Vehicle speed": "km/h", "Fuel rate": "L/h"})  # fmt: skip
        path = tmp_path / f"d{k}.nervres"
        res.save(path)
        when = datetime(2026, month, 3 + k).timestamp()
        os.utime(path, (when, when))
    drives = scan(tmp_path, extra=["over 60"], computed=[("over 60", "seconds({Vehicle speed} > 60)", "s")])
    assert [d.extra.get("over 60 max") for d in drives] == [0.0, 599.0, 599.0]
    months = monthly(drives, "distance [km]")
    assert [(m, n) for m, _v, n in months] == [("2026-09", 2), ("2026-10", 1)]
    assert months[0][1] == pytest.approx((50 + 100) / 6 / 2, rel=1e-2)  # 10 minutes at 50 and at 100 km/h
