"""Swedish and German menus and buttons (View ▸ Preferences ▸ Language)."""

from __future__ import annotations


def test_translate() -> None:
    from nervus.gui.i18n import DE, SV, translate

    assert translate("&File", SV) == "Arkiv" and translate("Open Recent", DE) == "Zuletzt geöffnet"
    assert translate("Save As…", SV) == "Spara som…" and translate("Arrange ▾", SV) == "Ordna ▾"
    assert translate("● Record", DE) == "● Aufzeichnen" and translate("+ Plot", SV) == "+ Diagram"
    assert translate("Codes && readiness", SV) == "Felkoder och beredskap"
    assert translate("Engine RPM", SV) == "Engine RPM"  # not in the table: stays as it is
    assert set(SV) == set(DE)  # both languages cover the same texts


def test_the_main_window_in_swedish(qapp, qsettings, qtbot) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui import i18n
    from nervus.gui.views.main_window import MainWindow

    qsettings.setValue(i18n.LANGUAGE_KEY, "sv")
    translator = i18n.install(qsettings)
    assert translator is not None
    try:
        w = MainWindow(qsettings)
        qtbot.addWidget(w)
        w.show()
        menus = [a.text() for a in w.menuBar().actions()]
        assert "Arkiv" in menus and "Verktyg" in menus and "Hjälp" in menus
        insp = w.show_inspector()
        assert insp.tools["fit"].text() == "Anpassa" and insp.tools["bookmarks"].text() == "Bokmärken"
        from PySide6.QtWidgets import QLabel

        assert "<b>Körningar</b>" in [lb.text() for lb in insp.findChildren(QLabel)]  # a heading in bold
        w.editor.undo_stack.setClean()
        insp.close()
    finally:
        qapp.removeEventFilter(translator)
    qsettings.setValue(i18n.LANGUAGE_KEY, "en")
    assert i18n.install(qsettings) is None  # English: nothing to translate


def test_choosing_the_language(window) -> None:  # type: ignore[no-untyped-def]
    dlg = window.show_preferences()
    dlg.language.setCurrentIndex(dlg.language.findData("de"))
    dlg.apply()
    assert window.qsettings.value("language") == "de"
    window.qsettings.setValue("language", "en")
    dlg.close()
