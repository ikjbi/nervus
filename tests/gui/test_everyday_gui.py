"""The everyday blocks in the editor: Display shows its value after a run, and the library finds blocks by the
names Simulink gives them."""

from nervus import Diagram
from nervus.blocks import Display, Sine
from nervus.gui.models import SimulationState


def test_display_shows_the_value_after_a_run(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    d = Diagram("show")
    d.chain(d.add(Sine(), name="s"), d.add(Display(), name="show"))
    d.settings.t_final = 1.0
    window.diagram_model.set_diagram(d)
    with qtbot.waitSignal(
        window.sim_model.stateChanged, timeout=30000, check_params_cb=lambda s: s is SimulationState.FINISHED
    ):
        assert window.simulation.run()
    block = window.diagram_model.root.block("show")
    assert block.shown == "0.84147"
    from nervus.gui.views.glyphs import glyph

    assert glyph(block) == "0.84147"


def test_the_library_finds_blocks_by_other_names(window) -> None:  # type: ignore[no-untyped-def]
    lib = window.library

    def shown() -> set[str]:
        out = set()
        for i in range(lib.tree.topLevelItemCount()):
            cat = lib.tree.topLevelItem(i)
            for j in range(cat.childCount()):
                if not cat.child(j).isHidden():
                    out.add(cat.child(j).text(0))
        return out

    lib.search.setText("trigonometric")
    assert shown() == {"Math Function"}
    lib.search.setText("white noise")
    assert shown() == {"Random Number"}
    lib.search.setText("")
