"""View ▸ Trace Signal: the traced lines and blocks are highlighted in every subsystem the signal goes through."""

from nervus import Diagram
from nervus.blocks import Gain, Inport, Outport, Scope, Sine, Subsystem


def model() -> Diagram:
    inner = Diagram()
    u = inner.add(Inport(port=1), name="u")
    inner.chain(u, inner.add(Gain(gain=2.0), name="k"), inner.add(Outport(port=1), name="y"))
    d = Diagram("m")
    s = d.add(Sine(), name="sine")
    sub = d.add(Subsystem(system=inner), name="ctrl")
    d.connect(s, sub)
    d.connect(sub, d.add(Scope(), name="scope"))
    return d


def test_trace_highlights_and_goes_to_the_ends(window) -> None:  # type: ignore[no-untyped-def]
    window.diagram_model.set_diagram(model())
    root = window.diagram_model.root
    first = root.connections[0]  # sine -> ctrl
    window.scene.wires[id(first)].setSelected(True)
    window.act_trace.trigger()
    t = window._trace
    assert [e.path for e in t.destinations] == ["ctrl/k"]
    assert window.scene.wires[id(first)].traced and not window.scene.wires[id(root.connections[1])].traced
    assert {i.block.name for i in window.scene.blocks.values() if i.traced} == {"sine", "ctrl"}
    assert "From sine to ctrl/k" in window.status_label.text()
    menu = window.context_menu(first)
    titles = [a.text().replace("&", "") for a in menu.actions()]
    assert "Go to Destination: ctrl/k" in titles and "Clear Signal Trace" in titles
    window.go_to_block("ctrl/k")  # into the subsystem: the trace is shown there too
    assert window.diagram_model.diagram is root.block("ctrl").system
    traced = {i.block.name for i in window.scene.blocks.values() if i.traced}
    assert traced == {"u", "k"} and [b.name for b in window.scene.selected_blocks()] == ["k"]
    inner_line = root.block("ctrl").system.connections[0]
    window.editor.delete([], [inner_line])  # the model changes: traced again from the same line
    assert window._trace.destinations == [] and window.scene.wires
    window.clear_trace()
    assert not any(w.traced for w in window.scene.wires.values()) and not window.act_clear_trace.isEnabled()


def test_nothing_selected(window) -> None:  # type: ignore[no-untyped-def]
    window.trace_selected()
    assert "Select a line first" in window.status_label.text()
