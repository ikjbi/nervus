"""The profiler: the time in each block and subsystem of a run."""

import numpy as np

from nervus import Diagram, simulate
from nervus.blocks import Gain, Inport, Outport, Scope, Sine, Subsystem, UnitDelay
from nervus.blocks.user import PythonFunction
from nervus.profiler import profile


def model() -> Diagram:
    inner = Diagram()
    slow = inner.add(
        PythonFunction(code="import time\n\ndef f(t, u0):\n    time.sleep(0.0005)\n    return u0\n"), name="slow"
    )
    inner.chain(inner.add(Inport(port=1), name="u"), slow, inner.add(Outport(port=1), name="y"))
    d = Diagram("p")
    s = d.add(Sine(), name="s")
    sub = d.add(Subsystem(system=inner), name="ctrl")
    d.chain(s, sub, d.add(Gain(gain=2.0), name="k"), d.add(UnitDelay(sample_time=0.01), name="z"), d.add(Scope()))
    d.settings.t_final = 0.5
    return d


def test_the_slow_block_and_its_subsystem_come_first() -> None:
    d = model()
    result, prof = profile(d)
    assert np.allclose(result["k"], 2 * result["s"])
    assert prof.blocks[0].path == "ctrl/slow" and prof.blocks[0].calls > 10
    assert prof.subsystems()[0][0] == "ctrl"
    assert 0 < prof.block_seconds <= prof.total_seconds and prof.share(prof.blocks[0].seconds) > 0.3
    assert "ctrl/slow" in prof.table(3) and "total" in prof.table(3)
    assert "outputs" not in d.block("k").__dict__  # the blocks are as before
    assert np.allclose(simulate(d)["k"], result["k"])
