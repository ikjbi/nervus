# Erste Schritte

*Aus dem Englischen übersetzt. Der größte Teil der Hilfe ist nur auf Englisch; [die ganze Seite auf Englisch](english:getting_started).*

Nervus beschreibt ein System als **Blockdiagramm**: Die Blöcke sind kleine dynamische Systeme (eine Verstärkung,
ein Integrator, ein PID-Regler), und die Linien zwischen ihnen führen Signale.

Neu hier? **Hilfe ▸ Rundgang durch den Editor** zeigt die Teile des Editors in einer Minute, und **Hilfe ▸
Willkommen** bietet das erste Tutorial an (ein Tempomat, Schritt für Schritt aufgebaut) und die Beispiele für
Einsteiger, jedes mit seinem Tutorial. Wegen Ihres Autos oder eines Steuergeräts gekommen? **Ihr Auto und
Steuergerät** im Willkommensfenster führt direkt zum Aufzeichnen einer Fahrt ([OBD-II](obd.md)), zum Öffnen
eines Fahrtlogs, zum CAN-Monitor und zum [Applikationsfenster](calibration.md).
Die Hilfe durchsuchen Sie im Feld **Search help** oben rechts im Editor: *PID*, *trigger* oder *seed key* eingeben
und Enter drücken: was das Wort bedeutet, kommt zuerst (das **Glossary**: *DBC file*, *J1939* …), dann wo es vorkommt. **Hilfe ▸ Befehl suchen…** (⌘K / Strg+K) führt
jeden Menübefehl über ein paar Buchstaben seines Namens aus oder durchsucht die Hilfe (die letzte Zeile).
**Hilfe ▸ Absturzprotokoll anzeigen** öffnet den Ordner des Absturzprotokolls, für einen Fehlerbericht; **Hilfe ▸
Nach Updates suchen…** fragt PyPI nach der neuesten Version (nur wenn Sie es wählen).
**Ansicht ▸ Einstellungen…** (⌘, / Strg+,) legt Design, Einheiten, Zeitachse und Zahlenformat in CSV-Dateien fest.

**Svenska, Deutsch.** *Einstellungen… ▸ Sprache* zeigt Menüs, Schaltflächen, Reiter, Fenstertitel, die häufigsten
Meldungen und einige Hilfeseiten (diese, [OBD-II](obd.md) und die [Tastenkürzel](shortcuts.md)) auf Schwedisch
oder Deutsch, ab dem nächsten Start. Die übrigen Hilfeseiten und der Inhalt von Dateien bleiben Englisch.

![Die Datenanalyse mit schwedischen Menüs und Schaltflächen](figures/language-swedish.png)

**Ein Fenster oder mehrere.** Die Datenanalyse, die Diagnose, die Applikation und der CAN-Monitor öffnen sich in
eigenen Fenstern. Mit **Ansicht ▸ Werkzeuge in diesem Fenster** werden sie stattdessen zu Reitern im
Hauptfenster: Ziehen Sie einen Reiter an eine andere Seite, neben einen anderen Reiter oder aus dem Fenster
heraus, damit er frei schwebt; einen Reiter zu schließen schließt das Werkzeug. **Ansicht ▸ Layouts ▸ Layout
speichern…** merkt sich die offenen Werkzeuge, angedockt oder nicht, und wo alles liegt, unter einem Namen
("Logs", "Applikation"); wählen Sie den Namen unter **Ansicht ▸ Layouts**, um dorthin zurückzukehren.

![Die Datenanalyse und die Diagnose als Reiter im Hauptfenster](figures/docked-tools.png)

## Das erste Modell in 5 Schritten

1. **Blöcke hinzufügen.** Ziehen Sie einen Block aus der **Bibliothek** (links) auf die Zeichenfläche, oder
   doppelklicken Sie ihn in der Bibliothek. Fügen Sie einen *Step*, eine *Transfer Fcn* und ein *Scope* hinzu.
2. **Verbinden.** Drücken Sie auf den **Ausgang** eines Blocks (das kleine Dreieck rechts) und ziehen Sie zum
   **Eingang** eines anderen Blocks (links). Lassen Sie auf dem Block selbst los, wird er mit seinem ersten
   freien Eingang verbunden.
3. **Parameter einstellen.** Wählen Sie einen Block aus und ändern Sie seine Parameter im Feld **Eigenschaften**
   (rechts). Werte können Ausdrücke wie `2*pi` und `1/0.05` und Matrizen wie `[1 2; 3 4]` sein.
4. **Starten.** Drücken Sie **▶ Starten** (⌘R / Strg+R oder F5). Die Stoppzeit steht in der Werkzeugleiste.
5. **Das Ergebnis ansehen.** Die Scope-Fenster öffnen sich nach dem ersten Lauf. Doppelklicken Sie einen
   Scope-Block, um ihn wieder zu öffnen. Fahren Sie mit der Maus über das Diagramm, um Werte abzulesen.

