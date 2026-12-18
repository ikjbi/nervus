"""Importing Simulink .slx models."""

import zipfile
from pathlib import Path

import numpy as np
import pytest

from nervus import simulate
from nervus.simulink import matlab_expr, read_slx

ROOT_SYSTEM = """<?xml version="1.0" encoding="utf-8"?>
<System>
  <P Name="Location">[-1, -8, 1921, 1033]</P>
  <Block BlockType="Step" Name="Step" SID="1">
    <P Name="Position">[30, 85, 60, 115]</P>
    <P Name="Time">0</P>
  </Block>
  <Block BlockType="Sum" Name="Sum" SID="2">
    <P Name="Ports">[2, 1]</P>
    <P Name="Position">[100, 90, 120, 110]</P>
    <P Name="IconShape">round</P>
    <P Name="Inputs">|+-</P>
  </Block>
  <Block BlockType="Gain" Name="Controller Gain" SID="3">
    <P Name="Position">[160, 85, 190, 115]</P>
    <P Name="Gain">Kp</P>
  </Block>
  <Block BlockType="TransferFcn" Name="Plant" SID="4">
    <P Name="Position">[230, 82, 290, 118]</P>
    <P Name="Denominator">[tau 1]</P>
  </Block>
  <Block BlockType="Outport" Name="y" SID="5">
    <P Name="Position">[360, 93, 390, 107]</P>
  </Block>
  <Block BlockType="SubSystem" Name="Scaled" SID="6">
    <P Name="Ports">[1, 1]</P>
    <P Name="Position">[230, 160, 290, 200]</P>
    <Mask>
      <MaskParameter Name="K" Type="edit"><Prompt>Gain</Prompt><Value>2^2</Value></MaskParameter>
    </Mask>
    <System Ref="system_6"/>
  </Block>
  <Block BlockType="Outport" Name="y4" SID="9">
    <P Name="Position">[360, 173, 390, 187]</P>
    <P Name="Port">2</P>
  </Block>
  <Block BlockType="S-Function" Name="Legacy driver" SID="10">
    <P Name="Ports">[1, 1]</P>
    <P Name="Position">[160, 240, 220, 270]</P>
  </Block>
  <Block BlockType="Terminator" Name="Terminator" SID="11">
    <P Name="Position">[260, 245, 280, 265]</P>
  </Block>
  <Line>
    <P Name="Src">1#out:1</P>
    <P Name="Dst">2#in:1</P>
  </Line>
  <Line>
    <P Name="Src">2#out:1</P>
    <P Name="Dst">3#in:1</P>
  </Line>
  <Line>
    <P Name="Src">3#out:1</P>
    <P Name="Dst">4#in:1</P>
  </Line>
  <Line>
    <P Name="Src">4#out:1</P>
    <Branch><P Name="Dst">5#in:1</P></Branch>
    <Branch><P Name="Dst">2#in:2</P></Branch>
    <Branch><P Name="Dst">6#in:1</P></Branch>
    <Branch><P Name="Dst">10#in:1</P></Branch>
  </Line>
  <Line>
    <P Name="Src">6#out:1</P>
    <P Name="Dst">9#in:1</P>
  </Line>
  <Line>
    <P Name="Src">10#out:1</P>
    <P Name="Dst">11#in:1</P>
  </Line>
</System>
"""

SUB_SYSTEM = """<?xml version="1.0" encoding="utf-8"?>
<System>
  <Block BlockType="Inport" Name="u" SID="7"><P Name="Position">[20, 40, 50, 55]</P></Block>
  <Block BlockType="Gain" Name="Gain" SID="8"><P Name="Position">[90, 35, 120, 65]</P><P Name="Gain">K</P></Block>
  <Block BlockType="Outport" Name="v" SID="12"><P Name="Position">[160, 40, 190, 55]</P></Block>
  <Line><P Name="Src">7#out:1</P><P Name="Dst">8#in:1</P></Line>
  <Line><P Name="Src">8#out:1</P><P Name="Dst">12#in:1</P></Line>
</System>
"""


def _slx(tmp_path: Path) -> Path:
    path = tmp_path / "loop.slx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("simulink/blockdiagram.xml", "<ModelInformation/>")
        z.writestr("simulink/systems/system_root.xml", ROOT_SYSTEM)
        z.writestr("simulink/systems/system_6.xml", SUB_SYSTEM)
    return path


