# Kom igång

*Översatt från engelska. Det mesta av hjälpen finns bara på engelska; [hela sidan på engelska](english:getting_started).*

Nervus beskriver ett system som ett **blockdiagram**: blocken är små dynamiska system (en förstärkning, en
integrator, en PID-regulator), och linjerna mellan dem bär signaler.

Ny här? **Hjälp ▸ Rundtur i editorn** visar editorns delar på en minut, och **Hjälp ▸ Välkommen** erbjuder den
första övningen (en farthållare, byggd steg för steg) och nybörjarexemplen, vart och ett med sin övning.
Kom du för din bil eller en styrenhet? Välkomstfönstrets **Din bil och styrenhet** går direkt till att spela in
en körning ([OBD-II](obd.md)), öppna en körlogg, CAN-monitorn och [kalibreringsfönstret](calibration.md).
**Hjälp ▸ Hitta ett kommando…** (⌘K / Ctrl+K) kör vilket menykommando som helst med några bokstäver av dess namn.
**Hjälp ▸ Visa kraschloggen** öppnar mappen med kraschloggen, för en felrapport; **Hjälp ▸ Sök efter
uppdateringar…** frågar PyPI efter den senaste versionen (bara när du väljer det).
**Visa ▸ Inställningar…** (⌘, / Ctrl+,) ställer in tema, enheter, tidsaxel och talformat i CSV-filer.

**Svenska, Deutsch.** *Inställningar… ▸ Språk* visar menyer, knappar, flikar, fönsterrubriker, de vanligaste
meddelandena och några hjälpsidor (den här, [OBD-II](obd.md) och [kortkommandona](shortcuts.md)) på svenska
eller tyska, från nästa start. Övriga hjälpsidor och filernas innehåll är på engelska.

![Dataanalysen med svenska menyer och knappar](figures/language-swedish.png)

**Ett fönster eller flera.** Dataanalysen, Diagnostik, Kalibrering och CAN-monitorn öppnas i egna fönster. Kryssa
i **Visa ▸ Verktygen i det här fönstret** för att få dem som flikar i huvudfönstret i stället: dra en flik till en
annan sida, bredvid en annan flik, eller ut ur fönstret så att den flyter fritt; att stänga en flik stänger
verktyget. **Visa ▸ Layouter ▸ Spara layout…** sparar de öppna verktygen, dockade eller inte, och var allt
ligger, under ett namn ("Loggar", "Kalibrering"); välj namnet i **Visa ▸ Layouter** för att gå tillbaka dit.

![Dataanalysen och Diagnostik som flikar i huvudfönstret](figures/docked-tools.png)

## Bygg din första modell i 5 steg

1. **Lägg till block.** Dra ett block från **Bibliotek** (till vänster) till ritytan, eller dubbelklicka på det
   i biblioteket. Lägg till ett *Step*, ett *Transfer Fcn* och ett *Scope*.
2. **Koppla ihop dem.** Tryck på ett blocks **utgång** (den lilla triangeln på högra sidan) och dra till ett
   annat blocks **ingång** (vänster sida). Släpper du på själva blocket kopplas det till dess första lediga
   ingång.
3. **Ställ in parametrar.** Markera ett block och ändra dess parametrar i panelen **Egenskaper** (till höger).
   Värden kan vara uttryck som `2*pi` och `1/0.05` och matriser som `[1 2; 3 4]`.
4. **Kör.** Tryck **▶ Kör** (⌘R / Ctrl+R eller F5). Stopptiden står i verktygsfältet.
5. **Titta på resultatet.** Scope-fönstren öppnas efter första körningen. Dubbelklicka på ett Scope-block för att
   öppna det igen. Håll muspekaren över diagrammet för att läsa av värden.

Blocknamnen (*Step*, *Gain*, *Scope*) och blockreferensen är på engelska, som i andra verktyg av det här slaget.

## Vad Nervus kan

