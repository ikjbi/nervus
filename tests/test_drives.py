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
