"""Regression tests for review findings F-0082..F-0100 (library code outside the GUI)."""

from __future__ import annotations

import math
import plistlib
import ssl
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nervus.blocks.math_ops import Gain
from nervus.blocks.ports import Inport, Outport
from nervus.blocks.sources import Constant, DriveCycle
from nervus.core.diagram import Diagram


def test_a_torn_history_line_is_skipped_and_not_appended_to(tmp_path: Path) -> None:  # F-0082
    from nervus.cal_history import ChangeHistory

    path = tmp_path / "ecu.calhistory"
    good = ChangeHistory(path)
    good.record("Kp", 1.0, 2.0, who="me")
    path.write_text(path.read_text(encoding="utf-8") + '{"name": "Ki", "old": 1', encoding="utf-8")  # cut short
    history = ChangeHistory(path)
    assert [c.name for c in history.changes] == ["Kp"] and "1 line(s)" in history.problem
    history.record("Kd", 0.0, 0.5, who="me")
    again = ChangeHistory(path)
    assert [c.name for c in again.changes] == ["Kp", "Kd"]  # the new change is on a line of its own


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_mac_app_keeps_an_app_it_did_not_make(tmp_path: Path) -> None:  # F-0083
    from nervus.mac_app import MacAppError, make_app

    contents = tmp_path / "Nervus.app" / "Contents"
    contents.mkdir(parents=True)
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": "org.example.other"}, f)
    with pytest.raises(MacAppError, match="not made by"):
        make_app(tmp_path / "Nervus.app", sign=False)
    assert (contents / "Info.plist").is_file()


def _gain_model() -> Diagram:
    d = Diagram("m")
    u = d.add(Inport(port=1, value=1.0), name="u")
    g = d.add(Gain(gain="k"), name="g")
    y = d.add(Outport(port=1), name="y")
    d.connect(u, g)
    d.connect(g, y)
    d.workspace["k"] = 2.0
    d.settings.t_final = 0.1
    return d


def test_a_run_failing_with_an_empty_message_does_not_end_the_sweep() -> None:  # F-0084
    from nervus.sweep import run_points

    def bad(_res: Any) -> float:
        raise ValueError()

    table = run_points(_gain_model(), [{"k": 1.0}, {"k": 2.0}], {"m": bad})
    assert [row["error"] for row in table.rows] == ["ValueError", "ValueError"]


def test_adding_signals_keeps_the_dbc_comments_and_value_tables() -> None:  # F-0085
    from nervus.car_file import CarFile

    car = CarFile("A car")
    car.set_dbc('VERSION ""\n\nBO_ 1281 GEARBOX: 8 Vector__XXX\n SG_ gear : 0|4@1+ (1,0) [0|8] "" Vector__XXX\n\n'
                'CM_ SG_ 1281 gear "The gear engaged";\nVAL_ 1281 gear 0 "N" 1 "first" ;\n')  # fmt: skip
    added = car.add_dbc('BO_ 1281 GEARBOX: 8 Vector__XXX\n SG_ clutch : 8|1@1+ (1,0) [0|1] "" Vector__XXX\n\n'
                        'BO_ 1536 BRAKE: 8 Vector__XXX\n SG_ brake : 0|16@1+ (0.1,0) [0|250] "bar" Vector__XXX\n')  # fmt: skip
    assert added == 2 and car.signals() == ["gear", "clutch", "brake"]
    assert 'CM_ SG_ 1281 gear "The gear engaged";' in car.dbc and 'VAL_ 1281 gear 0 "N" 1 "first" ;' in car.dbc
    assert car.dbc.index("BO_ 1536") < car.dbc.index("CM_ SG_")  # new messages before the comments


