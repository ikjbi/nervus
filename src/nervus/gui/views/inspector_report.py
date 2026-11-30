"""A printable report of what the Data Inspector shows: the trip summary and map (if the run has a GPS route),
the plots and the statistics, as one PDF."""

from __future__ import annotations

import html
from datetime import date
from typing import Any

from PySide6.QtCore import QMarginsF, QUrl
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtWidgets import QWidget


def _image(widget: QWidget, width: int) -> QImage:
    """A widget as a picture *width* pixels wide (twice that, for print)."""
    pix = widget.grab()
    return pix.toImage().scaledToWidth(width * 2)


def report_html(inspector: Any, title: str, map_window: Any | None) -> tuple[str, dict[str, QImage]]:
    """The report as HTML with the names of its pictures (see :func:`write_report`)."""
    from nervus.gui.views.data_inspector import clock

    runs = [r.label for r in inspector.checked_runs()]
    start = next(
        (r.result.start_of_day for r in inspector.checked_runs() if r.result.start_of_day is not None), None
    )  # the report gives clock times whether or not the plots show them
    images: dict[str, QImage] = {}
    parts = [f"<h1>{html.escape(title)}</h1>",
             f"<p style='color:#666'>{html.escape(', '.join(runs))}"
             + (f" · started {clock(start)}" if start is not None else "")
             + f" · report of {date.today().isoformat()}</p>"]  # fmt: skip
    if map_window is not None and len(map_window.route_x):
        parts.append("<h2>Trip</h2>")
        parts.append(f"<p>{map_window.summary.text()}</p>")
        images["map"] = _image(map_window.view, 500)
        colour = map_window.color_by.currentText()
        parts.append("<p><img src='map' width='500'></p>")
        parts.append(f"<p style='color:#666'>The route, coloured by {html.escape(colour)}. "
                     "Map data © OpenStreetMap contributors.</p>")  # fmt: skip
    new_page = "page-break-before: always" if "map" in images else ""  # the map fills the first page
    if map_window is not None and len(map_window.route_x) and map_window.profile_plots:
        parts.append(f"<h2 style='{new_page}'>Along the route</h2>")
        images["route"] = _image(map_window.profile, 500)
        parts.append("<p><img src='route' width='500'></p>")
        new_page = ""
    parts.append(f"<h2 style='{new_page}'>Plots</h2>")
    images["plots"] = _image(inspector.area, 500)
    parts.append("<p><img src='plots' width='500'></p>")
    rows = inspector.statistics()
    if rows:
        lo, hi = rows[0]["range"]
        where = "" if lo == float("-inf") else f" from {lo:.1f} s to {hi:.1f} s"
        if start is not None and lo != float("-inf"):
            where = f" from {clock(start + lo)} to {clock(start + hi)}"
        parts.append(f"<h2>Statistics{html.escape(where)}</h2>")
        head = "".join(f"<th align='{a}'>{h}</th>" for h, a in
                       (("Signal", "left"), ("Unit", "left"), ("Min", "right"), ("Max", "right"),
                        ("Mean", "right"), ("Std", "right")))  # fmt: skip
        body = []
        for r in rows:
            cells = ["" if r[k] is None else f"{r[k]:.5g}" for k in ("min", "max", "mean", "std")]
            body.append(f"<tr><td>{html.escape(r['signal'])}</td><td>{html.escape(r['unit'] or '')}</td>"
                        + "".join(f"<td align='right'>{c}</td>" for c in cells) + "</tr>")  # fmt: skip
        parts.append(f"<table cellspacing='0' cellpadding='4' border='1' style='border-color:#ccc'>"
                     f"<tr>{head}</tr>{''.join(body)}</table>")  # fmt: skip
    notes = sorted((n.x, n.text) for p in inspector.project.plots if p.over_time for n in p.notes if n.text)
    if notes:

        def at(x: float) -> str:
            return clock(start + x) if start is not None else f"{x:.1f} s"

        parts.append("<h2>Notes</h2><ul>"
                     + "".join(f"<li>{at(x)}: {html.escape(t)}</li>" for x, t in notes) + "</ul>")  # fmt: skip
    return "\n".join(parts), images


def write_report(inspector: Any, path: str, title: str = "Drive report", map_window: Any | None = None) -> str:
    """Write the report as an A4 PDF: title, runs and start time; the trip summary and the map (when
    *map_window* shows a route); the plots as they are now; the statistics (of the selection, between the
    cursors or of the visible time, like the Statistics table). Returns the path."""
    if not path.lower().endswith(".pdf"):
        path += ".pdf"
    text, images = report_html(inspector, title, map_window)
    doc = QTextDocument()
    for name, image in images.items():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
    doc.setDefaultStyleSheet("body { font-family: Helvetica, Arial; font-size: 10pt; } h1 { font-size: 18pt; } "
                             "h2 { font-size: 13pt; margin-top: 14px; } th { background: #eee; }")  # fmt: skip
    doc.setHtml(text)
    writer = QPdfWriter(path)
    writer.setTitle(title)
    writer.setCreator("Nervus")
    writer.setResolution(150)
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                     QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))  # fmt: skip
    doc.print_(writer)
    return path
