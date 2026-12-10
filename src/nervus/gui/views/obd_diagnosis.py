"""The OBD recorder's *Codes & readiness* tab: the warning lamp, the emission monitors (ready for an inspection?),
the trouble codes with their meanings, the freeze frame and the VIN; saved as a PDF report. Only reads."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from nervus.dtc import describe
from nervus.gui.theme import current_theme
from nervus.obd import PIDS, Diagnosis, diagnose

KINDS = {"stored": "stored (they light the lamp)", "pending": "pending (seen once, not confirmed)",
         "permanent": "permanent (cleared only by the car itself)"}  # fmt: skip


def diagnosis_html(d: Diagnosis, for_print: bool = False) -> str:
    """The findings as HTML (for the tab and the PDF report)."""
    t = current_theme()
    good, bad = ("#1a7f37", "#c62828") if for_print else (t.series[2] if len(t.series) > 2 else t.accent, t.error)
    parts: list[str] = []
    r = d.readiness
    if r is not None:
        ok, why = r.ready_for_inspection()
        parts.append(f"<h2 style='color:{good if ok else bad}'>{'Ready' if ok else 'Not ready'} for an emissions "
                     f"inspection</h2><p>{html.escape(why)}. Rules differ by country and model year.</p>")  # fmt: skip
        parts.append(f"<p>Warning lamp (MIL): <b>{'on' if r.mil else 'off'}</b> · codes the car counts: "
                     f"<b>{r.codes}</b> · engine: {'diesel' if r.diesel else 'petrol'}</p>")  # fmt: skip
        rows = "".join(f"<tr><td>{html.escape(m.name)}</td><td style='color:{good if m.complete else bad}'>"
                       f"{'complete' if m.complete else 'not complete'}</td><td>{'continuous' if m.continuous else ''}"
                       "</td></tr>" for m in r.monitors)  # fmt: skip
        parts.append("<h3>Monitors</h3><table cellpadding='3'><tr><th align='left'>Monitor</th><th align='left'>"
                     f"State</th><th></th></tr>{rows}</table>")  # fmt: skip
    else:
        parts.append("<p>The car did not report its readiness (mode 01 PID 01).</p>")
    parts.append("<h3>Trouble codes</h3>")
    if not any(d.codes.values()):
        parts.append("<p>None.</p>")
    for kind, codes in d.codes.items():
        if codes:
            rows = "".join(f"<tr><td><b>{c}</b></td><td>{html.escape(describe(c))}</td></tr>" for c in codes)
            parts.append(f"<p>{KINDS[kind]}:</p><table cellpadding='3'>{rows}</table>")
    if len(d.codes_by_ecu) > 1:
        parts.append("<h3>Each ECU</h3>")
        for rid, ecu_codes in d.codes_by_ecu.items():
            listed = ", ".join(f"<b>{c}</b> ({k})" for k, cs in ecu_codes.items() for c in cs) or "no codes"
            parts.append(f"<p>{html.escape(d.ecus.get(rid, hex(rid)))} ({rid:X}): {listed}</p>")
    elif d.ecus:
        parts.append("<p>ECUs answering: " + ", ".join(f"{html.escape(n)} ({r:X})" for r, n in d.ecus.items())
                     + "</p>")  # fmt: skip
    if d.freeze:
        cause = f" (stored when {d.freeze_code} was set)" if d.freeze_code else ""
        rows = "".join(f"<tr><td>{html.escape(PIDS[n].description)}</td><td align='right'>{v:.4g}</td>"
                       f"<td>{html.escape(PIDS[n].unit)}</td></tr>" for n, v in d.freeze.items())  # fmt: skip
        parts.append(f"<h3>Freeze frame{cause}</h3><table cellpadding='3'>{rows}</table>")
    if d.o2_tests:
        rows = "".join(f"<tr><td>{html.escape(str(t).split(':', 1)[0])}</td><td>{html.escape(t.what)}</td>"
                       f"<td>{t.value:.3g} {t.unit}</td></tr>" for t in d.o2_tests)  # fmt: skip
        parts.append("<h3>Oxygen sensor tests (mode 05)</h3><p>A switching sensor (switch times well under a tenth of "
                     f"a second) is a healthy one.</p><table cellpadding='3'>{rows}</table>")  # fmt: skip
    if d.tests:
        ordered = sorted(d.tests, key=lambda r: (r.passed, r.mid, r.tid))
        rows = "".join(f"<tr><td>{html.escape(r.name)}</td><td align='right'>{r.value}</td><td align='right'>"
                       f"{r.lo} … {r.hi}</td><td style='color:{good if r.passed else bad}'>"
                       f"{'passed' if r.passed else 'FAILED'}</td></tr>" for r in ordered)  # fmt: skip
        failed = sum(not r.passed for r in d.tests)
        parts.append(f"<h3>On-board tests (mode 06): {failed} of {len(d.tests)} failed</h3><p>Raw values and "
                     "limits (their unit depends on the test).</p><table cellpadding='3'><tr><th align='left'>Test"
                     f"</th><th>Value</th><th>Limits</th><th></th></tr>{rows}</table>")  # fmt: skip
    parts.append(f"<p>VIN: {html.escape(d.vin) if d.vin else 'not reported'}</p>")
    return "".join(parts)


DIAGNOSIS = "reading or clearing the codes"


class DiagnosisPanel(QWidget):
    """Read and show the car's codes and readiness (with :func:`nervus.obd.diagnose`)."""

    def __init__(self, dialog: Any) -> None:
        super().__init__(dialog)
        self.dialog = dialog
        self.result: Diagnosis | None = None
        self.read_btn = QPushButton("Read codes and readiness")
        self.read_btn.setToolTip("Only reads: the codes are not cleared (that also resets the monitors)")
        self.read_btn.clicked.connect(lambda: self.read())
        self.clear_btn = QPushButton("Clear codes…")
        self.clear_btn.setToolTip("Mode 04: clears the stored and pending codes and the freeze frame, and resets the "
                                  "readiness monitors (asks first)")  # fmt: skip
        self.clear_btn.clicked.connect(lambda: self.clear())
        self.report_btn = QPushButton("Report (PDF)…")
        self.report_btn.setEnabled(False)
        self.report_btn.clicked.connect(self._save_report)
        self.text = QTextBrowser()
        self.text.setHtml("<p>Connect, then read the trouble codes, the freeze frame and whether the emission "
                          "monitors are complete (ready for an inspection).</p>")  # fmt: skip
        row = QHBoxLayout()
        row.addWidget(self.read_btn)
        row.addWidget(self.clear_btn)
        row.addWidget(self.report_btn)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.text, 1)

    def read(self) -> Diagnosis | None:
        client = self.dialog.client
        if client is None:
            self.text.setHtml("<p>Connect first.</p>")
            return None
        if not self.dialog.claim_adapter(DIAGNOSIS):
            self.text.setHtml(f"<p>Not now: {html.escape(self.dialog.adapter_busy())}.</p>")
            return None
        try:
            self.result = diagnose(client)
        except Exception as exc:  # the link failed
            self.text.setHtml(f"<p style='color:{current_theme().error}'>{html.escape(str(exc))}</p>")
            return None
        finally:
            self.dialog.release_adapter(DIAGNOSIS)
        self.text.setHtml(diagnosis_html(self.result))
        self.report_btn.setEnabled(True)
        return self.result

    def clear(self, confirm: bool = True) -> bool:
        """Clear the codes (mode 04) after a warning; then read again."""
        from PySide6.QtWidgets import QMessageBox

        client = self.dialog.client
        if client is None or not callable(getattr(client, "clear_codes", None)):
            self.text.setHtml("<p>Connect first (an ELM327 adapter).</p>")
            return False
        busy = self.dialog.adapter_busy()
        if busy:
            self.text.setHtml(f"<p>Not now: {html.escape(busy)}.</p>")
            return False
        if confirm and QMessageBox.question(
            self, "Clear trouble codes",
            "Clear the stored and pending trouble codes and the freeze frame?\n\nThis also resets the readiness "
            "monitors: the car is NOT ready for an emissions inspection until it has been driven enough again (often "
            "several days of normal driving). A fault that is still there sets its code again. Do this with the "
            "engine off and the ignition on.") != QMessageBox.StandardButton.Yes:  # fmt: skip
            return False
        if not self.dialog.claim_adapter(DIAGNOSIS):  # taken while the question was open
            self.text.setHtml(f"<p>Not now: {html.escape(self.dialog.adapter_busy())}.</p>")
            return False
        try:
            ok = bool(client.clear_codes())
        except Exception as exc:  # the link failed
            self.text.setHtml(f"<p style='color:{current_theme().error}'>{html.escape(str(exc))}</p>")
            return False
        finally:
            self.dialog.release_adapter(DIAGNOSIS)
        self.read()
        prefix = ("<p><b>The codes were cleared.</b> The readiness monitors start again.</p>" if ok else
                  "<p style='color:#c62828'>The car did not confirm the clearing (some cars want the engine "
                  "off and the ignition on).</p>")  # fmt: skip
        self.text.setHtml(prefix + self.text.toHtml())
        return ok

    def save_report(self, path: str) -> str:
        assert self.result is not None
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        doc = QTextDocument()
        doc.setDefaultStyleSheet("body { font-family: Helvetica, Arial; font-size: 10pt; } th { background: #eee; }")
        doc.setHtml(f"<h1>Vehicle check</h1><p style='color:#666'>{datetime.now():%Y-%m-%d %H:%M} · Nervus</p>"
                    + diagnosis_html(self.result, for_print=True))  # fmt: skip
        writer = QPdfWriter(path)
        writer.setTitle("Vehicle check")
        writer.setCreator("Nervus")
        writer.setResolution(150)
        writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                         QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))  # fmt: skip
        doc.print_(writer)
        return path

    def _save_report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save the report", "vehicle-check.pdf", "PDF (*.pdf)")
        if path:
            self.save_report(path)