def test_no_last_good_image_for_an_unidentified_ecu(tmp_path: Path) -> None:  # F-0086
    from nervus.flashing import UNKNOWN_ECU, FlashHistory, ecu_name

    history = FlashHistory(tmp_path)
    (tmp_path / "img.hex").write_text(":00000001FF\n")
    history.log(UNKNOWN_ECU, "img.hex", "0", "a", "b", "ok")
    assert ecu_name({}) == UNKNOWN_ECU and history.last_good(UNKNOWN_ECU) is None


def test_autocal_restores_every_characteristic_it_can() -> None:  # F-0087
    from nervus.autocal import sweep

    values = {"a": 1.0, "b": 2.0}
    restored = []

    def write(name: str, value: float) -> None:
        if name == "a" and value == values[name]:
            raise OSError("the link dropped")
        if value == values[name]:
            restored.append(name)

    with pytest.raises(RuntimeError, match=r"a \(the link dropped\)"):
        sweep([{"a": 5.0, "b": 6.0}], write, lambda n: values[n], [], settle=0, average=0, wait=lambda _s: None)
    assert restored == ["b"]  # b is written back although a failed first


def test_readiness_with_an_allowed_incomplete_monitor() -> None:  # F-0088
    from nervus.dtc import readiness

    ok, text = readiness(bytes([0x00, 0x07, 0x65, 0x04])).ready_for_inspection()
    assert ok and "all monitors but 1 are complete (EVAP system)" in text and "monitors are complete (" not in text


def test_gps_keeps_the_rmc_speed_after_a_gga() -> None:  # F-0089
    from nervus.gps import GpsReader, parse_nmea

    reader = GpsReader.__new__(GpsReader)
    reader._fix = None
    rmc = parse_nmea("$GPRMC,123519,A,4807.038,N,01131.000,E,027.0,084.4,230394,003.1,W", received=10.0)
    gga = parse_nmea("$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,", received=10.2)
    assert rmc is not None and gga is not None
    reader._fix = reader._merged(rmc)
    reader._fix = reader._merged(gga)
    assert reader._fix.speed == pytest.approx(27 * 1.852)
    late = parse_nmea("$GPGGA,123521,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,", received=13.0)
    assert late is not None and math.isnan(reader._merged(late).speed)  # an old speed is not kept


def test_the_advisor_counts_chart_params_as_used() -> None:  # F-0090
    from nervus.advisor import advise
    from nervus.io import load

    model = load(Path(__file__).parents[1] / "examples" / "abs_braking.nervus")
    assert not [f for f in advise(model) if f.rule == "workspace-unused"]


def test_formula_shifts_are_bounded() -> None:  # F-0094
    from nervus.obd_custom import compile_formula

    assert compile_formula("A << 4")(bytes([1])) == 16
    with pytest.raises(OverflowError):
        compile_formula("A << 10000000000")(bytes([1]))


def test_doip_tls_never_trusts_the_public_cas() -> None:  # F-0095
    from nervus.doip import TlsOptions

    with pytest.raises(ValueError, match="CA certificate"):
        TlsOptions().client_context()
    ctx = TlsOptions(verify=False).client_context()
    assert ctx.verify_mode == ssl.CERT_NONE and ctx.cert_store_stats()["x509_ca"] == 0


def test_a_failed_linearization_leaves_the_in_blocks_alone() -> None:  # F-0096
    from nervus.analysis import linearize
    from nervus.core.errors import ModelError

    d = _gain_model()
    d.block("g").set_param("gain", "nonexistent")
    with pytest.raises(ModelError):
        linearize(d)
    assert d.block("u").signal is None


def test_a_bin_starts_at_the_image_and_loads_at_the_flash_base(tmp_path: Path) -> None:  # F-0097
    from nervus.datasets import DataSetError, MemoryImage

    image = MemoryImage([(0x80000000, b"\x01\x02"), (0x80000004, b"\x05")])
    assert image.to_bin() == b"\x01\x02\xff\xff\x05"
    image.save(tmp_path / "ecu.bin")
    again = MemoryImage.load(tmp_path / "ecu.bin", 0x80000000)
    assert again.read(0x80000004, 1) == b"\x05"
    with pytest.raises(DataSetError, match="too far apart"):
        MemoryImage([(0, b"\x00"), (0x70000000, b"\x00")]).to_bin()


