"""The short text drawn inside each block on the canvas (presentation only)."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from nervus.core import Block
from nervus.core.expressions import format_value


def _num(v: object) -> str:
    if isinstance(v, np.ndarray) and v.size == 1:
        v = float(v.ravel()[0])
    s = f"{v:.4g}" if isinstance(v, float) else v if isinstance(v, str) else format_value(v)
    return s if len(s) <= 10 else s[:9] + "…"


def _tf(b: Block, var: str) -> str:
    def poly(c: object) -> str:
        coeffs = [float(x) for x in np.atleast_1d(np.asarray(c, dtype=float))]
        n = len(coeffs) - 1
        terms = []
        for i, a in enumerate(coeffs):
            p = n - i
            if a == 0:
                continue
            mag = abs(a)
            coef = "" if (mag == 1 and p > 0) else f"{mag:g}"
            term = coef + (var if p == 1 else f"{var}²" if p == 2 else f"{var}^{p}" if p > 2 else "")
            terms.append(("-" if a < 0 else "+") + term)
        s = "".join(terms) or "0"
        return s[1:] if s.startswith("+") else s

    return f"{poly(b.params['numerator'])}\n{'─' * 6}\n{poly(b.params['denominator'])}"


def _src(b: Block, unit: str, key: str) -> str:
    return "⇢ u" if b.params.get("controlled") else f"{_num(b.param_source(key))} {unit}"


_GLYPHS: dict[str, Callable[[Block], str]] = {
    "electrical.reference": lambda b: "⏚",
    "electrical.resistor": lambda b: f"⏛ {_num(b.param_source('R'))} Ω",
    "electrical.capacitor": lambda b: f"┤├ {_num(b.param_source('C'))} F",
    "electrical.inductor": lambda b: f"∿∿ {_num(b.param_source('L'))} H",
    "electrical.voltage_source": lambda b: "⊕ " + _src(b, "V", "V"),
    "electrical.current_source": lambda b: "⇥ " + _src(b, "A", "I"),
    "electrical.voltage_sensor": lambda b: "Ⓥ",
    "electrical.current_sensor": lambda b: "Ⓐ",
    "electrical.switch": lambda b: "─╱ ─",
    "electrical.diode": lambda b: "▷|",
    "electrical.battery": lambda b: f"▮▯ {_num(b.param_source('capacity'))} Ah",
    "electrical.h_bridge": lambda b: "H-bridge",
    "electrical.vcvs": lambda b: f"◇ E ×{_num(b.param_source('gain'))}",
    "electrical.vccs": lambda b: f"◇ G {_num(b.param_source('gm'))} S",
    "semiconductors.diode": lambda b: "▷|" + (" Z" if b.params["BV"] < 1e3 else ""),
    "semiconductors.bjt": lambda b: f"BJT {b.params['type']}",
    "semiconductors.mosfet": lambda b: f"MOS {b.params['type']}",
    "semiconductors.opamp": lambda b: "▷ op-amp",
    "electrical.dc_motor": lambda b: "Ⓜ DC",
    "rotational.reference": lambda b: "⫽",
    "rotational.inertia": lambda b: f"J {_num(b.param_source('J'))}",
    "rotational.spring": lambda b: f"⌇ k {_num(b.param_source('k'))}",
    "rotational.damper": lambda b: f"⊐ d {_num(b.param_source('d'))}",
    "rotational.torque_source": lambda b: "τ " + _src(b, "N·m", "tau"),
    "rotational.speed_source": lambda b: "ω " + _src(b, "rad/s", "w"),
    "rotational.gear": lambda b: f"⚙ {_num(b.param_source('n'))}:1",
    "rotational.speed_sensor": lambda b: "ω",
    "rotational.angle_sensor": lambda b: "φ",
    "rotational.torque_sensor": lambda b: "τ",
    "thermal.mass": lambda b: f"m·c {_num(b.param_source('C'))}",
    "thermal.resistance": lambda b: f"R_th {_num(b.param_source('R'))}",
    "thermal.heat_source": lambda b: "Q " + _src(b, "W", "Q"),
    "thermal.temperature_source": lambda b: "T " + _src(b, "°C", "T"),
    "thermal.temperature_sensor": lambda b: "🌡 T",
    "thermal.heat_flow_sensor": lambda b: "Q̇",
    "sensors.sensor": lambda b: "sensor" + ("" if b.params["fault"] == "none" else " ⚠"),
    "sensors.actuator": lambda b: "actuator" + ("" if b.params["fault"] == "none" else " ⚠"),
    "automotive.solenoid": lambda b: "⧈ solenoid",
    "automotive.injector": lambda b: "⧈ injector",
    "automotive.relay": lambda b: "⧈ ─╱ ─",
    "automotive.glow_plug": lambda b: "⌇ glow",
    "automotive.alternator": lambda b: "Ⓖ alt",
    "hydraulic.reference": lambda b: "⊔ tank",
    "hydraulic.flow_source": lambda b: "⊚ pump",
    "hydraulic.pressure_source": lambda b: f"p {_num(b.param_source('p'))} bar",
    "hydraulic.orifice": lambda b: "⫯ orifice",
    "hydraulic.relief_valve": lambda b: f"⇥ {_num(b.param_source('p_crack'))} bar",
    "hydraulic.volume": lambda b: f"▭ {_num(b.param_source('V'))} L",
    "hydraulic.pressure_sensor": lambda b: "Ⓟ",
    "hydraulic.flow_sensor": lambda b: "Ⓠ",
    "ports.connection_port": lambda b: f"⧉ {b.params['port']}",
    "sources.constant": lambda b: _num(b.param_source("value")),
    "sources.step": lambda b: "⌐ step",
    "sources.ramp": lambda b: "⟋",
    "sources.sine": lambda b: "∿",
    "sources.pulse": lambda b: "⊓⊓",
    "sources.clock": lambda b: "🕒 t",
    "sources.from_workspace": lambda b: "data",
    "sources.drive_cycle": lambda b: "⛟ " + str(b.params["cycle"]).upper(),
    "math.gain": lambda b: _num(b.param_source("gain")),
    "math.sum": lambda b: "Σ " + b.params["signs"].replace("|", ""),
    "math.product": lambda b: "× " + b.params["ops"],
    "math.abs": lambda b: "|u|",
    "math.saturation": lambda b: "⟋̲̅",
    "math.function": lambda b: b.params["function"],
    "continuous.integrator": lambda b: "1/s",
    "continuous.derivative": lambda b: "du/dt",
    "continuous.transfer_function": lambda b: _tf(b, "s"),
    "continuous.state_space": lambda b: "ẋ = Ax+Bu\ny = Cx+Du",
    "discrete.unit_delay": lambda b: "1/z",
    "discrete.zero_order_hold": lambda b: "ZOH",
    "discrete.integrator": lambda b: "KTs\n───\nz-1",
    "discrete.transfer_function": lambda b: _tf(b, "z"),
    "control.pid": lambda b: "PID(s)",
    "control.discrete_pid": lambda b: "PID(z)",
    "sinks.scope": lambda b: "📈",
    "sinks.to_workspace": lambda b: b.params["variable"],
    "sinks.display": lambda b: getattr(b, "shown", "") or "  ·····  ",
    "continuous.transport_delay": lambda b: f"e^-Ts\n{_num(b.param_source('delay'))} s",
    "discontinuities.backlash": lambda b: "⊐⊏\nbacklash",
    "discontinuities.coulomb_friction": lambda b: "─╯╭─\nfriction",
    "logic.bitwise": lambda b: (
        "~u"
        if b.params["operator"] == "NOT"
        else f"{b.params['operator']}\n{b.params['mask']:#x}"
        if b.params["use_mask"]
        else b.params["operator"]
    ),
    "logic.shift": lambda b: ("<< " if b.params["direction"] == "left" else ">> ") + str(b.params["bits"]),
    "sources.random_number": lambda b: "⁂ rand\n" + str(b.params["distribution"]),
    "sources.chirp": lambda b: "∿∿〰\nchirp",
    "sources.pwm": lambda b: "PWM\n⊓_⊓_",
    "sinks.terminator": lambda b: "⊣",
    "sinks.stop": lambda b: "■ stop",
    "charts.state_chart": lambda b: f"chart\n{len(b.spec.states)} states",  # type: ignore[attr-defined]
    "sinks.assertion": lambda b: "assert",
    "routing.mux": lambda b: "mux",
    "routing.demux": lambda b: "demux",
    "routing.switch": lambda b: "switch",
    "routing.goto": lambda b: f"[{b.params['tag']}] ▸" + ("\nglobal" if b.params["visibility"] == "global" else ""),
    "routing.from": lambda b: f"▸ [{b.params['tag']}]",
    "routing.bus_creator": lambda b: "bus ▸",
    "routing.bus_selector": lambda b: "▸ bus",
    "ports.if": lambda b: "if",
    "ports.switch_case": lambda b: "switch",
    "ports.merge": lambda b: "merge",
    "routing.data_store_memory": lambda b: f"store\n{b.params['store']}",
    "routing.data_store_read": lambda b: f"read\n{b.params['store']} ▸",
    "routing.data_store_write": lambda b: f"write\n▸ {b.params['store']}",
    "user.python_function": lambda b: "f(u)",
    "sources.ground": lambda b: "⏚ 0",
    "can.unpack": lambda b: "CAN ▸\n" + (b.params["message"] or "unpack"),
    "can.pack": lambda b: "▸ CAN\n" + (b.params["message"] or "pack"),
    "routing.datatype_conversion": lambda b: "→ " + b.params["output_type"],
    "ports.inport": lambda b: str(b.params["port"]),
    "ports.outport": lambda b: str(b.params["port"]),
    "math.minmax": lambda b: b.params["function"],
    "math.bias": lambda b: "u + " + _num(b.param_source("bias")),
    "lookup.table_1d": lambda b: "1-D\n▁▃▆",
    "lookup.table_2d": lambda b: "2-D\n▦",
    "logic.relational": lambda b: b.params["operator"],
    "logic.compare_to_constant": lambda b: f"{b.params['operator']} {_num(b.param_source('constant'))}",
    "logic.logical": lambda b: b.params["operator"],
    "discontinuities.dead_zone": lambda b: "─╱\ndead zone",
    "discontinuities.quantizer": lambda b: "⌐¬ q",
    "discontinuities.relay": lambda b: "relay\n⊏⊐",
    "discontinuities.rate_limiter": lambda b: "rate\nlimit",
    "discrete.integer_delay": lambda b: f"z^-{b.params['delay']}",
    "discrete.counter": lambda b: "count",
    "discrete.edge_detect": lambda b: {"rising": "↑ edge", "falling": "↓ edge"}.get(b.params["direction"], "↕ edge"),
    "discrete.debounce": lambda b: "debounce",
    "discrete.filter": lambda b: "PT1",
    "discrete.moving_average": lambda b: f"avg {b.params['length']}",
}


def glyph(block: Block) -> str:
    fn = _GLYPHS.get(block.type_id)
    try:
        return fn(block) if fn else block.label
    except Exception:
        return block.label
