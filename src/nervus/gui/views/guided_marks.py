"""*Mark an action…*, guided: a quiet stretch (do nothing) and then an action stretch (do one thing), each with a
countdown shown large, for finding what a switch changes (the PID finder, the CAN Monitor's Reverse tab).

One click does both: "Don't touch anything … 5 4 3 2 1", then "Now: switch it … 5 4 3 2 1", then "Recorded". The
two times are in Preferences (5 and 5 seconds unless changed).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QLabel


def _main_settings() -> Any:
    """The settings of the main window (Preferences), if one is open."""
    from PySide6.QtWidgets import QApplication

    for w in QApplication.topLevelWidgets():
        settings = getattr(w, "qsettings", None)
        if settings is not None:
            return settings
    return None


def banner_label() -> QLabel:
    """A large, bold, centred label for the countdown: read at a glance from the driver's seat."""
    label = QLabel("")
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.6)
    font.setBold(True)
    label.setFont(font)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setVisible(False)
    return label


class GuidedMarks(QObject):
    """Runs the countdowns. *now* is the time on the recording's clock (seconds); *on_mark(kind, start, end)* is
    called with ``quiet`` and then ``action`` as each stretch ends; *settings* holds the two times."""

    def __init__(self, parent: QObject, banner: QLabel, now: Callable[[], float],
                 on_mark: Callable[[str, float, float], None], settings: Any = None,
                 what: str = "switch it now (A/C, lights, a gear)") -> None:  # fmt: skip
        super().__init__(parent)
        self.banner, self.now, self.on_mark, self.settings, self.what = banner, now, on_mark, settings, what
        self.phase: str | None = None
        """``quiet`` or ``action`` while counting down, else None."""
        self._start = self._length = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)

    def times(self) -> tuple[float, float]:
        from nervus.gui.views.preferences import mark_times

        return mark_times(self.settings if self.settings is not None else _main_settings())

    @property
    def running(self) -> bool:
        return self.phase is not None

    def start(self) -> None:
        """Begin with the quiet stretch (again from the start if one is running)."""
        self.phase, self._start, self._length = "quiet", self.now(), self.times()[0]
        self.banner.setVisible(True)
        self._timer.start()
        self._tick()

    def cancel(self, message: str = "") -> None:
        """Stop counting (the recording ended): a stretch not finished is not marked."""
        if self.phase is not None:
            self.phase = None
            self._timer.stop()
            self.banner.setText(message or "Stopped before the action was marked.")

    def _tick(self) -> None:
        if self.phase is None:
            self._timer.stop()
            return
        now = self.now()
        left = self._start + self._length - now
        if left > 0:
            seconds = math.ceil(left)
            self.banner.setText(f"Don't touch anything … {seconds}" if self.phase == "quiet" else
                                f"Listening: {self.what} … {seconds}")  # fmt: skip
            return
        kind, start, end = self.phase, self._start, self._start + self._length
        if kind == "quiet":
            self.phase, self._start, self._length = "action", now, self.times()[1]
        else:
            self.phase = None
            self._timer.stop()
            self.banner.setText("Recorded: the quiet and the action stretch are marked.")
        self.on_mark(kind, start, end)
        if self.phase is not None:
            self._tick()
