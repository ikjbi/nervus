"""Render screenshots of the editor for the documentation (docs/images/).

Run: QT_QPA_PLATFORM=offscreen uv run python scripts/screenshots.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QWidget

ROOT = Path(__file__).parent.parent
OUT = ROOT / "docs" / "images"


def masked_example():  # type: ignore[no-untyped-def]
    """A small model with a masked combustion-torque subsystem (for the mask screenshots)."""
    from nervus.blocks import Constant, Gain, Inport, Outport, Scope, Subsystem
    from nervus.core import Diagram, Variable

    md = Diagram("masked_example")
    inner = Diagram()
    air = inner.add(Inport(port=1), name="air_flow")
    gain = inner.add(Gain(gain="eta * Q_lhv / afr"), name="torque_gain")
    inner.chain(air, gain, inner.add(Outport(port=1), name="torque"))
    sub = Subsystem(system=inner)
    sub.mask.add(Variable("eta", 0.3, "Thermal efficiency", "-"))
    sub.mask.add(Variable("Q_lhv", 44e6, "Fuel heating value", "J/kg"))
    sub.mask.add(Variable("afr", 14.7, "Air-fuel ratio", "-"))
    sub.mask_icon = "Combustion\\ntorque"
    md.add(sub, name="combustion")
    md.chain(md.add(Constant(value=0.003), name="air"), sub, md.add(Scope(), name="scope"))
    return md, sub


def gated_example():  # type: ignore[no-untyped-def]
    """A subsystem with an enable and a rising-edge trigger input (for the docs)."""
    from nervus.blocks import Constant, Counter, Inport, Outport, Pulse, Scope, Subsystem
    from nervus.core import Diagram

    d = Diagram("gated_example")
    inner = Diagram()
    x = inner.add(Inport(port=1), name="tooth")
    cnt = inner.add(Counter(limit=1000, sample_time=0.001), name="count")
    inner.chain(x, cnt, inner.add(Outport(port=1), name="teeth"))
    sub = Subsystem(system=inner, enable_port=True, trigger="rising")
    d.add(sub, name="tooth_counter")
    d.connect(d.add(Constant(value=1.0), name="one"), (sub, 0))
    d.connect(d.add(Constant(value=1.0), name="engine_running"), (sub, 1))
    d.connect(d.add(Pulse(period=0.01, sample_time=0.001), name="crank_sensor"), (sub, 2))
    d.connect(sub, d.add(Scope(), name="scope"))
    return d


def rotated_example():  # type: ignore[no-untyped-def]
    """A sensor chain drawn top to bottom with rotated blocks, feeding a controller on the right."""
    from nervus.blocks import Constant, DiscreteFilter, Gain, Saturation, Scope, Sum, ZeroOrderHold
    from nervus.core import Diagram

    d = Diagram("rotated_example")
    sensor = d.add(Constant(value=2.5), name="sensor_volts")
    adc = d.add(ZeroOrderHold(sample_time=0.01), name="adc")
    scale = d.add(Gain(gain=40.0), name="to_kpa")
    filt = d.add(DiscreteFilter(time_constant=0.05), name="filter")
    d.chain(sensor, adc, scale, filt)
    target = d.add(Constant(value=100.0), name="target_kpa")
    err = d.add(Sum(signs="+-"), name="error")
    sat = d.add(Saturation(upper=1.0, lower=0.0), name="limit")
    d.connect(target, (err, 0))
    d.connect(filt, (err, 1))
    d.chain(err, d.add(Gain(gain=0.02), name="Kp"), sat, d.add(Scope(), name="valve"))
    positions = {"sensor_volts": (0, 0), "adc": (0, 110), "to_kpa": (0, 220), "filter": (0, 330),
                 "target_kpa": (160, 200), "error": (300, 220), "Kp": (430, 220), "limit": (560, 220),
                 "valve": (690, 220)}  # fmt: skip
    for name, (x, y) in positions.items():
        d.block(name).meta["position"] = [float(x), float(y)]
    for name in ("sensor_volts", "adc", "to_kpa", "filter"):
        d.block(name).meta["vertical"] = True
    return d


def circuit_example():  # type: ignore[no-untyped-def]
    """A battery, a switch and a DC motor with its rotor: a starter motor circuit."""
    from nervus.blocks import (
        Battery,
        CurrentSensor,
        DCMotor,
        ElectricalReference,
        ElectricalSwitch,
        Inertia,
        RotationalDamper,
        RotationalReference,
        Scope,
        SpeedSensor,
        Step,
    )  # fmt: skip
    from nervus.core import Diagram

    d = Diagram("starter_circuit")
    bat = d.add(Battery(), name="battery")
    key = d.add(Step(time=0.2), name="key")
    sw = d.add(ElectricalSwitch(), name="starter_relay")
    amp = d.add(CurrentSensor(), name="current")
    motor = d.add(DCMotor(R=0.02, L=1e-4, k=0.02), name="starter_motor")
    rotor = d.add(Inertia(J=0.002), name="rotor")
    friction = d.add(RotationalDamper(d=0.0005), name="friction")
    housing = d.add(RotationalReference(), name="housing")
    speed = d.add(SpeedSensor(), name="speed")
    gnd = d.add(ElectricalReference(), name="ground")
    d.connect(key, sw)
    d.link((bat, "p"), (sw, "p"))
    d.link((sw, "n"), (amp, "p"))
    d.link((amp, "n"), (motor, "p"))
    d.link((motor, "n"), (gnd, "p"))
    d.link((bat, "n"), (gnd, "p"))
    d.link((motor, "shaft"), (rotor, "a"))
    d.link((motor, "shaft"), (friction, "a"))
    d.link((friction, "b"), (housing, "a"))
    d.link((rotor, "a"), (speed, "a"))
    scope = d.add(Scope(num_inputs=2), name="scope")
    d.connect(amp, (scope, 0))
    d.connect(speed, (scope, 1))
    positions = {"battery": (0, 100), "key": (130, -20), "starter_relay": (130, 90), "current": (260, 90),
                 "starter_motor": (400, 90), "ground": (260, 230), "rotor": (560, 60), "friction": (560, 170),
                 "housing": (700, 170), "speed": (560, -40), "scope": (720, 0)}  # fmt: skip
    for name, (x, y) in positions.items():
        d.block(name).meta["position"] = [float(x), float(y)]
    return d


def tasks_example():  # type: ignore[no-untyped-def]
    """An ECU with a 10 ms and a 100 ms task (atomic subsystems with their own sample time)."""
    from nervus.blocks import DiscretePID, Inport, MovingAverage, Outport, Scope, Sine, Subsystem, Sum
    from nervus.core import Diagram

    d = Diagram("tasks_example")
    fast = Diagram()
    rpm = fast.add(Inport(port=1), name="rpm")
    target = fast.add(Inport(port=2), name="target")
    err = fast.add(Sum(signs="-+"), name="error")
    fast.connect(rpm, err.in_port(0))
    fast.connect(target, err.in_port(1))
    fast.chain(
        err,
        fast.add(DiscretePID(P=0.04, I=0.03, sample_time=-1), name="idle_pi"),
        fast.add(Outport(port=1), name="throttle"),
    )
    slow = Diagram()
    temp = slow.add(Inport(port=1), name="coolant_temp")
    slow.chain(
        temp,
        slow.add(MovingAverage(length=10, sample_time=-1), name="filter"),
        slow.add(Outport(port=1), name="temp_filtered"),
    )
    t10 = d.add(Subsystem(system=fast, sample_time=0.01), name="task_10ms")
    t100 = d.add(Subsystem(system=slow, sample_time=0.1), name="task_100ms")
    d.connect(d.add(Sine(amplitude=20.0, bias=800.0), name="engine_rpm"), (t10, 0))
    d.connect(d.add(Sine(amplitude=0.0, bias=800.0), name="target_rpm"), (t10, 1))
    d.chain(d.add(Sine(amplitude=2.0, bias=90.0), name="coolant_sensor"), t100)
    d.connect(t10, d.add(Scope(), name="throttle_cmd"))
    d.connect(t100, d.add(Scope(), name="coolant"))
    for name, (x, y) in {
        "engine_rpm": (0, 0),
        "target_rpm": (0, 110),
        "task_10ms": (200, 40),
        "throttle_cmd": (520, 40),
        "coolant_sensor": (0, 260),
        "task_100ms": (200, 260),
        "coolant": (520, 260),
    }.items():
        d.block(name).meta["position"] = [float(x), float(y)]
    return d


def console_and_can_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The scripting console and the CAN bus trace (also runnable alone: ``screenshots.py console``)."""
    from nervus import simulate

    win.files.open(ROOT / "examples" / "can_network.nervus")
    simulate(win.diagram_model.root, 0.3)
    tr = win.show_can_trace()
    tr.bus_box.setCurrentText("body")
    tr.refresh()
    tr.resize(1100, 420)
    grab(tr, "can-trace.png")
    tr.close()
    win.files.open(ROOT / "examples" / "throttle_pi.nervus")
    win.simulation.run()
    win.simulation.wait()
    QApplication.processEvents()
    win.console_dock.raise_()
    win.resizeDocks([win.console_dock], [260], Qt.Orientation.Vertical)
    con = win.console
    con.output.clear()
    for line in ("[b.name for b in model.blocks][:6]", "model.workspace['Kp']",
                 "print(f\"max plate angle {res['plate_angle'].max():.2f} deg\")",
                 "model.workspace['Kp'] = 1.2", "r = simulate(model)", "r['plate_angle'][-1]"):  # fmt: skip
        con.run(line if not line.startswith("[") else f"print({line})")
    QApplication.processEvents()
    grab(win, "console.png")
    win.editor.undo_stack.undo()


