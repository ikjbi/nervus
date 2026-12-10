"""A Nervus app for macOS that starts Nervus from this Python environment (a checkout run with ``uv run``, say), so
that macOS asks *it* for Bluetooth.

macOS gives Bluetooth to the application that started a program, and ends the program at once if that
application does not say why it wants Bluetooth (``NSBluetoothAlwaysUsageDescription`` in its Info.plist).
Terminal, Warp and most editors do not, so Nervus started from them cannot use a Bluetooth OBD adapter, whatever
the settings say. The app made here does::

    nervus --mac-app            # makes ~/Applications/Nervus.app; open it from the Finder, Launchpad or Spotlight

Inside is a small compiled starter (a few lines of C, built with the Xcode command line tools' ``clang``) that
starts this Python with Nervus as its child and waits for it: macOS counts the child as the app's, so it asks
for Bluetooth the first time, names Nervus in the question, and remembers the answer. A shell script would not do:
macOS judges the program that runs, and a script becomes the shell or Python itself. The app is signed for this
computer only (ad hoc), which is all macOS needs to remember the answer.
"""

from __future__ import annotations

import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from nervus import __version__

BUNDLE_ID = "io.github.ikjbi.nervus.local"
"""Not the released app's id: the two are different apps to macOS, each with its own permissions."""
BLUETOOTH_REASON = "Nervus connects to Bluetooth OBD-II adapters to read live data from a car."

STARTER_C = r"""
/* Starts Nervus with the Python named in ../Resources/python.txt as a child, and waits for it: macOS then counts
   Python as part of this app (for Bluetooth and the other permissions it asks for). */
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>

extern char **environ;

int main(int argc, char **argv) {
    char exe[PATH_MAX], real[PATH_MAX], conf[PATH_MAX + 64], python[PATH_MAX];
    uint32_t size = sizeof exe;
    if (_NSGetExecutablePath(exe, &size) != 0 || realpath(exe, real) == NULL) return 1;
    snprintf(conf, sizeof conf, "%s/../Resources/python.txt", dirname(real));
    FILE *f = fopen(conf, "r");
    if (f == NULL || fgets(python, sizeof python, f) == NULL) return 1;
    fclose(f);
    python[strcspn(python, "\r\n")] = 0;
    char **args = calloc((size_t)argc + 4, sizeof(char *));
    int n = 0;
    args[n++] = python;
    args[n++] = "-c";
    args[n++] = "import sys; from nervus.cli import main; sys.exit(main())";
    for (int k = 1; k < argc; k++)
        if (strncmp(argv[k], "-psn_", 5) != 0) args[n++] = argv[k]; /* the Finder's process serial number */
    pid_t pid;
    if (posix_spawn(&pid, python, NULL, NULL, args, environ) != 0) return 1;
    int status = 0;
    while (waitpid(pid, &status, 0) < 0) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
"""


class MacAppError(RuntimeError):
    pass


def info_plist() -> dict[str, object]:
    return {
        "CFBundleName": "Nervus",
        "CFBundleDisplayName": "Nervus",
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleExecutable": "Nervus",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        "NSBluetoothAlwaysUsageDescription": BLUETOOTH_REASON,
    }


def _bundle_id(plist: Path) -> str:
    try:
        with open(plist, "rb") as f:
            return str(plistlib.load(f).get("CFBundleIdentifier", ""))
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ""


def make_app(dest: str | Path | None = None, python: str | None = None, sign: bool = True) -> Path:
    """Make (or remake) the app at *dest* (default ``~/Applications/Nervus.app``) that starts Nervus with *python*
    (default: this Python). Needs ``clang`` (``xcode-select --install``)."""
    if sys.platform != "darwin":
        raise MacAppError("--mac-app is for macOS only. On Windows and Linux no app is needed: Nervus started from a "
                          "terminal may use Bluetooth (on Linux the user may need to be in the bluetooth group)")  # fmt: skip
    app = Path(dest).expanduser() if dest is not None else Path.home() / "Applications" / "Nervus.app"
    if app.suffix != ".app":
        app = app / "Nervus.app"
    clang = shutil.which("clang") or shutil.which("cc")
    if clang is None:
        raise MacAppError("making the app needs a C compiler: install the command line tools with "
                          "xcode-select --install")  # fmt: skip
    contents = app / "Contents"
    if app.exists():
        if _bundle_id(contents / "Info.plist") != BUNDLE_ID:  # e.g. Nervus.app from the release page
            raise MacAppError(f"{app} exists and was not made by nervus --mac-app: not replaced (choose another "
                              "place, or remove it first)")  # fmt: skip
        shutil.rmtree(app)
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump(info_plist(), f)
    (contents / "Resources" / "python.txt").write_text((python or sys.executable) + "\n", encoding="utf-8")
    source = contents / "Resources" / "starter.c"
    source.write_text(STARTER_C, encoding="utf-8")
    built = subprocess.run([clang, "-O2", "-o", str(contents / "MacOS" / "Nervus"), str(source)],
                           capture_output=True, text=True)  # fmt: skip
    if built.returncode != 0:
        raise MacAppError(f"the starter did not compile: {built.stderr.strip()[:500]}")
    if sign and shutil.which("codesign"):  # ad hoc: enough for macOS to remember the permissions
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], capture_output=True)
    return app
