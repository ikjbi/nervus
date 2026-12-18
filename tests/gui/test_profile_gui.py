"""Simulation ▸ Profile Run: the time of each block and subsystem, and back to the block."""

from nervus import Diagram
from nervus.blocks import Gain, Inport, Outport, Scope, Sine, Subsystem


def test_profile_run(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    inner = Diagram()
    inner.chain(inner.add(Inport(port=1), name="u"), inner.add(Gain(gain=3.0), name="k"),
                inner.add(Outport(port=1), name="y"))  # fmt: skip
    d = Diagram("prof")
    d.chain(d.add(Sine(), name="s"), d.add(Subsystem(system=inner), name="ctrl"), d.add(Scope(), name="scope"))
    d.settings.t_final = 1.0
    window.diagram_model.set_diagram(d)
    with qtbot.waitSignal(window.simulation.profiled, timeout=30000) as got:
        assert window.profile_run()
    prof = got.args[0]
    assert {b.path for b in prof.blocks} >= {"s", "ctrl/k"}
    dialog = window._profile_dialog
    qtbot.addWidget(dialog)
    names = {dialog.blocks.item(r, 0).text() for r in range(dialog.blocks.rowCount())}
    assert "ctrl/k" in names and dialog.subsystems.item(0, 0).text() == "ctrl"
    row = next(r for r in range(dialog.blocks.rowCount()) if dialog.blocks.item(r, 0).text() == "ctrl/k")
    dialog.blocks.cellDoubleClicked.emit(row, 0)
    assert window.diagram_model.diagram is inner and [b.name for b in window.scene.selected_blocks()] == ["k"]
    assert "outputs" not in inner.block("k").__dict__
