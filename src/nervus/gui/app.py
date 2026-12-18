"""Entry point for the desktop editor: ``nervus [model.nervus]`` or ``python -m nervus.gui``."""

from __future__ import annotations

import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from nervus.gui.qtfix import unhide_qt_plugins
from nervus.gui.theme import ThemeManager, ThemeMode
from nervus.gui.views.welcome import show_at_startup

_collectors: list[object] = []


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if unhide_qt_plugins():
        print("Nervus: cleared the macOS 'hidden' flag on Qt plugin files so Qt can load them.", file=sys.stderr)
    app = QApplication.instance() or QApplication(argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("Nervus")
    app.setOrganizationName("Nervus")
    app.setStyle("Fusion")
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)  # macOS hides menu icons by default
    from pyqtgraph.util.garbage_collector import GarbageCollector

    # Python frees cycles of objects in whatever thread happens to run then; Qt objects freed outside the GUI
    # thread can crash it (simulations and tests run in threads). Collect only here, in the GUI thread.
    _collectors.append(GarbageCollector(interval=1.0))
    from nervus.gui.support import install_crash_log

    install_crash_log()

    settings = QSettings("Nervus", "Nervus")
    try:
        mode = ThemeMode(settings.value("theme", ThemeMode.SYSTEM.value))
    except ValueError:
        mode = ThemeMode.SYSTEM
    ThemeManager.instance().set_mode(mode)
    from nervus.gui.i18n import install

    install(settings)  # Swedish or German menus and buttons, if chosen in the preferences

    from nervus.gui.views.splash import Splash

    splash = Splash()
    splash.show()
    splash.step("Loading the block library…")
    from nervus.gui.views.main_window import MainWindow  # after the theme, so icons use its colours

    splash.step("Opening the main window…")
    window = MainWindow(settings)
    files = [a for a in argv[1:] if not a.startswith("-")]
    if files:
        splash.step(f"Opening {files[0]}…")
        window.files.open(files[0])
    window.show()
    splash.finish(window)
    restored = window.offer_recovery()  # Nervus closed before a model was saved: its autosave
    news = window.news_after_update()  # once after an update: what changed since the version used before
    if not files and not restored and news is None and show_at_startup(settings):
        window.show_welcome()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