def test_import_and_simulate(tmp_path: Path) -> None:
    d = read_slx(_slx(tmp_path))
    names = {b.name for b in d.blocks}
    assert {"Step", "Sum", "Controller_Gain", "Plant", "y", "Scaled", "Legacy_driver"} <= names
    assert d.block("Sum").params["signs"] == "+-" and d.block("Controller_Gain").param_source("gain") == "Kp"
    assert d.block("Plant").param_source("denominator") == "[tau 1]"
    assert d.block("Step").meta["position"] == [30.0, 90.0]  # snapped to the grid
    report = d.meta["simulink_report"]
    assert "Legacy driver (S-Function)" in report and "Kp" in report and "tau" in report
    assert d.block("Scaled").mask["K"] == 4.0  # 2^2 in the mask
    # Give the workspace variables their values: a first-order loop, y(t) = Kp/(1+Kp) (1 - exp(-(1+Kp) t / tau)).
    d.workspace["Kp"] = 3.0
    d.workspace["tau"] = 0.5
    res = simulate(d, 2.0)
    y = np.ravel(res["y"])
    expected = 0.75 * (1 - np.exp(-4 * res.t / 0.5))
    assert np.max(np.abs(y - expected)) < 1e-3
    assert np.ravel(res["y4"])[-1] == pytest.approx(4 * 0.75, abs=1e-3)  # the masked subsystem: K = 4


@pytest.mark.parametrize(("matlab", "nervus"), [
    ("2^3", "2**3"), ("a.*b./c", "a*b/c"), ("x.^2", "x**2"), ("[0:0.5:2]", "[0 0.5 1 1.5 2]"),
    ("[1:3]", "[1 2 3]"), ("[1 2; 3 4]", "[1 2; 3 4]"), ("K*pi", "K*pi"),
])  # fmt: skip
def test_matlab_expressions(matlab: str, nervus: str) -> None:
    assert matlab_expr(matlab) == nervus


def test_not_an_slx(tmp_path: Path) -> None:
    from nervus.core.errors import NervusError

    bad = tmp_path / "model.slx"
    bad.write_text('Model { Name "x" }')
    with pytest.raises(NervusError, match=r"not an \.slx file"):
        read_slx(bad)


MDL = """Model {
  Name                    "loop"
  Version                 7.9
  System {
    Name                    "loop"
    Location                [-1, -8, 1921, 1033]
    Block {
      BlockType               Step
      Name                    "Step"
      SID                     "1"
      Position                [30, 85, 60, 115]
      Time                    "0"
    }
    Block {
      BlockType               Sum
      Name                    "Sum"
      SID                     "2"
      Ports                   [2, 1]
      Position                [100, 90, 120, 110]
      Inputs                  "|+-"
    }
    Block {
      BlockType               Gain
      Name                    "Controller Gain"
      SID                     "3"
      Position                [160, 85, 190, 115]
      Gain                    "K"
      "p"
    }
    Block {
      BlockType               TransferFcn
      Name                    "Plant"
      SID                     "4"
      Position                [230, 82, 290, 118]
      Denominator             "[tau 1]"
    }
    Block {
      BlockType               Outport
      Name                    "y"
      SID                     "5"
      Position                [360, 93, 390, 107]
    }
    Block {
      BlockType               SubSystem
      Name                    "Scaled"
      SID                     "6"
      Ports                   [1, 1]
      Position                [230, 160, 290, 200]
      MaskNames               "K"
      MaskValueString         "2^2"
      System {
        Name            "Scaled"
        Block {
          BlockType       Inport
          Name            "u"
          SID             "7"
        }
        Block {
          BlockType       Gain
          Name            "Gain"
          SID             "8"
          Gain            "K"
        }
        Block {
          BlockType       Outport
          Name            "v"
          SID             "12"
        }
        Line {
          SrcBlock        "u"
          SrcPort         1
          DstBlock        "Gain"
          DstPort         1
        }
        Line {
          SrcBlock        "Gain"
          SrcPort         1
          DstBlock        "v"
          DstPort         1
        }
      }
    }
    Block {
      BlockType               Outport
      Name                    "y4"
      SID                     "9"
      Port                    "2"
    }
    Line {
      SrcBlock                "Step"
      SrcPort                 1
      DstBlock                "Sum"
      DstPort                 1
    }
    Line {
      SrcBlock                "Sum"
      SrcPort                 1
      DstBlock                "Controller Gain"
      DstPort                 1
    }
    Line {
      SrcBlock                "Controller Gain"
      SrcPort                 1
      DstBlock                "Plant"
      DstPort                 1
    }
    Line {
      SrcBlock                "Plant"
      SrcPort                 1
      Branch {
        DstBlock                "y"
        DstPort                 1
      }
      Branch {
        DstBlock                "Sum"
        DstPort                 2
      }
      Branch {
        DstBlock                "Scaled"
        DstPort                 1
      }
    }
    Line {
      SrcBlock                "Scaled"
      SrcPort                 1
      DstBlock                "y4"
      DstPort                 1
    }
  }
}
"""


