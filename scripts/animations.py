"""Render short GIF animations of the editor at work for the README (docs/images/anim-*.gif).

Run: QT_QPA_PLATFORM=offscreen uv run python scripts/animations.py [build|tune|inspector]

Each clip is made from made-up models and data (the examples), frame by frame, so it can be made again for every
release. The GIFs are kept small (about 900 pixels wide, a few hundred kB to a few MB) so PyPI shows them too.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QSettings
from PySide6.QtWidgets import QApplication, QWidget

ROOT = Path(__file__).parent.parent
OUT = ROOT / "docs" / "images"
WIDTH = 900


def settle(n: int = 10) -> None:
    for _ in range(n):
        QApplication.processEvents()


def shot(widget: QWidget) -> Image.Image:
    """The widget as a PIL image."""
    settle(3)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    widget.grab().save(buf, "PNG")
    from io import BytesIO

    return Image.open(BytesIO(bytes(buf.data()))).convert("RGB")


def stack(*images: Image.Image) -> Image.Image:
    """Images one above the other, at the width of the widest."""
    w = max(i.width for i in images)
    out = Image.new("RGB", (w, sum(i.height for i in images)), images[0].getpixel((2, 2)))
    y = 0
    for i in images:
        out.paste(i, (0, y))
        y += i.height
    return out


def pointer(img: Image.Image, x: float, y: float) -> Image.Image:
    """Draw a mouse pointer (offscreen grabs have none) with its tip at (x, y)."""
    img = img.copy()
    d = ImageDraw.Draw(img)
    pts = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    d.polygon([(x + px, y + py) for px, py in pts], fill="black", outline="white")
    return img


class Clip:
    """Frames with their durations, written as one looping GIF."""

    def __init__(self, name: str, height: int = 500) -> None:
        self.name, self.height = name, height
        self.frames: list[tuple[Image.Image, int]] = []

    def add(self, img: Image.Image, ms: int = 120) -> None:
        """Add a frame, scaled to fit the clip's box and centred on its own background colour."""
        scale = min(WIDTH / img.width, self.height / img.height)
        if scale != 1:
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
        box = Image.new("RGB", (WIDTH, self.height), img.getpixel((2, 2)))
        box.paste(img, ((WIDTH - img.width) // 2, (self.height - img.height) // 2))
        self.frames.append((box, ms))

    def hold(self, ms: int) -> None:
        """Show the last frame longer."""
        img, t = self.frames[-1]
        self.frames[-1] = (img, t + ms)

    def save(self) -> Path:
        frames = []
        for img, _ms in self.frames:
            frames.append(img.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
        path = OUT / f"anim-{self.name}.gif"
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=[ms for _, ms in self.frames],
                       loop=0, optimize=True, disposal=1)  # fmt: skip
        print(f"wrote {path} ({len(frames)} frames, {path.stat().st_size / 1e6:.1f} MB)")
        return path


def _cruise():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("cruise", ROOT / "examples" / "cruise_control.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TYPES = {"set_speed": ("sources.step", {"time": 1.0, "final": 100.0}), "error": ("math.sum", {"signs": "+-"}),
         "cruise_control": ("control.pid", {}), "net_force": ("math.sum", {"signs": "+-"}),
         "accel": ("math.gain", {}), "speed": ("continuous.integrator", {}), "drag": ("math.gain", {}),
         "scope": ("sinks.scope", {"num_inputs": 2})}  # fmt: skip
WIRES = (("set_speed", 0, "error", 0), ("speed", 0, "error", 1), ("error", 0, "cruise_control", 0),
         ("cruise_control", 0, "net_force", 0), ("drag", 0, "net_force", 1), ("net_force", 0, "accel", 0),
         ("accel", 0, "speed", 0), ("speed", 0, "drag", 0), ("set_speed", 0, "scope", 0),
         ("speed", 0, "scope", 1))  # fmt: skip


def _cruise_model(win, clip: Clip | None = None):  # type: ignore[no-untyped-def]
    """Build the cruise control of the first tutorial in the editor (recording each step into *clip*)."""
    cruise = _cruise()
    win.files.new()
    ed = win.editor
    blocks = {}
    for name, (type_id, params) in TYPES.items():
        x, y = cruise.POSITIONS[name]
        b = ed.add_block(type_id, QPointF(x, y), **params)
        ed.rename(b, name)
        blocks[name] = b
        win.view.fit()
        if clip is not None:
            clip.add(shot(win.view), 350)
    ed.flip_blocks([blocks["drag"]])
    for src, sp, dst, dp in WIRES:
        ed.connect_ports(blocks[src], sp, blocks[dst], dp)
        win.view.fit()
        if clip is not None:
            clip.add(shot(win.view), 250)
    for name, value in (("m", 1500.0), ("c_drag", 8.0), ("Kp", 300.0), ("Ki", 0.0)):
        ed.add_variable(name, value)
    ed.set_params(blocks["cruise_control"], {"P": "Kp", "I": "Ki", "upper": 4000.0, "lower": -6000.0})
    ed.set_params(blocks["accel"], {"gain": "3.6 / m"})
    ed.set_params(blocks["drag"], {"gain": "c_drag"})
    ed.set_settings(replace(win.diagram_model.root.settings, t_final=40.0))
    return blocks


def _run(win) -> None:  # type: ignore[no-untyped-def]
    win.simulation.run()
    win.simulation.wait()
    settle(20)


def build_clip(win) -> None:  # type: ignore[no-untyped-def]
    """From an empty model to a simulated cruise control: blocks, wires, run, scope."""
    clip = Clip("build-model")
    clip.add(shot(win.view), 600)
    blocks = _cruise_model(win, clip)
    clip.hold(800)
    _run(win)
    scope = win.open_scope(blocks["scope"])
    scope.resize(900, 460)
    settle(20)
    clip.add(shot(scope), 3000)
    scope.close()
    clip.save()


def tune_clip(win) -> None:  # type: ignore[no-untyped-def]
    """The Tune panel: dragging the PID's I gain runs the model again; the Scope keeps the earlier runs faded."""
    clip = Clip("tune-pid", 620)
    blocks = _cruise_model(win)
    _run(win)
    scope = win.open_scope(blocks["scope"])
    scope.resize(900, 440)
    panel = win.tune_panel
    rows = panel.add_block(blocks["cruise_control"], ["P", "I"])
    win.tune_dock.show() if hasattr(win, "tune_dock") else None
    panel.resize(900, max(120, panel.sizeHint().height()))
    row = next(r for r in rows if r.knob.name in ("Ki", "I"))
    row.lo, row.hi = 0.0, 60.0
    row.low.setText("0")
    row.high.setText("60")
    row._place()
    settle()

    def frame(ms: int, drag: bool) -> None:
        top = shot(panel)
        right = row.remove.mapTo(panel, row.remove.rect().topRight()).x() + 12
        top = top.crop((0, 0, min(top.width, right), top.height))  # the rows only, not the empty space beside them
        if drag:  # the pointer on the slider's handle
            s = row.slider
            frac = s.value() / max(1, s.maximum())
            pos = s.mapTo(panel, s.rect().topLeft())
            top = pointer(top, pos.x() + 8 + frac * (s.width() - 16), pos.y() + s.height() / 2)
        clip.add(stack(top, shot(scope)), ms)

    frame(900, False)
    for target in (10.0, 25.0, 45.0):
        start = row.slider.value()
        end = round(target / 60.0 * row.slider.maximum())
        for k in range(1, 9):  # the drag, in a few steps
            row.slider.setValue(round(start + (end - start) * k / 8))
            frame(90, True)
        row.set(row.slider_value())  # let go: the model runs with the new value
        win.simulation.wait()
        settle(30)
        frame(1600, False)
    clip.hold(1500)
    scope.close()
    clip.save()


def inspector_clip(win) -> None:  # type: ignore[no-untyped-def]
    """The Data Inspector: a cursor moves along a logged drive and reads every signal at that time."""
    clip = Clip("inspector-cursor", 560)
    inspector = win.show_inspector()
    inspector.resize(1200, 720)
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))
    inspector.rename_signal("Speed (OBD)", "Vehicle speed")
    inspector.rename_signal("Engine Coolant Temperature", "Coolant")
    inspector.plot_signals([["Engine RPM"], ["Vehicle speed"], ["Engine Load", "Throttle Position(Manifold)"]])
    inspector.set_cursor(True)
    settle(20)
    cursors = [c for c in inspector._cursors if c.cursor == "A"]
    for k in range(0, 61):
        t = 10 + 100 * k / 60
        for c in cursors:
            c.setValue(t)
        clip.add(shot(inspector), 80)
    clip.hold(1500)
    inspector.close()
    clip.save()