def dictionary_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Data Dictionary panel with named wires in the throttle example."""
    from nervus.core.dictionary import SignalObject

    win.files.open(ROOT / "examples" / "throttle_pi.nervus")
    root = win.diagram_model.root
    for obj in (SignalObject("throttle_cmd", "double", "%", 0.0, 100.0, "Duty cycle to the H-bridge"),
                SignalObject("plate_angle_meas", "double", "deg", 0.0, 90.0, "Throttle position sensor")):  # fmt: skip
        win.editor.add_signal_object(obj.name, data_type=obj.data_type, unit=obj.unit, min=obj.min, max=obj.max,
                                     description=obj.description)  # fmt: skip
    for block, name in (("throttle_pi", "throttle_cmd"), ("tps_sample", "plate_angle_meas")):
        wire = next(c for c in root.connections if c.src.name == block)
        win.name_signal(wire, name)
    win.view.fit()
    win.dictionary_dock.raise_()
    win.resizeDocks([win.dictionary_dock], [190], Qt.Orientation.Vertical)
    QApplication.processEvents()
    grab(win, "data-dictionary.png")
    for _ in range(4):
        win.editor.undo_stack.undo()


def trace_shots(win) -> None:  # type: ignore[no-untyped-def]
    """View ▸ Trace Signal: engine speed traced into a bus, through a subsystem and out of a Bus Selector."""
    from nervus.blocks import BusCreator, BusSelector, Constant, Gain, Inport, Outport, Scope, Sine, Subsystem
    from nervus.core import Diagram

    inner = Diagram()
    bus = inner.add(Inport(port=1), name="sensors")
    sel = inner.add(BusSelector(elements="rpm, speed"), name="pick")
    inner.connect(bus, sel)
    inner.connect((sel, 0), inner.add(Gain(gain=0.01), name="rpm_gain"))
    inner.connect(inner.block("rpm_gain"), inner.add(Outport(port=1), name="load"))
    inner.connect((sel, 1), inner.add(Outport(port=2), name="speed"))
    d = Diagram("trace")
    rpm = d.add(Sine(amplitude=1000.0, bias=2000.0), name="engine_speed")
    speed = d.add(Constant(value=50.0), name="vehicle_speed")
    bc = d.add(BusCreator(elements="rpm, speed"), name="sensor_bus")
    d.connect(rpm, (bc, 0))
    d.connect(speed, (bc, 1))
    ctrl = d.add(Subsystem(system=inner), name="controller")
    d.connect(bc, ctrl)
    d.connect((ctrl, 0), d.add(Scope(), name="load_scope"))
    d.connect((ctrl, 1), d.add(Scope(), name="speed_scope"))
    d.connect(rpm, d.add(Scope(), name="rpm_scope"))
    win.diagram_model.set_diagram(d)
    win.trace_signal(d.connections[0])
    win.view.fit()
    grab(win.view, "trace-signal.png")
    win.go_to_block("controller/rpm_gain")
    win.scene.clearSelection()
    win.view.fit()
    grab(win.view, "trace-signal-inside.png")


def first_model_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The first tutorial, step by step: blocks, wires, parameters, scope, Data Inspector."""
    import importlib.util

    from PySide6.QtCore import QPointF

    spec = importlib.util.spec_from_file_location("cruise", ROOT / "examples" / "cruise_control.py")
    assert spec is not None and spec.loader is not None
    cruise = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cruise)
    win.files.new()
    ed, model = win.editor, win.diagram_model
    types = {"set_speed": ("sources.step", {"time": 1.0, "final": 100.0}), "error": ("math.sum", {"signs": "+-"}),
             "cruise_control": ("control.pid", {}), "net_force": ("math.sum", {"signs": "+-"}),
             "accel": ("math.gain", {}), "speed": ("continuous.integrator", {}), "drag": ("math.gain", {}),
             "scope": ("sinks.scope", {"num_inputs": 2})}  # fmt: skip
    blocks = {}
    for name, (type_id, params) in types.items():
        x, y = cruise.POSITIONS[name]
        b = ed.add_block(type_id, QPointF(x, y), **params)
        ed.rename(b, name)
        blocks[name] = b
    win.view.fit()
    grab(win, "first-model-1-blocks.png")
    for src, sp, dst, dp in (("set_speed", 0, "error", 0), ("speed", 0, "error", 1), ("error", 0, "cruise_control", 0),
                             ("cruise_control", 0, "net_force", 0), ("drag", 0, "net_force", 1),
                             ("net_force", 0, "accel", 0), ("accel", 0, "speed", 0), ("speed", 0, "drag", 0),
                             ("set_speed", 0, "scope", 0), ("speed", 0, "scope", 1)):  # fmt: skip
        ed.connect_ports(blocks[src], sp, blocks[dst], dp)
    ed.flip_blocks([blocks["drag"]])
    win.view.fit()
    grab(win, "first-model-2-wired.png")
    for name, value, unit in (("m", 1500.0, "kg"), ("c_drag", 8.0, "N/(km/h)"), ("Kp", 300.0, "N/(km/h)"),
                              ("Ki", 0.0, "N/(km/h·s)")):  # fmt: skip
        ed.add_variable(name, value)
        ed.update_variable(name, unit=unit)
    ed.set_params(blocks["cruise_control"], {"P": "Kp", "I": "Ki", "upper": 4000.0, "lower": -6000.0})
    ed.set_params(blocks["accel"], {"gain": "3.6 / m"})
    ed.set_params(blocks["drag"], {"gain": "c_drag"})
    from dataclasses import replace

    ed.set_settings(replace(model.root.settings, t_final=40.0))
    win.scene.select_blocks(["cruise_control"])
    win.workspace_dock.raise_()
    win.resizeDocks([win.workspace_dock], [270], Qt.Orientation.Vertical)
    QApplication.processEvents()
    grab(win, "first-model-3-parameters.png")
    for ki, aw in ((0.0, "none"), (30.0, "none"), (30.0, "clamping")):
        ed.update_variable("Ki", value=ki)
        ed.set_params(blocks["cruise_control"], {"anti_windup": aw})
        win.simulation.run()
        win.simulation.wait()
        for _ in range(10):
            QApplication.processEvents()
        if ki == 0.0:
            scope = win.open_scope(blocks["scope"])
            scope.resize(760, 420)
            grab(scope, "first-model-4-scope.png")
            scope.close()
    inspector = win.show_inspector()
    inspector.resize(1100, 560)
    labels = [r.label for r in win.sim_model.runs[-3:]]
    inspector.select(labels, ["speed"])
    grab(inspector, "first-model-5-inspector.png")
    inspector.close()
    import shutil

    for shot in OUT.glob("first-model-*.png"):  # Tutorial 1 shows its screenshots in the app's help too
        shutil.copy(shot, ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / shot.name)
    ed.undo_stack.setClean()


def requirements_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Requirements panel on the idle speed example, after running its tests."""
    import copy

    from nervus.core.requirements import Requirement

    win.files.open(ROOT / "examples" / "idle_speed_control.nervus")
    ed, root = win.editor, win.diagram_model.root
    for req in (Requirement("IDLE-01", "Idle speed", "The engine idles at the target speed ± 50 rpm when warm.",
                            "ECU spec 4.2"),
                Requirement("IDLE-02", "Load changes", "Switching on the AC compressor drops the speed by < 100 rpm.",
                            "ECU spec 4.3"),
                Requirement("IDLE-03", "Cold start", "The idle target is raised while the coolant is below 60 °C.",
                            "ECU spec 4.5")):  # fmt: skip
        ed.set_requirement(None, req)
    ed.link_requirements(root.block("ECU"), ["IDLE-01", "IDLE-02", "IDLE-03"])
    tests = copy.deepcopy(root.tests)
    tests[0].requirements = ["IDLE-02"]
    tests[2].requirements = ["IDLE-01"]
    ed.set_tests(tests)
    win.test_panel.run_all()
    win.tests.wait()
    for _ in range(30):
        QApplication.processEvents()
    win.requirements_dock.raise_()
    win.resizeDocks([win.requirements_dock], [220], Qt.Orientation.Vertical)
    QApplication.processEvents()
    grab(win.requirements_panel, "requirements.png")
    ed.undo_stack.setClean()


def chart_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The graphical chart editor, on the engine operating modes."""
    win.files.open(ROOT / "examples" / "engine_modes.nervus")
    block = next(b for _p, b in win.diagram_model.root.walk() if b.type_id == "charts.state_chart")
    ed = win.open_chart_editor(block)
    ed.resize(1280, 760)
    QApplication.processEvents()
    ed.fit()
    ed.state_items["crank"].setSelected(True)
    QApplication.processEvents()
    grab(ed, "chart-editor.png")
    ed.scene.clearSelection()
    tr = next(t for t in ed.transition_items if t.transition.source == "crank" and t.transition.target == "idle")
    tr.setSelected(True)
    QApplication.processEvents()
    grab(ed, "chart-editor-transition.png")
    ed.close()
    for shot in ("chart-editor.png", "chart-editor-transition.png"):  # shown in the app's help too
        shutil.copy(OUT / shot, ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / shot)


