"""The charge air cooler (intercooler): how hot the boost air is, what the cooler takes away, and what the ECU does
with the intake air temperature.

Compressing air heats it: at 2.2 bar the compressor's outlet is well above 100 °C. Hot air is thin (less oxygen
per litre) and makes a petrol engine knock and a diesel smoke and run hot, so a **charge air cooler** between the
compressor and the engine cools it with the air flowing through the car's front:

* **Compressor outlet** (isentropic compression with an efficiency):
  ``T2 = T1 · (1 + (PR^0.286 − 1) / eta_c)``, with the pressure ratio PR = boost / ambient.
* **Cooler effectiveness** ``eps``: how much of the way to the cooling air's temperature the charge air gets,
  ``T_out = T2 − eps · (T2 − T_amb)``. It is high with a lot of air through the front (speed) and little charge
  air through the cooler (load), from a map. The cooler's metal holds heat (``tau_cooler``).
* **Heat soak**: at a standstill the hot engine bay warms the air the compressor draws in.

The ECU (100 ms):

* **Torque derating** above 55 °C intake air temperature, down to 70 % at 75 °C, to protect the engine.
* **Charge density** compared to 1 bar and 25 °C: what the engine really gets.
* **Cooler efficiency monitor**: the ECU works out the compressor outlet temperature from the boost and the
  ambient temperature, and so the cooler's effectiveness; below ``eps_min`` for 5 s at high boost it sets a
  fault, like OBD's P026A *Charge Air Cooler Efficiency Below Threshold* (a clogged or dirty cooler, ``fouling``).

The drive: the motorway, a long climb at full load, a traffic jam, and a full-load pull-away out of it.

Run with ``uv run python examples/charge_air_cooler.py``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from nervus import Diagram, SimResult, save, simulate
from nervus.blocks import (
    Bias,
    CompareToConstant,
    Constant,
    Debounce,
    Gain,
    Inport,
    LogicalOperator,
    Lookup1D,
    Lookup2D,
    MathFunction,
    MinMax,
    Outport,
    Product,
    Scope,
    SignalBuilder,
    Subsystem,
    Sum,
    TransferFunction,
)
from nervus.core import Check, TestCase, Variable

HERE = Path(__file__).parent
KAPPA = 0.286
"""(γ − 1) / γ of air."""
AIR = [0.0, 100.0, 200.0, 300.0, 400.0, 500.0]
SPEED = [0.0, 30.0, 60.0, 100.0, 140.0]


def effectiveness(air: float, speed: float) -> float:
    """The cooler's effectiveness at a charge air flow [kg/h] and a vehicle speed [km/h] (the fan's air at a
    standstill)."""
    return float(np.clip((0.98 - 0.0004 * air) * (0.55 + 0.45 * min(speed / 60.0, 1.0)), 0.0, 1.0))


def _place(d: Diagram, positions: dict[str, tuple[int, int]]) -> None:
    for name, (x, y) in positions.items():
        d.block(name).meta["position"] = [float(x), float(y)]


def _compressor(d: Diagram, prefix: str, pr: object, t1_c: object, eta: str) -> object:
    """Blocks for ``T2 = T1 (1 + (PR^0.286 − 1) / eta)`` in °C, from the pressure ratio and T1 in °C."""
    log = d.add(MathFunction(function="log"), name=f"{prefix}ln_pr")
    k = d.add(Gain(gain=KAPPA), name=f"{prefix}times_kappa")
    exp = d.add(MathFunction(function="exp"), name=f"{prefix}pr_pow")
    rise = d.add(Bias(bias=-1.0), name=f"{prefix}minus_1")
    by_eta = d.add(Gain(gain=f"1 / {eta}"), name=f"{prefix}over_eta")
    factor = d.add(Bias(bias=1.0), name=f"{prefix}factor")
    kelvin = d.add(Bias(bias=273.15), name=f"{prefix}t1_kelvin")
    t2 = d.add(Product(ops="**"), name=f"{prefix}t2_kelvin")
    celsius = d.add(Bias(bias=-273.15), name=f"{prefix}t2_c")
    d.connect(pr, log)
    d.chain(log, k, exp, rise, by_eta, factor)
    d.connect(t1_c, kelvin)
    d.connect(factor, t2.in_port(0))
    d.connect(kelvin, t2.in_port(1))
    d.chain(t2, celsius)
    return celsius


def build_ecu() -> Subsystem:
    """The air temperature task (100 ms): derating, charge density and the cooler efficiency monitor."""
    d = Diagram("charge_air")
    iat = d.add(Inport(port=1), name="intake_air_temp")
    boost = d.add(Inport(port=2), name="boost")
    t_amb = d.add(Inport(port=3), name="ambient_temp")
    derate = d.add(Lookup1D(breakpoints=[55.0, 75.0], table=[1.0, 0.7]), name="derating")
    # charge density compared to 1 bar and 25 °C
    iat_k = d.add(Bias(bias=273.15), name="iat_kelvin")
    rho = d.add(Product(ops="*/"), name="boost_over_t")
    rho_rel = d.add(Gain(gain=298.15), name="charge_density")
    # the cooler's effectiveness as the ECU sees it: (T2 - IAT) / (T2 - T_amb), T2 worked out from the boost
    t2 = _compressor(d, "model_", boost, t_amb, "eta_model")
    drop = d.add(Sum(signs="+-"), name="cooled_by")
    span = d.add(Sum(signs="+-"), name="could_cool")
    floor = d.add(Constant(value=1.0), name="one_kelvin")
    span_min = d.add(MinMax(function="max"), name="never_zero")  # no boost: nothing to cool, no division by 0
    eps = d.add(Product(ops="*/"), name="eps_estimate")
    low = d.add(CompareToConstant(operator="<", constant="eps_min"), name="eps_low")
    valid = d.add(CompareToConstant(operator=">", constant=1.6), name="high_boost")
    both = d.add(LogicalOperator(operator="AND"), name="low_at_high_boost")
    fault = d.add(Debounce(on_samples=50, off_samples=600, sample_time=-1), name="cooler_fault")
    d.chain(iat, derate, d.add(Outport(port=1), name="torque_factor"))
    d.chain(iat, iat_k)
    d.connect(boost, rho.in_port(0))
    d.connect(iat_k, rho.in_port(1))
    d.chain(rho, rho_rel, d.add(Outport(port=2), name="density"))
    d.connect(t2, drop.in_port(0))
    d.connect(iat, drop.in_port(1))
    d.connect(t2, span.in_port(0))
    d.connect(t_amb, span.in_port(1))
    d.connect(span, span_min.in_port(0))
    d.connect(floor, span_min.in_port(1))
    d.connect(drop, eps.in_port(0))
    d.connect(span_min, eps.in_port(1))
    d.chain(eps, low)
    d.chain(boost, valid)
    d.connect(low, both.in_port(0))
    d.connect(valid, both.in_port(1))
    d.chain(both, fault, d.add(Outport(port=3), name="p026a"))
    d.chain(eps, d.add(Outport(port=4), name="eps_seen"))
    _place(d, {
        "intake_air_temp": (0, 0), "derating": (200, 0), "torque_factor": (400, 0), "iat_kelvin": (200, 100),
        "boost": (0, 220), "boost_over_t": (400, 160), "charge_density": (560, 160), "density": (720, 160),
        "ambient_temp": (0, 520), "model_ln_pr": (160, 300), "model_times_kappa": (320, 300),
        "model_pr_pow": (480, 300), "model_minus_1": (640, 300), "model_over_eta": (800, 300),
        "model_factor": (960, 300), "model_t1_kelvin": (960, 420), "model_t2_kelvin": (1120, 340),
        "model_t2_c": (1280, 340), "cooled_by": (1440, 260), "could_cool": (1440, 420), "one_kelvin": (1440, 540),
        "never_zero": (1600, 460), "eps_estimate": (1760, 340),
        "eps_low": (1920, 340), "high_boost": (1760, 560), "low_at_high_boost": (2080, 400),
        "cooler_fault": (2240, 400), "p026a": (2400, 400), "eps_seen": (1920, 240),
    })  # fmt: skip
    return Subsystem(system=d, sample_time="Ts")


def build() -> Diagram:
    d = Diagram("charge_air_cooler")
    d.settings.t_final = 300.0
    d.settings.solver = "rk4"
    d.settings.step = 0.05
    ws = d.workspace
    ws.add(Variable("Ts", 0.1, "ECU task period", "s"))
    ws.add(Variable("T_amb", 25.0, "Ambient temperature", "°C"))
    ws.add(Variable("eta_c", 0.70, "Compressor efficiency", "-"))
    ws.add(Variable("eta_model", 0.70, "Compressor efficiency the ECU assumes", "-"))
    ws.add(Variable("tau_cooler", 15.0, "Time constant of the cooler's metal", "s"))
    ws.add(Variable("tau_iat", 2.0, "Time constant of the intake air temperature sensor", "s"))
    ws.add(Variable("fouling", 0.0, "Lost cooler effectiveness (0.5: a clogged, dirty cooler)", "-"))
    ws.add(Variable("eps_min", 0.6, "Effectiveness below which the monitor sets its fault", "-"))

    drive = d.add(SignalBuilder(definition=(
        "# the motorway, a long climb at full load, a traffic jam, a full-load pull-away\n"
        "group drive\n"
        "  speed_kmh: 0 110, 60 110, 70 70, 150 70, 160 0, 230 0, 260 90, 300 110\n"
        "  boost_bar: 0 1.4, 60 1.4, 62 2.2, 150 2.2, 155 1.0, 230 1.0, 231 2.2, 280 2.2, 285 1.5, 300 1.5\n"
        "  air_kgh: 0 260, 60 260, 62 460, 150 460, 155 40, 230 40, 231 430, 280 430, 285 280, 300 280\n")),
        name="drive")  # fmt: skip
    t_amb = d.add(Bias(bias="T_amb"), name="ambient")  # T_amb added to 0: a signal for the wiring
    zero = d.add(Gain(gain=0.0), name="zero")
    # heat soak: the engine bay warms the compressor's inlet air at low speed
    soak = d.add(Lookup1D(breakpoints=[0.0, 20.0, 60.0], table=[20.0, 6.0, 0.0]), name="engine_bay_warming")
    t1 = d.add(Sum(signs="++"), name="compressor_inlet")
    eps_map = d.add(Lookup2D(row_breakpoints=AIR, column_breakpoints=SPEED,
                             table=[[round(effectiveness(a, v), 3) for v in SPEED] for a in AIR]),
                    name="cooler_effectiveness")  # fmt: skip
    dirty = d.add(Gain(gain="1 - fouling"), name="fouling_loss")
    above = d.add(Sum(signs="+-"), name="above_ambient")
    taken = d.add(Product(ops="**"), name="cooled_away")
    out_ss = d.add(Sum(signs="+-"), name="outlet_steady")
    rel = d.add(Sum(signs="+-"), name="outlet_rel")
    metal = d.add(TransferFunction(numerator=[1.0], denominator="[tau_cooler, 1]"), name="cooler_metal")
    outlet = d.add(Sum(signs="++"), name="cooler_outlet")
    rel_s = d.add(Sum(signs="+-"), name="sensor_rel")
    sensor_lag = d.add(TransferFunction(numerator=[1.0], denominator="[tau_iat, 1]"), name="iat_sensor_lag")
    iat = d.add(Sum(signs="++"), name="iat_sensor")
    ecu = d.add(build_ecu(), name="ECU")
    d.connect(drive.out_port(0), zero)
    d.chain(zero, t_amb)
    d.connect(drive.out_port(0), soak.in_port(0))
    d.connect(t_amb, t1.in_port(0))
    d.connect(soak, t1.in_port(1))
    t2 = _compressor(d, "", drive.out_port(1), t1, "eta_c")
    d.connect(drive.out_port(2), eps_map.in_port(0))
    d.connect(drive.out_port(0), eps_map.in_port(1))
    d.chain(eps_map, dirty)
    d.connect(t2, above.in_port(0))
    d.connect(t_amb, above.in_port(1))
    d.connect(dirty, taken.in_port(0))
    d.connect(above, taken.in_port(1))
    d.connect(t2, out_ss.in_port(0))
    d.connect(taken, out_ss.in_port(1))
    # the lags act on the temperature above ambient, so they start settled at T_amb
    d.connect(out_ss, rel.in_port(0))
    d.connect(t_amb, rel.in_port(1))
    d.chain(rel, metal)
    d.connect(metal, outlet.in_port(0))
    d.connect(t_amb, outlet.in_port(1))
    d.connect(outlet, rel_s.in_port(0))
    d.connect(t_amb, rel_s.in_port(1))
    d.chain(rel_s, sensor_lag)
    d.connect(sensor_lag, iat.in_port(0))
    d.connect(t_amb, iat.in_port(1))
    d.connect(iat, ecu.in_port(0))
    d.connect(drive.out_port(1), ecu.in_port(1))
    d.connect(t_amb, ecu.in_port(2))
    temps = d.add(Scope(num_inputs=3), name="temperatures")
    d.connect(t2, temps.in_port(0))
    d.connect(outlet, temps.in_port(1))
    d.connect(iat, temps.in_port(2))
    d.connect(ecu.out_port(0), d.add(Scope(), name="torque"))
    d.connect(ecu.out_port(2), d.add(Scope(), name="cooler_fault"))
    _place(d, {
        "drive": (0, 200), "zero": (200, 560), "ambient": (360, 560), "engine_bay_warming": (200, 0),
        "compressor_inlet": (520, 40), "ln_pr": (200, 200), "times_kappa": (360, 200), "pr_pow": (520, 200),
        "minus_1": (680, 200), "over_eta": (840, 200), "factor": (1000, 200), "t1_kelvin": (840, 60),
        "t2_kelvin": (1160, 140), "t2_c": (1320, 140), "cooler_effectiveness": (520, 360),
        "fouling_loss": (680, 360), "above_ambient": (1480, 260), "cooled_away": (1640, 320),
        "outlet_steady": (1800, 160), "outlet_rel": (1960, 160), "cooler_metal": (2120, 160),
        "cooler_outlet": (2280, 160), "sensor_rel": (2440, 160), "iat_sensor_lag": (2600, 160),
        "iat_sensor": (2760, 160), "ECU": (2920, 300), "temperatures": (2920, 40), "torque": (3240, 260),
        "cooler_fault": (3240, 380),
    })  # fmt: skip
    d.tests = [
        TestCase(
            "a healthy cooler",
            "On the climb the intake air stays below 50 °C; the pull-away out of the traffic jam, with the cooler "
            "and the inlet air heat-soaked, derates the torque a little for a few seconds; no fault",
            checks=[
                Check("bounds", "iat_sensor", {"upper": 50.0, "t_to": 155.0}),
                Check("bounds", "ECU/torque_factor", {"lower": 1.0, "t_to": 230.0}),
                Check("min", "ECU/torque_factor", {"value": 0.95}),
                Check("max", "ECU/p026a", {"value": 0.0}),
            ],
        ),
        TestCase(
            "a clogged cooler",
            "Half the effectiveness lost: the intake air gets hot, the torque is derated and the monitor sets "
            "its fault during the climb",
            parameters={"fouling": 0.5},
            checks=[
                Check("reaches", "ECU/p026a", {"value": 1.0, "before": 80.0}),
                Check("reaches", "ECU/torque_factor", {"value": 0.95, "direction": "below", "before": 150.0}),
            ],
        ),
        TestCase(
            "compressor outlet temperature",
            "At 2.2 bar and 25 °C the compressor's outlet is about 130 °C",
            checks=[Check("bounds", "t2_c", {"lower": 125.0, "upper": 140.0, "t_from": 100.0, "t_to": 150.0})],
        ),
    ]
    return d


def main() -> SimResult:
    d = build()
    save(d, HERE / "charge_air_cooler.nervus")
    res = simulate(d)
    for when in (50.0, 140.0, 220.0, 250.0, 290.0):
        k = int(np.argmin(abs(res.t - when)))
        print(f"t = {when:5.1f} s: compressor out {res['t2_c'][k]:5.1f} °C, cooler out {res['cooler_outlet'][k]:5.1f} "
              f"°C, IAT {res['iat_sensor'][k]:5.1f} °C, torque {res['ECU/torque_factor'][k]:.2f}")  # fmt: skip
    from nervus.testing import run_tests

    for r in run_tests(d):
        print(r.summary())
    return res


if __name__ == "__main__":
    main()
