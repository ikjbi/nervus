"""In-app help: user guide pages and the block reference."""

from __future__ import annotations

import html
import re
from importlib import resources
from typing import Any

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QKeySequence, QPen, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nervus.blocks import categories
from nervus.gui.theme import ThemeManager, current_theme
from nervus.gui.views.math_render import markdown_with_math
from nervus.help import SearchHit, admonitions_to_quotes, block_help_markdown, search_help

FIGURE_WIDTH = 680  # px; figures are rendered at 2x for sharp display


class HelpText(QTextBrowser):
    """A text browser that serves typeset equations (``math:<id>``) and block figures (``figures/<name>``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.images: dict[str, QImage] = {}

    def loadResource(self, type_: int, url: QUrl | str) -> Any:
        key = url.toString() if isinstance(url, QUrl) else url
        if key in self.images:
            return self.images[key]
        if "figures/" in key:
            name = key.rsplit("figures/", 1)[1]
            path = resources.files("nervus.gui.resources.figures").joinpath(name)
            if path.is_file():
                img = QImage.fromData(path.read_bytes())
                if img.width() > 2 * FIGURE_WIDTH:
                    img = img.scaledToWidth(2 * FIGURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
                img.setDevicePixelRatio(2.0)
                return img
        return super().loadResource(type_, url)

    def show_markdown(self, markdown: str) -> None:
        md = markdown_with_math(admonitions_to_quotes(markdown), self.images, current_theme().text)
        self.setMarkdown(md)


_TUTORIALS_PAGE = ("tutorials", "Tutorials")

HELP_PAGES = [
    ("getting_started", "Getting started"),
    ("concepts", "Concepts"),
    ("glossary", "Glossary"),
    ("editor", "Using the editor"),
    ("simulation", "Running simulations"),
    ("workspace", "Workspace and calibrations"),
    ("subsystems", "Subsystems"),
    ("libraries", "Component libraries"),
    ("datatypes", "Data types and fixed point"),
    ("statecharts", "State machines"),
    ("physical", "Physical modelling"),
    ("can", "CAN communication"),
    ("obd", "OBD-II live data"),
    ("car_profile_guide", "Your car's profile: more values"),
    ("uds", "Diagnostics over UDS"),
    ("calibration", "Measurement and calibration"),
    ("dashboard", "Dashboards and recording triggers"),
    ("analysis", "Linear analysis"),
    ("codegen", "C code generation"),
    ("boards", "Development boards"),
    ("hardware", "Hardware: what to buy"),
    ("testing", "Test cases and results"),
    ("data_inspector", "Data Inspector: plots and logs"),
    ("verification", "Coverage, requirements, Model Advisor"),
    ("python_api", "Python API"),
    ("api_reference", "Python API reference"),
    _TUTORIALS_PAGE,
    ("coming_from_simulink", "Coming from Simulink"),
    ("model_files", "Model files"),
    ("shortcuts", "Keyboard shortcuts"),
]
"""The guide pages, in the order of the list; the tutorials (from :mod:`nervus.tutorials`) are under *Tutorials*."""


def _tutorial_pages() -> list[tuple[str, str]]:
    from nervus.tutorials import ordered

    return [(t.help_page, t.title) for t in ordered()]


HELP_PAGES += _tutorial_pages()

BLOCK_REFERENCE = "block_reference"
"""The page key of the block reference overview (help pages link to it as ``block_reference.md``)."""


def help_page(name: str, language: str | None = None) -> str:
    """A help page, in the interface's language (*language*, or the one chosen in the preferences) where it has
    been translated (``resources/help/<language>/<name>.md``), else in English."""
    from nervus.gui.i18n import current_language

    folder = resources.files("nervus.gui.resources.help")
    language = language or current_language()
    if translated(name, language):
        return folder.joinpath(language, f"{name}.md").read_text(encoding="utf-8")
    return folder.joinpath(f"{name}.md").read_text(encoding="utf-8")


def translated(name: str, language: str | None = None) -> bool:
    """Whether a help page has a translation in *language* (default: the interface's language)."""
    from nervus.gui.i18n import current_language

    language = language or current_language()
    folder = resources.files("nervus.gui.resources.help")
    return language != "en" and folder.joinpath(language, f"{name}.md").is_file()


def _title(markdown: str, default: str) -> str:
    """A translated page's own title (its first heading), else *default*."""
    first = markdown.lstrip().splitlines()[0] if markdown.strip() else ""
    return first[2:].strip() if first.startswith("# ") else default


def _slug(text: str) -> str:
    """A heading's anchor, as the docs site makes it: ``## Solver settings`` → ``solver-settings``."""
    text = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    return re.sub(r"[\s]+", "-", text)


class _HitDelegate(QStyledItemDelegate):
    """A search hit as a card: the page and section in bold, the text found under it, a line between hits."""

    PAD = 6

    def _doc(self, index: Any, width: int, selected: bool = False) -> QTextDocument:
        t = current_theme()
        where, _nl, snippet = str(index.data()).partition("\n")
        snippet = re.sub(r"\$\$.*?(\$\$|$)|\$[^$]+\$", "[equation]", snippet)  # TeX reads badly as text
        muted = QApplication.palette().highlightedText().color().name() if selected else t.text_secondary
        title = f"color:{muted};" if selected else ""
        doc = QTextDocument()
        doc.setDefaultFont(QApplication.font())
        doc.setHtml(f"<div style='font-weight:600;{title}'>{html.escape(where)}</div>"
                    f"<div style='color:{muted}'>{html.escape(snippet)}</div>")  # fmt: skip
        doc.setTextWidth(max(50, width - 2 * self.PAD))
        return doc

    def paint(self, painter: Any, option: Any, index: Any) -> None:
        t = current_theme()
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
        doc = self._doc(index, option.rect.width(), bool(option.state & QStyle.StateFlag.State_Selected))
        painter.translate(option.rect.left() + self.PAD, option.rect.top() + self.PAD)
        doc.drawContents(painter)
        painter.restore()
        painter.save()
        painter.setPen(QPen(QColor(t.plot_grid), 1))
        painter.drawLine(option.rect.left(), option.rect.bottom(), option.rect.right(), option.rect.bottom())
        painter.restore()

    def sizeHint(self, option: Any, index: Any) -> QSize:
        width = option.rect.width() or 260
        doc = self._doc(index, width)
        return QSize(width, int(doc.size().height()) + 2 * self.PAD + 1)


class HelpBrowser(QDialog):
    """The Help window: the guide, the tutorials and the block reference in a tree on the left (the tutorials and
    the block categories fold away), the page on the right. Links between pages open in the window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Nervus Help")
        self.resize(1000, 680)
        self.index = QTreeWidget()
        self.index.setHeaderHidden(True)
        self.index.setIndentation(14)
        self.index.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.text = HelpText()
        self.text.setOpenLinks(False)
        self.text.anchorClicked.connect(self.open_link)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the help (⌘F): CAN, trigger, seed…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_for)
        self.search.returnPressed.connect(lambda: self.open_hit(0))
        self.results = QListWidget()
        self.results.setWordWrap(True)
        self.results.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.results.setItemDelegate(_HitDelegate(self.results))
        self.results.setSpacing(0)
        self.results.currentRowChanged.connect(lambda r: self.open_hit(r) if r >= 0 else None)
        self.no_results = QLabel("")
        self.no_results.setWordWrap(True)
        self.no_results.setObjectName("muted")
        self.hits: list[SearchHit] = []
        self.left = QStackedWidget()
        self.left.addWidget(self.index)
        found = QWidget()
        fl = QVBoxLayout(found)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(self.no_results)
        fl.addWidget(self.results, 1)
        self.left.addWidget(found)
        side = QWidget()
        side.setMinimumWidth(220)
        side.setMaximumWidth(380)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self.search)
        sl.addWidget(self.left, 1)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self, self.focus_search)
        splitter = QSplitter()
        splitter.addWidget(side)
        splitter.addWidget(self.text)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([280, 720])
        layout = QHBoxLayout(self)
        layout.addWidget(splitter)

        self._pages: dict[str, str] = {}
        self._items: dict[str, QTreeWidgetItem] = {}
        from nervus.tutorials import CATEGORIES, TUTORIALS

        tutorials: QTreeWidgetItem | None = None
        for key, title in HELP_PAGES:
            if key.startswith("tutorial_"):
                continue
            page = help_page(key)
            item = self._add(None, f"page:{key}", _title(page, title) if translated(key) else title, page)
            if key == _TUTORIALS_PAGE[0]:
                tutorials = item
        assert tutorials is not None
        for cat, _intro, _subs in CATEGORIES:
            group = self._group(tutorials, cat)
            for tut in TUTORIALS:
                if tut.category == cat:
                    self._add(group, f"page:{tut.help_page}", tut.title, help_page(tut.help_page))
        blocks = self._add(None, f"page:{BLOCK_REFERENCE}", "Block reference", self._block_overview())
        for cat, classes in sorted(categories().items()):
            group = self._group(blocks, cat)
            for cls in sorted(classes, key=lambda c: c.label):
                self._add(group, f"block:{cls.type_id}", cls.label, block_help_markdown(cls, heading_level=1))
        self._current = ""
        self.index.currentItemChanged.connect(self._show)
        ThemeManager.instance().themeChanged.connect(self._on_theme)
        self.show_page("page:getting_started")

    @staticmethod
    def _block_overview() -> str:
        lines = ["# Block reference", "", "Every block, its equation and its parameters. Select a block on the canvas "
                 "and press **F1** to open its page.", ""]  # fmt: skip
        for cat, classes in sorted(categories().items()):
            names = ", ".join(f"[{c.label}](block:{c.type_id})" for c in sorted(classes, key=lambda c: c.label))
            lines += [f"## {cat}", "", names, ""]
        return "\n".join(lines)

    def _on_theme(self, _theme: object) -> None:
        if self._current:  # equations are rendered in the theme's text colour
            self.text.show_markdown(self._pages[self._current])

    def _group(self, parent: QTreeWidgetItem, title: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent, [title])
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        item.setToolTip(0, title)
        f = item.font(0)
        f.setBold(True)
        item.setFont(0, f)
        return item

    def _add(self, parent: QTreeWidgetItem | None, key: str, title: str, markdown: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title])
        item.setData(0, Qt.ItemDataRole.UserRole, key)
        item.setToolTip(0, title)
        if parent is None:
            self.index.addTopLevelItem(item)
        else:
            parent.addChild(item)
        self._pages[key] = markdown
        self._items[key] = item
        return item

    def _show(self, item: QTreeWidgetItem | None, _prev: QTreeWidgetItem | None = None) -> None:
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key in self._pages:
            self._current = key
            self.text.show_markdown(self._pages[key])
        elif item.childCount():  # a group heading: open or close it
            item.setExpanded(not item.isExpanded())

    def show_page(self, key: str, anchor: str = "") -> None:
        item = self._items.get(key)
        if item is None:
            return
        parent = item.parent()
        while parent is not None:  # a folded section opens to show where the page is
            parent.setExpanded(True)
            parent = parent.parent()
        self.index.setCurrentItem(item)
        self.index.scrollToItem(item)
        if anchor:
            self.scroll_to_heading(anchor)

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def search_for(self, query: str) -> list[SearchHit]:
        """List the sections that have every word of *query*; an empty query shows the contents again."""
        if not query.strip():
            self.left.setCurrentIndex(0)
            self.hits = []
            return []
        titles = {key: item.text(0) for key, item in self._items.items()}
        pages = {key: (titles.get(key, key), md) for key, md in self._pages.items()}
        self.hits = search_help(pages, query)
        self.results.blockSignals(True)
        self.results.clear()
        for hit in self.hits:
            where = f"{hit.page} › {hit.heading}" if hit.heading else hit.page
            item = QListWidgetItem(f"{where}\n{hit.snippet}")
            item.setToolTip(where)
            self.results.addItem(item)
        self.results.blockSignals(False)
        self.no_results.setText(f"{len(self.hits)} sections" if self.hits else
                                f"Nothing found for “{query.strip()}”. Try fewer or other words.")  # fmt: skip
        self.left.setCurrentIndex(1)
        return self.hits

    def open_hit(self, row: int) -> None:
        """Show a search hit: its page, scrolled to its section, with the first word found selected."""
        if not 0 <= row < len(self.hits):
            return
        hit = self.hits[row]
        item = self._items.get(hit.key)
        if item is None:
            return
        self.index.blockSignals(True)
        self.index.setCurrentItem(item)
        self.index.blockSignals(False)
        self._show(item)
        if hit.anchor:
            self.scroll_to_heading(hit.anchor)
        words = self.search.text().split()
        if words and not self.text.find(words[0]):  # the word from the section on; else from the top
            self.text.moveCursor(QTextCursor.MoveOperation.Start)
            self.text.find(words[0], QTextDocument.FindFlag(0))

    def show_block(self, type_id: str) -> None:
        self.show_page(f"block:{type_id}")

    def scroll_to_heading(self, anchor: str) -> None:
        """Scroll the page to the heading whose anchor (as on the docs site) is ``anchor``."""
        block = self.text.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() and _slug(block.text()) == anchor:
                cursor = QTextCursor(block)
                self.text.setTextCursor(cursor)
                bar = self.text.verticalScrollBar()
                bar.setValue(bar.maximum())  # then back up, so the heading ends up at the top
                self.text.ensureCursorVisible()
                return
            block = block.next()

    def open_link(self, url: QUrl) -> None:
        """A link in a page: another help page (``editor.md#anchor``), a block (``block:<type>``), a heading on
        this page (``#anchor``), a page in English (``english:obd``), or a web page (opened in the browser)."""
        link = url.toString()
        if link.startswith("english:"):  # a translated page's link to its English original
            self.text.show_markdown(help_page(link.removeprefix("english:"), "en"))
            return
        if link.startswith("block:"):
            self.show_block(link.removeprefix("block:"))
            return
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
            return
        page, _, anchor = link.partition("#")
        if not page:
            self.scroll_to_heading(anchor)
            return
        key = f"page:{page.removesuffix('.md')}"
        if key in self._items:
            self.show_page(key, anchor)
