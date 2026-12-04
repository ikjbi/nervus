"""A large MDF file in the Data Inspector: a channel is read only when it is plotted."""

from __future__ import annotations

import numpy as np
import pytest


def test_a_large_mdf_file_is_read_as_it_is_plotted(window, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    asammdf = pytest.importorskip("asammdf")
    import nervus.mdf

    t = np.arange(0, 60, 0.01)
    mdf = asammdf.MDF(version="4.10")
    mdf.append([asammdf.Signal(np.sin(t + k), t, name=f"channel_{k}", unit="V") for k in range(40)])
    mdf.save(tmp_path / "big.mf4")
    mdf.close()
    import nervus.gui.views.inspector_files as files

    monkeypatch.setattr(nervus.mdf, "LAZY_BYTES", 0)  # as if it were several GB
    monkeypatch.setattr(files, "BIG_FILE", 0)  # and with the busy bar (where the file is loaded)
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    assert insp.load_file(str(tmp_path / "big.mf4"))
    run = window.sim_model.runs[-1]
    assert isinstance(run.result.signals, nervus.mdf.LazyChannels) and insp.signals.count() == 40
    insp.plot_signals([["channel_3"], ["channel_7"]])
    assert run.result.signals.read == 2  # only what is plotted
    assert np.allclose(run.result["channel_3"], np.sin(t + 3))
