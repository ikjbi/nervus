# OBD-II: läs data från en bil

*Översatt från engelska. Avsnitten för programmerare (kommandoraden, Python, egna modeller, en simulerad bil, OBD
direkt på CAN) finns [på engelska](english:obd).*

Varje bensinbil sedan 2001 (EU) / 1996 (USA), och varje dieselbil sedan 2004, har ett **OBD-II**-uttag för
diagnos, oftast under instrumentbrädan nära rattstången. Med en **ELM327**-adapter (USB, Bluetooth, Bluetooth LE
eller WiFi) läser Nervus de standardvärden som SAE J1979 kallar *mode 01 PIDs*: motorvarvtal, hastighet,
temperaturer, luftflöde, gasspjällsläge, bränsletrimmar med mera.

Använd det för att:

- spela in en riktig körning och jämföra den med din modell i **Dataanalysen**, eller öppna en logg från en
  scanner-app eller en CAN-loggare ([nedan](#loggar-från-scanner-appar-och-can-loggare));
- spela upp inspelningen som indata till ett **testfall** (till exempel bilens varvtal och gaspådrag in i din
  tomgångsregulator);
- kontrollera att din modell beter sig som din bil.

**Läsning:** Inspelningen skickar bara standardförfrågningar som *läser* (mode 01, 02, 03, 07, 09 och 0A). Att
radera felkoder görs bara med knappen *Radera felkoder…*, efter en varning (se nedan). Nervus skriver aldrig till
och programmerar aldrig om bilens styrenheter härifrån.

## Var värdena kommer ifrån: fråga och lyssna

Det finns tre sätt att få ut värden ur en bil:

1. **Standardvärden (OBD-II):** inspelaren *frågar* motorstyrningen efter ett nummer (`01 0C`) och får svar. Lagen
   definierar ungefär 150 sådana (varvtal, laddtryck, rail-tryck, avgas- och DPF-temperaturer, moment …). Nervus
   kan alla; efter **Connect** visas de som din bil rapporterar.
2. **Tillverkarens egna värden:** också *frågor*, men med tillverkarens nummer (`22 1310`): växel, oljetemperatur,
   sot i DPF … Någon måste ta reda på dem (delade listor, se vad en annan app frågar, eller pröva och testa). De
   sparas i en PID-fil (`.nervpid`, **Manufacturer PIDs…**).
3. **Sniffning:** att *lyssna* på det styrenheterna säger till varandra hela tiden: bromsen, rattvinkeln, hjulens
   hastigheter … Vad som är vad tar man reda på genom att göra saker i bilen och se vad som ändras. Sparas i en
   DBC-fil (CAN Monitor, se självstudien *Sniffing a car's CAN bus*).

Att fråga är som att fråga i en reception: man får bara svar på frågor man vet hur man ställer. Att lyssna är som
att höra samtalen i korridoren. En **bilprofil** (`.nervcar`) håller båda: frågorna
(tillverkarens PID:er) och lyssnandet (CAN-meddelandena).

**PID-sökaren** (*Car profile ▾ ▸ Find manufacturer PIDs…*) hittar tillverkarens värden med bara din adapter: den frågar styrenheten efter identifierare (bara läsfrågor), läser dem under en körning bredvid standardvärdena och jämför. En **bilprofil** (`.nervcar`) samlar PID:er, CAN-meddelanden och bilens data i en fil.

## Ansluta adaptern

ELM327-adaptrar ansluts till datorn på ett av fyra sätt. Det står på adapterns förpackning eller i appbutiken:

| Adapter | Hur den ansluts | I Nervus |
|---|---|---|
| **USB** | en kabel; den syns som en serieport | *ELM327: USB or Bluetooth (serial port)* |
| **Bluetooth** (klassisk, "SPP"; säljs oftast för Android och Windows) | para ihop den i systemets Bluetooth-inställningar (PIN ofta `1234` eller `0000`); sedan syns den som en serieport | samma: `/dev/cu.OBDII` (macOS), `COM5` (Windows), `/dev/rfcomm0` (Linux) |
| **Bluetooth LE** (Low Energy; adaptrar gjorda för iPhone, som vLinker MC+ för iOS, OBDLink CX, Veepeak BLE+) | ingen ihopparning och ingen serieport: Nervus hittar den genom en sökning | *ELM327: Bluetooth LE*, **Sök**, välj den |
| **WiFi** | adaptern är ett litet WiFi-nät: anslut till det, och sedan till adapterns adress | *ELM327: WiFi*, adressen `192.168.0.10:35000` (den vanliga) |

**Bluetooth eller Bluetooth LE?** Båda är Bluetooth-radio, men de pratar olika. Klassisk Bluetooth härmar en
seriekabel; Bluetooth LE (som iPhone använder, eftersom den inte tillåter klassisk seriell Bluetooth) skickar små
paket till namngivna "characteristics". Fungerar adaptern med en iPhone-app är den troligen Bluetooth LE. En
*sökning* hittar bara Bluetooth LE-adaptrar; en klassisk syns inte där, utan i listan över serieportar efter
ihopparningen.

![Verktyg ▸ Spela in från OBD-II med en Bluetooth LE-adapter som hittats av en sökning](figures/obd-connect.png)

Innan du ansluter: sätt i adaptern, slå på tändningen och **stäng mobilappen** (eller slå av mobilens Bluetooth):
en adapter pratar med en enhet i taget. På macOS frågar den första sökningen om Nervus får använda Bluetooth.
Startad från en terminal (`uv run nervus`) kan den inte fråga: Terminal, Warp och de flesta editorers terminaler
kan inte få Bluetooth, så macOS stoppar sökningen. Kör `uv run nervus --mac-app` en gång och starta Nervus från
appen den gör (~/Applications/Nervus.app): den frågar själv om Bluetooth och kör koden i din utcheckning. Medan datorn är ansluten till en adapters WiFi-nät har den oftast inget internet.

De fristående Nervus-programmen har allt som behövs. Från en källkodskopia installeras det med
`uv sync --all-extras` (pyserial för serieportar, bleak för Bluetooth LE).

Vilken adapter du ska köpa, och vad som fungerar med en Mac, står på sidan *Hardware* i dokumentationen på GitHub.

## Kontrollera en adapter

Före en körning kan du kontrollera adaptern mot bilen (tändningen på) med `python -m nervus.hwcheck obd`. Den
ansluter, frågar adaptern vad den är och bilen vilka PID:er den har, mäter hur snabbt de besvaras, räknar
felkoderna, läser VIN och provar dina tillverkar-PID:er. Varje steg säger om det fungerade, och en rapport
(`hwcheck-<datum>.md`) skrivs. Den utelämnar VIN och själva felkoderna, så den kan skickas med en felrapport som
den är. Bara läsförfrågningar skickas.

## Spela in i editorn

**Verktyg ▸ Spela in från OBD-II…** spelar in med diagram medan det pågår. Välj källa: en **ELM327**-adapter (via
serieport, en Bluetooth LE-sökning eller dess WiFi-adress, se [ovan](#ansluta-adaptern)), ett **CAN-gränssnitt**
(python-can: SocketCAN, PEAK, Kvaser, Vector, ...) eller en **simulerad styrenhet** (en modell med ett OBD
Responder-block som körs i Nervus). Tryck **Anslut**: PID:er som bilen inte har blir gråa. Kryssa i PID:erna,
ställ in en längd (eller spela in tills **Stoppa**) och ett intervall, och tryck **Spela in**. Varje PID får ett
eget diagram under inspelningen. Efteråt sparar **Spara…** en `.nervres`- eller `.csv`-fil, och **Öppna i
dataanalys** lägger till körningen där, för att jämföra med en simulering.

Fliken **Instrumentpanel** visar värdena som visare, staplar, tal, lampor och texter, med varnings- och larmgränser,
och raden **Utlösare** spelar bara in det du vill: från `throttle > 90` till `throttle < 20`, med sekunderna
innan. Se [Dashboards and recording triggers](dashboard.md).

**Snabba och långsamma värden.** *Långsamma värden mer sällan* (på från början) läser temperaturerna, bränslenivån,
batterispänningen och tiden sedan start bara var tionde varv, så att varvtal, hastighet och gaspådrag läses flera
gånger så ofta. När inspelningen slutar står det i statusraden hur ofta varje värde lästes. I Dataanalysen visar
*Samples* var varje värde verkligen lästes.

**OBDLink-adaptrar.** Nervus frågar adaptern vad den är. En OBDLink (dess STN-krets svarar på `STI`) får veta hur
många svar den ska vänta på när bara en styrenhet svarar (`010C1`): den svarar så fort motorstyrenheten har svarat,
i stället för att vänta på andra som aldrig kommer, vilket gör varje förfrågan snabbare. Varje adapter ställs in på
adaptiv timing (`AT AT2`). Som CAN-lyssnare använder en OBDLink sin egen monitor (`STMA`), som hänger med på en
livligare buss.

**Av sig själv.** *Spela in vid anslutning* startar inspelningen så fort bilen svarar (med de ikryssade PID:erna
och utlösaren), och *Öppna sedan i dataanalysen* lägger till den där när den stoppas; båda sparas till nästa gång.

**En rutt för inspelningar.** En bärbar dator har ingen GPS. Ge inspelaren en under **GPS**: en USB-GPS-mottagare
(dess serieport, som `/dev/cu.usbmodem1101` eller `COM4`), eller en mobilapp som skickar NMEA över nätverket (till
exempel *GPS2IP* på en iPhone eller *Share GPS* på Android: ha mobilen och datorn på samma nät, starta appens
TCP-server och skriv `tcp:<mobilens adress>:<port>`). Inspelningen får då *Latitude*, *Longitude* och *Speed (GPS)*,
fliken **Karta** visar rutten medan du kör (och följer bilen; kryssa ur *Följ bilen* för att se dig omkring), och
Dataanalysens karta visar körningen efteråt.

**Inget går förlorat.** Varje inspelning skrivs också, sampel för sampel, till en CSV-fil i
`Documents/Nervus/recordings` (statusraden säger vilken), så att en krasch eller ett tomt batteri i adaptern inte
kostar körningen. Bryts förbindelsen under en körning (utom räckhåll för Bluetooth, adaptern startade om) ansluter
Nervus igen i upp till en minut och spelar in vidare, med ett glapp; statusraden säger det.

**Bilen.** *Bil…* (under PID-listan) sparar bilens bränsle, motorvolym, vikt, tank och bränslepris. När bilen inte
rapporterar någon bränsleförbrukning (PID 5E; många bensinbilar gör inte det) får inspelningen en uppskattad
**fuel_rate_est** (L/h) från luftflödet (MAF), eller utan MAF-givare från insugstrycket, varvtalet och
insugstemperaturen med motorvolymen: bensin bränner 14,7 g luft per g bränsle. Dataanalysens karta visar då
bränslet som gått åt och, med ett pris, vad det kostat. En diesel går mager med varierande mängd, så för den
behövs bränsleförbrukningen från bilen. Med hastigheten inspelad får inspelningen också **wheel_power_est** (kW): effekten vid
hjulen ur accelerationen, vikten, luftmotståndsarean (Cd × frontarea) och rullmotståndet i *Bil…*; på plan väg
stämmer den på ungefär 10 %, bra för att jämföra körningar med samma bil.

## Felkoder och beredskap

Inspelarens flik **Felkoder och beredskap** läser, med ett tryck:

- om bilen är **redo för en avgaskontroll** (besiktningen): varningslampan (MIL) och varje avgasmonitor motorn har
  (katalysator, EVAP, lambdasonder, EGR, … för en bensinmotor; partikelfilter, NOx och laddtryck för en diesel),
  klar eller inte sedan felkoderna senast raderades. En monitor som inte är klar behöver mer körning (ofta en
  kallstart, en jämn sträcka på motorväg och ett stopp), till exempel efter ett batteribyte;
- **felkoderna**, lagrade, väntande och permanenta, var och en med sin betydelse (*P0302: Cylinder 2 misfire
  detected*; tillverkarspecifika koder anges som sådana);
- **frysbilden** (freeze frame): varvtal, last, temperaturer, bränsletrimmar och hastighet när koden sattes, och
  vilken kod som satte den;
- VIN.

Med headers påslagna i adaptern frågar Nervus också **vilka styrenheter som svarar** (motorn på 7E8, växellådan på
7E9, ett hybridsystem …) och listar var och ens koder. Bilens **testresultat** (mode 06, CAN-bilar) kommer sist:
varje test motorn kört, dess värde och gränser och om det gick igenom, de underkända först, med
**feltändningar per cylinder** (senaste körningen och medel av de tio senaste). Bilar från före CAN (ungefär
1996–2007) ger i stället sina **lambdasondtester** (mode 05): tröskelspänningar och omslagstider för varje sond;
en som slår om snabbt (klart under en tiondels sekund) är frisk.

**Rapport (PDF)…** sparar allt, till exempel inför ett bilköp eller en besiktning. **Radera felkoder…** (mode 04)
raderar de lagrade och väntande koderna och frysbilden, efter en varning: det nollställer också
beredskapsmonitorerna, så bilen är *inte redo* för en besiktning förrän den körts tillräckligt igen (ofta flera
dagar). Radera efter en reparation, inte före en besiktning.

![Felkoder och beredskap för en simulerad bil med feltändning på cylinder 2](figures/obd-codes.png)

| Sort | OBD-mode | Betydelse |
|---|---|---|
| lagrad | 03 | bekräftade fel; de tänder motorlampan (MIL) |
| väntande | 07 | sedda under den här eller förra körcykeln, inte bekräftade än |
| permanent | 0A | finns kvar tills styrenheten själv ser att felet är borta; ett verktyg kan inte radera dem |
| frysbild | 02 | en ögonblicksbild av värdena när den första koden lagrades |

En kod som **P0133** läses så här: bokstaven är systemet (**P**: drivlina, **C**: chassi, **B**: kaross, **U**:
nätverk), första siffran 0/2 betyder en generell SAE-kod (1/3 tillverkarspecifik), sedan delsystemet (1 =
luft/bränsle, 3 = tändning/feltändning, 4 = avgasrening, ...) och felnumret. Nervus känner till beskrivningarna av
vanliga generella koder; slå upp andra i SAE J2012-listan eller bilens verkstadsinformation.

## Tillverkar-PID:er

Standard-PID:erna slutar vid det avgaslagstiftningen kräver. Växeln, oljetemperaturen, batteriets laddningsnivå,
sotet i partikelfiltret och mycket mer finns bara i tillverkarnas egna data, som läses med **mode 22** (*read data
by identifier*: `22 1310`) eller **mode 21** (äldre bilar), ofta från en viss styrenhet: växellådan på `7E1` i
stället för motorn på `7E0`. Appar som Torque och Car Scanner beskriver dem med förfrågan, styrenheten och en
formel över svarets byte, och det gör Nervus också.

**Tillverkar-PID:er…** (under PID-listan) öppnar editorn: en rad per värde.

| Kolumn | Exempel | Betydelse |
|---|---|---|
| Name | `oil_temp` | signalens namn i inspelningen (och i villkor för utlösaren) |
| Request | `22 1310` | mode och identifierare, hexadecimalt |
| ECU (header) | `7E0` | CAN-identifieraren som förfrågan skickas till; tomt: varje avgasrelaterad styrenhet (7DF) |
| Formula | `A-40`, `(A*256+B)/10`, `signed(A)`, `{A:7}` | värdet ur svarets databyte `A`, `B`, `C`, … |
| Unit, Min, Max | `°C`, `-40`, `160` | för diagrammen och instrumentpanelen |

**Importera…** läser en fil med Torque-PID:er (`.csv`, som Torque exporterar och som många delade listor är) eller
en Nervus-PID-lista (`.nervpid`); **Exportera…** skriver båda. **Test** läser den markerade raden en gång från den
anslutna bilen: *no answer* betyder att styrenheten inte har den identifieraren, eller att headern är fel. PID:erna
listas efter standard-PID:erna (i accentfärgen), kryssas i och spelas in som de, och sparas till nästa gång. En
formel körs aldrig som kod: bara tal, bytenamnen, aritmetik, jämförelser och funktionerna `signed`, `signed16`,
`bit`, `abs`, `min`, `max` och `round` är tillåtna.

![Editorn för tillverkar-PID:er: oljetemperatur från motorn och växel från växellådan, testade mot en simulerad bil](figures/obd-pids.png)

Identifierarna och formlerna skiljer sig mellan märken, och ofta mellan årsmodeller: de kommer från forum, apparnas
delade listor eller tillverkarens dokumentation. Jämför ett värde med vad bilen själv visar (oljetemperaturmätaren,
växelindikatorn) innan du litar på det. Att läsa dem är en läsförfrågan som standard-PID:erna; Nervus skickar inga
förfrågningar som skriver eller kodar.

## Loggar från scanner-appar och CAN-loggare

Har du redan en logg? **Verktyg ▸ Öppna fordonslogg…** (eller *Load…* i Dataanalysen) öppnar den som en körning i
Dataanalysen, bredvid dina simuleringar. Nervus läser:

| Logg | Från | Hur den ser ut |
|---|---|---|
| CSV, en kolumn per värde | Torque, OBD Fusion, OBDLink, FORScan, ScanMaster, Nervus egen export, de flesta loggare | `Device Time,Engine RPM(rpm),Speed (OBD)(km/h)` |
| CSV, en rad per sampel | Car Scanner (CSV #1, vertikal: den bästa av dess exporter) | `"SECONDS";"PID";"VALUE";"UNITS"` |
| CSV, en kolumn per värde | Car Scanner (CSV #2 och #3, horisontell) | `time,"Motor RPM (rpm)","Kylvätsketemperatur (℃)"` |
| CAN-logg med en DBC-fil | CAN-loggare, CANalyzer, PCAN-View, SavvyCAN, candump; lastbilar (J1939) | `.asc`, `.blf`, `.trc`, `.log` |
| CAN-logg utan DBC-fil | en CAN-logg av ett diagnosverktyg som pratar med bilen | OBD-II-svaren (0x7E8 till 0x7EF) |

För CSV-filer hittar Nervus rubrikraden (rader ovanför, som fordonets namn, hoppas över), avgränsaren (`,`, `;`
eller tabb), decimalkomma, och enheten i kolumnnamnet (`Engine RPM(rpm)` eller `Fuel rate [l/h]` blir värdet
*Engine RPM* i rpm). Tidskolumnen är den första som heter *time*, *seconds*, *timestamp* och liknande, i sekunder
(millisekunder om namnet eller enheten säger *ms*), eller som datum och klockslag, räknat från första raden. Tomma
celler och `-` (ett värde som inte lästes den gången) fylls i från samplen runt omkring; textkolumner utelämnas.

För en CAN-logg frågar Nervus efter en **DBC-fil** och avkodar varje signal i varje meddelande i den. En lastbils
J1939-meddelanden matchas på parametergrupp, oavsett vilken styrenhet som skickat dem, så en J1939-DBC-fil passar
alla lastbilar. Avbryt frågan om DBC-fil för att bara avkoda OBD-II-svaren i loggen, med de PID:er Nervus känner.

![En scanner-apps logg (examples/data/obd_scanner_log.csv) i Dataanalysen](figures/vehicle-log.png)

## Hur en PID avkodas

Adaptern skickar en förfrågan som `010C` (mode 01, PID 0x0C = motorvarvtal). Bilen svarar med `41 0C A B`, där *A*
och *B* är databyte. Varje PID har en formel, till exempel:

$$ n_{\text{motor}} = \frac{256\,A + B}{4}\ \text{rpm}, \qquad T_{\text{kylvätska}} = A - 40\ \text{°C} $$

Alla bilar har inte alla PID:er; Nervus frågar bilen vilka den har när den ansluter. Över en ELM327 tar varje PID
ungefär 30–100 ms, så fyra PID:er ger några sampel per sekund; en OBDLink, flera PID:er per förfrågan eller ett
CAN-gränssnitt går fortare.

En PID med flera värden (laddtryck, avgastemperaturer …) börjar med en byte som säger vilka givare bilen har; ett
värde vars bit inte är satt lämnas tomt. Vissa bilar, bland andra Kia och Hyundai, svarar kortare än standarden: bara
givarna som finns. Nervus läser båda och frågar sådana PID:er en i taget. Ser ett värde ändå fel ut: anslut, sedan
**Car profile ▾ ▸ Copy the car's answers**, som kopierar bilens svar som text (bara levande värden: inget VIN).

Många bilar anger också givar-PID:er de inte har och svarar bara `00`; **Connect** frågar var och en en gång och döljer de tomma värdena.

**iPhone som GPS:** anslut datorn till iPhonens Personlig hotspot, starta appen GPS2IP (TCP, port 11123, *Operate in background*) och skriv `hotspot` under **GPS**. Bryts länken ansluter Nervus igen av sig själv.
På en Mac: säger **Test** *No route to host*, slå på appen som kör Nervus (Terminal …) under Systeminställningar ▸ Integritet och säkerhet ▸ Lokalt nätverk.
