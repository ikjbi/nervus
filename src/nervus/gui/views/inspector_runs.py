"""The Runs list's columns beside each run's name: the date, the time of day it starts, how long it is and the size
of its file, so a folder of drives can be told apart without reading the file names."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QModelIndex, QObject, QPersistentModelIndex, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QListWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

FACTS_ROLE = Qt.ItemDataRole.UserRole + 7
"""The item data of a run in the Runs list: its :func:`run_facts`."""
_SAMPLES = ("28 Nov 2026", "17:04", "1 h 05 min", "12.3 MB")
"""The widest text of each column, which sets its width."""
_GAP = 12
NAME_ROOM = 110
"""Pixels a run's name keeps before columns are left out in a narrow list."""

_DATE = re.compile(r"(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})")
_TIME = re.compile(r"(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})[ T_-]+(\d{2})[-:._h]?(\d{2})")


def file_size(size: int) -> str:
    """A file size as people read it: 820 kB, 1.2 MB, 34 MB."""
    if size < 1000:
        return f"{size} B"
    for unit, scale in (("kB", 1e3), ("MB", 1e6), ("GB", 1e9)):
        if size < scale * 1000 or unit == "GB":
            v = size / scale
            return f"{v:.1f} {unit}" if v < 10 else f"{v:.0f} {unit}"
    return ""  # not reached


def duration(seconds: float) -> str:
    """How long a run is: 45 s, 23 min, 1 h 05 min."""
    if not np.isfinite(seconds) or seconds < 0:
        return ""
    if seconds < 60:
        return f"{seconds:.0f} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


def run_facts(
    path: str | None, t: Any, start_of_day: float | None, today: dt.date | None = None
) -> tuple[str, str, str, str]:
    """The date, start time, length and file size of a run, each "" when not known. The date and time come from
    the file name when it has them (a logger's ``2026-11-28 17-04-34.csv``), else the clock time the log gives and
    the day the file was saved."""
    today = today or dt.date.today()
    name = Path(path).name if path else ""
    day: dt.date | None = None
    m = _DATE.search(name)
    if m:
        try:
            day = dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            day = None
    size = ""
    if path:
        try:
            stat = Path(path).stat()
            size = file_size(stat.st_size)
            if day is None:
                day = dt.date.fromtimestamp(stat.st_mtime)
        except OSError:
            pass
    date = "" if day is None else f"{day.day} {day:%b}" + ("" if day.year == today.year else f" {day.year}")
    clock = ""
    if start_of_day is not None and np.isfinite(start_of_day):
        s = int(start_of_day) % 86400
        clock = f"{s // 3600:02d}:{s % 3600 // 60:02d}"
    else:
        m = _TIME.search(name)
        if m and int(m[4]) < 24 and int(m[5]) < 60:
            clock = f"{m[4]}:{m[5]}"
    times = np.asarray(t, dtype=float)
    length = duration(float(times[-1] - times[0])) if times.size > 1 else ""
    return date, clock, length, size


HEADINGS = ("Date", "Start", "Length", "Size")


def fitted(fm: QFontMetrics, room: int, name: int) -> list[int]:
    """The widths of the columns that fit beside a name *name* pixels wide in *room* pixels: the name keeps up to
    :data:`NAME_ROOM`, then as many columns as fit, from the left (size is left out first)."""
    widths = [max(fm.horizontalAdvance(s), fm.horizontalAdvance(h)) for s, h in zip(_SAMPLES, HEADINGS, strict=True)]
    name = min(name, NAME_ROOM)
    while widths and room - sum(widths) - _GAP * len(widths) < name:
        widths.pop()
    return widths


class RunsHeader(QWidget):
    """The headings over the Runs list's columns (*Run*, *Date*, *Start*, *Length*, *Size*), each over its column
    and left out with it in a narrow list."""

    def __init__(self, runs: QListWidget, muted: Any) -> None:
        super().__init__()
        self.runs, self.muted = runs, muted
        self.setFixedHeight(self.fontMetrics().height() + 4)
        runs.viewport().installEventFilter(self)
        model = runs.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset, model.dataChanged):
            signal.connect(self.update)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.update()
        return False

    def columns(self) -> list[tuple[str, int, int]]:
        """(heading, left, width) in this widget's coordinates: *Run* over the names, then the columns that fit."""
        runs = self.runs
        if not runs.count():
            return []
        index = runs.model().index(0, 0)
        opt = QStyleOptionViewItem()
        runs.initViewItemOption(opt)
        opt.rect = runs.visualRect(index)
        delegate = runs.itemDelegate()
        if isinstance(delegate, QStyledItemDelegate):
            delegate.initStyleOption(opt, index)
        text = runs.style().subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, runs)
        fm = self.fontMetrics()
        name = max(fm.horizontalAdvance(runs.item(k).text()) for k in range(runs.count()))
        widths = fitted(fm, text.width(), name)
        dx = runs.viewport().mapTo(self.window(), QPoint(0, 0)).x() - self.mapTo(self.window(), QPoint(0, 0)).x()
        out = [("Run", text.left() + dx, fm.horizontalAdvance("Run"))]
        x = text.right() - sum(widths) - _GAP * len(widths) + dx
        for heading, width in zip(HEADINGS, widths, strict=False):
            x += _GAP
            out.append((heading, x, width))
            x += width
        return out

    def paintEvent(self, event: Any) -> None:
        painter = QPainter(self)
        painter.setPen(QColor(self.muted()))
        for k, (heading, left, width) in enumerate(self.columns()):
            align = Qt.AlignmentFlag.AlignLeft if k == 0 else Qt.AlignmentFlag.AlignRight
            painter.drawText(QRect(left, 0, width, self.height()), int(align | Qt.AlignmentFlag.AlignVCenter), heading)
        painter.end()


class RunsDelegate(QStyledItemDelegate):
    """Draws a run's name and, right-aligned in columns after it, its :data:`FACTS_ROLE` in the muted colour."""

    def __init__(self, parent: QWidget, muted: Any) -> None:
        super().__init__(parent)
        self.muted = muted
        """A callable giving the colour of the columns (the theme's secondary text)."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        """As wide as the name alone: the columns take the room there is and never make the list scroll sideways."""
        return super().sizeHint(option, index)

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        facts = index.data(FACTS_ROLE)
        if not facts:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else None
        if style is None:
            super().paint(painter, option, index)
            return
        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, opt, widget)
        widths = fitted(opt.fontMetrics, text_rect.width(), opt.fontMetrics.horizontalAdvance(opt.text))
        facts = facts[: len(widths)]
        columns = sum(widths) + _GAP * len(widths)
        room = max(0, text_rect.width() - columns)
        opt.text = opt.fontMetrics.elidedText(opt.text, Qt.TextElideMode.ElideMiddle, room)
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        painter.save()
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        painter.setPen(opt.palette.highlightedText().color() if selected else QColor(self.muted()))
        x = text_rect.right() - columns
        for text, width in zip(facts, widths, strict=False):
            x += _GAP
            painter.drawText(QRect(x, text_rect.top(), width, text_rect.height()),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), text)  # fmt: skip
            x += width
        painter.restore()