Die Blocknamen (*Step*, *Gain*, *Scope*) und die Blockreferenz sind englisch, wie in anderen Werkzeugen dieser Art.

## Was Nervus kann

Jede Funktion hat eine Seite in diesem Hilfefenster (die Liste links). Um etwas nachzuschlagen, schreiben Sie in
das **Suchfeld** über der Liste (⌘F / Strg+F); gesucht wird im englischen Text: *CAN*, *trigger*, *seed and key*,
*map*.

| Bereich | Funktionen | Hilfeseite |
|---|---|---|
| Editor | Blockbibliothek, Leitungen, Rückgängig, Kopieren/Einfügen, Kontextmenüs, Blöcke spiegeln, automatisches Layout, Designs | [Using the editor](editor.md), [Tastenkürzel](shortcuts.md) |
| Simulation | kontinuierliche, diskrete und Multiraten-Modelle, Löser, Nulldurchgänge, Stopp- und Prüfblöcke | [Running simulations](simulation.md), [Concepts](concepts.md) |
| Parameter | Modell-Arbeitsbereich, Ausdrücke, Parametersätze (`.nervcal`), Datenwörterbuch | [Workspace and calibrations](workspace.md) |
| Struktur | Subsysteme, Masken, aktivierte/getriggerte Subsysteme, atomare Tasks, Varianten, Komponentenbibliotheken | [Subsystems](subsystems.md), [Component libraries](libraries.md) |
| Logik | der State-Chart-Block mit grafischem Editor | [State machines](statecharts.md) |
| Physikalische Modelle | elektrische, mechanische und hydraulische Netze, SPICE-Netzlisten | [Physical modelling](physical.md) |
| Steuergerätecode | C-Code, A2L-Datei, Festkomma-Datentypen, Software-in-the-Loop, FMI | [C code generation](codegen.md), [Data types and fixed point](datatypes.md) |
| Entwicklungsboards | Boardprojekte (STM32, ESP32), bauen und flashen | [Development boards](boards.md) |
| Test | Testfälle, Signal Builder, Testmanager, Abdeckung, Anforderungen, Modellprüfung | [Test cases and results](testing.md), [Coverage, requirements, Model Advisor](verification.md) |
| Diagramme und Logs | Datenanalyse: mehrere Diagramme, Linien und Zonen, Cursor und Statistik, berechnete Signale, X-Y-Diagramme, Fahrzeuglogs, Projekte | [Data Inspector](data_inspector.md) |
| Analyse | Linearisierung, Arbeitspunkt, Bode, Reserven | [Linear analysis](analysis.md) |
| Fahrzeugnetze | CAN mit DBC-Dateien, Gateways, E2E; OBD-II-Daten und Fehlercodes (USB, Bluetooth, WLAN) | [CAN communication](can.md), [OBD-II](obd.md) |
| Diagnose | Diagnose (UDS): Fehlercodes mit Status, Daten per Identifier, Sitzungen, Flashen von HEX/S-Record; ein simuliertes Steuergerät | [Diagnostics over UDS](uds.md) |
| Applikation | das Applikationsfenster: die A2L-Datei jedes Steuergeräts, XCP auf CAN und Ethernet, DAQ, Werte, Kennlinien und Kennfelder, Referenzseite, Aufzeichnung, Datensätze (DCM, CDF, HEX, S-Records), ein virtuelles Steuergerät | [Measurement and calibration](calibration.md) |
| Simulink-Nutzer | wie Simulinks Namen in Nervus heißen; Import von `.slx`/`.mdl`-Modellen und Stateflow-Diagrammen | [Coming from Simulink](coming_from_simulink.md) |
| Dateien | was in einer `.nervus`-Datei steht | [Model files](model_files.md) |

## Wie es weitergeht

- **[Using the editor](editor.md)**: auswählen, verschieben, kopieren und rückgängig machen.
- **[Running simulations](simulation.md)**: Löser, Abtastzeiten und was zu tun ist, wenn etwas schiefgeht.
- **[Block reference](block_reference.md)**: jeder Block, seine Gleichung und seine Parameter (der letzte Abschnitt
  in der Liste links). Wählen Sie einen Block aus und drücken Sie **F1**, um zu seiner Seite zu springen.
- **[Tutorials](tutorials.md)**: eines für jeden Bereich oben, vom ersten Modell bis zur Analyse einer Fahrt, der
  Applikation eines Steuergeräts und dem Lesen seiner Fehlercodes.

Fertige Beispielmodelle werden mit Nervus geliefert: **Datei ▸ Beispiel öffnen** listet das Modell jedes Tutorials
nach Thema, und *All examples…* öffnet den Ordner. Um die Beispiel*skripte* auszuführen und zu ändern, kopieren Sie
sie in einen eigenen Ordner: `nervus --copy-examples ~/nervus-examples`. Die Liste aller Beispiele steht
[auf Englisch](english:getting_started).