def _tiles(m) -> None:  # type: ignore[no-untyped-def]
    """Wait for the map tiles (they load in the background, from OpenStreetMap)."""
    import time

    start = time.time()
    while time.time() < start + 30 and (time.time() < start + 5 or "tiles to load" in m.status.text()):
        QApplication.processEvents()
        time.sleep(0.1)


def map_clip(win) -> None:  # type: ignore[no-untyped-def]
    """A logged drive: speed and engine speed beside the map, the route coloured by speed; the cursor moves along
    the drive and the map follows; then the route coloured by engine speed and by the estimated gear."""
    clip = Clip("drive-map", 660)
    inspector = win.show_inspector()
    inspector.resize(1500, 860)
    inspector.load_file(str(ROOT / "examples" / "data" / "obd_scanner_log.csv"))  # a made-up drive in Stockholm
    inspector.rename_signal("Speed (OBD)", "Vehicle speed")
    inspector.add_derived("Gear", "gear({Engine RPM}, {Vehicle speed})", "", plot=False)
    inspector.plot_signals([["Vehicle speed"], ["Engine RPM"]])
    inspector.set_cursor(True)
    m = inspector.map_window()
    m.color_by.setCurrentText("Vehicle speed")
    _tiles(m)
    settle(20)
    cursor = next(c for c in inspector._cursors if c.cursor == "A")
    left = inspector.center.mapTo(inspector, inspector.center.rect().topLeft()).x() - 4  # where the plots begin

    def frame(ms: int) -> None:  # without the list of runs and signals: the plots and the map, larger
        img = shot(inspector)
        clip.add(img.crop((max(0, left), 0, img.width, img.height)), ms)

    for k in range(0, 46):
        cursor.setValue(5 + 110 * k / 45)
        frame(90)
    clip.hold(1200)
    for by in ("Engine RPM", "Gear"):
        m.color_by.setCurrentText(by)
        settle(20)
        frame(2200)
    inspector.close()
    clip.save()


CLIPS = {"build": build_clip, "tune": tune_clip, "inspector": inspector_clip, "map": map_clip}


def main() -> None:
    from nervus.gui.qtfix import unhide_qt_plugins
    from nervus.gui.theme import ThemeManager, ThemeMode
    from nervus.gui.views.main_window import MainWindow

    unhide_qt_plugins()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    ThemeManager.instance().set_mode(ThemeMode.LIGHT)
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or list(CLIPS):
        win = MainWindow(QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat))
        win.resize(1300, 760)
        win.show()
        CLIPS[name](win)
        win.editor.undo_stack.setClean()
        win.close()
    del app


if __name__ == "__main__":
    main()
