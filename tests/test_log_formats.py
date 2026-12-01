import zipfile

import numpy as np
import pytest

from nervus.core.errors import MissingDependencyError, NervusError
from nervus.logs import read_log
from nervus.sim import SimResult


def test_matlab_files(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from scipy.io import savemat

    t = np.linspace(0, 1, 11)
    res = SimResult(t, {"rpm": (1000 + 100 * t)[:, None]})
    res.to_mat(tmp_path / "nervus.mat")  # Nervus's own export reads back
    assert read_log(tmp_path / "nervus.mat")["rpm"][-1] == pytest.approx(1100)
    savemat(tmp_path / "simulink.mat", {"speed": {"time": t, "signals": {"values": 3 * t}},
                                        "tout": t, "torque": np.column_stack([t, 2 * t])})  # fmt: skip
    r = read_log(tmp_path / "simulink.mat")
    assert set(r.names()) == {"speed", "torque[1]", "torque[2]"} and r["speed"][-1] == pytest.approx(3)
    savemat(tmp_path / "none.mat", {"a": np.ones(3), "b": np.ones(4)})
    with pytest.raises(NervusError, match="time vector"):
        read_log(tmp_path / "none.mat")


def _xlsx(path, rows) -> None:  # type: ignore[no-untyped-def]
    strings: list[str] = []
    cells = []
    for r, row in enumerate(rows, start=1):
        xml = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(value, str):
                strings.append(value)
                xml.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                xml.append(f'<c r="{ref}"><v>{value}</v></c>')
        cells.append(f'<row r="{r}">{"".join(xml)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{''.join(cells)}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml",
                   f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")  # fmt: skip


def test_excel_workbooks(tmp_path) -> None:  # type: ignore[no-untyped-def]
    _xlsx(tmp_path / "log.xlsx", [["A drive"], ["Time (s)", "Engine RPM (rpm)", "Speed [km/h]"],
                                  [0, 800, 0], [0.5, 1200, 5.5], [1.0, 1500, 9]])  # fmt: skip
    r = read_log(tmp_path / "log.xlsx")
    assert r.unit("Engine RPM") == "rpm" and r["Speed"][-1] == 9 and r.t[-1] == 1.0
    (tmp_path / "old.xlsx").write_bytes(b"not a zip")
    with pytest.raises(NervusError, match=r"not an \.xlsx"):
        read_log(tmp_path / "old.xlsx")


VBO = """File created on 01/12/2026 at 10:15:00

[header]
satellites
time
latitude
longitude
velocity kmh

[column names]
sats time lat long velocity

[data]
008 101500.00 +03560.40000 -01083.60000 000.000
008 101500.10 +03560.40030 -01083.60000 012.500
008 101500.20 +03560.40060 -01083.60000 013.000
"""


def test_vbox_files(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "run.vbo").write_text(VBO)
    r = read_log(tmp_path / "run.vbo")
    assert r["Latitude"][0] == pytest.approx(59.34) and r["Longitude"][0] == pytest.approx(18.06)  # west negative
    assert r.unit("Speed (GPS)") == "km/h" and r["Speed (GPS)"][1] == 12.5
    assert r.t[-1] == pytest.approx(0.2) and r.start_of_day == pytest.approx(10 * 3600 + 15 * 60)


RACECHRONO = """This file is created using RaceChrono v9.0.3 ( http://racechrono.com/ ).
Format,3
Session title,"Test"

timestamp,fragment_id,lap_number,elapsed_time,latitude,longitude,speed,engine_rpm
unix time,,,s,deg,deg,m/s,rpm
,,,,100: gps,100: gps,100: gps,200: obd
1764584100.000,0,,0.000,59.3400000,18.0600000,0.00,800
1764584100.100,0,,0.100,59.3400050,18.0600000,5.00,1200
"""


def test_racechrono_exports(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "session.csv").write_text(RACECHRONO)
    r = read_log(tmp_path / "session.csv")
    assert r["Speed (GPS)"][-1] == pytest.approx(18.0) and r.unit("Speed (GPS)") == "km/h"  # 5 m/s
    assert r["Engine RPM"][-1] == 1200 and r["Latitude"][0] == pytest.approx(59.34)
    assert r.start_of_day is not None


def test_parquet_and_tdms_need_their_libraries(tmp_path) -> None:  # type: ignore[no-untyped-def]
    for name, lib in (("x.parquet", "pyarrow"), ("x.tdms", "nptdms")):
        try:
            __import__(lib)
        except ImportError:
            (tmp_path / name).write_bytes(b"\0")
            with pytest.raises(MissingDependencyError, match="pip install"):
                read_log(tmp_path / name)
