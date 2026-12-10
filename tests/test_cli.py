"""The nervus command without the editor's packages explains how to install them."""

import builtins
import plistlib
import shutil
import sys
from typing import Any

import pytest

from nervus import cli


def test_missing_pyside6_gives_instructions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "PySide6":
            raise ImportError("No module named 'PySide6'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert cli.main([]) == 1
    assert "uv sync --extra gui" in capsys.readouterr().err


def test_copy_examples(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    out = tmp_path / "ex"
    assert cli.main(["nervus", "--copy-examples", str(out)]) == 0
    assert (out / "cruise_control.nervus").exists() and (out / "cruise_control.py").exists()
    assert not list(out.rglob("__pycache__"))
    assert cli.main(["nervus", "--copy-examples", str(out)]) == 1  # not into a folder with files
    assert "not empty" in capsys.readouterr().err


def test_version_and_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["nervus", "--version"]) == 0 and capsys.readouterr().out.startswith("nervus ")
    assert cli.main(["nervus", "--help"]) == 0 and "--copy-examples" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "darwin" or shutil.which("clang") is None, reason="macOS with clang only")
def test_mac_app_starts_this_nervus(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The app's compiled starter runs Nervus with this Python as its child (macOS then asks the app, which says
    why it wants Bluetooth, instead of the terminal)."""
    import subprocess

    from nervus import __version__
    from nervus.mac_app import BLUETOOTH_REASON, MacAppError, make_app

    app = make_app(tmp_path / "Apps", sign=False)
    assert app.name == "Nervus.app"
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["NSBluetoothAlwaysUsageDescription"] == BLUETOOTH_REASON and info["CFBundleExecutable"] == "Nervus"
    run = subprocess.run([str(app / "Contents" / "MacOS" / "Nervus"), "--version", "-psn_0_12345"],
                         capture_output=True, text=True, timeout=60)  # fmt: skip
    assert run.returncode == 0 and run.stdout.strip() == f"nervus {__version__}"
    assert make_app(app, sign=False) == app  # made again over its own
    (tmp_path / "Other.app").mkdir()
    with pytest.raises(MacAppError, match="not made by nervus --mac-app"):
        make_app(tmp_path / "Other.app")
    released = tmp_path / "Released" / "Nervus.app" / "Contents"  # an installed app with its own Info.plist
    released.mkdir(parents=True)
    with open(released / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": "io.github.ikjbi.nervus"}, f)
    with pytest.raises(MacAppError, match="not made by nervus --mac-app"):
        make_app(released.parent, sign=False)
    assert (released / "Info.plist").is_file()


def test_mac_app_is_for_macos_only(monkeypatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.mac_app import MacAppError, make_app

    for platform in ("linux", "win32"):
        monkeypatch.setattr(sys, "platform", platform)
        with pytest.raises(MacAppError, match="no app is needed"):
            make_app(tmp_path / "Apps")
    assert not (tmp_path / "Apps").exists()
