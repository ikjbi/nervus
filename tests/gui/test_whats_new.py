"""Help ▸ What's New, and the release notes shown once after an update."""

from nervus import __version__
from nervus.whats_new import UNRELEASED, current_notes, news_since, releases, version_key

TEXT = """# Changelog

## [Unreleased]

## [0.4.10] - 2026-12-20

### Added

- ten

## [0.4.9] - 2026-12-19

- nine

## [0.4.8] - 2026-12-18 (not published)

- eight
"""


def test_releases_and_what_an_update_brought() -> None:
    notes = releases(TEXT)
    assert [(r.version, r.date) for r in notes] == [("0.4.10", "2026-12-20"), ("0.4.9", "2026-12-19"),
                                                    ("0.4.8", "2026-12-18 (not published)")]  # fmt: skip
    assert notes[0].body == "### Added\n\n- ten" and notes[0].title == "Nervus 0.4.10 (2026-12-20)"
    assert [r.version for r in news_since("0.4.8", "0.4.10", notes)] == ["0.4.10", "0.4.9"]
    assert news_since("0.4.10", "0.4.10", notes) == [] and news_since("", "0.4.10", notes) == []
    assert version_key("0.4.10") > version_key("0.4.9")
    assert [r.version for r in current_notes("0.4.9", notes)] == ["0.4.9"]
    with_changes = releases(TEXT.replace("## [Unreleased]\n", "## [Unreleased]\n\n- soon\n"))
    assert [r.version for r in current_notes("0.4.10", with_changes)] == [UNRELEASED, "0.4.10"]


def test_the_changelog_is_read() -> None:
    from nervus.whats_new import changelog_text

    versions = [r.version for r in releases(changelog_text())]
    assert "0.1.0" in versions and versions.index("0.4.3") < versions.index("0.1.0")


def test_shown_once_after_an_update(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    s = window.qsettings
    assert window.news_after_update() is None  # the first start: the welcome window instead
    assert s.value("whats_new/seen") == __version__
    assert window.news_after_update() is None  # the same version again
    s.setValue("whats_new/seen", "0.4.1")
    dialog = window.news_after_update()
    qtbot.addWidget(dialog)
    assert "updated from 0.4.1" in dialog.heading.text() and "Nervus 0.4.2" in dialog.text.toPlainText()
    assert window.news_after_update() is None
    help_dialog = window.show_whats_new()
    qtbot.addWidget(help_dialog)
    assert __version__ in help_dialog.heading.text() and help_dialog.text.toPlainText()
