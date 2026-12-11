"""Mark an action…: a quiet stretch, then an action stretch, each counted down (PID finder, CAN Reverse tab)."""

from __future__ import annotations

import tempfile

from PySide6.QtCore import QObject, QSettings

from nervus.gui.views.guided_marks import GuidedMarks, banner_label
from nervus.gui.views.preferences import MARK_ACTION, MARK_QUIET, mark_times


def test_quiet_then_action_with_countdowns(qapp) -> None:  # type: ignore[no-untyped-def]
    clock = {"t": 100.0}
    marks: list[tuple[str, float, float]] = []
    settings = QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat)
    settings.setValue(MARK_QUIET, 4)
    settings.setValue(MARK_ACTION, 6)
    owner = QObject()
    banner = banner_label()
    guide = GuidedMarks(owner, banner, lambda: clock["t"], lambda k, a, b: marks.append((k, a, b)), settings)
    guide.start()
    assert guide.phase == "quiet" and banner.text() == "Don't touch anything … 4" and not banner.isHidden()
    clock["t"] = 102.5
    guide._tick()
    assert banner.text() == "Don't touch anything … 2" and not marks
    clock["t"] = 104.0
    guide._tick()  # the quiet stretch ends: marked, and the action begins
    assert marks == [("quiet", 100.0, 104.0)] and guide.phase == "action"
    assert banner.text().startswith("Listening:") and banner.text().endswith("… 6")
    clock["t"] = 110.0
    guide._tick()
    assert marks[-1] == ("action", 104.0, 110.0) and not guide.running and banner.text().startswith("Recorded")
    # stopped halfway: nothing is marked for the unfinished stretch
    guide.start()
    clock["t"] = 111.0
    guide.cancel("The drive stopped.")
    assert len(marks) == 2 and not guide.running and banner.text() == "The drive stopped."


def test_the_times_have_defaults_and_limits(qapp) -> None:  # type: ignore[no-untyped-def]
    settings = QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat)
    assert mark_times(settings) == (5.0, 5.0) and mark_times(None) == (5.0, 5.0)
    settings.setValue(MARK_QUIET, 0)
    settings.setValue(MARK_ACTION, "not a number")
    assert mark_times(settings) == (2.0, 5.0)


def test_the_pid_finder_marks_with_one_button(window) -> None:  # type: ignore[no-untyped-def]
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1]))
    from test_pid_discovery import _made_up_car

    from nervus.obd import Elm327

    dlg = window.show_obd()
    assert dlg.connect_car(Elm327(_made_up_car()))
    finder = dlg.find_pids()
    assert finder.mark_btn.text() == "Mark an action…" and not finder.mark_btn.isEnabled()
    finder.start_marking()  # not during a drive: nothing happens
    assert not finder.guide.running
    finder._marked("quiet", 1.0, 6.0)
    finder._marked("action", 6.0, 11.0)
    assert finder.marks == {"quiet": (1.0, 6.0), "action": (6.0, 11.0)}
    finder.close()
