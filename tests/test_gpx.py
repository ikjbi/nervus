import numpy as np
import pytest

from nervus.gpx import read_gpx, write_gpx


def test_gpx_round_trip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    t = np.arange(0, 60.0, 1.0)
    lat = 59.33 + t * 1e-4  # about 11 m per second north: 40 km/h
    lon = np.full_like(t, 18.06)
    path = write_gpx(tmp_path / "drive", t, lat, lon, start_of_day=8 * 3600 + 30 * 60, name="drive")
    assert path.suffix == ".gpx" and "<trkpt" in path.read_text()
    channels, start = read_gpx(path)
    assert start == pytest.approx(8 * 3600 + 30 * 60, abs=1)
    tt, la, _u = channels["Latitude"]
    assert len(tt) == 60 and la[0] == pytest.approx(59.33)
    assert np.median(channels["Speed (GPS)"][1]) == pytest.approx(40.0, rel=0.02)


def test_a_gpx_file_opens_as_a_log(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.logs import read_log

    t = np.arange(0, 30.0)
    write_gpx(tmp_path / "ride.gpx", t, 59.0 + t * 1e-4, np.full_like(t, 18.0), start_of_day=3600.0)
    res = read_log(tmp_path / "ride.gpx")
    assert {"Latitude", "Longitude", "Speed (GPS)"} <= set(res.names()) and res.start_of_day == pytest.approx(
        3600, abs=1
    )
    with pytest.raises(Exception, match="no track points"):
        (tmp_path / "empty.gpx").write_text('<gpx xmlns="http://www.topografix.com/GPX/1/1"></gpx>')
        read_log(tmp_path / "empty.gpx")