@pytest.mark.parametrize("separator", [" ", "\t\t"])
def test_mdl_import(tmp_path: Path, separator: str) -> None:
    """Simulink writes tabs between the keys and the values; both are read."""
    import re

    from nervus.simulink import read_model

    path = tmp_path / "loop.mdl"
    path.write_text(re.sub(r"(?m)^(\s*\w+) +", lambda m: m.group(1) + separator, MDL))
    d = read_model(path)
    assert d.block("Controller_Gain").param_source("gain") == "Kp"  # a string continued on the next line
    assert d.block("Scaled").mask["K"] == 4.0
    d.workspace["Kp"] = 3.0
    d.workspace["tau"] = 0.5
    res = simulate(d, 2.0)
    expected = 0.75 * (1 - np.exp(-4 * res.t / 0.5))
    assert np.max(np.abs(np.ravel(res["y"]) - expected)) < 1e-3
    assert np.ravel(res["y4"])[-1] == pytest.approx(3.0, abs=1e-3)


def test_not_an_mdl(tmp_path: Path) -> None:
    from nervus.core.errors import NervusError
    from nervus.simulink import read_model

    bad = tmp_path / "x.mdl"
    bad.write_text("hello")
    with pytest.raises(NervusError, match=r"not a Simulink \.mdl file"):
        read_model(bad)


def _archive(tmp_path: Path, systems: dict[str, str]) -> Path:
    path = tmp_path / "model.slx"
    with zipfile.ZipFile(path, "w") as z:
        for name, xml in systems.items():
            z.writestr(f"simulink/systems/{name}.xml", xml)
    return path


@pytest.mark.parametrize(("systems", "message"), [
    ({"system_root": "<System><Block BlockType='Gain' Name='g' SID='1'>"}, "cannot read"),
    ({"system_root": "<System><Block BlockType='SubSystem' Name='s' SID='1'><System Ref='system_1'/></Block></System>",
      "system_1": "<System><Block BlockType='SubSystem' Name='t' SID='2'><System Ref='system_1'/></Block></System>"},
     "contains itself"),
    ({"system_root": "<System><Block BlockType='Inport' Name='u' SID='1'><P Name='Port'>[1]</P></Block></System>"},
     "port number"),
])  # fmt: skip
def test_damaged_slx_files(systems: dict[str, str], message: str, tmp_path: Path) -> None:
    """Regression: bad XML, a subsystem that contains itself and a bad port number raised ParseError,
    RecursionError and ValueError."""
    from nervus.core.errors import NervusError

    with pytest.raises(NervusError, match=message):
        read_slx(_archive(tmp_path, systems))


def test_same_subsystem_contents_twice(tmp_path: Path) -> None:
    """Two subsystems may refer to the same system file (only a system inside itself is refused)."""
    sub = "<Block BlockType='SubSystem' Name='{}' SID='{}'><System Ref='system_9'/></Block>"
    root = f"<System>{sub.format('a', 1)}{sub.format('b', 2)}</System>"
    d = read_slx(_archive(tmp_path, {"system_root": root, "system_9": "<System/>"}))
    assert {b.name for b in d.blocks} == {"a", "b"}


def test_ranges_keep_their_digits() -> None:
    assert matlab_expr("10000:0.25:10001") == "10000 10000.25 10000.5 10000.75 10001"
    assert matlab_expr("1000000:1:1000002") == "1000000 1000001 1000002"
    assert matlab_expr("0:0.1:0.3") == "0 0.1 0.2 0.3"


