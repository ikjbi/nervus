"""Translations of the user interface: Swedish and German (View ▸ Preferences ▸ Language; used from the next start).

Nervus is written in English. A :class:`Translator` watches the application: when a window, menu or panel
appears, the texts of its menus, buttons, tabs, labels and titles that are in the language's table are shown
translated. A text not in the table stays English, so a missing translation never hides anything. Message boxes
are translated from templates (:mod:`nervus.gui.i18n_messages`), Qt's own buttons and dialogs from Qt's
translations, and help pages that have a translation (``resources/help/<language>/``) are shown in it. File
contents, signal names, block names and the other help pages stay English.

The tables are keyed by the English text without its ``&`` shortcut marker; an ending ``…`` or `` ▾``, and a
leading symbol (``● Record``, ``+ Plot``), are kept around the translation.
"""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import QEvent, QLibraryInfo, QObject, QSettings, QTranslator
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDockWidget,
    QGroupBox,
    QLabel,
    QMenu,
    QMessageBox,
    QTabWidget,
    QWidget,
)

from nervus.gui.i18n_messages import TABLES as MESSAGES
from nervus.gui.i18n_messages import translate_message

LANGUAGES = {"en": "English", "sv": "Svenska", "de": "Deutsch"}
LANGUAGE_KEY = "language"

