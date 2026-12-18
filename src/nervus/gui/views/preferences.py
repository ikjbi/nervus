"""Nervus ▸ Preferences: the theme, the units, the time axis and the CSV number format, in one place."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nervus.gui.theme import ThemeManager, ThemeMode
from nervus.units import METRIC, QUANTITIES, UK, US

TIME_FORMAT = "inspector/time_format"
"""``auto``: m:ss or h:mm:ss for runs longer than a minute, seconds otherwise; ``seconds``: always seconds."""
CSV_DECIMAL = "export/decimal"
"""``.`` (``1.5,2.0``) or ``,`` (``1,5;2,0``, as spreadsheets in many European languages read CSV files)."""


MARK_QUIET = "pid_finder/quiet_s"
MARK_ACTION = "pid_finder/action_s"
"""The PID finder's guided marking: seconds of doing nothing, then seconds to do the one thing (5 and 5)."""


def mark_times(settings: QSettings | None) -> tuple[float, float]:
    """(quiet, action) seconds for the PID finder's *Mark an action*, each 2 to 60 (default 5 and 5)."""

    def get(key: str) -> float:
        try:
            value = float(settings.value(key, 5.0)) if settings is not None else 5.0  # type: ignore[arg-type]
        except (TypeError, ValueError):
            value = 5.0
        return min(max(value, 2.0), 60.0)

    return get(MARK_QUIET), get(MARK_ACTION)


def time_format(settings: QSettings | None) -> str:
    value = str(settings.value(TIME_FORMAT, "auto")) if settings is not None else "auto"
    return value if value in ("auto", "seconds") else "auto"


def csv_format(settings: QSettings | None) -> tuple[str, str]:
    """(separator, decimal mark) for CSV files Nervus writes."""
    comma = settings is not None and str(settings.value(CSV_DECIMAL, ".")) == ","
    return (";", ",") if comma else (",", ".")


class PreferencesDialog(QDialog):
    """The preferences of the main window (*main*: for the theme and the Data Inspector)."""

    def __init__(self, main: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent or main)
        self.setWindowTitle("Preferences")
        self.main = main
        self.settings: QSettings = main.qsettings
        self.theme = QComboBox()
        for mode, label in ((ThemeMode.SYSTEM, "Follow the system"), (ThemeMode.LIGHT, "Light"),
                            (ThemeMode.DARK, "Dark")):  # fmt: skip
            self.theme.addItem(label, mode.value)
        self.theme.setCurrentIndex(max(0, self.theme.findData(ThemeManager.instance().mode.value)))
        self.system = QComboBox()
        self.system.addItem("Metric (km/h, °C, L/100 km, kPa)", "metric")
        self.system.addItem("US (mph, °F, mpg, psi)", "us")
        self.system.addItem("UK (mph, °C, mpg, psi)", "uk")
        self.system.addItem("Custom (set per quantity in the Data Inspector's Units menu)", "custom")
        current = {q: str(self.settings.value(f"inspector/units/{q}", u)) for q, u in METRIC.items()}
        system = next((k for k, s in (("metric", METRIC), ("us", US), ("uk", UK)) if s == current), "custom")
        self.system.setCurrentIndex(self.system.findData(system))
        self.time = QComboBox()
        self.time.addItem("m:ss or h:mm:ss for runs longer than a minute", "auto")
        self.time.addItem("Always seconds", "seconds")
        self.time.setCurrentIndex(max(0, self.time.findData(time_format(self.settings))))
        self.decimal = QComboBox()
        self.decimal.addItem("1.5, separated by commas", ".")
        self.decimal.addItem("1,5; separated by semicolons (for spreadsheets in many European languages)", ",")
        self.decimal.setCurrentIndex(max(0, self.decimal.findData(str(self.settings.value(CSV_DECIMAL, ".")))))
        from nervus.gui.i18n import LANGUAGE_KEY, LANGUAGES

        self.language = QComboBox()
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(str(self.settings.value(LANGUAGE_KEY, "en")))))
        self.language.setToolTip("The menus, buttons and window titles; used from the next start. Help pages and "
                                 "messages stay in English.")  # fmt: skip
        self._language_key = LANGUAGE_KEY
        quiet, action = mark_times(self.settings)
        self.mark_quiet, self.mark_action = QSpinBox(), QSpinBox()
        for spin, value in ((self.mark_quiet, quiet), (self.mark_action, action)):
            spin.setRange(2, 60)
            spin.setSuffix(" s")
            spin.setValue(round(value))
        self.mark_quiet.setToolTip("Mark an action: first this long doing nothing")
        self.mark_action.setToolTip("Mark an action: then this long to do the one thing (A/C, lights, a gear …)")
        from nervus.gui.controllers.autosave import autosave_minutes

        self.autosave = QSpinBox()
        self.autosave.setRange(0, 30)
        self.autosave.setSuffix(" min")
        self.autosave.setSpecialValueText("Off")
        self.autosave.setValue(autosave_minutes(self.settings))
        self.autosave.setToolTip("A copy of a model with unsaved changes, offered back if Nervus closes without "
                                 "saving it (a crash, a power cut)")  # fmt: skip
        marks = QHBoxLayout()
        marks.addWidget(QLabel("quiet"))
        marks.addWidget(self.mark_quiet)
        marks.addWidget(QLabel("then action"))
        marks.addWidget(self.mark_action)
        marks.addStretch(1)
        form = QFormLayout()
        form.addRow("Language", self.language)
        form.addRow("Theme", self.theme)
        form.addRow("Autosave every", self.autosave)
        form.addRow("Units", self.system)
        form.addRow("Time axis", self.time)
        form.addRow("CSV numbers", self.decimal)
        form.addRow("PID finder: mark an action", marks)
        note = QLabel("The units and the time axis are those of the Data Inspector, its map and its reports; logs keep "
                      "their own units. Computed signals use the files' units.")  # fmt: skip
        note.setWordWrap(True)
        note.setObjectName("muted")
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.apply)
        box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(box)

    def apply(self) -> None:
        """Keep the choices and use them now."""
        self.main.set_theme(ThemeMode(self.theme.currentData()))
        system = {"metric": METRIC, "us": US, "uk": UK}.get(str(self.system.currentData()))
        if self.language.currentData() != str(self.settings.value(self._language_key, "en")):
            self.settings.setValue(self._language_key, self.language.currentData())
            self.main.statusBar().showMessage("The language changes when Nervus starts again.", 8000)
        self.settings.setValue(TIME_FORMAT, self.time.currentData())
        self.settings.setValue(CSV_DECIMAL, self.decimal.currentData())
        self.settings.setValue(MARK_QUIET, self.mark_quiet.value())
        self.settings.setValue(MARK_ACTION, self.mark_action.value())
        from nervus.gui.controllers.autosave import AUTOSAVE_MINUTES

        self.settings.setValue(AUTOSAVE_MINUTES, self.autosave.value())
        autosave = getattr(self.main, "autosave", None)
        if autosave is not None:
            autosave.apply_settings()
        insp = getattr(self.main, "_inspector", None)
        if system is not None:
            if insp is not None:
                insp.set_units(system)
            else:
                for q, u in system.items():
                    if u in QUANTITIES[q]:
                        self.settings.setValue(f"inspector/units/{q}", u)
        if insp is not None:
            insp.refresh()
        self.accept()