def test_settings_that_are_not_imported_are_reported(tmp_path: Path) -> None:
    root = """<System>
      <Block BlockType="DiscreteIntegrator" Name="acc" SID="1">
        <P Name="IntegratorMethod">Accumulation: Forward Euler</P><P Name="LimitOutput">on</P>
      </Block>
      <Block BlockType="Lookup_n-D" Name="map" SID="2"><P Name="NumberOfTableDimensions">1</P></Block>
      <Block BlockType="Lookup_n-D" Name="clipped" SID="3">
        <P Name="NumberOfTableDimensions">1</P><P Name="ExtrapMethod">Clip</P>
      </Block>
    </System>"""
    report = read_slx(_archive(tmp_path, {"system_root": root})).meta["simulink_report"]
    assert "acc: integrator method 'Accumulation: Forward Euler' not imported" in report
    assert "acc: output limits not imported" in report
    assert "map: extrapolation '(Simulink default)' not imported" in report
    assert "clipped:" not in report


def test_a_mask_parameter_does_not_hide_a_workspace_variable_of_the_same_name(tmp_path: Path) -> None:
    """The outer gain uses the workspace variable K; the masked subsystem has its own parameter K. K must still be
    created in the model workspace (it used to be dropped, and the model did not run)."""
    from nervus.simulink import read_model

    path = tmp_path / "loop.mdl"
    path.write_text(MDL.replace('Gain                    "K"\n      "p"', 'Gain                    "K"'))
    d = read_model(path)
    assert d.block("Controller_Gain").param_source("gain") == "K"
    assert "K" in d.workspace and "K" in d.meta["simulink_report"]
    assert d.block("Scaled").mask["K"] == 4.0


def test_goto_and_from(tmp_path: Path) -> None:
    """Goto/From pairs keep their tags; a scoped Goto becomes a global one (with a note), its Goto Tag Visibility
    block is dropped, and the model runs."""
    from nervus import simulate

    root = """<System>
      <Block BlockType="Constant" Name="c" SID="1"><P Name="Value">7</P></Block>
      <Block BlockType="Goto" Name="g" SID="2"><P Name="GotoTag">rpm</P><P Name="TagVisibility">scoped</P></Block>
      <Block BlockType="GotoTagVisibility" Name="vis" SID="3"><P Name="GotoTag">rpm</P></Block>
      <Block BlockType="SubSystem" Name="sub" SID="4"><P Name="Ports">[0, 1]</P><System Ref="system_4"/></Block>
      <Line><P Name="Src">1#out:1</P><P Name="Dst">2#in:1</P></Line>
    </System>"""
    sub = """<System>
      <Block BlockType="From" Name="f" SID="5"><P Name="GotoTag">rpm</P></Block>
      <Block BlockType="Outport" Name="y" SID="6"/>
      <Line><P Name="Src">5#out:1</P><P Name="Dst">6#in:1</P></Line>
    </System>"""
    d = read_slx(_archive(tmp_path, {"system_root": root, "system_4": sub}))
    assert {b.name for b in d.blocks} == {"c", "g", "sub"}
    assert d.meta["simulink_report"].count("scoped tag imported as global") == 1
    assert simulate(d, 0.1)["sub/f"][-1] == 7.0


def test_buses(tmp_path: Path) -> None:
    """A Bus Creator's elements are named after the lines into it (a branch has its line's name, an unnamed line
    gives signal<n>), and a Bus Selector picks them by name."""
    from nervus import simulate

    root = """<System>
      <Block BlockType="Constant" Name="c" SID="1"><P Name="Value">7</P></Block>
      <Block BlockType="Constant" Name="d" SID="2"><P Name="Value">8</P></Block>
      <Block BlockType="BusCreator" Name="bus" SID="3"><P Name="Inputs">3</P></Block>
      <Block BlockType="BusSelector" Name="sel" SID="4"><P Name="OutputSignals">signal3,engine speed</P>
        <P Name="Ports">[1, 2]</P></Block>
      <Line><P Name="Name">engine speed</P><P Name="Src">1#out:1</P>
        <Branch><P Name="Dst">3#in:1</P></Branch><Branch><P Name="Dst">3#in:2</P></Branch></Line>
      <Line><P Name="Src">2#out:1</P><P Name="Dst">3#in:3</P></Line>
      <Line><P Name="Src">3#out:1</P><P Name="Dst">4#in:1</P></Line>
    </System>"""
    d = read_slx(_archive(tmp_path, {"system_root": root}))
    assert d.block("bus").params["elements"] == "engine_speed, engine_speed_2, signal3"
    assert d.block("sel").params["elements"] == "signal3, engine_speed"
    r = simulate(d, 0.1)
    assert (r.signal("sel", 0)[-1], r.signal("sel", 1)[-1]) == (8.0, 7.0)