SV: dict[str, str] = {
    # menus
    "File": "Arkiv", "Edit": "Redigera", "View": "Visa", "Simulation": "Simulering", "Analysis": "Analys",
    "Tools": "Verktyg", "Code": "Kod", "Help": "Hjälp", "New": "Ny", "Open": "Öppna", "Open Example": "Öppna exempel", "New from Template": "Ny från mall", "Save as Template…": "Spara som mall…",
    "Open Templates Folder": "Öppna mallmappen",
    "Open Recent": "Öppna senaste", "Save": "Spara", "Save As": "Spara som", "Quit": "Avsluta",
    "Import Simulink Model": "Importera Simulink-modell", "Import SPICE Netlist": "Importera SPICE-nätlista",
    "Export SPICE Netlist": "Exportera SPICE-nätlista", "Export FMU": "Exportera FMU", "Undo": "Ångra",
    "Redo": "Gör om", "Cut": "Klipp ut", "Copy": "Kopiera", "Paste": "Klistra in", "Delete": "Ta bort",
    "Duplicate": "Duplicera", "Select All": "Markera allt", "Find a Command": "Hitta ett kommando",
    "Find Usages": "Hitta användningar", "Create Subsystem from Selection": "Skapa delsystem av markeringen",
    "Flip Block": "Vänd block", "Rotate Block": "Rotera block", "Reset Block Size": "Återställ blockstorlek",
    "Save Subsystem to Library": "Spara delsystem i biblioteket", "Auto Layout": "Automatisk layout",
    "Zoom In": "Zooma in", "Zoom Out": "Zooma ut", "Fit to Window": "Anpassa till fönstret",
    "Up to Parent": "Upp till överordnad", "Show Data Types": "Visa datatyper",
    "Autosave every": "Spara automatiskt var", "Restore unsaved changes": "Återställ osparade ändringar",
    "Restore": "Återställ", "Discard": "Kasta", "Later": "Senare",
    "Trace Signal": "Spåra signal", "Clear Signal Trace": "Ta bort signalspårning",
    "Show Signal Widths": "Visa signalbredder", "Sample Time Colours": "Färger för samplingstider",
    "Library": "Bibliotek", "Properties": "Egenskaper", "Diagnostics": "Diagnostik",
    "Model Workspace": "Modellens arbetsyta", "Data Dictionary": "Dataordlista", "Test Manager": "Testhanterare",
    "Requirements": "Krav", "Console": "Konsol", "Tools in This Window": "Verktygen i det här fönstret",
    "Layouts": "Layouter", "Save Layout": "Spara layout", "Preferences": "Inställningar", "Theme": "Tema",
    "Follow System": "Följ systemet", "Light": "Ljust", "Dark": "Mörkt", "Run": "Kör", "Stop": "Stoppa",
    "Run All Tests": "Kör alla tester", "Data Inspector": "Dataanalys", "Simulation Settings": "Simuleringsinställningar",
    "Linear Analysis": "Linjär analys", "Parameter Sweep / Monte Carlo": "Parametersvep / Monte Carlo",
    "Model Advisor": "Modellgranskare", "Calibration": "Kalibrering", "Record from OBD-II": "Spela in från OBD-II",
    "Diagnostics (UDS)": "Diagnostik (UDS)", "Open Vehicle Log": "Öppna fordonslogg",
    "Drive Library": "Körningsbibliotek", "Drive library": "Körningsbibliotek", "CAN Monitor": "CAN-monitor",
    "CAN Bus Trace": "CAN-busspårning", "Generate C Code": "Generera C-kod", "Board Project": "Kortprojekt",
    "Welcome": "Välkommen", "Editor Tour": "Rundtur i editorn", "Nervus Help": "Nervus hjälp",
    "Search Help": "Sök i hjälpen", "Help for Selected Block": "Hjälp för markerat block",
    "Check for Updates": "Sök efter uppdateringar", "What's New": "Nyheter", "Profile Run": "Profilera körning", "Interface…": "Gränssnitt…",
    "Copy as Markdown": "Kopiera som Markdown", "Save as Markdown…": "Spara som Markdown…", "All Releases…": "Alla versioner…", "Show the Crash Log": "Visa kraschloggen",
    "About Nervus": "Om Nervus", "Update Library Links": "Uppdatera bibliotekslänkar",
    "Add Component Library": "Lägg till komponentbibliotek", "All examples": "Alla exempel",
    "Getting started": "Kom igång", "Stop time": "Stopptid", "Ready": "Klar", "untitled": "namnlös",
    # common buttons
    "OK": "OK", "Cancel": "Avbryt", "Add": "Lägg till", "Remove": "Ta bort", "Clear": "Rensa", "Load": "Läs in",
    "Connect": "Anslut", "Scan": "Sök", "Start": "Starta", "Pause": "Paus", "Record": "Spela in", "Read": "Läs",
    "Write": "Skriv", "Settings": "Inställningar", "Export": "Exportera", "Import": "Importera", "Report": "Rapport",
    "Rename": "Byt namn", "Compute": "Beräkna", "All": "Alla", "None": "Inga", "Folder": "Mapp", "Source": "Källa",
    "Device": "Enhet", "Interface": "Gränssnitt", "Channel": "Kanal", "Bit rate": "Bithastighet",
    "Bitrate": "Bithastighet", "Address": "Adress", "Target": "Mål", "Trigger": "Utlösare", "Action": "Åtgärd",
    "Result": "Resultat", "Request": "Begäran", "Answer": "Svar", "Progress": "Förlopp", "Log": "Logg",
    "Search Help…": "Sök i hjälpen…", "Not connected": "Inte ansluten", "Suggest": "Föreslå",
    # Data Inspector
    "History": "Historik", "Plots": "Diagram", "Plot": "Diagram", "Arrange": "Ordna", "All in one plot": "Allt i ett diagram",
    "One plot per signal": "Ett diagram per signal", "One plot per unit": "Ett diagram per enhet",
    "Against the distance": "Mot sträckan", "Scroll: every plot its own height": "Rulla: varje diagram sin egen höjd",
    "Height of each plot": "Höjd på varje diagram", "Fit": "Anpassa", "Zoom box": "Zoomruta", "Select": "Markera",
    "Show": "Visa", "Units": "Enheter", "Time of day": "Klockslag", "Samples": "Mätpunkter", "Wheel zoom": "Hjulzoom",
    "Plot type": "Diagramtyp", "X–Y": "X–Y", "Histogram": "Histogram", "Spectrum": "Spektrum", "Normalise": "Normalisera",
    "Annotate": "Anteckna", "Line": "Linje", "Horizontal line": "Vågrät linje", "Vertical line": "Lodrät linje",
    "Zone": "Zon", "Note": "Anteckning", "Analyse": "Analysera", "Cursor": "Markör", "Cursor B": "Markör B",
    "Statistics": "Statistik", "Find": "Sök", "Performance": "Prestanda", "Operating map": "Driftkarta",
    "Map": "Karta", "Dashboard": "Instrumentpanel", "Table": "Tabell", "Video": "Video", "Bookmarks": "Bokmärken",
    "Project": "Projekt", "Picture": "Bild", "Report (PDF)": "Rapport (PDF)", "Visible data as CSV": "Synliga data som CSV",
    "Selection as CSV": "Markeringen som CSV", "Zoom to the selection": "Zooma till markeringen",
    "Highlight the selection as a zone": "Markera markeringen som zon", "Clear the selection": "Rensa markeringen",
    "Select in every plot": "Markera i alla diagram", "Runs": "Körningar", "Signals": "Signaler",
    "Save run": "Spara körning", "Difference to first run": "Skillnad mot första körningen",
    "Computed signals": "Beräknade signaler", "Distance": "Sträcka", "Speed": "Hastighet",
    "Temperature": "Temperatur", "Consumption": "Förbrukning", "Pressure": "Tryck", "Volume": "Volym",
    "Fuel rate": "Bränsleflöde", "Metric": "Metriskt", "Bookmark this view": "Bokmärk den här vyn",
    "with the plots": "med diagrammen", "Go to": "Gå till", "Notes in the plots": "Anteckningar i diagrammen",
    # OBD
    "PIDs": "PID:er", "Manufacturer PIDs": "Tillverkar-PID:er", "Car": "Bil", "duration": "längd",
    "interval": "intervall", "start when": "starta när", "stop when": "stoppa när",
    "Slow values less often": "Långsamma värden mer sällan", "Record when connected": "Spela in vid anslutning",
    "Then open in the Data Inspector": "Öppna sedan i dataanalysen", "Open in Data Inspector": "Öppna i dataanalys",
    "Codes  readiness": "Felkoder och beredskap", "Codes & readiness": "Felkoder och beredskap",
    "Read codes and readiness": "Läs felkoder och beredskap", "Clear codes": "Radera felkoder",
    "Follow the car": "Följ bilen", "Full screen": "Helskärm", "Sound on alarms": "Ljud vid larm",
    "Reset peaks": "Nollställ toppvärden", "Serial port": "Seriell port",
    # Diagnostics, calibration, CAN
    "Change session": "Byt session", "Read identification": "Läs identifiering", "Read trouble codes": "Läs felkoder",
    "Trouble codes": "Felkoder", "Snapshot": "Ögonblicksbild", "Data and sessions": "Data och sessioner",
    "Flash": "Flasha", "Routines": "Rutiner", "Unlock": "Lås upp", "Security level": "Säkerhetsnivå",
    "Tester": "Testare", "Control": "Styr", "Description": "Beskrivning", "Read all described": "Läs alla beskrivna",
    "All ECUs": "Alla styrenheter", "The last software that worked": "Den senaste programvaran som fungerade",
    "A2L file": "A2L-fil", "Seed  key": "Seed och key", "Seed & key": "Seed och key", "Allow writes": "Tillåt skrivning",
    "Save data set": "Spara dataset", "Load data set": "Läs in dataset", "Experiment": "Experiment",
    "Open experiment": "Öppna experiment", "Save experiment": "Spara experiment",
    "Open label list": "Öppna etikettlista", "Save label list": "Spara etikettlista",
    "Automatic calibration": "Automatisk kalibrering", "Remote control": "Fjärrstyrning", "Variant": "Variant",
    "Curves": "Kurvor", "Monitor": "Monitor", "Transmit": "Sänd", "Trace": "Spårning", "Reverse": "Bakåtanalys",
    "Send once": "Skicka en gång", "Send periodically": "Skicka periodiskt", "Listen only": "Endast lyssna",
    "Identifier": "Identifierare", "Replay a log": "Spela upp en logg", "Bit activity": "Bitaktivitet",
    "Edit DBC": "Redigera DBC", "Save DBC": "Spara DBC", "DBC file": "DBC-fil", "Save CSV": "Spara CSV",
    "Capture": "Fånga", "Quiet": "Tyst", "No capture yet.": "Ingen fångst ännu.",
    "no DBC file: raw frames": "ingen DBC-fil: råa ramar", "no A2L file": "ingen A2L-fil",
    # drive library and preferences
    "Reports": "Rapporter", "Trend": "Trend", "Language": "Språk", "CSV numbers": "Tal i CSV",
    "Time axis": "Tidsaxel", "No requirements yet": "Inga krav ännu", "Run all": "Kör alla",
    "Run selected": "Kör markerade", "Coverage report": "Täckningsrapport", "Import CSV": "Importera CSV",
    # message boxes and the welcome window
    'Unsaved changes': 'Osparade ändringar', 'Open example': 'Öppna exempel', 'Open project': 'Öppna projekt', 'Load result': 'Läs in resultat', 'Export view': 'Exportera vyn', 'Clear trouble codes': 'Radera felkoder', 'Send on the CAN bus': 'Skicka på CAN-bussen', 'Seed and key': 'Seed och key', 'Page': 'Sida', 'Open an experiment': 'Öppna ett experiment', 'Open a dashboard': 'Öppna en instrumentpanel', 'Simulink import': 'Simulink-import', 'Check for updates': 'Sök efter uppdateringar', 'Your car and ECU': 'Din bil och styrenhet', 'RomRaider definition': 'RomRaider-definition',
}  # fmt: skip