def stateflow_shots(win) -> None:  # type: ignore[no-untyped-def]
    """A Stateflow chart made in MATLAB (scripts/matlab/stateflow_samples), imported, in the chart editor."""
    win.import_simulink(str(ROOT / "scripts" / "matlab" / "stateflow_samples" / "sf_gearbox.slx"), show_report=False)
    block = next(b for _p, b in win.diagram_model.root.walk() if b.type_id == "charts.state_chart")
    ed = win.open_chart_editor(block)
    ed.resize(1280, 700)
    QApplication.processEvents()
    ed.fit()
    tr = next(t for t in ed.transition_items if t.transition.source == "High" and t.transition.target == "Low")
    tr.setSelected(True)
    QApplication.processEvents()
    grab(ed, "stateflow-import.png")
    ed.close()
    shutil.copy(
        OUT / "stateflow-import.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "stateflow-import.png"
    )


def signal_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Signal Builder's editor: a pedal and a brake signal, two scenarios."""
    from PySide6.QtCore import QPointF

    win.diagram_model.set_diagram(__import__("nervus").Diagram("signals"))
    block = win.editor.add_block("sources.signal_builder", QPointF(0, 0))
    win.editor.set_params(block, {"definition": (
        "group tip_in\n  pedal: 0 0, 1 0, 1 80, 6 80, 6 0, 10 0\n  brake: 0 0, 7 0, 7.5 40, 10 40\n"
        "group panic_stop\n  pedal: 0 30, 2 30, 2 0, 10 0\n  brake: 0 0, 2 0, 2.2 100, 10 100\n")})  # fmt: skip
    ed = win.open_signal_editor(block)
    ed.resize(1200, 640)
    ed.select(0, 2)
    QApplication.processEvents()
    grab(ed, "signal-editor.png")
    shutil.copy(
        OUT / "signal-editor.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "signal-editor.png"
    )
    ed.close()


def about_shots(win) -> None:  # type: ignore[no-untyped-def]
    """Help > About Nervus, on the Contributors tab."""
    dlg = win.about()
    dlg.tabs.setCurrentIndex(1)
    QApplication.processEvents()
    grab(dlg, "about-contributors.png")
    dlg.close()


def help_search_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Help window searching for CAN, the first hit open."""
    browser = win.search_help("CAN")
    browser.resize(1200, 760)
    browser.results.setCurrentRow(0)
    QApplication.processEvents()
    grab(browser, "help-search.png")
    browser.close()


def swedish_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Data Inspector with Swedish menus and buttons."""
    from nervus.gui.i18n import Translator

    translator = Translator("sv")
    app = QApplication.instance()
    app.installEventFilter(translator)
    try:
        inspector = win.show_inspector()
        inspector.resize(1300, 720)
        inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
        inspector.plot_signals([["Engine RPM"], ["Speed (OBD)"]])
        inspector.hide()
        inspector.show()
        QApplication.processEvents()
        grab(inspector, "language-swedish.png")
    finally:
        app.removeEventFilter(translator)


def orders_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The order analysis of a made-up run-up: a four-cylinder engine's 2nd order, a weaker 4th, and a resonance
    of the mount near 3500 rpm that the 2nd order runs through."""
    from nervus.sim import SimResult

    fs = 1000.0
    t = np.arange(0, 20, 1 / fs)
    rpm = 1000 + 250 * t
    revs = np.cumsum(rpm / 60) / fs
    resonance = 1 + 2.5 * np.exp(-(((rpm - 3500) / 300) ** 2))  # the 2nd order at 3500 rpm is the mount's 117 Hz
    vib = 0.8 * resonance * np.sin(2 * np.pi * 2 * revs) + 0.3 * np.sin(2 * np.pi * 4 * revs)
    vib += 0.1 * np.sin(2 * np.pi * 1 * revs) + np.random.default_rng(3).normal(0, 0.08, len(t))
    result = SimResult.from_channels({"Engine speed": (t, rpm), "Accelerometer": (t, vib)})
    result.units["Engine speed:0"] = "rpm"
    result.units["Accelerometer:0"] = "m/s²"
    insp = win.show_inspector()
    win.sim_model.clear_runs()
    win.sim_model.add_run(result, "run-up")
    dlg = insp.order_analysis()
    dlg.resize(1000, 720)
    dlg.max_order.setValue(8.0)
    dlg.compute()
    QApplication.processEvents()
    grab(dlg, "data-inspector-orders.png")
    dlg.close()
    insp.close()


def autocal_shots(win) -> None:  # type: ignore[no-untyped-def]
    """Automatic calibration of a made-up engine on a bench (torque over spark advance, best near 25 degrees):
    the virtual ECUs of the examples run without their plant, so nothing there answers a sweep."""
    from nervus.a2l import parse_a2l
    from nervus.gui.views.autocal_dialog import AutoCalDialog

    class Bench(QWidget):  # what the dialog needs of the Calibration window
        def __init__(self) -> None:
            super().__init__()
            self.a2l = parse_a2l("""/begin PROJECT P "" /begin MODULE M ""
                /begin RECORD_LAYOUT RL FNC_VALUES 1 FLOAT32_IEEE ROW_DIR DIRECT /end RECORD_LAYOUT
                /begin CHARACTERISTIC spark_advance "" VALUE 0x100 RL 0 NO_COMPU_METHOD 0 45 /end CHARACTERISTIC
                /begin MEASUREMENT torque "" FLOAT32_IEEE NO_COMPU_METHOD 0 0 0 400 ECU_ADDRESS 0x200
                /end MEASUREMENT /end MODULE /end PROJECT""")
            self.master, self.watched, self.advance = object(), ["torque"], 15.0
            self.rng = np.random.default_rng(3)

        def write(self, name, value):  # type: ignore[no-untyped-def]
            self.advance = value

        def read(self, name):  # type: ignore[no-untyped-def]
            return self.advance

        def value(self, name):  # type: ignore[no-untyped-def]
            return 180 - 0.12 * (self.advance - 25) ** 2 + float(self.rng.normal(0, 0.8))

        def watch(self, names):  # type: ignore[no-untyped-def]
            self.watched = list(names)

    bench = Bench()
    dlg = AutoCalDialog(bench)
    dlg.set_variable(0, "spark_advance", 5.0, 45.0, 9)
    dlg.response.setCurrentText("torque")
    dlg.settle.setValue(0.0)
    dlg.average.setValue(0.3)
    dlg.run()
    dlg.find_best()
    QApplication.processEvents()
    grab(dlg, "calibration-autocal.png")
    dlg.close()


def xdf_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Calibration window offline: the made-up demo ECU's TunerPro definition on its .bin image."""
    import shutil

    from nervus.gui.views.calibration import OFFLINE

    data = ROOT / "examples" / "data"
    folder = Path(tempfile.mkdtemp())
    shutil.copy(data / "demo_ecu.bin", folder / "demo_ecu.bin")
    cal = win.show_calibration()
    cal.resize(1300, 760)
    cal.target.setCurrentText(OFFLINE)
    cal.load_a2l(data / "demo_ecu.xdf")
    cal.address.setText(str(folder / "demo_ecu.bin"))
    cal.connect_ecu()
    cal.show_characteristic("Ignition_advance")
    cal.address.setText("demo_ecu.bin")
    QApplication.processEvents()
    grab(cal, "calibration-xdf.png")
    cal.disconnect_ecu()
    cal.close()


def docked_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Data Inspector and the Diagnostics window as tabs in the main window, beside the model."""
    win.resize(1600, 900)
    win.files.open(ROOT / "examples" / "obd_ecu.nervus")
    win.act_dock_tools.setChecked(True)
    win.show_uds()
    inspector = win.show_inspector()
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.plot_signals([["Engine RPM"], ["Speed (OBD)"]])
    for dock in (win.library_dock, win.properties_dock):
        dock.hide()
    QApplication.processEvents()
    win.resizeDocks([win.tool_docking.docks["inspector"]], [1000], Qt.Orientation.Horizontal)
    win.resizeDocks([win.diagnostics_dock], [120], Qt.Orientation.Vertical)
    QApplication.processEvents()
    win.view.fit()
    grab(win, "docked-tools.png")
    win.act_dock_tools.setChecked(False)


def drive_library_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The drive library over a folder of made-up drives (synthetic speeds and fuel rates, no real routes)."""
    import os
    import shutil
    from datetime import datetime, timedelta

    from nervus.sim import SimResult

    folder = Path(tempfile.mkdtemp())
    rng = np.random.default_rng(4)
    start = datetime(2026, 9, 1, 7, 40)
    for k in range(9):
        minutes = int(rng.integers(12, 55))
        t = np.arange(0, minutes * 60.0, 1.0)
        cruise = float(rng.choice([45, 70, 95, 110]))
        speed = np.clip(cruise * (1 - np.exp(-t / 60)) + 8 * np.sin(t / 37 + k), 0, None)
        speed[-60:] *= np.linspace(1, 0, 60)
        rpm = 800 + speed * 26 + 40 * np.sin(t / 5)
        fuel = 0.7 + speed * 0.055 + 0.4 * rng.random(len(t))
        cool = 90 - 70 * np.exp(-t / 300)
        res = SimResult(t, {"Vehicle speed": speed[:, None], "Engine speed": rpm[:, None],
                            "Fuel rate": fuel[:, None], "Coolant temperature": cool[:, None]},
                        units={"Vehicle speed": "km/h", "Engine speed": "rpm", "Fuel rate": "L/h",
                               "Coolant temperature": "°C"})  # fmt: skip
        path = folder / f"drive_{k + 1:02d}.nervres"
        res.save(path)
        when = (start + timedelta(days=4 * k, hours=int(rng.integers(0, 10)))).timestamp()
        os.utime(path, (when, when))
    shutil.copy(ROOT / "examples" / "data" / "obd_scanner_log.csv", folder / "scanner_app.csv")
    when = (start + timedelta(days=37, hours=9)).timestamp()
    os.utime(folder / "scanner_app.csv", (when, when))
    lib = win.show_drive_library()
    lib.resize(1700, 520)
    lib.folder.setText(str(folder))
    lib.extra.setText("Coolant temperature, Engine speed")
    lib.scan()
    lib.folder.setText("~/Documents/Nervus/recordings")  # as it reads on a real computer
    QApplication.processEvents()
    grab(lib, "drive-library.png")
    lib.close()