def test_data_stores(tmp_path: Path) -> None:
    from nervus import simulate

    root = """<System>
      <Block BlockType="DataStoreMemory" Name="mem" SID="1"><P Name="DataStoreName">count</P>
        <P Name="InitialValue">5</P></Block>
      <Block BlockType="DataStoreRead" Name="r" SID="2"><P Name="DataStoreName">count</P></Block>
      <Block BlockType="Outport" Name="y" SID="3"/>
      <Line><P Name="Src">2#out:1</P><P Name="Dst">3#in:1</P></Line>
    </System>"""
    d = read_slx(_archive(tmp_path, {"system_root": root}))
    assert d.block("mem").params["store"] == "count"
    assert simulate(d, 0.1)["r"][-1] == 5.0


def test_if_action_subsystems_and_merge(tmp_path: Path) -> None:
    """If with elseif conditions (commas, also inside brackets), action subsystems (an Action Port inside) on
    'ifaction' lines, and a Merge."""
    from nervus import simulate
    from nervus.blocks import ActionSubsystem

    def action(k: int, sid: int) -> str:
        return (
            f'<Block BlockType="SubSystem" Name="a{k}" SID="{sid}"><P Name="Ports">[1, 1, 0, 0, 0, 0, 0, 1]</P>'
            f'<System Ref="system_{sid}"/></Block>'
        )

    def inside(gain: str) -> str:
        return f"""<System>
          <Block BlockType="ActionPort" Name="Action Port" SID="1"/>
          <Block BlockType="Inport" Name="u" SID="2"/>
          <Block BlockType="Gain" Name="k" SID="3"><P Name="Gain">{gain}</P></Block>
          <Block BlockType="Outport" Name="y" SID="4"/>
          <Line><P Name="Src">2#out:1</P><P Name="Dst">3#in:1</P></Line>
          <Line><P Name="Src">3#out:1</P><P Name="Dst">4#in:1</P></Line>
        </System>"""

    root = f"""<System>
      <Block BlockType="Constant" Name="c" SID="1"><P Name="Value">-3</P></Block>
      <Block BlockType="If" Name="if" SID="2"><P Name="IfExpression">u1 &gt; 0</P>
        <P Name="ElseIfExpressions">max(u1, -5) &lt; -2, u1 == 0</P><P Name="Ports">[1, 4]</P></Block>
      {action(0, 10)}{action(1, 11)}{action(2, 12)}{action(3, 13)}
      <Block BlockType="Merge" Name="merge" SID="5"><P Name="Inputs">4</P></Block>
      <Line><P Name="Src">1#out:1</P><P Name="Dst">2#in:1</P>
        <Branch><P Name="Dst">10#in:1</P></Branch><Branch><P Name="Dst">11#in:1</P></Branch>
        <Branch><P Name="Dst">12#in:1</P></Branch><Branch><P Name="Dst">13#in:1</P></Branch></Line>
      {"".join(f'<Line><P Name="Src">2#out:{k + 1}</P><P Name="Dst">{10 + k}#ifaction</P></Line>' for k in range(4))}
      {"".join(f'<Line><P Name="Src">{10 + k}#out:1</P><P Name="Dst">5#in:{k + 1}</P></Line>' for k in range(4))}
    </System>"""
    systems = {"system_root": root, **{f"system_{10 + k}": inside(str(k + 1)) for k in range(4)}}
    d = read_slx(_archive(tmp_path, systems))
    assert d.block("if").params["elseif_expressions"] == "max(u1, -5) < -2; u1 == 0"
    assert all(isinstance(d.block(f"a{k}"), ActionSubsystem) for k in range(4))
    assert simulate(d, 0.1)["merge"][-1] == -6.0  # the elseif branch: gain 2


def test_model_reference(tmp_path: Path) -> None:
    """A Model block becomes a Model Reference to <name>.nervus with the block's ports (the referenced model is
    imported on its own)."""
    from nervus.blocks import ModelReference

    root = """<System>
      <Block BlockType="ModelReference" Name="ctrl" SID="1"><P Name="ModelNameDialog">controller.slx</P>
        <P Name="Ports">[2, 1]</P></Block>
    </System>"""
    d = read_slx(_archive(tmp_path, {"system_root": root}))
    ref = d.block("ctrl")
    assert isinstance(ref, ModelReference) and ref.params["model_file"] == "controller.nervus"
    assert (ref.num_inputs(), ref.num_outputs()) == (2, 1)
    assert "import controller.slx too" in d.meta["simulink_report"]