DE: dict[str, str] = {
    "File": "Datei", "Edit": "Bearbeiten", "View": "Ansicht", "Simulation": "Simulation", "Analysis": "Analyse",
    "Tools": "Werkzeuge", "Code": "Code", "Help": "Hilfe", "New": "Neu", "Open": "Öffnen",
    "Open Example": "Beispiel öffnen", "New from Template": "Neu aus Vorlage", "Save as Template…": "Als Vorlage speichern…",
    "Open Templates Folder": "Vorlagenordner öffnen", "Open Recent": "Zuletzt geöffnet", "Save": "Speichern",
    "Save As": "Speichern unter", "Quit": "Beenden", "Import Simulink Model": "Simulink-Modell importieren",
    "Import SPICE Netlist": "SPICE-Netzliste importieren", "Export SPICE Netlist": "SPICE-Netzliste exportieren",
    "Export FMU": "FMU exportieren", "Undo": "Rückgängig", "Redo": "Wiederholen", "Cut": "Ausschneiden",
    "Copy": "Kopieren", "Paste": "Einfügen", "Delete": "Löschen", "Duplicate": "Duplizieren",
    "Select All": "Alles auswählen", "Find a Command": "Befehl suchen", "Find Usages": "Verwendungen suchen",
    "Create Subsystem from Selection": "Subsystem aus Auswahl erstellen", "Flip Block": "Block spiegeln",
    "Rotate Block": "Block drehen", "Reset Block Size": "Blockgröße zurücksetzen",
    "Save Subsystem to Library": "Subsystem in Bibliothek speichern", "Auto Layout": "Automatisches Layout",
    "Zoom In": "Vergrößern", "Zoom Out": "Verkleinern", "Fit to Window": "An Fenster anpassen",
    "Up to Parent": "Eine Ebene höher", "Show Data Types": "Datentypen anzeigen",
    "Autosave every": "Automatisch speichern alle",
    "Restore unsaved changes": "Nicht gespeicherte Änderungen wiederherstellen",
    "Restore": "Wiederherstellen", "Discard": "Verwerfen", "Later": "Später",
    "Trace Signal": "Signal verfolgen", "Clear Signal Trace": "Signalverfolgung entfernen",
    "Show Signal Widths": "Signalbreiten anzeigen", "Sample Time Colours": "Farben der Abtastzeiten",
    "Library": "Bibliothek", "Properties": "Eigenschaften", "Diagnostics": "Diagnose",
    "Model Workspace": "Modell-Arbeitsbereich", "Data Dictionary": "Datenwörterbuch", "Test Manager": "Testmanager",
    "Requirements": "Anforderungen", "Console": "Konsole", "Tools in This Window": "Werkzeuge in diesem Fenster",
    "Layouts": "Layouts", "Save Layout": "Layout speichern", "Preferences": "Einstellungen", "Theme": "Design",
    "Follow System": "System folgen", "Light": "Hell", "Dark": "Dunkel", "Run": "Starten", "Stop": "Stopp",
    "Run All Tests": "Alle Tests ausführen", "Data Inspector": "Datenanalyse",
    "Simulation Settings": "Simulationseinstellungen", "Linear Analysis": "Lineare Analyse",
    "Parameter Sweep / Monte Carlo": "Parametervariation / Monte Carlo", "Model Advisor": "Modellprüfung",
    "Calibration": "Applikation", "Record from OBD-II": "Von OBD-II aufzeichnen", "Diagnostics (UDS)": "Diagnose (UDS)",
    "Open Vehicle Log": "Fahrzeuglog öffnen", "Drive Library": "Fahrtenbibliothek", "Drive library": "Fahrtenbibliothek",
    "CAN Monitor": "CAN-Monitor", "CAN Bus Trace": "CAN-Bus-Trace", "Generate C Code": "C-Code erzeugen",
    "Board Project": "Board-Projekt", "Welcome": "Willkommen", "Editor Tour": "Rundgang durch den Editor",
    "Nervus Help": "Nervus-Hilfe", "Search Help": "Hilfe durchsuchen", "Help for Selected Block": "Hilfe zum Block",
    "Check for Updates": "Nach Updates suchen", "What's New": "Neuigkeiten", "Profile Run": "Lauf profilieren", "Interface…": "Schnittstelle…",
    "Copy as Markdown": "Als Markdown kopieren", "Save as Markdown…": "Als Markdown speichern…", "All Releases…": "Alle Versionen…", "Show the Crash Log": "Absturzprotokoll anzeigen",
    "About Nervus": "Über Nervus", "Update Library Links": "Bibliotheksverknüpfungen aktualisieren",
    "Add Component Library": "Komponentenbibliothek hinzufügen", "All examples": "Alle Beispiele",
    "Getting started": "Erste Schritte", "Stop time": "Stoppzeit", "Ready": "Bereit", "untitled": "unbenannt",
    "OK": "OK", "Cancel": "Abbrechen", "Add": "Hinzufügen", "Remove": "Entfernen", "Clear": "Leeren",
    "Load": "Laden", "Connect": "Verbinden", "Scan": "Suchen", "Start": "Start", "Pause": "Pause",
    "Record": "Aufzeichnen", "Read": "Lesen", "Write": "Schreiben", "Settings": "Einstellungen",
    "Export": "Exportieren", "Import": "Importieren", "Report": "Bericht", "Rename": "Umbenennen",
    "Compute": "Berechnen", "All": "Alle", "None": "Keine", "Folder": "Ordner", "Source": "Quelle",
    "Device": "Gerät", "Interface": "Schnittstelle", "Channel": "Kanal", "Bit rate": "Bitrate", "Bitrate": "Bitrate",
    "Address": "Adresse", "Target": "Ziel", "Trigger": "Trigger", "Action": "Aktion", "Result": "Ergebnis",
    "Request": "Anfrage", "Answer": "Antwort", "Progress": "Fortschritt", "Log": "Protokoll",
    "Search Help…": "Hilfe durchsuchen…", "Not connected": "Nicht verbunden", "Suggest": "Vorschlagen",
    "History": "Verlauf", "Plots": "Diagramme", "Plot": "Diagramm", "Arrange": "Anordnen",
    "All in one plot": "Alles in einem Diagramm", "One plot per signal": "Ein Diagramm pro Signal",
    "One plot per unit": "Ein Diagramm pro Einheit", "Against the distance": "Über der Strecke",
    "Scroll: every plot its own height": "Scrollen: jedes Diagramm eigene Höhe",
    "Height of each plot": "Höhe jedes Diagramms", "Fit": "Einpassen", "Zoom box": "Zoomrahmen",
    "Select": "Auswählen", "Show": "Anzeigen", "Units": "Einheiten", "Time of day": "Uhrzeit",
    "Samples": "Messpunkte", "Wheel zoom": "Mausrad-Zoom", "Plot type": "Diagrammtyp", "X–Y": "X–Y",
    "Histogram": "Histogramm", "Spectrum": "Spektrum", "Normalise": "Normieren", "Annotate": "Beschriften",
    "Line": "Linie", "Horizontal line": "Waagrechte Linie", "Vertical line": "Senkrechte Linie", "Zone": "Bereich",
    "Note": "Notiz", "Analyse": "Analysieren", "Cursor": "Cursor", "Cursor B": "Cursor B", "Statistics": "Statistik",
    "Find": "Suchen", "Performance": "Fahrleistung", "Operating map": "Betriebskennfeld", "Map": "Karte",
    "Dashboard": "Armaturenbrett", "Table": "Tabelle", "Video": "Video", "Bookmarks": "Lesezeichen",
    "Project": "Projekt", "Picture": "Bild", "Report (PDF)": "Bericht (PDF)",
    "Visible data as CSV": "Sichtbare Daten als CSV", "Selection as CSV": "Auswahl als CSV",
    "Zoom to the selection": "Auf Auswahl zoomen", "Highlight the selection as a zone": "Auswahl als Bereich markieren",
    "Clear the selection": "Auswahl aufheben", "Select in every plot": "In allen Diagrammen auswählen",
    "Runs": "Läufe", "Signals": "Signale", "Save run": "Lauf speichern",
    "Difference to first run": "Differenz zum ersten Lauf", "Computed signals": "Berechnete Signale",
    "Distance": "Strecke", "Speed": "Geschwindigkeit", "Temperature": "Temperatur", "Consumption": "Verbrauch",
    "Pressure": "Druck", "Volume": "Volumen", "Fuel rate": "Kraftstoffdurchfluss", "Metric": "Metrisch",
    "Bookmark this view": "Diese Ansicht merken", "with the plots": "mit den Diagrammen", "Go to": "Gehe zu",
    "Notes in the plots": "Notizen in den Diagrammen", "PIDs": "PIDs", "Manufacturer PIDs": "Hersteller-PIDs",
    "Car": "Fahrzeug", "duration": "Dauer", "interval": "Intervall", "start when": "Start wenn",
    "stop when": "Stopp wenn", "Slow values less often": "Langsame Werte seltener",
    "Record when connected": "Beim Verbinden aufzeichnen", "Then open in the Data Inspector": "Danach in der Datenanalyse öffnen",
    "Open in Data Inspector": "In Datenanalyse öffnen", "Codes  readiness": "Fehlercodes und Bereitschaft",
    "Codes & readiness": "Fehlercodes und Bereitschaft", "Read codes and readiness": "Fehlercodes und Bereitschaft lesen",
    "Clear codes": "Fehlercodes löschen", "Follow the car": "Dem Fahrzeug folgen", "Full screen": "Vollbild",
    "Sound on alarms": "Ton bei Alarm", "Reset peaks": "Spitzenwerte zurücksetzen", "Serial port": "Serielle Schnittstelle",
    "Change session": "Sitzung wechseln", "Read identification": "Identifikation lesen",
    "Read trouble codes": "Fehlercodes lesen", "Trouble codes": "Fehlercodes", "Snapshot": "Umgebungsdaten",
    "Data and sessions": "Daten und Sitzungen", "Flash": "Flashen", "Routines": "Routinen", "Unlock": "Entsperren",
    "Security level": "Sicherheitsstufe", "Tester": "Tester", "Control": "Ansteuern", "Description": "Beschreibung",
    "Read all described": "Alle beschriebenen lesen", "All ECUs": "Alle Steuergeräte",
    "The last software that worked": "Die letzte funktionierende Software", "A2L file": "A2L-Datei",
    "Seed  key": "Seed und Key", "Seed & key": "Seed und Key", "Allow writes": "Schreiben erlauben",
    "Save data set": "Datensatz speichern", "Load data set": "Datensatz laden", "Experiment": "Experiment",
    "Open experiment": "Experiment öffnen", "Save experiment": "Experiment speichern",
    "Open label list": "Labelliste öffnen", "Save label list": "Labelliste speichern",
    "Automatic calibration": "Automatische Applikation", "Remote control": "Fernsteuerung", "Variant": "Variante",
    "Curves": "Kurven", "Monitor": "Monitor", "Transmit": "Senden", "Trace": "Trace", "Reverse": "Reverse Engineering",
    "Send once": "Einmal senden", "Send periodically": "Periodisch senden", "Listen only": "Nur zuhören",
    "Identifier": "Kennung", "Replay a log": "Log abspielen", "Bit activity": "Bitaktivität",
    "Edit DBC": "DBC bearbeiten", "Save DBC": "DBC speichern", "DBC file": "DBC-Datei", "Save CSV": "CSV speichern",
    "Capture": "Erfassen", "Quiet": "Ruhe", "No capture yet.": "Noch nichts erfasst.",
    "no DBC file: raw frames": "keine DBC-Datei: Rohframes", "no A2L file": "keine A2L-Datei",
    "Reports": "Berichte", "Trend": "Trend", "Language": "Sprache", "CSV numbers": "Zahlen in CSV",
    "Time axis": "Zeitachse", "No requirements yet": "Noch keine Anforderungen", "Run all": "Alle ausführen",
    "Run selected": "Auswahl ausführen", "Coverage report": "Abdeckungsbericht", "Import CSV": "CSV importieren",
    # message boxes and the welcome window
    'Unsaved changes': 'Ungespeicherte Änderungen', 'Open example': 'Beispiel öffnen', 'Open project': 'Projekt öffnen', 'Load result': 'Ergebnis laden', 'Export view': 'Ansicht exportieren', 'Clear trouble codes': 'Fehlercodes löschen', 'Send on the CAN bus': 'Auf dem CAN-Bus senden', 'Seed and key': 'Seed and Key', 'Page': 'Seite', 'Open an experiment': 'Ein Experiment öffnen', 'Open a dashboard': 'Ein Armaturenbrett öffnen', 'Simulink import': 'Simulink-Import', 'Check for updates': 'Nach Updates suchen', 'Your car and ECU': 'Ihr Auto und Steuergerät', 'RomRaider definition': 'RomRaider-Definition',
}  # fmt: skip

