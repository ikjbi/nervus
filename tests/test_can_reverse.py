import numpy as np
import pytest

from nervus.can_reverse import (
    FoundSignal,
    bit_activity,
    example_capture,
    find_action,
    fit_signal,
    obd_references,
    write_dbc,
)


def test_bit_activity_and_finding_an_action() -> None:
    frames = example_capture()
    act = bit_activity(frames)
    assert act[(0x0C9, False)][56] > 900  # the counter's lowest bit changes in every frame
    assert act[(0x3E9, False)][2 * 8 + 4] == 2  # pressed and released
    found = find_action(frames, quiet=(0.0, 5.0), action=(5.5, 9.0))
    assert found[0].label == "3E9 byte 2 bit 4"


def test_fitting_a_field_to_a_reference_and_a_dbc_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    frames = example_capture()
    refs = obd_references(frames)
    name = next(n for n, (_t, _v, unit) in refs.items() if unit == "rpm")
    t, v, _u = refs[name]
    best = fit_signal(frames, 0x0C9, t, v)[0]
    assert (best.start, best.length, best.little_endian, best.signed) == (1, 16, False, False)
    assert best.factor == pytest.approx(0.25, rel=1e-3) and best.r2 > 0.999
    path = write_dbc([FoundSignal("EngineSpeed", best, "rpm")], tmp_path / "found.dbc")
    pytest.importorskip("cantools")
    from nervus.can import load_dbc, unpack

    msg = load_dbc(path)["MSG_C9"]
    sig = msg.signal("EngineSpeed")
    at_5s = next(f for f in frames if f[1] == 0x0C9 and f[0] >= 5.0)
    data = np.frombuffer(at_5s[3], dtype=np.uint8).astype(float)
    assert unpack(sig, data) == pytest.approx(800 + 200 * 5.0, abs=1)
