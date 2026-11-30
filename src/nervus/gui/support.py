"""Support: a crash log to attach to a bug report, and a check for a newer version (only when asked)."""

from __future__ import annotations

import contextlib
import json
import platform
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path
from types import TracebackType
from typing import Any

from nervus import __version__

PYPI = "https://pypi.org/pypi/nervus/json"


def log_folder() -> Path:
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation) or str(Path.home())
    folder = Path(base) / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def crash_log() -> Path:
    return log_folder() / "crash.log"


def write_crash(kind: type[BaseException], value: BaseException, tb: TracebackType | None, where: str = "") -> Path:
    """Append an error with its traceback to the crash log (the newest last); returns the log's path."""
    path = crash_log()
    text = "".join(traceback.format_exception(kind, value, tb))
    head = (f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} · Nervus {__version__} · Python {platform.python_version()} "
            f"· {platform.system()} {platform.release()}{' · ' + where if where else ''}\n")  # fmt: skip
    with path.open("a", encoding="utf-8") as fh:
        fh.write(head + text + "\n")
    return path


def install_crash_log() -> None:
    """Errors nobody catches (in the GUI and in threads) are written to the crash log, then handled as before."""
    previous = sys.excepthook

    def hook(kind: type[BaseException], value: BaseException, tb: TracebackType | None) -> None:
        with contextlib.suppress(OSError):
            write_crash(kind, value, tb)
        previous(kind, value, tb)

    sys.excepthook = hook
    previous_thread = threading.excepthook

    def thread_hook(args: Any) -> None:
        with contextlib.suppress(OSError):
            write_crash(
                args.exc_type, args.exc_value, args.exc_traceback, f"thread {args.thread.name if args.thread else ''}"
            )
        previous_thread(args)

    threading.excepthook = thread_hook


def _key(version: str) -> tuple[int, ...]:
    out = []
    for part in version.split("."):
        digits = "".join(c for c in part if c.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def newer_version(timeout: float = 5.0, fetch: Any = None) -> tuple[str | None, str]:
    """The newest version on PyPI if it is newer than this one (None if not), and a message. Asks PyPI only when
    called (Help ▸ Check for Updates); nothing is sent but the request for the version list."""
    try:
        if fetch is not None:
            data = fetch()
        else:
            with urllib.request.urlopen(PYPI, timeout=timeout) as answer:
                data = json.loads(answer.read().decode("utf-8"))
        latest = str(data["info"]["version"])
    except Exception as exc:  # offline, or PyPI did not answer
        return None, f"Could not ask PyPI for the newest version ({exc})."
    if _key(latest) > _key(__version__):
        return latest, (f"Nervus {latest} is out (you have {__version__}): `uv pip install -U nervus`, or the "
                        "installers on the release page.")  # fmt: skip
    return None, f"Nervus {__version__} is the newest version."