def test_xcp_checksums_of_every_standard_type() -> None:  # F-0098
    from nervus.xcp import checksum_of

    data = b"123456789"
    assert checksum_of(7, data) == 0xBB3D and checksum_of(8, data) == 0x29B1 and checksum_of(9, data) == 0xCBF43926
    assert checksum_of(1, bytes([200, 100])) == 44 and checksum_of(2, bytes([200, 100])) == 300
    assert checksum_of(4, b"\x01\x02\x03\x04", "big") == 0x0406 and checksum_of(4, b"\x01\x02\x03\x04") == 0x0604
    assert checksum_of(6, b"abc") is None and checksum_of(0xFF, data) is None


def test_freeze_frame_asks_every_ecu() -> None:  # F-0099
    from nervus.obd import Elm327, Pid

    elm = Elm327.__new__(Elm327)
    headers = []
    elm._set_header = headers.append  # type: ignore[method-assign]
    elm.command = lambda *_a, **_k: "NO DATA"  # type: ignore[method-assign]
    elm.freeze_frame(Pid(0x0C, "rpm", "Engine speed", "rpm", 2, lambda d: 0.0))
    assert headers == [""]


def test_drive_cycle_csv_is_next_to_the_model_and_read_once(tmp_path: Path, monkeypatch: Any) -> None:  # F-0092/3
    (tmp_path / "cycle.csv").write_text("0,0\n10,36\n20,0\n")
    d = Diagram("m")
    d.source_path = str(tmp_path / "m.nervus")
    block = d.add(DriveCycle(cycle="csv_file", csv_file="cycle.csv"), name="cycle")
    monkeypatch.chdir(Path(__file__).parent)  # another folder
    block.validate_params()
    reads = []
    real = np.loadtxt
    monkeypatch.setattr(np, "loadtxt", lambda *a, **k: reads.append(1) or real(*a, **k))
    block.configure([], [1, 1])
    for t in np.linspace(0, 20, 50):
        block.outputs(float(t), [], np.zeros(0), np.zeros(0))
    assert len(reads) == 0  # cached by validate_params, never read again
    assert block.outputs(5.0, [], np.zeros(0), np.zeros(0))[0][0] == pytest.approx(18.0)  # km/h


def test_compiling_a_model_with_an_untrusted_fmu_runs_none_of_its_code(tmp_path: Path) -> None:  # F-0100
    pytest.importorskip("fmpy")
    import importlib.util

    from nervus.blocks.fmi import FMU
    from nervus.codegen.fmu import export_fmu
    from nervus.codegen.sil import find_compiler
    from nervus.core.errors import ModelError
    from nervus.sim import compile_diagram, simulate

    if find_compiler() is None:
        pytest.skip("no C compiler")
    spec = importlib.util.spec_from_file_location(
        "throttle_ecu", Path(__file__).parents[1] / "examples" / "throttle_ecu.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = export_fmu(mod.build().block("ECU"), tmp_path / "ECU.fmu")
    d = Diagram("plant")
    fmu = d.add(FMU(fmu_file=str(path)), name="fmu")
    for k in range(2):
        d.connect(d.add(Constant(value=10.0), name=f"c{k}"), (fmu, k))
    d.settings.t_final = 0.05
    compile_diagram(d)
    assert getattr(fmu, "_fmu", None) is None  # compiling only read the description
    fmu.trusted = False
    with pytest.raises(ModelError, match="not trusted"):
        simulate(d)
    assert getattr(fmu, "_fmu", None) is None
    fmu.trusted = True
    res = simulate(d)  # trusted: it runs, with the FMU's own first outputs
    assert getattr(fmu, "_fmu", None) is not None and len(res.t) > 1