TABLES = {"sv": SV, "de": DE}
_ENDINGS = ("…", " ▾", "▾", "...")
_LEADS = ("● ", "↶ ", "↷ ", "+ ", "− ", "■ ")


def translate(text: str, table: dict[str, str]) -> str:
    """*text* in the table's language, or *text* itself if the table does not have it (see the module docs)."""
    if not text or not table:
        return text
    plain = text.replace("&&", "\0").replace("&", "").replace("\0", "&")
    lead = next((p for p in _LEADS if plain.startswith(p)), "")
    stem = plain[len(lead) :]
    end = next((e for e in _ENDINGS if stem.endswith(e) and len(stem) > len(e)), "")
    if end:
        stem = stem[: -len(end)].rstrip() if end != " ▾" else stem[: -len(end)]
    if stem in table:
        return f"{lead}{table[stem]}{end}"
    return table.get(plain, text)


class Translator(QObject):
    """Translates widgets as they appear (see the module docs)."""

    def __init__(self, language: str) -> None:
        super().__init__()
        self.language = language
        self.table = TABLES.get(language, {})
        self.messages = MESSAGES.get(language, {})

    def translated(self, text: str) -> str:
        return translate(text, self.table)

    def widget(self, w: QWidget) -> None:
        if isinstance(w, QMessageBox):
            w.setText(translate_message(w.text(), self.messages))
            if w.informativeText():
                w.setInformativeText(translate_message(w.informativeText(), self.messages))
        if isinstance(w, QMenu):
            w.setTitle(self.translated(w.title()))
            for a in w.actions():
                if a.text():
                    a.setText(self.translated(a.text()))
        elif isinstance(w, QAbstractButton):
            w.setText(self.translated(w.text()))
            if hasattr(w, "defaultAction") and w.defaultAction() is not None:  # a tool button's action
                act = w.defaultAction()
                act.setText(self.translated(act.text()))
        elif isinstance(w, QLabel) and len(w.text()) < 60:
            text = w.text()
            bold = re.fullmatch(r"<b>([^<]*)</b>", text)
            if bold:  # a heading such as <b>Runs</b>
                w.setText(f"<b>{self.translated(bold.group(1))}</b>")
            elif "<" not in text:
                w.setText(self.translated(text))
        elif isinstance(w, QTabWidget):
            for i in range(w.count()):
                w.setTabText(i, self.translated(w.tabText(i)))
        elif isinstance(w, QGroupBox):
            w.setTitle(self.translated(w.title()))
        elif isinstance(w, QDockWidget):
            w.setWindowTitle(self.translated(w.windowTitle()))
        if w.isWindow() and w.windowTitle():
            w.setWindowTitle(self.translated(w.windowTitle()))
        menubar = getattr(w, "menuBar", None)
        if w.isWindow() and callable(menubar):
            try:
                for a in menubar().actions():
                    a.setText(self.translated(a.text()))
            except RuntimeError:
                pass

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.Show, QEvent.Type.Polish) and isinstance(watched, QWidget):
            self.widget(watched)
            if kind == QEvent.Type.Show and watched.isWindow():
                for child in watched.findChildren(QWidget):
                    self.widget(child)
        return False


_installed: list[Translator] = []
_qt: list[QTranslator] = []


def install(settings: QSettings | Any) -> Translator | None:
    """Translate the application into the language chosen in the preferences (none for English)."""
    language = str(settings.value(LANGUAGE_KEY, "en") or "en")
    app = QApplication.instance()
    if language not in TABLES or app is None:
        return None
    translator = Translator(language)
    app.installEventFilter(translator)
    _installed.append(translator)
    qt = QTranslator(app)  # Qt's own texts: the Yes, No and Cancel buttons, the file dialogs
    if qt.load(f"qtbase_{language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt)
        _qt.append(qt)
    return translator


def current_language() -> str:
    """The language the interface is shown in (``en`` when nothing is translated)."""
    return _installed[-1].language if _installed else "en"


def uninstall() -> None:
    """Back to English (for tests): the translators stop translating what appears next."""
    app = QApplication.instance()
    while _installed:
        translator = _installed.pop()
        if app is not None:
            app.removeEventFilter(translator)
    while _qt:
        qt = _qt.pop()
        if app is not None:
            app.removeTranslator(qt)