def can_monitor_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The CAN Monitor on a virtual bus carrying the messages of examples/data/chassis.dbc and an OBD answer."""
    import threading

    import can

    from nervus.can import load_dbc, pack

    dbc = ROOT / "examples" / "data" / "chassis.dbc"
    msgs = load_dbc(dbc)
    car = can.Bus(interface="virtual", channel="shots_monitor")
    mon = win.show_can_monitor()
    mon.resize(1250, 700)
    mon.interface.setCurrentText("virtual")
    mon.channel.setText("bench")
    assert mon.connect_bus(can.Bus(interface="virtual", channel="shots_monitor"))
    mon.load_dbc(str(dbc))
    stop = threading.Event()

    def drive() -> None:
        k = 0
        while not stop.is_set():
            gear = 2 + (k // 40) % 3
            for m, values in ((msgs["TransmissionStatus"], {"CurrentGear": gear, "GearSelector": 4,
                                                             "OutputSpeed": 1200 + 15 * (k % 40)}),
                              (msgs["Diagnostics"], {"Page": 0, "OilTemp": 92, "BatteryVoltage": 14.1})):  # fmt: skip
                car.send(can.Message(arbitration_id=m.frame_id, data=bytes(int(x) for x in pack(m, values)),
                                     is_extended_id=m.is_extended))  # fmt: skip
            if k % 5 == 0:
                car.send(can.Message(arbitration_id=0x7E8, data=bytes([3, 0x41, 0x0D, 40 + k % 30, 0, 0, 0, 0]),
                                     is_extended_id=False))  # fmt: skip
            k += 1
            time.sleep(0.02)

    thread = threading.Thread(target=drive, daemon=True)
    thread.start()
    end = time.monotonic() + 2.5
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.03)
    mon.table.selectRow(1)
    for k in range(mon.signal_list.count()):
        if mon.signal_list.item(k).data(Qt.ItemDataRole.UserRole) == "OutputSpeed":
            mon.signal_list.item(k).setCheckState(Qt.CheckState.Checked)
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.03)
    grab(mon, "can-monitor.png")
    shutil.copy(OUT / "can-monitor.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "can-monitor.png")
    stop.set()
    thread.join()
    mon.disconnect_bus()
    car.shutdown()
    # the Reverse tab on a made-up car: the brake switch found, engine speed fitted to the OBD answers
    from nervus.can_reverse import example_capture

    rev = mon.reverse
    rev.frames, rev.capturing = example_capture(), False
    rev._refresh()
    rev.ident.setCurrentText("3E9")
    rev.quiet_from.setValue(0)
    rev.quiet_to.setValue(5)
    rev.action_from.setValue(5.5)
    rev.action_to.setValue(9)
    rev.find_bits()
    rev.fit_id.setText("0C9")
    rev.fit()
    mon.tabs.setCurrentWidget(rev)
    mon.resize(1400, 640)
    QApplication.processEvents()
    grab(mon, "can-reverse.png")
    shutil.copy(OUT / "can-reverse.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "can-reverse.png")
    mon.close()


def pid_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The manufacturer PID editor with two made-up PIDs, tested against a simulated car."""
    from nervus.obd import Elm327
    from nervus.obd_custom import CustomPid
    from nervus.obd_sim import SimulatedEcu

    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0})
    car.identifiers = {0x1310: bytes([131])}
    gearbox = SimulatedEcu({})
    gearbox.response_id = 0x7E9  # answers requests to 7E1
    gearbox.identifiers = {0x1E12: bytes([4])}
    car.others = [gearbox]
    dlg = win.show_obd()
    assert dlg.connect_car(Elm327(car))
    ed = dlg.edit_custom()
    ed.resize(980, 330)
    for p in (CustomPid("oil_temp", 0x22, 0x1310, "A-40", "°C", "7E0", -40, 160, "Engine oil temperature"),
              CustomPid("gear", 0x22, 0x1E12, "A", "", "7E1", 0, 8, "Engaged gear (gearbox)"),
              CustomPid("battery_soc", 0x22, 0x4028, "A*100/255", "%", "7E0", 0, 100, "Battery state of charge")):  # fmt: skip
        ed._add_row(p)
    ed.table.selectRow(1)
    ed.test(1)
    grab(ed, "obd-pids.png")
    shutil.copy(OUT / "obd-pids.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "obd-pids.png")
    ed.reject()
    from nervus.obd_sim import CONFIRMED

    car.dtcs = {"P0302": CONFIRMED | 0x80}
    car.freeze = {"rpm": 2350.0, "speed": 62.0}
    dlg.source.setCurrentIndex(dlg.source.count() - 1)  # the simulated ECU (connected to directly)
    dlg.resize(820, 1250)
    dlg.views.setCurrentWidget(dlg.diagnosis)
    dlg.diagnosis.read()
    grab(dlg.diagnosis, "obd-codes.png")
    shutil.copy(OUT / "obd-codes.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "obd-codes.png")
    dlg.close()


def dashboard_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The OBD recorder's dashboard during a triggered recording from a simulated car speeding up."""
    import threading

    from nervus.obd import Elm327
    from nervus.obd_sim import SimulatedEcu

    car = SimulatedEcu({"rpm": 900.0, "speed": 0.0, "coolant_temp": 88.0, "throttle": 15.0,
                        "module_voltage": 14.1, "engine_load": 20.0})  # fmt: skip
    dlg = win.show_obd()
    dlg.resize(1050, 980)
    dlg.source.setCurrentIndex(dlg.source.count() - 1)  # a simulated ECU (connected to directly below)
    assert dlg.connect_car(Elm327(car))
    for k in range(dlg.pid_list.count()):  # every value the car has
        item = dlg.pid_list.item(k)
        if item.data(Qt.ItemDataRole.UserRole) in car.values:
            item.setCheckState(Qt.CheckState.Checked)
    dlg.interval.setValue(0.05)
    dlg.start_when.setText("throttle > 60")
    dlg.before.setValue(2.0)
    dlg.stop_when.setText("throttle < 20")
    dlg.views.setCurrentIndex(1)
    dlg.dashboard.suggest()
    stop = threading.Event()

    def drive() -> None:
        t0 = time.time()
        while not stop.is_set():
            x = time.time() - t0
            pull = 1.0 < x < 5.0
            car.update({"rpm": 900 + 1300 * (x - 1) if pull else 1500, "speed": min(130.0, 24 * max(0.0, x - 1)),
                        "throttle": 85.0 if pull else 12.0, "engine_load": 78.0 if pull else 22.0,
                        "coolant_temp": 88 + 4 * x})  # fmt: skip
            time.sleep(0.02)

    threading.Thread(target=drive, daemon=True).start()
    assert dlg.start(), dlg.status.text()
    start = time.time()
    while time.time() < start + 4.6:
        QApplication.processEvents()
        time.sleep(0.02)
    grab(dlg, "dashboard.png")
    stop.set()
    dlg._stop.set()
    dlg.wait()
    dlg.close()


def calibration_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Calibration window, measuring and calibrating the virtual ECU of examples/throttle_ecu.nervus."""
    import time

    from nervus import load

    win.diagram_model.set_diagram(load(ROOT / "examples" / "throttle_ecu.nervus"))
    cal = win.show_calibration()
    cal.resize(1300, 800)
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    cal.connect_ecu()
    cal.watch(["ECU_B.tps_deg", "ECU_B.target_deg", "ECU_B.throttle_pi"])
    cal.vecu.inputs = lambda t: {"target_deg": 30.0 if (t % 4) < 2 else 60.0, "tps_deg": 30.0 + 10 * ((t % 4) >= 2)}
    end = time.monotonic() + 4.5
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    cal.show_characteristic("ECU_P.Kp")
    cal.write_value("ECU_P.Kp", 0, 0, 2.0)
    QApplication.processEvents()
    grab(cal, "calibration.png")
    shutil.copy(OUT / "calibration.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "calibration.png")
    cal.disconnect_ecu()
    # the ignition advance map of examples/ignition_knock.nervus, in 3-D
    win.diagram_model.set_diagram(load(ROOT / "examples" / "ignition_knock.nervus"))
    cal._fill_subsystems()
    cal.subsystem.setCurrentIndex(cal.subsystem.findData("ECU"))
    cal.connect_ecu()
    cal.watch(["ECU_B.base_advance", "ECU_B.spark_advance"])
    cal.vecu.inputs = lambda t: {"rpm": 1500 + 1000 * (t % 3), "load_pct": 40.0 + 15 * (t % 2), "knock_sensor": 0.0}
    cal.show_characteristic("ECU_P.advance_map")  # its axes' measurements are measured: the operating point
    cal.editor_views.setCurrentIndex(1)
    cal.editor.setCurrentCell(3, 1)
    cal.write_value("ECU_P.advance_map", 3, 1, 30.0)  # marked as changed (bold)
    end = time.monotonic() + 2.6
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    grab(cal, "calibration-map.png")
    shutil.copy(OUT / "calibration-map.png",
                ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "calibration-map.png")  # fmt: skip
    cal.disconnect_ecu()
    cal.close()


def board_shots(win) -> None:  # type: ignore[no-untyped-def]
    """Code > Board Project, after creating an STM32 project for the throttle ECU."""
    from nervus import load

    win.diagram_model.set_diagram(load(ROOT / "examples" / "throttle_ecu.nervus"))
    dlg = win.show_board_project()
    dlg.folder.setText(str(Path(tempfile.mkdtemp()) / "throttle_ecu_stm32"))
    dlg.make_project()
    dlg.output.setPlainText(dlg.output.toPlainText().replace(str(Path(dlg.folder.text()).parent), "~"))
    dlg.folder.setText("~/throttle_ecu_stm32")
    dlg.resize(720, 400)
    QApplication.processEvents()
    grab(dlg, "board-project.png")
    shutil.copy(
        OUT / "board-project.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "board-project.png"
    )
    dlg.close()


def settings_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Simulation Settings dialog, with the simulation mode."""
    from nervus.gui.views.settings_dialog import SettingsDialog

    dlg = SettingsDialog(win.diagram_model.diagram.settings, win)
    dlg.show()
    grab(dlg, "settings.png")
    dlg.close()


def log_shots(win) -> None:  # type: ignore[no-untyped-def]
    """A scanner app's CSV log (examples/data/obd_scanner_log.csv) in the Data Inspector."""
    inspector = win.show_inspector()
    inspector.resize(1100, 560)
    inspector.load_file(str(Path(__file__).parent.parent / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.select(["obd_scanner_log.csv"], ["Engine RPM"])
    grab(inspector, "vehicle-log.png")
    inspector.close()
    shutil.copy(OUT / "vehicle-log.png", ROOT / "src" / "nervus" / "gui" / "resources" / "figures" / "vehicle-log.png")


def uds_shots(win) -> None:  # type: ignore[no-untyped-def]
    """Tools > Diagnostics (UDS) against the simulated ECU of examples/obd_ecu.nervus: the trouble codes, and
    the tuned calibration image of examples/data_sets.py flashed into it."""
    import re
    import tempfile

    import nervus.gui.views.uds_dialog as uds_dialog
    from nervus import load, simulate
    from nervus.flashing import FlashHistory
    from nervus.gui.views.uds_dialog import SIMULATED

    history = Path(tempfile.mkdtemp())  # not the real Documents/Nervus/flash, and no home folder in the picture
    uds_dialog.flash_history = lambda: FlashHistory(history)  # type: ignore[assignment]

    def short_status() -> None:
        w.status.setText(re.sub(r"kept in \S*?([^/\s]+\.hex)", r"kept in Documents/Nervus/flash/\1", w.status.text()))

    simulate(load(ROOT / "examples" / "obd_ecu.nervus"))
    w = win.show_uds()
    w.resize(900, 520)
    w.source.setCurrentText(SIMULATED)
    w.connect_ecu()
    w.read_codes()
    w.tabs.setCurrentIndex(0)
    grab(w, "uds-codes.png")
    w.image_path.setText("examples/data/ecu_tuned.s19")  # relative: no home folder in the picture
    w.flash(confirm=False, wait=True)
    QApplication.processEvents()
    short_status()
    w.tabs.setCurrentIndex(2)
    grab(w, "uds-flash.png")
    w.flash_session = "Calibration"  # the session of the made-up flash container that can be flashed
    w.image_path.setText("examples/data/ecu_tuned.odx-f")
    w.flash(confirm=False, wait=True)
    QApplication.processEvents()
    short_status()
    grab(w, "uds-flash-container.png")
    from nervus.uds import EXTENDED

    w.server.routines[0x0204] = lambda data: b"\x00"  # the made-up fan test of examples/data/engine_ecu.odx
    w.load_odx(str(ROOT / "examples" / "data" / "engine_ecu.odx"))
    w.change_session(EXTENDED)
    services = w.show_services()
    services.choose("Fan_Test")
    services.set_value("Fan speed", "fast")
    services.set_value("Duration", 5)
    services.send(confirm=False)
    QApplication.processEvents()
    grab(services, "uds-services.png")
    services.close()
    w.close()


def axes_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The example drive as in INCA's MDA: three signals in one plot, each with an axis of its own, a lower plot
    under it, and the timeline with the time shown as a window."""
    inspector = win.show_inspector()
    win.sim_model.clear_runs()
    inspector.resize(1300, 760)
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.rename_signal("Speed (OBD)", "Vehicle speed")
    inspector.rename_signal("Engine Coolant Temperature", "Coolant")
    inspector.plot_signals([["Engine RPM", "Vehicle speed", "Coolant"], ["Engine Load"]])
    inspector.set_axes("signal", 0)
    inspector.resize_plot(1, 0.5)
    inspector.show_time(20, 70)
    grab(inspector, "data-inspector-axes.png")
    inspector.close()


def video_shots(win) -> None:  # type: ignore[no-untyped-def]
    """A made-up dashcam clip (a drawn road) beside the example drive, with the values of the moment on it."""
    from PySide6.QtCore import QPointF, QSize
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

    from nervus.gui.views.video_export import VideoWriter

    clip = Path(tempfile.mkdtemp()) / "dashcam.mp4"
    writer = VideoWriter(clip, QSize(640, 360), 10)
    for k in range(30):
        image = QImage(640, 360, QImage.Format.Format_ARGB32)
        p = QPainter(image)
        p.fillRect(0, 0, 640, 170, QColor("#9cc3e6"))
        p.fillRect(0, 170, 640, 190, QColor("#6b8f4e"))
        p.setBrush(QColor("#555a60"))
        p.setPen(QColor("#555a60"))
        p.drawPolygon(QPolygonF([QPointF(300, 170), QPointF(340, 170), QPointF(620, 360), QPointF(20, 360)]))
        p.setBrush(QColor("#f0f0f0"))
        for j in range(6):  # the dashes of the middle line come closer
            y = 175 + ((j * 40 + k * 6) % 190)
            w = 2 + (y - 170) / 25
            p.drawRect(int(320 - w / 2), int(y), int(w), int(6 + (y - 170) / 12))
        p.end()
        writer.add(image)
    writer.close()
    inspector = win.show_inspector()
    win.sim_model.clear_runs()
    inspector.resize(1400, 760)
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.rename_signal("Speed (OBD)", "Vehicle speed")
    inspector.plot_signals([["Vehicle speed"], ["Engine RPM"]])
    inspector.show_time(30, 60)
    video = inspector.video_panel()
    video.open_video(str(clip), offset=44.0)
    inspector.set_cursor(True)
    inspector.move_cursor_to(45.5)
    start = time.time()
    while time.time() < start + 3:
        QApplication.processEvents()
        time.sleep(0.05)
    grab(inspector, "data-inspector-video-values.png")
    video.player.stop()
    inspector.close_side("video")
    inspector.close()


def engine_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The models of the air path, diesel and lambda tutorials, and the ECU block inside each."""
    from PySide6.QtWidgets import QDockWidget

    win.resize(2200, 1250)
    for dock in win.findChildren(QDockWidget):  # the diagram alone: these models are wide
        dock.hide()
    QApplication.processEvents()
    for model, name in (("boost_control", "boost"), ("charge_air_cooler", "cooler"),
                        ("exhaust_brake", "exhaust-brake"), ("lambda_two_point", "lambda-two-point"),
                        ("catalyst_control", "catalyst"), ("diesel_smoke_limit", "diesel-smoke")):  # fmt: skip
        win.files.open(ROOT / "examples" / f"{model}.nervus")
        win.view.fit()
        grab(win.view, f"{name}-model.png")
        win.diagram_model.enter(win.diagram_model.root.block("ECU"))
        win.view.fit()
        grab(win.view, f"{name}-ecu.png")
        win.diagram_model.up()


def inspector_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The Data Inspector with several plots, a renamed signal, lines and the cursor; the rename dialog; the
    splash screen; the Bluetooth LE page of the OBD-II recorder."""
    from nervus.gui.views.obd_dialog import BLE
    from nervus.gui.views.splash import splash_pixmap
    from nervus.obd_link import BleDevice

    figures = ROOT / "src" / "nervus" / "gui" / "resources" / "figures"
    inspector = win.show_inspector()
    inspector.resize(1300, 820)
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.rename_signal("Speed (OBD)", "Vehicle speed")
    inspector.rename_signal("Engine Coolant Temperature", "Coolant")
    inspector.plot_signals(
        [["Engine RPM"], ["Vehicle speed"], ["Coolant"], ["Engine Load", "Throttle Position(Manifold)"]]
    )
    inspector.add_zone(True, 22, 48, "accelerating")
    inspector.add_zone(False, 80, 95, "normal", plot=2, color="#2ca02c")
    inspector.add_line(vertical=False, value=50, label="limit", plot=1, style="dot", color="#d62728")
    inspector.add_line(vertical=True, value=75, label="braking", style="dashdot")
    inspector.project.plots[0].title = "A drive logged with a scanner app"
    inspector.add_note(62, 2000, "steady at 70 km/h", plot=0)
    inspector.set_cursor_b(True)
    for c in inspector._cursors:
        c.setValue(30 if c.cursor == "A" else 60)
    inspector.show_stats(True)
    inspector.filter.setText("e")
    inspector.tools["select"].setChecked(True)
    inspector.set_selection(88, 104, 3)
    grab(inspector, "data-inspector-plots.png")
    inspector.clear_selection()
    inspector.tools["select"].setChecked(False)
    inspector.set_cursor(False)
    inspector.show_stats(False)
    inspector.filter.setText("")
    inspector.project.zones, inspector.project.lines = [], []
    marks = inspector.bookmark_panel()
    inspector.show_time(20, 50)
    marks.add("Pulling away", "second gear a little late")
    inspector.show_time(60, 100)
    marks.add("Steady at 70 km/h")
    inspector.show_time(78, 118)
    marks.add("Braking to a stop", "the coolant still at 80 °C")
    inspector.add_note(37, 1700, "second gear", plot=0)
    inspector.add_note(95, 60, "brake", plot=1)
    marks.go_to(0)
    grab(inspector, "data-inspector-bookmarks.png")
    inspector.project.bookmarks = []
    inspector.close_side("bookmarks")
    inspector.add_derived("Gear ratio", "where({Vehicle speed} > 3, {Engine RPM} / {Vehicle speed}, nan)",
                          "rpm/(km/h)", plot=False)  # fmt: skip
    inspector.plot_signals([["Engine RPM"], ["Gear ratio"], ["Engine RPM"]])
    inspector.set_x_signal("Vehicle speed", 2)
    inspector.project.plots[2].title = "Engine speed against vehicle speed: one line per gear"
    inspector.changed()
    inspector.set_cursor(True)
    inspector._cursors[0].setValue(40)
    grab(inspector, "data-inspector-xy.png")

    def tiles(m) -> None:  # type: ignore[no-untyped-def]
        start = time.time()
        while time.time() < start + 30 and (time.time() < start + 5 or "tiles to load" in m.status.text()):
            QApplication.processEvents()  # the map tiles load in the background
            time.sleep(0.1)

    # the map and the dashboard beside the plots, at the cursor
    inspector.plot_signals([["Vehicle speed"], ["Engine RPM"]])
    inspector.resize(1500, 860)
    m = inspector.map_window()  # the example drive's (made-up) route in Stockholm, on OpenStreetMap
    tiles(m)
    inspector._cursors[0].setValue(70)
    QApplication.processEvents()
    grab(inspector, "data-inspector-docked.png")
    n = len(m.route_t)
    m.select_between(n // 3, n // 2)  # a stretch selected on the map: the plots zoom to it
    QApplication.processEvents()
    grab(inspector, "data-inspector-map-stretch.png")
    inspector.clear_selection()
    inspector.fit()  # the whole drive again, for the shots after this one
    inspector.dashboard_panel()
    inspector._cursors[0].setValue(70)
    QApplication.processEvents()
    grab(inspector, "data-inspector-dashboard.png")
    inspector.close_side("dashboard")
    inspector.table_panel()
    inspector._cursors[0].setValue(70)
    QApplication.processEvents()
    grab(inspector, "data-inspector-table.png")
    inspector.close_side("table")
    opmap = inspector.operating_map()
    opmap.resize(820, 520)
    opmap.z_box.setCurrentText("Throttle Position(Manifold)")
    QApplication.processEvents()
    grab(opmap, "data-inspector-opmap.png")
    opmap.close()
    # the map in a window of its own
    own = inspector.float_side("map")
    own.resize(1200, 820)
    tiles(m)
    m.hover_at(len(m.route_x) * 3 // 5)  # the values where the mouse is
    QApplication.processEvents()
    grab(m, "data-inspector-map.png")
    own.close()  # docked again
    inspector.resize(1300, 820)
    # a report: speed with engine speed on the right axis, the estimated gear, the time of day, the map by gear
    inspector.add_derived("Gear", "gear({Engine RPM}, {Vehicle speed})", "", plot=False)
    inspector.plot_signals([["Vehicle speed", "Engine RPM"], ["Gear"]])
    inspector.set_right_axis("Engine RPM", True)
    inspector.tools["clock"].setChecked(True)
    m.reload()
    m.color_by.setCurrentText("Gear")
    QApplication.processEvents()
    report_shot(inspector.save_report(str(Path(tempfile.mkdtemp()) / "report.pdf")), "data-inspector-report.png")
    inspector.tools["clock"].setChecked(False)
    inspector.close_side("map")
    inspector.set_cursor(False)
    line = inspector.line_dialog(False, 50.0, 1)
    line.label.setText("speed limit")
    line.style_box.setCurrentIndex(line.style_box.findData("dot"))
    line.color.set_color("#d62728")
    grab(line, "data-inspector-line.png")
    line.close()
    zone = inspector.zone_dialog(True, 0)
    zone.start.setValue(22)
    zone.end.setValue(48)
    zone.label.setText("accelerating")
    grab(zone, "data-inspector-zone.png")
    zone.close()
    dlg = inspector.rename_dialog()
    dlg.find_edit.setText("Engine ")
    dlg.replace_edit.setText("")
    dlg.resize(620, 420)
    grab(dlg, "data-inspector-rename.png")
    dlg.close()
    inspector.close()
    # the tutorial "Analysing a drive in the Data Inspector": the example project
    win.sim_model.clear_runs()
    inspector = win.show_inspector()
    inspector.resize(1300, 900)
    inspector.open_project(str(ROOT / "examples" / "drive_analysis.nervplot"))
    inspector.set_cursor(True)
    inspector._cursors[0].setValue(40)
    grab(inspector, "drive-log-project.png")
    inspector.set_cursor(False)
    inspector.plot_signals([["Vehicle speed"], ["Engine RPM"], ["Acceleration"]])
    inspector.set_cursor_b(True)
    for c in inspector._cursors:
        c.setValue(26 if c.cursor == "A" else 70)
    inspector.show_stats(True)
    grab(inspector, "drive-log-stats.png")
    find = inspector.find_dialog()
    find.condition.setText("{Vehicle speed} > 50")
    find.resize(560, 360)
    grab(find, "drive-log-find.png")
    find.close()
    inspector.set_cursor(False)
    inspector.show_stats(False)
    inspector.plot_signals([["Engine RPM"], ["Vehicle speed"]])
    for k in (0, 1):
        inspector.set_histogram(20, k)
    inspector.project.plots[0].title = "Time at each engine speed"
    inspector.project.plots[1].title = "Time at each vehicle speed"
    inspector.changed()
    inspector.resize(1100, 640)
    grab(inspector, "data-inspector-histogram.png")
    inspector.resize(1300, 900)
    derived = inspector.derived_dialog(inspector.project.derived_named("Acceleration"))
    derived.resize(640, 330)
    grab(derived, "drive-log-compute.png")
    derived.close()
    inspector.set_cursor(False)
    inspector.show_stats(False)
    # a made-up track day: the spectrum of a vibration, and the performance runs
    from nervus.sim import SimResult

    tt = np.arange(0, 40, 0.05)
    speed = np.where(tt < 2, 0.0, np.minimum(130.0, 11.0 * (tt - 2)))
    speed = np.where(tt > 22, np.maximum(0.0, 130 - 32 * (tt - 22)), speed)
    shake = 0.15 * np.sin(2 * np.pi * 4.2 * tt) + 0.05 * np.sin(2 * np.pi * 8.5 * tt) + 0.02 * np.cos(7 * tt)
    win.sim_model.add_run(SimResult(tt, {"Vehicle speed:0": speed.reshape(-1, 1), "Seat vibration:0":
                                         shake.reshape(-1, 1)}, units={"Vehicle speed:0": "km/h",
                                                                       "Seat vibration:0": "g"}), "track day")  # fmt: skip
    inspector.project.zones.clear()
    for plot in inspector.project.plots:
        plot.zones.clear()
        plot.lines.clear()
        plot.notes.clear()
    inspector.project.lines.clear()
    inspector.select(["track day"], [])
    inspector.plot_signals([["Vehicle speed"], ["Seat vibration"]])
    inspector.set_spectrum(True, 1)
    perf = inspector.performance_dialog()
    perf.move(inspector.x() + 600, inspector.y() + 120)
    QApplication.processEvents()
    grab(inspector, "data-inspector-spectrum.png")
    grab(perf, "data-inspector-performance.png")
    perf.close()
    inspector.close()
    for name in ("data-inspector-spectrum.png", "data-inspector-performance.png"):
        shutil.copy(OUT / name, figures / name)
    splash_pixmap(2.0).save(str(OUT / "splash.png"))
    print("wrote", OUT / "splash.png")
    obd = win.show_obd()
    obd.resize(900, 420)
    obd.source.setCurrentText(BLE)
    obd.show_devices([BleDevice("vLinker MC-IOS", "5D0C2F7A-1B6E-4C9A-9C1A-2E5B6A7C8D9E", -58),
                      BleDevice("OBDII", "8A41C0DE-22F1-4E5A-B7C3-90D2E4F6A812", -71),
                      BleDevice("JBL Flip 5", "1F2E3D4C-5B6A-4798-8A9B-0C1D2E3F4A5B", -80)])  # fmt: skip
    grab(obd, "obd-connect.png")
    obd.close()
    for name in ("data-inspector-plots.png", "data-inspector-rename.png", "obd-connect.png"):
        shutil.copy(OUT / name, figures / name)


def report_shot(pdf: str, name: str) -> None:
    """The pages of a PDF side by side, as a picture."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtPdf import QPdfDocument

    doc = QPdfDocument()
    doc.load(pdf)
    pages = [doc.render(k, QSize(620, 877)) for k in range(doc.pageCount())]
    out = QImage(sum(p.width() for p in pages) + 20 * (len(pages) + 1), 877 + 40, QImage.Format.Format_RGB32)
    out.fill(QColor("#d9d9d9"))
    painter = QPainter(out)
    x = 20
    for page in pages:
        painter.drawImage(x, 20, page)
        x += page.width() + 20
    painter.end()
    out.save(str(OUT / name))
    print("wrote", OUT / name)


def sniffing_shots(win) -> None:  # type: ignore[no-untyped-def]
    """The CAN sniffing tutorial on the practice car (made up): the monitor, the Reverse tab, the found signals."""
    from nervus.can_reverse import obd_references
    from nervus.practice_car import PracticeCar

    figures = ROOT / "src" / "nervus" / "gui" / "resources" / "figures"

    def wait(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.02)

    mon = win.show_can_monitor()
    mon.resize(1400, 720)
    mon.interface.setCurrentText("practice")
    assert mon.connect_bus()
    mon.practice.pedal.setValue(35)
    wait(4.0)
    mon.table.selectRow(0)
    grab(mon, "sniff-monitor.png")
    mon.disconnect_bus()

    car, frames, t = PracticeCar(), [], 0.0

    def drive(seconds: float) -> None:
        nonlocal t
        for _ in range(int(seconds / 0.01)):
            car.step(0.01)
            frames.extend((t, cid, False, data) for cid, data in car.frames())
            t += 0.01

    car.pedal = 45.0
    drive(14.0)
    car.pedal = 0.0
    car.press_brake(True)
    drive(8.0)
    car.press_brake(False)
    quiet = t
    drive(5.0)
    action = t
    car.press_brake(True)
    drive(2.0)
    car.press_brake(False)
    drive(3.0)
    rev = mon.reverse
    rev.frames, rev.capturing = frames, False
    rev._refresh()
    rev.ident.setCurrentText("3E9")
    rev.quiet_from.setValue(quiet)
    rev.quiet_to.setValue(quiet + 5)
    rev.action_from.setValue(action)
    rev.action_to.setValue(action + 5)
    rev.find_bits()
    rev.found_table.selectRow(0)
    rev.keep_bit("brake_switch")
    rev.fit_id.setText("110")
    rev.reference.clear()
    rev.reference.addItems(list(obd_references(frames)))
    rev.reference.setCurrentText("rpm")
    rev.fit()
    rev.keep("engine_speed", "rpm")
    mon.tabs.setCurrentWidget(rev)
    grab(mon, "sniff-reverse.png")

    dbc = Path(tempfile.mkdtemp()) / "practice_car.dbc"
    rev.save_dbc(str(dbc))
    assert mon.connect_bus()
    mon.practice.pedal.setValue(50)
    mon.tabs.setCurrentIndex(2)
    for k in range(mon.signal_list.count()):
        if "engine_speed" in mon.signal_list.item(k).text():
            mon.signal_list.item(k).setCheckState(Qt.CheckState.Checked)
    wait(5.0)
    mon.practice.brake.setChecked(True)
    mon.practice.pedal.setValue(0)
    wait(3.0)
    mon.tabs.setCurrentIndex(0)
    for r in range(mon.table.rowCount()):
        if mon.table.item(r, 0).text() == "3E9":
            mon.table.selectRow(r)
    wait(0.5)
    grab(mon, "sniff-decoded.png")
    mon.tabs.setCurrentIndex(2)
    wait(0.3)
    grab(mon, "sniff-signals.png")
    mon.disconnect_bus()
    mon.close()
    for name in ("sniff-monitor.png", "sniff-reverse.png", "sniff-signals.png", "sniff-decoded.png"):
        shutil.copy(OUT / name, figures / name)


def grab(widget: QWidget, name: str) -> None:
    QApplication.processEvents()
    widget.grab().save(str(OUT / name))
    print("wrote", OUT / name)


def main() -> None:
    from nervus.gui.qtfix import unhide_qt_plugins

    unhide_qt_plugins()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    from nervus.gui.theme import ThemeManager, ThemeMode

    if sys.argv[1:] in (
        ["console"],
        ["dictionary"],
        ["first"],
        ["requirements"],
        ["chart"],
        ["signals"],
        ["about"],
        ["log"],
        ["settings"],
        ["calibration"],
        ["board"],
        ["stateflow"],
        ["inspector"],
        ["uds"],
        ["dashboard"],
        ["pids"],
        ["canmonitor"],
        ["drives"],
        ["helpsearch"],
        ["docked"],
        ["xdf"],
        ["autocal"],
        ["swedish"],
        ["orders"],
        ["axes"],
        ["video"],
        ["engines"],
        ["sniffing"],
        ["trace"],
    ):  # only the newest shots
        from nervus.gui.views.main_window import MainWindow

        ThemeManager.instance().set_mode(ThemeMode.LIGHT)
        win = MainWindow(QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat))
        win.resize(1400, 860)
        win.show()
        shots = {"console": console_and_can_shots, "dictionary": dictionary_shots, "first": first_model_shots,
                 "requirements": requirements_shots, "chart": chart_shots,
                 "signals": signal_shots, "about": about_shots, "log": log_shots,
                 "settings": settings_shots, "calibration": calibration_shots,
                 "board": board_shots, "stateflow": stateflow_shots,
                 "inspector": inspector_shots, "uds": uds_shots, "dashboard": dashboard_shots,
                 "pids": pid_shots, "canmonitor": can_monitor_shots, "drives": drive_library_shots,
                 "helpsearch": help_search_shots, "docked": docked_shots, "xdf": xdf_shots, "autocal": autocal_shots, "swedish": swedish_shots,
                 "orders": orders_shots, "axes": axes_shots,
                 "video": video_shots, "engines": engine_shots, "sniffing": sniffing_shots, "trace": trace_shots}  # fmt: skip
        shots[sys.argv[1]](win)
        win.editor.undo_stack.setClean()
        win.close()
        return

    OUT.mkdir(parents=True, exist_ok=True)
    for mode in (ThemeMode.LIGHT, ThemeMode.DARK):
        ThemeManager.instance().set_mode(mode)
        from nervus.gui.views.main_window import MainWindow

        settings = QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat)
        win = MainWindow(settings)
        win.resize(1400, 860)
        win.show()
        win.files.open(ROOT / "examples" / "throttle_pi.nervus")
        win.view.fit()
        win.scene.select_blocks(["throttle_pi"])
        suffix = "" if mode is ThemeMode.LIGHT else "-dark"
        grab(win, f"editor{suffix}.png")
        if mode is ThemeMode.LIGHT:
            win.workspace_dock.raise_()
            win.resizeDocks([win.workspace_dock], [210], Qt.Orientation.Vertical)
            grab(win, "workspace.png")
            grab(win.workspace_panel, "workspace-panel.png")
            win.diagnostics_dock.raise_()

        win.simulation.run()
        win.simulation.wait()
        for _ in range(20):
            QApplication.processEvents()
        scope = next(iter(win.scopes.values()))
        scope.resize(900, 520)
        grab(scope, f"scope{suffix}.png")

        if mode is ThemeMode.LIGHT:
            # Subsystems: group the ECU part of the throttle model.
            root = win.diagram_model.root
            ecu = win.editor.create_subsystem([root.block(n) for n in ("tps_sample", "error", "throttle_pi")])
            assert ecu is not None
            win.editor.rename(ecu, "ECU")
            win.editor.auto_layout()
            win.view.fit()
            win.scene.select_blocks(["ECU"])
            grab(win, "subsystem-outer.png")
            win.diagram_model.enter(ecu)
            win.editor.auto_layout()
            win.view.fit()
            grab(win, "subsystem-inner.png")
            win.diagram_model.up()
            for _ in range(4):
                win.editor.undo_stack.undo()
            # Code generation dialog for the ECU subsystem of the throttle_ecu example.
            win.files.open(ROOT / "examples" / "throttle_ecu.nervus")
            win.view.fit()
            win.scene.select_blocks(["ECU"])
            dlg = win.generate_code()
            assert dlg is not None
            dlg.resize(1000, 720)
            dlg.tabs.setCurrentIndex(1)
            dlg.run_sil()
            grab(dlg, "codegen.png")
            dlg.close()

            # Test Manager with results, then the Data Inspector comparing two calibrations.
            win.tests_dock.raise_()
            win.resizeDocks([win.tests_dock], [230], Qt.Orientation.Vertical)
            win.test_panel.run_all()
            win.tests.wait()
            for _ in range(30):
                QApplication.processEvents()
            win.test_panel.tree.resizeColumnToContents(0)
            grab(win, "test-manager.png")
            inspector = win.show_inspector()
            inspector.resize(1100, 560)
            inspector.select(["test: tip-in, baseline calibration", "test: tip-in, tight calibration"], ["plate_angle"])
            grab(inspector, "data-inspector.png")
            inspector.close()
            win.diagnostics_dock.raise_()

            # A masked subsystem: parameters in the Properties panel, and the Edit Mask dialog.
            md, sub = masked_example()
            win.diagram_model.set_diagram(md)
            win.scene.select_blocks(["combustion"])
            win.view.fit()
            grab(win, "mask-properties.png")
            from nervus.gui.views.mask_dialog import MaskDialog

            mdlg = MaskDialog(sub, win)
            mdlg.show()
            grab(mdlg, "mask-dialog.png")
            mdlg.close()

            # Right-click menu of a subsystem.
            md4, sub4 = masked_example()
            win.diagram_model.set_diagram(md4)
            win.scene.select_blocks([sub4.name])
            cmenu = win.context_menu(sub4)
            cmenu.popup(win.mapToGlobal(win.rect().center()))
            QApplication.processEvents()
            grab(cmenu, "context-menu.png")
            cmenu.close()

            # Atomic subsystems with their own task period.
            win.diagram_model.set_diagram(tasks_example())
            win.view.fit()
            grab(win.view, "subsystem-tasks.png")
            win.act_rates.setChecked(True)
            win.act_widths.setChecked(True)
            win.refresh_types()
            grab(win, "sample-time-colours.png")
            win.act_rates.setChecked(False)
            win.act_widths.setChecked(False)
            win.refresh_types()

            # Parameter sweep of the throttle controller gain.
            win.files.open(ROOT / "examples" / "throttle_pi.nervus")
            sw = win.show_sweep()
            sw.signal.setCurrentText("plate_angle")
            sw.add_parameter("Kp", "0.5, 1, 1.5, 3")
            sw.add_parameter("Ki", "20, 40")
            sw.stat.setCurrentText("max")
            sw.start()
            sw.wait()
            QApplication.processEvents()
            QApplication.processEvents()
            grab(sw, "sweep-signals.png")
            sw.tabs.setCurrentIndex(1)
            grab(sw, "sweep-metric.png")
            sw.close()

            # The physical examples.
            for model, shot in (
                ("electronic_throttle", "electronic-throttle.png"),
                ("starter_motor", "starter-motor.png"),
            ):
                win.files.open(ROOT / "examples" / f"{model}.nervus")
                win.view.fit()
                grab(win.view, shot)

            # A circuit drawn with physical links.
            win.diagram_model.set_diagram(circuit_example())
            win.view.fit()
            grab(win.view, "circuit.png")

            # Rotated blocks: a vertical sensor chain.
            win.diagram_model.set_diagram(rotated_example())
            win.view.fit()
            grab(win.view, "rotated-blocks.png")

            # Enabled and triggered subsystem.
            gd = gated_example()
            win.diagram_model.set_diagram(gd)
            win.scene.select_blocks(["tooth_counter"])
            win.view.fit()
            grab(win.view, "subsystem-gated.png")

            # Variant subsystem: the Variants dialog.
            md2, sub2 = masked_example()
            sub2.mask_icon = ""
            sub2.active_variant = "petrol"
            sub2.add_variant("diesel", condition="ENGINE == 2")
            sub2.variants["petrol"].condition = "ENGINE == 1"
            md2.workspace["ENGINE"] = 1
            win.diagram_model.set_diagram(md2)
            win.scene.select_blocks(["combustion"])
            win.view.fit()
            grab(win, "variants-properties.png")
            from nervus.gui.views.variant_dialog import VariantDialog

            vdlg = VariantDialog(sub2, win)
            vdlg.show()
            grab(vdlg, "variants-dialog.png")
            vdlg.close()

            # Component library: a library in the panel and a linked copy (dashed outline).
            from nervus.library import instantiate, save_to_library

            lib_dir = Path(tempfile.mkdtemp())
            md3, comp = masked_example()
            lib_path = save_to_library(comp, lib_dir / "engine_parts.nervlib")
            win.library.add_library(lib_path)
            md3.remove("combustion")
            linked = instantiate(lib_path, "combustion")
            md3.add(linked, name="combustion")
            md3.connect(md3.block("air"), linked)
            md3.connect(linked, md3.block("scope"))
            win.diagram_model.set_diagram(md3)
            win.scene.select_blocks(["combustion"])
            win.view.fit()
            tree = win.library.tree
            tree.scrollToBottom()
            grab(win, "library-linked.png")
            win.library.remove_library(lib_path.resolve())

            # Drive cycle example.
            win.files.open(ROOT / "examples" / "drive_cycle.nervus")
            win.view.fit()
            grab(win.view, "drive-cycle-model.png")
            win.diagram_model.enter(win.diagram_model.root.block("vehicle"))
            win.view.fit()
            grab(win.view, "drive-cycle-vehicle.png")
            win.diagram_model.up()

            # Gear-shift example: the model and the TCU.
            win.files.open(ROOT / "examples" / "gear_shift.nervus")
            win.view.fit()
            grab(win.view, "gear-shift-model.png")
            win.diagram_model.enter(win.diagram_model.root.block("tcu"))
            win.view.fit()
            grab(win.view, "gear-shift-tcu.png")
            win.diagram_model.up()
            win.diagram_model.enter(win.diagram_model.root.block("car"))
            win.view.fit()
            grab(win.view, "gear-shift-car.png")
            win.diagram_model.enter(win.diagram_model.diagram.block("engine"))
            win.view.fit()
            grab(win.view, "gear-shift-engine.png")
            win.diagram_model.up()
            win.diagram_model.up()

            # Lambda control example: the plant and the fuel task.
            win.files.open(ROOT / "examples" / "lambda_control.nervus")
            win.view.fit()
            grab(win.view, "lambda-model.png")
            win.diagram_model.enter(win.diagram_model.root.block("ECU"))
            win.view.fit()
            grab(win.view, "lambda-ecu.png")
            win.diagram_model.up()

            # Library example: two linked engines, and the inside of one.
            win.files.open(ROOT / "examples" / "engine_comparison.nervus")
            win.view.fit()
            grab(win.view, "engine-comparison.png")
            win.diagram_model.enter(win.diagram_model.root.block("engine_1_6l"))
            win.view.fit()
            grab(win.view, "engine-component.png")
            win.diagram_model.up()

            # Data types shown on the wires.
            win.files.open(ROOT / "examples" / "fixed_point_sensor.nervus")
            win.act_types.setChecked(True)
            win.refresh_types()
            win.view.fit()
            grab(win.view, "datatypes.png")
            win.act_types.setChecked(False)
            win.refresh_types()

            # Linear analysis of a textbook open loop.
            from nervus import Diagram
            from nervus.blocks import Inport, Outport, TransferFunction

            ol = Diagram("open_loop")
            u = ol.add(Inport(port=1), name="u")
            g = ol.add(TransferFunction(numerator=[10.0], denominator=[0.1, 1.1, 1.0, 0.0]), name="L")
            ol.chain(u, g, ol.add(Outport(port=1), name="y"))
            win.diagram_model.set_diagram(ol)
            adlg = win.show_analysis()
            adlg.resize(980, 680)
            adlg.run()
            grab(adlg, "analysis.png")
            adlg.tabs.setCurrentIndex(2)
            grab(adlg, "analysis-nyquist.png")
            adlg.tabs.setCurrentIndex(3)
            grab(adlg, "analysis-root-locus.png")
            adlg.close()
            win.files.open(ROOT / "examples" / "throttle_pi.nervus")
            adlg = win.show_analysis()
            adlg.resize(980, 680)
            adlg.tabs.setCurrentIndex(4)
            adlg.tune()
            grab(adlg, "analysis-pid-tuning.png")
            adlg.close()
            win.show_help_for_type("control.discrete_pid")
            assert win._help is not None
            grab(win._help, "help.png")
            win.show_help_for_type("math.gain")
            win._help.resize(980, 720)
            grab(win._help, "help-gain.png")
            console_and_can_shots(win)
            dictionary_shots(win)
            first_model_shots(win)
            requirements_shots(win)
            dlg_mod = __import__("nervus.gui.views.settings_dialog", fromlist=["SettingsDialog"])
            dlg = dlg_mod.SettingsDialog(win.diagram_model.diagram.settings, win)
            dlg.show()
            grab(dlg, "settings.png")
            dlg.close()
        win.files.editor.undo_stack.setClean()
        for w in list(win.scopes.values()):
            w.close()
        win.close()


if __name__ == "__main__":
    main()
