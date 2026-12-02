"""The Data Inspector's order analysis of a run-up."""

from __future__ import annotations

import numpy as np
import pytest


def test_order_analysis_of_a_run_up(window) -> None:  # type: ignore[no-untyped-def]
    from nervus.sim import SimResult

    fs = 1000.0
    t = np.arange(0, 20, 1 / fs)
    rpm = 1000 + 250 * t
    revs = np.cumsum(rpm / 60) / fs
    vib = np.sin(2 * np.pi * 2 * revs) + 0.3 * np.sin(2 * np.pi * 4 * revs)
    result = SimResult.from_channels({"Engine speed": (t, rpm), "Accelerometer": (t, vib)})
    result.units["Engine speed:0"] = "rpm"
    result.units["Accelerometer:0"] = "m/s²"
    insp = window.show_inspector()
    window.sim_model.clear_runs()
    window.sim_model.add_run(result, "run-up")
    dlg = insp.order_analysis()
    assert (dlg.signal.currentText(), dlg.rpm.currentText()) == ("Accelerometer", "Engine speed")
    second = int(np.flatnonzero(dlg.orders == 2.0)[0])
    assert np.nanmean(dlg.amplitudes[:, second]) == pytest.approx(1.0, rel=0.1)
    assert "the strongest is order 2" in dlg.message.text()
    assert len(dlg.cuts.getPlotItem().listDataItems()) == 3  # orders 1, 2 and 4
    insp.set_selection(0.0, 8.0)  # only the start of the run-up: up to 3000 rpm
    dlg.compute()
    assert dlg.speeds[-1] < 3100 and "in the selection" in dlg.message.text()
    dlg.follow.setText("2")
    dlg.draw_cuts()
    assert len(dlg.cuts.getPlotItem().listDataItems()) == 1
    dlg.close()
    insp.close()
