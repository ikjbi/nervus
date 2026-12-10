"""Icons of the menus, the toolbar and the block library (Lucide, tinted by category)."""

from __future__ import annotations

import nervus.blocks  # noqa: F401  (registers the blocks)
from nervus.blocks.registry import categories
from nervus.gui.theme import ThemeManager, ThemeMode
from nervus.gui.views.icons import FOLDER, ICONS, LIBRARY_CATEGORIES, category_color, icon, library_icon


def test_every_icon_has_its_file_and_the_licence_is_kept() -> None:
    files = {f for f, _c in ICONS.values()} | {f for f, _c in LIBRARY_CATEGORIES.values()}
    missing = [f for f in files if not (FOLDER / f"{f}.svg").is_file()]
    assert not missing
    assert "ISC" in (FOLDER / "LICENSE-lucide.txt").read_text(encoding="utf-8")


def test_every_block_category_has_an_icon(qapp) -> None:  # type: ignore[no-untyped-def]
    assert set(categories()) <= set(LIBRARY_CATEGORIES)
    assert all(not library_icon(c).isNull() for c in categories())  # type: ignore[union-attr]


def test_every_menu_command_has_an_icon(window) -> None:  # type: ignore[no-untyped-def]
    dynamic = {"&Window"}  # filled with the open windows when it opens
    for menu_action in window.menuBar().actions():
        menu = menu_action.menu()
        if menu is None or menu.title() in dynamic:
            continue
        for a in menu.actions():
            if a.isSeparator():
                continue
            assert not a.icon().isNull(), f"{menu.title()} > {a.text()} has no icon"


def test_colours_follow_the_category_and_the_theme(window) -> None:  # type: ignore[no-untyped-def]
    manager = ThemeManager.instance()
    try:
        manager.set_mode(ThemeMode.LIGHT)
        light = category_color("obd").name()
        assert light != category_color("simulation").name() and light != category_color("run").name()
        manager.set_mode(ThemeMode.DARK)
        assert category_color("obd").name() != light  # a lighter shade on a dark background
        assert not icon("can_monitor").isNull()
    finally:
        manager.set_mode(ThemeMode.LIGHT)


def test_handles_between_panels_have_a_grip(window) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QApplication, QSplitter, QStyle

    from nervus.gui.theme import HANDLE, has_grips

    style = QApplication.instance().style()  # type: ignore[union-attr]
    assert has_grips(QApplication.instance())  # type: ignore[arg-type]  # installed with the theme
    assert style.pixelMetric(QStyle.PixelMetric.PM_DockWidgetSeparatorExtent) == HANDLE
    ThemeManager.instance().set_mode(ThemeMode.DARK)
    ThemeManager.instance().set_mode(ThemeMode.LIGHT)
    assert has_grips(QApplication.instance())  # type: ignore[arg-type]  # and kept when it changes
    inspector = window.show_inspector()
    splitter = inspector.findChildren(QSplitter)[0]
    assert splitter.handleWidth() == HANDLE
    pixmap = splitter.handle(1).grab()  # the grip is drawn: not one plain colour
    image = pixmap.toImage()
    colours = {image.pixel(x, y) for x in range(image.width()) for y in range(0, image.height(), 4)}
    assert len(colours) > 1
