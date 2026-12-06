# OBD-II: Daten aus einem Auto lesen

*Aus dem Englischen übersetzt. Die Abschnitte für Programmierer (Kommandozeile, Python, eigene Modelle, ein
simuliertes Auto, OBD direkt auf CAN) stehen [auf Englisch](english:obd).*

Jeder Benziner seit 2001 (EU) / 1996 (USA) und jeder Diesel seit 2004 hat eine **OBD-II**-Diagnosebuchse, meist
unter dem Armaturenbrett nahe der Lenksäule. Mit einem **ELM327**-Adapter (USB, Bluetooth, Bluetooth LE oder WLAN)
liest Nervus die Standardwerte, die SAE J1979 als *Mode-01-PIDs* festlegt: Motordrehzahl, Geschwindigkeit,
Temperaturen, Luftmasse, Drosselklappenstellung, Kraftstofftrimm und mehr.

Damit können Sie:

- eine echte Fahrt aufzeichnen und in der **Datenanalyse** mit Ihrem Modell vergleichen, oder ein Log einer
  Scanner-App oder eines CAN-Loggers öffnen ([unten](#logs-von-scanner-apps-und-can-loggern));
- die Aufzeichnung als Eingang eines **Testfalls** abspielen (zum Beispiel die echte Drehzahl und Gasstellung in
  Ihren Leerlaufregler);
- prüfen, ob Ihr Streckenmodell sich wie Ihr Auto verhält.

**Lesen:** Die Aufzeichnung sendet nur lesende Standardanfragen (Mode 01, 02, 03, 07, 09 und 0A). Fehlercodes werden
nur mit der Schaltfläche *Fehlercodes löschen…* gelöscht, nach einer Warnung (siehe unten). Nervus schreibt von hier
aus nie in die Steuergeräte des Autos und programmiert sie nie um.

## Woher die Werte kommen: fragen und zuhören

Es gibt drei Wege, Werte aus einem Auto zu bekommen:

1. **Standardwerte (OBD-II):** der Rekorder *fragt* das Motorsteuergerät nach einer Nummer (`01 0C`) und bekommt
   eine Antwort. Das Gesetz definiert etwa 150 davon (Drehzahl, Ladedruck, Raildruck, Abgas- und DPF-Temperaturen,
   Moment …). Nervus kennt alle; nach **Connect** werden die gezeigt, die Ihr Auto meldet.
2. **Die eigenen Werte des Herstellers:** ebenfalls *Fragen*, mit den Nummern des Herstellers (`22 1310`): Gang,
   Öltemperatur, Ruß im DPF … Jemand muss sie herausfinden (geteilte Listen, einer anderen App zusehen, oder
   probieren und testen). Sie stehen in einer PID-Datei (`.nervpid`, **Manufacturer PIDs…**).
3. **Mitlesen (Sniffing):** *zuhören*, was die Steuergeräte untereinander ständig sagen: Bremse, Lenkwinkel,
   Raddrehzahlen … Was was ist, findet man heraus, indem man im Auto etwas tut und zusieht, was sich ändert.
   Gespeichert in einer DBC-Datei (CAN Monitor, siehe das Tutorial *Sniffing a car's CAN bus*).

Fragen ist wie an einer Rezeption fragen: Antworten gibt es nur auf Fragen, die man zu stellen weiß. Zuhören ist
wie die Gespräche im Flur zu hören. Ein **Fahrzeugprofil** (`.nervcar`) hält beides: die Fragen
(die PIDs des Herstellers) und das Zuhören (die CAN-Nachrichten).

Der **PID-Finder** (*Car profile ▾ ▸ Find manufacturer PIDs…*) findet die Werte des Herstellers nur mit Ihrem Adapter: er fragt das Steuergerät nach Kennungen (nur Leseanfragen), liest sie während einer Fahrt neben den Standardwerten und vergleicht. Ein **Fahrzeugprofil** (`.nervcar`) hält PIDs, CAN-Nachrichten und die Daten des Autos in einer Datei.

## Den Adapter verbinden

ELM327-Adapter verbinden sich auf eine von vier Arten mit dem Rechner. Die Verpackung oder die App-Store-Seite sagt,
welche:

| Adapter | Wie er sich verbindet | In Nervus |
|---|---|---|
| **USB** | ein Kabel; er erscheint als serielle Schnittstelle | *ELM327: USB or Bluetooth (serial port)* |
| **Bluetooth** (klassisch, "SPP"; meist für Android und Windows verkauft) | in den Bluetooth-Einstellungen des Systems koppeln (PIN oft `1234` oder `0000`); dann erscheint er als serielle Schnittstelle | ebenso: `/dev/cu.OBDII` (macOS), `COM5` (Windows), `/dev/rfcomm0` (Linux) |
| **Bluetooth LE** (Low Energy; Adapter für iPhones, etwa vLinker MC+ für iOS, OBDLink CX, Veepeak BLE+) | kein Koppeln und keine serielle Schnittstelle: Nervus findet ihn mit einer Suche | *ELM327: Bluetooth LE*, **Suchen**, auswählen |
| **WLAN** | der Adapter ist ein kleines WLAN: verbinden Sie sich damit, dann mit seiner Adresse | *ELM327: WiFi*, Adresse `192.168.0.10:35000` (die übliche) |

**Bluetooth oder Bluetooth LE?** Beides ist Bluetooth-Funk, aber sie sprechen verschieden. Klassisches Bluetooth
ahmt ein serielles Kabel nach; Bluetooth LE (das iPhones verwenden, weil sie klassisches serielles Bluetooth nicht
erlauben) sendet kleine Pakete an benannte "Characteristics". Funktioniert der Adapter mit einer iPhone-App, ist er
sehr wahrscheinlich Bluetooth LE. Eine *Suche* findet nur Bluetooth-LE-Adapter; ein klassischer erscheint dort
nicht, sondern nach dem Koppeln in der Liste der seriellen Schnittstellen.

![Werkzeuge ▸ Von OBD-II aufzeichnen mit einem Bluetooth-LE-Adapter, den eine Suche gefunden hat](figures/obd-connect.png)

Vor dem Verbinden: Adapter einstecken, Zündung einschalten und **die Handy-App schließen** (oder Bluetooth am
Handy ausschalten): Ein Adapter spricht nur mit einem Gerät gleichzeitig. Auf macOS fragt die erste Suche, ob
Nervus Bluetooth verwenden darf. Aus einem Terminal gestartet (`uv run nervus`) kann es nicht fragen: Terminal,
Warp und die Terminals der meisten Editoren können kein Bluetooth bekommen, also beendet macOS die Suche. Führen
Sie einmal `uv run nervus --mac-app` aus und starten Sie Nervus mit der App, die es anlegt
(~/Applications/Nervus.app): Sie fragt selbst nach Bluetooth und startet den Code Ihres Checkouts. Solange der Rechner im WLAN eines Adapters ist, hat
er meist kein Internet.

Die eigenständigen Nervus-Programme enthalten alles Nötige. Aus einem Quellcode-Checkout wird es mit
`uv sync --all-extras` installiert (pyserial für serielle Schnittstellen, bleak für Bluetooth LE).

Welchen Adapter Sie kaufen sollten und was mit einem Mac funktioniert, steht auf der Seite *Hardware* in der
Dokumentation auf GitHub.

## Einen Adapter prüfen

Vor einer Fahrt können Sie den Adapter mit dem Auto prüfen (Zündung an): `python -m nervus.hwcheck obd`. Es
verbindet sich, fragt den Adapter, was er ist, und das Auto, welche PIDs es hat, misst, wie schnell sie beantwortet
werden, zählt die Fehlercodes, liest die FIN und probiert Ihre Hersteller-PIDs. Jeder Schritt sagt, ob er geklappt
hat, und ein Bericht (`hwcheck-<Datum>.md`) wird geschrieben. Er lässt die FIN und die Fehlercodes selbst weg, kann
also so wie er ist einem Fehlerbericht beigelegt werden. Es werden nur Leseanfragen gesendet.

## Im Editor aufzeichnen

**Werkzeuge ▸ Von OBD-II aufzeichnen…** zeichnet mit laufenden Diagrammen auf. Wählen Sie die Quelle: einen
**ELM327**-Adapter (über seine serielle Schnittstelle, eine Bluetooth-LE-Suche oder seine WLAN-Adresse, siehe
[oben](#den-adapter-verbinden)), eine **CAN-Schnittstelle** (python-can: SocketCAN, PEAK, Kvaser, Vector, ...) oder
ein **simuliertes Steuergerät** (ein Modell mit einem OBD-Responder-Block, das in Nervus läuft). Drücken Sie
**Verbinden**: PIDs, die das Auto nicht hat, werden grau. Haken Sie die PIDs an, stellen Sie eine Dauer ein (oder
zeichnen Sie bis **Stopp** auf) und ein Intervall, und drücken Sie **Aufzeichnen**. Jede PID bekommt während der
Aufzeichnung ihr eigenes Diagramm. Danach schreibt **Speichern…** eine `.nervres`- oder `.csv`-Datei, und **In
Datenanalyse öffnen** fügt die Fahrt dort hinzu, zum Vergleich mit einer Simulation.

Der Reiter **Armaturenbrett** zeigt die Werte als Zeiger, Balken, Zahlen, Lampen und Texte, mit Warn- und
Alarmgrenzen, und die Zeile **Trigger** zeichnet nur auf, was Sie wollen: von `throttle > 90` bis
`throttle < 20`, mit den Sekunden davor. Siehe [Dashboards and recording triggers](dashboard.md).

**Schnelle und langsame Werte.** *Langsame Werte seltener* (anfangs an) liest die Temperaturen, den Tankinhalt, die
Bordspannung und die Zeit seit dem Start nur bei jedem zehnten Durchlauf, damit Drehzahl, Geschwindigkeit und
Gasstellung mehrfach so oft gelesen werden. Am Ende der Aufzeichnung sagt die Statuszeile, wie oft jeder Wert
gelesen wurde. In der Datenanalyse zeigt *Samples*, wo jeder Wert wirklich gelesen wurde.

**OBDLink-Adapter.** Nervus fragt den Adapter, was er ist. Ein OBDLink (sein STN-Chip antwortet auf `STI`) erfährt,
auf wie viele Antworten er warten soll, wenn nur ein Steuergerät antwortet (`010C1`): Er antwortet, sobald das
Motorsteuergerät geantwortet hat, statt auf andere zu warten, die nie kommen, und jede Anfrage wird schneller.
Jeder Adapter wird auf adaptives Timing gestellt (`AT AT2`). Als CAN-Mithörer verwendet ein OBDLink seinen eigenen
Monitor (`STMA`), der auch bei einem volleren Bus mithält.

**Von selbst.** *Beim Verbinden aufzeichnen* startet die Aufzeichnung, sobald das Auto antwortet (mit den
angehakten PIDs und dem Trigger), und *Danach in der Datenanalyse öffnen* fügt sie dort hinzu, wenn sie stoppt;
beides bleibt für das nächste Mal.

**Eine Route für Aufzeichnungen.** Ein Laptop hat kein GPS. Geben Sie der Aufzeichnung eines unter **GPS**: einen
USB-GPS-Empfänger (seine serielle Schnittstelle, etwa `/dev/cu.usbmodem1101` oder `COM4`), oder eine Handy-App, die
NMEA über das Netz sendet (etwa *GPS2IP* auf einem iPhone oder *Share GPS* auf Android: Handy und Laptop ins
gleiche Netz, den TCP-Server der App starten und `tcp:<Adresse des Handys>:<Port>` eintragen). Die Aufzeichnung
bekommt dann *Latitude*, *Longitude* und *Speed (GPS)*, der Reiter **Karte** zeigt die Route während der Fahrt (und
folgt dem Fahrzeug; *Dem Fahrzeug folgen* abhaken, um sich umzusehen), und die Karte der Datenanalyse zeigt die
Fahrt danach.

**Nichts geht verloren.** Jede Aufzeichnung wird außerdem Wert für Wert in eine CSV-Datei in
`Documents/Nervus/recordings` geschrieben (die Statuszeile nennt sie), so dass ein Absturz oder ein leerer Akku im
Adapter die Fahrt nicht kostet. Reißt die Verbindung während der Fahrt ab (außer Bluetooth-Reichweite, der Adapter
startete neu), verbindet Nervus sich bis zu einer Minute lang neu und zeichnet weiter auf, mit einer Lücke; die
Statuszeile sagt es.

**Das Fahrzeug.** *Fahrzeug…* (unter der PID-Liste) merkt sich Kraftstoff, Hubraum, Masse, Tank und
Kraftstoffpreis. Meldet das Auto keinen Kraftstoffverbrauch (PID 5E; viele Benziner nicht), bekommt die Aufzeichnung
einen geschätzten **fuel_rate_est** (L/h) aus der Luftmasse (MAF), oder ohne Luftmassenmesser aus Saugrohrdruck,
Drehzahl und Ansauglufttemperatur mit dem Hubraum: Benzin verbrennt 14,7 g Luft je g Kraftstoff. Die Karte der
Datenanalyse zeigt dann den verbrauchten Kraftstoff und, mit einem Preis, seine Kosten. Ein Diesel läuft
unterschiedlich mager, dafür braucht es den Verbrauch vom Auto. Mit aufgezeichneter Geschwindigkeit bekommt die Aufzeichnung auch **wheel_power_est**
(kW): die Leistung an den Rädern aus Beschleunigung, Masse, Luftwiderstandsfläche (Cd × Stirnfläche) und
Rollwiderstand unter *Fahrzeug…*; auf ebener Straße auf etwa 10 % genau, gut zum Vergleich von Fahrten desselben
Autos.

## Fehlercodes und Bereitschaft

Der Reiter **Fehlercodes und Bereitschaft** der Aufzeichnung liest mit einem Klick:

- ob das Auto **bereit für die Abgasuntersuchung** ist: die Warnlampe (MIL) und jeden Abgas-Monitor des Motors
  (Katalysator, Tankentlüftung, Lambdasonden, AGR, … bei einem Benziner; Partikelfilter, NOx und Ladedruck bei einem
  Diesel), abgeschlossen oder nicht seit dem letzten Löschen der Codes. Ein nicht abgeschlossener Monitor braucht
  mehr Fahrt (oft ein Kaltstart, eine gleichmäßige Autobahnstrecke und ein Halt), zum Beispiel nach einem
  Batteriewechsel;
- die **Fehlercodes**, gespeichert, anstehend und permanent, jeder mit seiner Bedeutung (*P0302: Cylinder 2
  misfire detected*; Herstellercodes werden als solche genannt);
- den **Freeze Frame**: Drehzahl, Last, Temperaturen, Kraftstofftrimm und Geschwindigkeit, als der Code gesetzt
  wurde, und welcher Code ihn gesetzt hat;
- die FIN.

Mit eingeschalteten Headern im Adapter fragt Nervus auch, **welche Steuergeräte antworten** (der Motor auf 7E8, das
Getriebe auf 7E9, ein Hybridsystem …), und listet die Codes jedes einzelnen. Die **Testergebnisse** des Autos
(Mode 06, CAN-Fahrzeuge) kommen zuletzt: jeder Test, den der Motor gefahren hat, sein Wert und seine Grenzen und ob
er bestanden wurde, die nicht bestandenen zuerst, mit den **Zündaussetzern je Zylinder** (die letzte Fahrt und der
Mittelwert der letzten zehn). Fahrzeuge vor CAN (etwa 1996–2007) liefern stattdessen ihre **Lambdasondentests**
(Mode 05): die Schwellspannungen und Umschaltzeiten jeder Sonde; eine, die schnell umschaltet (deutlich unter einer
Zehntelsekunde), ist gesund.

**Bericht (PDF)…** speichert alles, zum Beispiel vor einem Gebrauchtwagenkauf oder der Hauptuntersuchung.
**Fehlercodes löschen…** (Mode 04) löscht die gespeicherten und anstehenden Codes und den Freeze Frame, nach einer
Warnung: Es setzt auch die Bereitschafts-Monitore zurück, so dass das Auto *nicht bereit* für eine Untersuchung ist,
bis es wieder genug gefahren wurde (oft mehrere Tage). Löschen Sie nach einer Reparatur, nicht vor einer
Untersuchung.

![Fehlercodes und Bereitschaft eines simulierten Autos mit Zündaussetzern auf Zylinder 2](figures/obd-codes.png)

| Art | OBD-Mode | Bedeutung |
|---|---|---|
| gespeichert | 03 | bestätigte Fehler; sie schalten die Motorkontrollleuchte (MIL) ein |
| anstehend | 07 | im aktuellen oder letzten Fahrzyklus gesehen, noch nicht bestätigt |
| permanent | 0A | bleiben, bis das Steuergerät selbst sieht, dass der Fehler weg ist; ein Werkzeug kann sie nicht löschen |
| Freeze Frame | 02 | eine Momentaufnahme der Werte, als der erste Code gespeichert wurde |

Ein Code wie **P0133** liest sich so: Der Buchstabe ist das System (**P**: Antrieb, **C**: Fahrwerk, **B**:
Karosserie, **U**: Netzwerk), die erste Ziffer 0/2 bedeutet einen allgemeinen SAE-Code (1/3 herstellerspezifisch),
dann das Teilsystem (1 = Luft/Kraftstoff, 3 = Zündung/Aussetzer, 4 = Abgas, ...) und die Fehlernummer. Nervus kennt
die Beschreibungen häufiger allgemeiner Codes; andere stehen in der SAE-J2012-Liste oder den Werkstattunterlagen.

## Hersteller-PIDs

Die Standard-PIDs enden bei dem, was das Abgasrecht verlangt. Der Gang, die Öltemperatur, der Ladezustand der
Batterie, der Ruß im Partikelfilter und vieles mehr stehen nur in den eigenen Daten der Hersteller, gelesen mit
**Mode 22** (*read data by identifier*: `22 1310`) oder **Mode 21** (ältere Fahrzeuge), oft von einem bestimmten
Steuergerät: dem Getriebe auf `7E1` statt dem Motor auf `7E0`. Apps wie Torque und Car Scanner beschreiben sie
durch die Anfrage, das Steuergerät und eine Formel über die Bytes der Antwort, und Nervus ebenso.

**Hersteller-PIDs…** (unter der PID-Liste) öffnet den Editor: eine Zeile je Wert.

| Spalte | Beispiel | Bedeutung |
|---|---|---|
| Name | `oil_temp` | der Name des Signals in der Aufzeichnung (und in Trigger-Bedingungen) |
| Request | `22 1310` | Mode und Identifier, hexadezimal |
| ECU (header) | `7E0` | der CAN-Identifier, an den die Anfrage geht; leer: jedes abgasrelevante Steuergerät (7DF) |
| Formula | `A-40`, `(A*256+B)/10`, `signed(A)`, `{A:7}` | der Wert aus den Datenbytes der Antwort `A`, `B`, `C`, … |
| Unit, Min, Max | `°C`, `-40`, `160` | für die Diagramme und das Armaturenbrett |

**Importieren…** liest eine Torque-PID-Datei (`.csv`, wie Torque sie exportiert und viele geteilte Listen sind) oder
eine Nervus-PID-Liste (`.nervpid`); **Exportieren…** schreibt beide. **Test** liest die ausgewählte Zeile einmal vom
verbundenen Auto: *no answer* heißt, das Steuergerät hat diesen Identifier nicht, oder der Header ist falsch. Die
PIDs stehen nach den Standard-PIDs (in der Akzentfarbe), werden wie diese angehakt und aufgezeichnet und für das
nächste Mal gemerkt. Eine Formel wird nie als Code ausgeführt: Nur Zahlen, die Bytenamen, Arithmetik, Vergleiche und
die Funktionen `signed`, `signed16`, `bit`, `abs`, `min`, `max` und `round` sind erlaubt.

![Der Editor für Hersteller-PIDs: Öltemperatur vom Motor und Gang vom Getriebe, gegen ein simuliertes Auto getestet](figures/obd-pids.png)

Die Identifier und Formeln sind für jede Marke anders, oft für jedes Modelljahr: Sie stammen aus Foren, den
geteilten Listen der Apps oder der Dokumentation des Herstellers. Vergleichen Sie einen Wert mit dem, was das Auto
selbst anzeigt (die Öltemperaturanzeige, die Ganganzeige), bevor Sie ihm trauen. Sie zu lesen ist eine Leseanfrage
wie bei den Standard-PIDs; Nervus sendet keine schreibenden oder codierenden Anfragen.

## Logs von Scanner-Apps und CAN-Loggern

Schon ein Log? **Werkzeuge ▸ Fahrzeuglog öffnen…** (oder *Load…* in der Datenanalyse) öffnet es als Lauf in der
Datenanalyse, neben Ihren Simulationen. Nervus liest:

| Log | Von | So sieht es aus |
|---|---|---|
| CSV, eine Spalte je Wert | Torque, OBD Fusion, OBDLink, FORScan, ScanMaster, Nervus' eigener Export, die meisten Logger | `Device Time,Engine RPM(rpm),Speed (OBD)(km/h)` |
| CSV, eine Zeile je Wert | Car Scanner (CSV #1, vertikal: der beste seiner Exporte) | `"SECONDS";"PID";"VALUE";"UNITS"` |
| CSV, eine Spalte je Wert | Car Scanner (CSV #2 und #3, horizontal) | `time,"Motor RPM (rpm)","Kylvätsketemperatur (℃)"` |
| CAN-Log mit DBC-Datei | CAN-Logger, CANalyzer, PCAN-View, SavvyCAN, candump; Lkw (J1939) | `.asc`, `.blf`, `.trc`, `.log` |
| CAN-Log ohne DBC-Datei | ein CAN-Log eines Diagnosegeräts, das mit dem Auto spricht | die OBD-II-Antworten (0x7E8 bis 0x7EF) |

Bei CSV-Dateien findet Nervus die Kopfzeile (Zeilen darüber, etwa der Fahrzeugname, werden übersprungen), das
Trennzeichen (`,`, `;` oder Tabulator), ein Dezimalkomma und die Einheit im Spaltennamen (`Engine RPM(rpm)` oder
`Fuel rate [l/h]` wird der Wert *Engine RPM* in rpm). Die Zeitspalte ist die erste namens *time*, *seconds*,
*timestamp* und ähnlich, in Sekunden (Millisekunden, wenn Name oder Einheit *ms* sagt) oder als Datum und Uhrzeit,
ab der ersten Zeile gezählt. Leere Zellen und `-` (ein Wert, der dieses Mal nicht gelesen wurde) werden aus den
Werten daneben aufgefüllt; Textspalten werden weggelassen.

Bei einem CAN-Log fragt Nervus nach einer **DBC-Datei** und dekodiert jedes Signal jeder Botschaft darin. Die
J1939-Botschaften eines Lkw werden über ihre Parametergruppe zugeordnet, gleich welches Steuergerät sie sendet, so
dass eine J1939-DBC-Datei zu jedem Lkw passt. Brechen Sie die Frage nach der DBC-Datei ab, um nur die
OBD-II-Antworten im Log zu dekodieren, mit den PIDs, die Nervus kennt.

![Das Log einer Scanner-App (examples/data/obd_scanner_log.csv) in der Datenanalyse](figures/vehicle-log.png)

## Wie eine PID dekodiert wird

Der Adapter sendet eine Anfrage wie `010C` (Mode 01, PID 0x0C = Motordrehzahl). Das Auto antwortet mit
`41 0C A B`, wobei *A* und *B* Datenbytes sind. Jede PID hat eine Formel, zum Beispiel:

$$ n_{\text{Motor}} = \frac{256\,A + B}{4}\ \text{rpm}, \qquad T_{\text{Kühlmittel}} = A - 40\ \text{°C} $$

Nicht jedes Auto hat jede PID; Nervus fragt das Auto beim Verbinden, welche es hat. Über einen ELM327 dauert jede
PID etwa 30–100 ms, vier PIDs ergeben also einige Werte pro Sekunde; ein OBDLink, mehrere PIDs pro Anfrage oder eine
CAN-Schnittstelle sind schneller.

Eine PID mit mehreren Werten (Ladedruck, Abgastemperaturen …) beginnt mit einem Byte, das sagt, welche Sensoren das
Auto hat; ein Wert ohne gesetztes Bit bleibt leer. Manche Autos, darunter Kia und Hyundai, antworten kürzer als der
Standard: nur mit den vorhandenen Sensoren. Nervus liest beides und fragt solche PIDs einzeln ab. Sieht ein Wert
trotzdem falsch aus: verbinden, dann **Car profile ▾ ▸ Copy the car's answers**, das die Antworten des Autos als Text
kopiert (nur Live-Werte: keine VIN).

Viele Autos melden auch Sensor-PIDs, die sie nicht haben, und antworten nur `00`; **Connect** fragt jede einmal ab und blendet die leeren Werte aus.

**iPhone als GPS:** den Laptop mit dem persönlichen Hotspot des iPhones verbinden, die App GPS2IP starten (TCP, Port 11123, *Operate in background*) und unter **GPS** `hotspot` eintragen. Bricht die Verbindung ab, verbindet Nervus sich von selbst neu.
Auf einem Mac: meldet **Test** *No route to host*, die App, die Nervus ausführt (Terminal …), unter Systemeinstellungen ▸ Datenschutz & Sicherheit ▸ Lokales Netzwerk erlauben.