Sök i hjälpen från rutan **Search help** längst upp till höger i editorn: skriv *PID*, *trigger* eller *seed key*
och tryck Enter: vad ordet betyder kommer först (**Glossary**, ordlistan: *DBC file*, *J1939* …), sedan var det används. Varje funktion har en sida i det här hjälpfönstret (listan till vänster). Skriv i **sökfältet** ovanför listan
för att slå upp något (⌘F / Ctrl+F); sökningen gäller den engelska texten: *CAN*, *trigger*, *seed and key*, *map*.

| Område | Funktioner | Hjälpsida |
|---|---|---|
| Editor | blockbibliotek, ledningar, ångra, kopiera/klistra in, högerklicksmenyer, vända block, automatisk layout, teman | [Using the editor](editor.md), [Kortkommandon](shortcuts.md) |
| Simulering | kontinuerliga, diskreta och flerfrekventa modeller, lösare, nollgenomgångar, stopp- och kontrollblock | [Running simulations](simulation.md), [Concepts](concepts.md) |
| Parametrar | modellens arbetsyta, uttryck, parameteruppsättningar (`.nervcal`), dataordlista | [Workspace and calibrations](workspace.md) |
| Struktur | delsystem, masker, aktiverade/triggade delsystem, atomära uppgifter, varianter, komponentbibliotek | [Subsystems](subsystems.md), [Component libraries](libraries.md) |
| Logik | State Chart-blocket med en grafisk editor | [State machines](statecharts.md) |
| Fysikaliska modeller | elektriska, mekaniska och hydrauliska nät, SPICE-nätlistor | [Physical modelling](physical.md) |
| Styrenhetskod | C-kod, A2L-fil, fixpunktstyper, software-in-the-loop, FMI | [C code generation](codegen.md), [Data types and fixed point](datatypes.md) |
| Utvecklingskort | kortprojekt (STM32, ESP32), bygga och flasha | [Development boards](boards.md) |
| Test | testfall, Signal Builder, testhanteraren, täckning, krav, modellgranskaren | [Test cases and results](testing.md), [Coverage, requirements, Model Advisor](verification.md) |
| Diagram och loggar | Dataanalysen: flera diagram, linjer och zoner, markörer och statistik, beräknade signaler, x-y-diagram, fordonsloggar, projekt | [Data Inspector](data_inspector.md) |
| Analys | linjärisering, jämviktspunkt, Bode, marginaler | [Linear analysis](analysis.md) |
| Fordonsnät | CAN med DBC-filer, gateways, E2E; OBD-II-data och felkoder (USB, Bluetooth, WiFi) | [CAN communication](can.md), [OBD-II](obd.md) |
| Diagnostik | Diagnostik (UDS): felkoder med status, data per identifierare, sessioner, flashning av HEX/S-record; en simulerad styrenhet | [Diagnostics over UDS](uds.md) |
| Kalibrering | kalibreringsfönstret: valfri styrenhets A2L-fil, XCP på CAN och Ethernet, DAQ, värden, kurvor och kartor, referenssida, inspelning, datauppsättningar (DCM, CDF, HEX, S-records), en virtuell styrenhet | [Measurement and calibration](calibration.md) |
| Simulink-användare | hur Simulinks namn motsvaras i Nervus; import av `.slx`/`.mdl`-modeller och Stateflow-diagram | [Coming from Simulink](coming_from_simulink.md) |
| Filer | vad som sparas i en `.nervus`-fil | [Model files](model_files.md) |

## Vart härnäst

- **[Using the editor](editor.md)**: markera, flytta, kopiera och ångra.
- **[Running simulations](simulation.md)**: lösare, samplingstider och vad man gör när något går fel.
- **[Block reference](block_reference.md)**: varje block, dess ekvation och parametrar (sista avsnittet i listan
  till vänster). Markera ett block och tryck **F1** för att gå till dess sida.
- **[Tutorials](tutorials.md)**: en övning för varje område ovan, från din första modell till att analysera en
  körning, kalibrera en styrenhet och läsa dess felkoder.

Färdiga exempelmodeller följer med Nervus: **Arkiv ▸ Öppna exempel** listar varje övnings modell efter ämne, och
*All examples…* öppnar mappen. Kopiera exempel*skripten* till en egen mapp för att köra och ändra dem:
`nervus --copy-examples ~/nervus-examples`. Listan över alla exempel finns [på engelska](english:getting_started).
