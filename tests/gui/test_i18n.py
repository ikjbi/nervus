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
        i18n.uninstall()
    qsettings.setValue(i18n.LANGUAGE_KEY, "en")
    assert i18n.install(qsettings) is None  # English: nothing to translate


def test_choosing_the_language(window) -> None:  # type: ignore[no-untyped-def]
    dlg = window.show_preferences()
    dlg.language.setCurrentIndex(dlg.language.findData("de"))
    dlg.apply()
    assert window.qsettings.value("language") == "de"
    window.qsettings.setValue("language", "en")
    dlg.close()


def test_messages_from_templates() -> None:
    from nervus.gui.i18n_messages import DE, SV, translate_message

    assert translate_message("Could not read car.a2l:\nno such file", SV) == "Kunde inte läsa car.a2l:\nno such file"
    assert (
        translate_message("Lambda already has a signal named 'x'.", DE) == "Lambda hat bereits ein Signal namens 'x'."
    )
    assert translate_message("Choose the ECU's A2L file first.", SV) == "Välj först styrenhetens A2L-fil."
    assert translate_message("Something else entirely", SV) == "Something else entirely"
    assert set(SV) == set(DE)
    for template, text in [*SV.items(), *DE.items()]:  # every part of the English comes back in the translation
        n = template.count("{}")
        assert all(f"{{{k}}}" in text for k in range(n)), template


def test_a_message_box_and_help_in_swedish(qapp, qsettings, qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from nervus.gui import i18n
    from nervus.gui.views.help_browser import HelpBrowser, help_page

    qsettings.setValue(i18n.LANGUAGE_KEY, "sv")
    assert i18n.install(qsettings) is not None
    try:
        assert i18n.current_language() == "sv"
        seen: list[str] = []

        def answer() -> None:
            box = qapp.activeModalWidget()
            seen.append(box.text())
            box.done(QMessageBox.StandardButton.No)

        QTimer.singleShot(50, answer)
        QMessageBox.question(None, "Clear trouble codes", "Clear every trouble code of the ECU? The readiness "
                             "monitors start again.")  # fmt: skip
        assert seen == ["Radera alla styrenhetens felkoder? Beredskapsmonitorerna börjar om."]
        assert help_page("obd").startswith("# OBD-II: läs data") and help_page("obd", "en").startswith("# OBD-II: read")
        assert help_page("concepts") == help_page("concepts", "en")  # not translated: English
        browser = HelpBrowser()
        qtbot.addWidget(browser)
        titles = [browser.index.topLevelItem(i).text(0) for i in range(browser.index.topLevelItemCount())]
        assert "Kom igång" in titles and "Kortkommandon" in titles and "Concepts" in titles
        from PySide6.QtCore import QUrl

        browser.open_link(QUrl("english:getting_started"))
        assert "Build your first model" in browser.text.toPlainText()
    finally:
        i18n.uninstall()
        qsettings.setValue(i18n.LANGUAGE_KEY, "en")
    assert i18n.current_language() == "en"


def test_translated_help_pages_match_the_english_ones() -> None:
    import re

    from nervus.examples import examples_dir

    help_dir = examples_dir().parent / "src" / "nervus" / "gui" / "resources" / "help"
    if not help_dir.is_dir():  # an installed package: the pages are checked in the source tree
        import nervus.gui.resources.help as pkg

        help_dir = __import__("pathlib").Path(pkg.__file__).parent
    figures = help_dir.parent / "figures"
    for language in ("sv", "de"):
        for page in (help_dir / language).glob("*.md"):
            assert (help_dir / page.name).exists(), f"{language}/{page.name} has no English page"
            text = page.read_text(encoding="utf-8")
            assert f"](english:{page.stem})" in text, f"{language}/{page.name}: no link to the English page"
            for link in re.findall(r"\]\((?!https?:|figures/|english:|#)([^)]+)\)", text):
                name = link.partition("#")[0]
                assert name == "block_reference.md" or (help_dir / name).exists(), f"{page}: {link}"
            for fig in re.findall(r"\]\(figures/([^)]+)\)", text):
                assert (figures / fig).exists(), f"{page}: {fig}"