def test_everyday_blocks(tmp_path: Path) -> None:
    """Math, Trigonometry, Rounding and Signum as Math Function; Transport Delay, Backlash, Display, random numbers,
    Arithmetic Shift; and the library blocks Bitwise Operator, Chirp Signal, Coulomb friction, white noise."""
    from nervus import blocks as nb

    def ref(name: str, sid: int, source: str, params: str = "") -> str:
        return (f'<Block BlockType="Reference" Name="{name}" SID="{sid}"><P Name="SourceBlock">{source}</P>'
                f"{params}</Block>")  # fmt: skip

    root = f"""<System>
      <Block BlockType="Trigonometry" Name="trig" SID="1"><P Name="Operator">atan2</P></Block>
      <Block BlockType="Math" Name="math" SID="2"><P Name="Operator">mod</P></Block>
      <Block BlockType="Math" Name="ten" SID="3"><P Name="Operator">10^u</P></Block>
      <Block BlockType="Rounding" Name="round" SID="4"><P Name="Operator">fix</P></Block>
      <Block BlockType="Signum" Name="sign" SID="5"/>
      <Block BlockType="TransportDelay" Name="td" SID="6"><P Name="DelayTime">0.2</P></Block>
      <Block BlockType="Backlash" Name="bl" SID="7"><P Name="BacklashWidth">0.5</P></Block>
      <Block BlockType="Display" Name="disp" SID="8"><P Name="Format">long</P></Block>
      <Block BlockType="RandomNumber" Name="rn" SID="9"><P Name="Variance">4</P><P Name="Seed">[7]</P>
        <P Name="SampleTime">0.01</P></Block>
      <Block BlockType="UniformRandomNumber" Name="ru" SID="10"><P Name="Minimum">-2</P></Block>
      <Block BlockType="ArithShift" Name="sh" SID="11"><P Name="BitShiftNumber">3</P>
        <P Name="BitShiftDirection">Right</P></Block>
      {
        ref(
            "bits",
            12,
            "simulink/Logic and Bit&#xA;Operations/Bitwise&#xA;Operator",
            '<P Name="logicop">XOR</P><P Name="BitMask">bin2dec(&apos;1010&apos;)</P>',
        )
    }
      {ref("chirp", 13, "simulink/Sources/Chirp Signal", '<P Name="f1">1</P><P Name="T">5</P><P Name="f2">3</P>')}
      {ref("fric", 14, "simulink/Discontinuities/Coulomb &amp;&#xA;Viscous Friction", '<P Name="offset">2</P>')}
      {
        ref(
            "noise",
            15,
            "simulink/Sources/Band-Limited&#xA;White Noise",
            '<P Name="Cov">0.5</P><P Name="Ts">0.1</P><P Name="seed">[23341]</P>',
        )
    }
    </System>"""
    d = read_slx(_archive(tmp_path, {"system_root": root}))
    assert [d.block(n).params["function"] for n in ("trig", "math", "round", "sign")] == ["atan2", "mod", "fix", "sign"]
    assert "ten (Math)" in d.meta["simulink_report"]  # 10^u has no Nervus function
    assert isinstance(d.block("td"), nb.TransportDelay) and d.block("td").params["delay"] == 0.2
    assert d.block("bl").params["width"] == 0.5 and d.block("disp").params["format"] == "long"
    rn, ru = d.block("rn"), d.block("ru")
    assert (rn.params["variance"], rn.params["seed"], ru.params["distribution"]) == (4.0, 7, "uniform")
    assert (d.block("sh").params["direction"], d.block("sh").params["bits"]) == ("right", 3)
    bits = d.block("bits")
    assert (bits.params["operator"], bits.params["mask"], bits.params["use_mask"]) == ("XOR", 10, True)
    assert d.block("chirp").params["target_frequency"] == 3.0 and d.block("fric").params["offset"] == 2.0
    noise = d.block("noise")
    assert noise.params["variance"] == pytest.approx(5.0) and noise.params["seed"] == 23341
