import gc
import os
import tempfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")

from PySide6.QtCore import QSettings

from nervus.gui.qtfix import unhide_qt_plugins

unhide_qt_plugins()  # before pytest-qt creates the QApplication

from PySide6.QtCore import QStandardPaths  # noqa: E402

QStandardPaths.setTestModeEnabled(True)  # recordings and caches go to ~/.qttest, not the user's folders


@pytest.fixture(scope="session")
def qapp_args():  # type: ignore[no-untyped-def]
    """pytest-qt asks for these just before it creates the QApplication: clear the macOS "hidden" flag on the Qt
    plugins once more there (macOS sets it again on files under a synced folder, and Qt then aborts)."""
    unhide_qt_plugins()
    return ["pytest-qt-nervus"]


@pytest.fixture(autouse=True)
def _collect_in_the_gui_thread():  # type: ignore[no-untyped-def]
    """No garbage collection while a test runs (it could free Qt objects in a simulation's thread and crash);
    afterwards, in this (the GUI) thread. The application does the same with pyqtgraph's GarbageCollector."""
    gc.disable()
    yield
    gc.collect()
    gc.enable()


@pytest.fixture
def qsettings() -> QSettings:
    s = QSettings(tempfile.mktemp(suffix=".ini"), QSettings.Format.IniFormat)
    s.setValue("autosave/folder", tempfile.mkdtemp(prefix="nervus-recovery-"))  # each test its own
    return s


@pytest.fixture
def window(qtbot, qsettings):  # type: ignore[no-untyped-def]
    from nervus.gui.theme import ThemeManager
    from nervus.gui.views.main_window import MainWindow

    ThemeManager.instance().apply()
    w = MainWindow(qsettings)
    w.show()
    qtbot.waitExposed(w)
    yield w
    # Close it ourselves (not via qtbot.addWidget) so the "save changes?" prompt never appears.
    w.editor.undo_stack.setClean()
    w.simulation.stop()
    w.simulation.wait()
    w.tests.stop()  # a test case still running would touch the window's objects while they are deleted
    w.tests.wait()
    w.close()
    w.deleteLater()


def pytest_sessionfinish(session, exitstatus) -> None:  # type: ignore[no-untyped-def]
    """Delete all Qt windows before Python shuts down (avoids PySide6 teardown crashes)."""
    import gc

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None:
        for w in QApplication.topLevelWidgets():
            w.close()
            w.deleteLater()
        app.processEvents()
    gc.collect()
