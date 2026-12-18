"""Every equation and figure referenced by the block help must render, in the app and in the docs."""

import re
from importlib import resources

import pytest

from nervus.blocks import block_types
from nervus.help import block_doc

EQUATIONS = [
    (cls.__name__, tex) for cls in block_types().values() for tex in re.findall(r"\$\$(.+?)\$\$", block_doc(cls), re.S)
]
FIGURES = sorted({f for cls in block_types().values() for f in re.findall(r"figures/(\w+\.png)", block_doc(cls))})


def test_blocks_have_equations_and_figures() -> None:
    assert len(EQUATIONS) >= 15
    assert "gain_modes.png" in FIGURES


@pytest.mark.parametrize(("block", "tex"), EQUATIONS)
def test_equation_renders(qapp, block: str, tex: str) -> None:  # type: ignore[no-untyped-def]
    from nervus.gui.views.math_render import render_latex

    images = render_latex(tex, "#000000")
    assert images and not any(img.isNull() for img in images)


@pytest.mark.parametrize("name", FIGURES)
def test_figure_is_bundled(name: str) -> None:
    assert resources.files("nervus.gui.resources.figures").joinpath(name).is_file()


def test_help_browser_renders_math_and_figures(window) -> None:  # type: ignore[no-untyped-def]
    window.show_help_for_type("math.gain")
    browser = window._help
    assert browser is not None
    html = browser.text.toHtml()
    assert "math:" in html  # typeset equation images
    assert "figures/gain_modes.png" in html
    assert not browser.text.loadResource(
        2, browser.text.source().resolved(__import__("PySide6.QtCore").QtCore.QUrl("figures/gain_modes.png"))
    ).isNull()


def test_searching_the_help(window) -> None:  # type: ignore[no-untyped-def]
    browser = window.search_help("CAN Monitor")
    assert browser.left.currentIndex() == 1 and browser.hits
    top = browser.hits[0]
    assert "CAN" in top.page + top.heading and "Monitor" in top.page + top.heading
    browser.results.setCurrentRow(0)
    assert browser._current == top.key and browser.text.textCursor().hasSelection()
    assert not browser.search_for("qwertyuiop") and "Nothing found" in browser.no_results.text()
    browser.search.clear()
    assert browser.left.currentIndex() == 0  # the contents again
    browser.close()


def test_the_help_search_is_in_the_toolbar_and_the_command_palette(window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """Searching for a block's name finds its own page first, from the main window's toolbar or from ⌘K."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    field = window.help_search
    assert field.isVisible()
    QTest.keyClicks(field, "PID")
    QTest.keyClick(field, Qt.Key.Key_Return)
    browser = window._help
    assert browser is not None and browser.isVisible() and browser.search.text() == "PID"
    pages = [h.page for h in browser.hits]
    assert pages[0] == "Glossary", "what the word means first"
    blocks = [p for p in pages if p.endswith("PID Controller")]
    assert blocks[0] == "PID Controller", "then the block, the shorter, exact title first"
    assert window.search_help("gain").hits[0].page == "Gain"
    browser.close()

    palette = window.show_palette()
    QTest.keyClicks(palette.query, "integrator")
    last = palette.list.item(palette.list.count() - 1)
    assert "Search the help" in last.text()
    palette.list.setCurrentRow(palette.list.count() - 1)
    assert palette.run().endswith("integrator")
    assert window._help.isVisible() and window._help.hits[0].page == "Integrator"
    window._help.close()


def test_every_guide_is_in_the_help_and_found_by_the_search(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Each page of the docs has its page in the app (except the site's index, the roadmap and the release
    history), and the newest
    features are found by the help's search."""
    from pathlib import Path

    from nervus.gui.views.help_browser import HELP_PAGES, HelpBrowser
    from nervus.help import app_page_for_docs

    docs = Path(__file__).parents[2] / "docs"
    keys = {k for k, _t in HELP_PAGES}
    missing = [p.name for p in sorted(docs.glob("*.md"))
               if p.name not in ("index.md", "roadmap.md", "changelog.md") and (app_page_for_docs(p.name) or "")[:-3] not in keys]  # fmt: skip
    assert missing == []
    browser = HelpBrowser()
    qtbot.addWidget(browser)
    for query in ("K-line", "TLS certificates", "timeline", "one per signal", "values on the video", "STIM",
                  "program the flash", "KKL cable"):  # fmt: skip
        assert browser.search_for(query), query


def test_every_word_in_the_can_monitor_is_explained_first(qtbot) -> None:  # type: ignore[no-untyped-def]
    """A new user who opens the CAN Monitor and searches the help for what they see there gets the word's
    explanation (the Glossary) as the first hit, then the places it is used."""
    from nervus.gui.views.help_browser import HelpBrowser

    browser = HelpBrowser()
    qtbot.addWidget(browser)
    words = ["Interface", "Channel", "Bit rate", "Bitrate", "CAN FD", "Listen only", "J1939", "DBC file", "DBC files",
             "Monitor", "Trace", "Signal", "Dashboard", "Transmit", "Reverse", "ID", "Message", "DLC", "Count",
             "Cycle", "Pause", "Filter", "Record", "PID", "OBD-II", "ELM327", "frame", "error frame", "bus load"]  # fmt: skip
    wrong = {w: f"{h[0].page} › {h[0].heading}" if h else "nothing"
             for w in words if not (h := browser.search_for(w)) or h[0].page != "Glossary"}  # fmt: skip
    assert not wrong, wrong
