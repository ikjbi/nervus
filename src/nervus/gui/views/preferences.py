"""Nervus ▸ Preferences: the theme, the units, the time axis and the CSV number format, in one place."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from nervus.gui.theme import ThemeManager, ThemeMode
from nervus.units import METRIC, QUANTITIES, UK, US

TIME_FORMAT = "inspector/time_format"
"""``auto``: m:ss or h:mm:ss for runs longer than a minute, seconds otherwise; ``seconds``: always seconds."""
CSV_DECIMAL = "export/decimal"
"""``.`` (``1.5,2.0``) or ``,`` (``1,5;2,0``, as spreadsheets in many European languages read CSV files)."""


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
        form = QFormLayout()
        form.addRow("Language", self.language)
        form.addRow("Theme", self.theme)
        form.addRow("Units", self.system)
        form.addRow("Time axis", self.time)
        form.addRow("CSV numbers", self.decimal)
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
