# Diagnostics over UDS

OBD-II ([OBD-II live data](obd.md)) is the small, standard part of diagnostics that every car answers. The
manufacturers' workshop testers use **UDS** (Unified Diagnostic Services, ISO 14229) on CAN: diagnostic
sessions, security access, reading and writing data by identifier (the VIN, part numbers, software versions),
every trouble code with its status, clearing them, routines (a self-test, an actuator test) and resetting the
ECU. Nervus speaks UDS from Python and the command line, through any CAN interface python-can supports (PEAK,
Kvaser, Vector, SocketCAN, CANable; see [Hardware](hardware.md)).

!!! warning "Reading is safe; writing changes the ECU"
    Reading data and trouble codes is always safe. Writing data, clearing codes, routines and resets change the
    ECU: do them on a bench or a test vehicle, never on a car in traffic.

## The Diagnostics window

**Tools ▸ Diagnostics (UDS)…** is a workshop tester in a window. Choose the source: a **CAN interface**
(interface, channel, bit rate, and the request and answer identifiers, 7E0 and 7E8 for the engine ECU), or the
**simulated ECU of a model** (an [OBD Responder](obd.md) block's ECU, after running the model), then **Connect**.

![The trouble codes of the OBD example model, read with UDS](images/uds-codes.png)

- **Trouble codes**: *Read trouble codes* lists every code with its status (*confirmed*, *pending*, *failing
  now*, ...) and description; the box limits the list (only confirmed codes, say). *Clear…* asks first, then
  clears them in the extended session.
- **Data and sessions**: *Read identification* reads the VIN and the part, software and hardware numbers; any
  identifier is read by its hex number (`F40C`: engine speed). *Write…* writes bytes to one. Change the
  diagnostic session, and *Unlock* a security level with the seed-and-key file (**Seed & key…**: a Python file
  with `key(seed) -> bytes`, or the supplier's DLL; see [Calibration](calibration.md#connect)). **Control…** takes over an actuator or input by its identifier (input/output
  control, service 0x2F): set it to a value (switch a fan on, open a valve to 30 %), hold its present value,
  reset it to its default, or give it back to the ECU. ECUs allow it only in the extended session, usually
  after unlocking, and leaving the session gives everything back. Do it only with the car standing. The
  simulated ECU has two outputs to try: `D001` (a fan, one byte) and `D002` (a valve, two bytes).
- **Flash**: program a memory image into the ECU (below).
- **Routines**: a library of the ECU's routines (service 0x31: bleed the brakes, learn the throttle, reset
  adaptations), with their identifiers, start data and a note on when to run them. *Start*, *Stop* and *Result*
  run the selected one (in the extended session, usually after *Unlock*); *From the description* fills it from
  the ODX file; *Save…* keeps it as a JSON file for the next time (`nervus.routines`).
- **Log**: every service and its result, with the time.

Outside the default session, the window sends a **tester present** every 2 seconds, so the ECU keeps the
extended or programming session (it falls back to the default one after a few seconds of silence).
**Report (PDF)…** on the data tab writes the ECU's identification (the VIN, part, software and hardware numbers)
and its trouble codes, for a workshop file or before and after a repair.

**All ECUs…** (connected with a CAN interface) asks every ECU on the bus, at the eight OBD addresses (7E0 to 7E7):
the ones that answer are listed with their part and software numbers, and the report (PDF) gives each one's
identification and trouble codes, with the VIN: the whole car on one page, before and after a repair or when
buying a used car. In Python: `nervus.flashing.scan_ecus(bus)`.

## Flashing

Flashing writes new software or a new calibration into the ECU's flash memory through its **bootloader**. Nervus
follows the sequence most bootloaders use: the programming session, security access (level 0x11 by default),
and for every segment of the image erase (routine FF00), RequestDownload, TransferData in blocks as large as the
ECU allows, RequestTransferExit and a check of the memory (routine 0202, CRC-32); then the dependency check
(routine FF01) and a reset. The image is an Intel HEX or S-record file ([Data sets](calibration.md#data-sets)), or a
session of a [flash container](#flash-containers-odx-f-pdx).

In the window: **Flash ▸ Image…**, the security level, **Flash…**. Before anything is written it shows what is
in the ECU now (its part number, software number and version) and what will be (the segments and their CRC-32),
and asks.

**A way back.** Before erasing, Nervus reads the memory that is about to be overwritten, if the bootloader allows
it (*read memory by address*, service 0x23, in the programming session), and keeps it as a HEX file. If the
programming fails (the link drops, the ECU refuses a block), that backup is flashed back at once. Every flash is
logged with the ECU, the image, its CRC and the software before and after, in `Documents/Nervus/flash` (the
command line: `--history`); **The last software that worked…** flashes the image of the last flash of this ECU
that worked, for when the bootloader does not allow reading.

![The tuned calibration of examples/data_sets.py flashed into the simulated ECU](images/uds-flash.png)

From Python and the command line:

```python
from nervus.datasets import MemoryImage

ecu.flash(
    MemoryImage.load("ecu_tuned.s19"),
    seed_key=my_key,
    level=0x11,
    progress=lambda done, total: print(f"{done}/{total}"),
)
```

```sh
python -m nervus.uds --interface pcan --channel PCAN_USBBUS1 flash ecu_tuned.s19 --key key.py
```

`nervus.flashing.flash_safely(ecu, image, FlashHistory(folder), seed_key=…)` does the same with the backup, the
way back and the log.

The simulated ECU has a bootloader too (flash memory at 0x8000–0x17FFF and 0x80000–0x80FFF), so the whole way
from a tuned data set to the ECU can be tried without hardware: `examples/data_sets.py` writes the tuned
calibration into `examples/data/ecu_tuned.s19`; flash it in the window. Every refusal of the ECU (a wrong key,
memory that is not flash, a failed check) stops the programming with the ECU's reason.

### Flash containers (ODX-F, PDX)

ECU makers ship software for flashing as a **flash container**: an `.odx-f` file (ODX, ISO 22901), usually
inside a `.pdx` package with the data files. Choose one in **Flash ▸ Image…** like a HEX file. A container
holds **sessions** (what is flashed together, for example the application or only the calibration); Nervus
asks which one, and shows its data blocks and their addresses, the identifiers the session expects in the ECU
(its hardware or part number), what it brings (the new software numbers), and its **checksums** (CRC-32 is
checked against the data; others are left to the ECU). Before flashing, Nervus compares what the session expects
with what the ECU says it is and warns when they differ: it may be software for another ECU. On the command
line a difference stops the flash.

Much of the software in real containers is **compressed or encrypted** (an `ENCRYPT-COMPRESS-METHOD` other
than 00), and signed. Only the ECU maker's tools can unpack such blocks, so Nervus lists those sessions as
*cannot be flashed* and leaves them alone. A signature is sent as it is; the ECU checks it.
`examples/data/ecu_tuned.odx-f` is a made-up container for the simulated ECU: its *Calibration* session
flashes `ecu_tuned.s19`, its *Application* session is encrypted.

![The Calibration session of a flash container, checked and flashed into the simulated ECU](images/uds-flash-container.png)

```sh
python -m nervus.uds --interface virtual --channel test flash examples/data/ecu_tuned.odx-f --session Calibration
```

In Python: `load_flash_container("software.pdx").session("Calibration").image()` gives the memory image
(`nervus.odx_flash`).

!!! warning "A wrong image can make an ECU unusable"
    Flash only images made for that ECU, on a bench, with a stable power supply. A real bootloader checks the
    software before it starts it, but recovering a failed flash may need the supplier's tools.

## Snapshots (freeze frames)

An ECU stores a **snapshot** with a trouble code: the values when the code was set. Select a code and press
**Snapshot**: Nervus reads its snapshot records (ReadDTCInformation 0x04) and shows the OBD-II values in them
(engine speed, vehicle speed, coolant temperature, load). Other identifiers in a snapshot are the maker's; their
lengths are in the ECU's ODX description. In Python: `ecu.snapshot(dtc)` and `nervus.uds.snapshot_values()`.

## KWP2000

ECUs from before UDS (roughly 1998 to 2010) speak **KWP2000** (ISO 14230), on CAN or the K-line. Choose
**KWP2000** next to the source: the trouble codes (ReadDiagnosticTroubleCodesByStatus, with *present now*,
*stored*, *intermittent* and the warning lamp), clearing them (in an extended session), the identification
(ReadEcuIdentification: `F190` reads `1A 90`, the VIN, as UDS took those numbers over) and local identifiers
(`01` … `FF`, ReadDataByLocalIdentifier `21`) work as with UDS. The sessions differ between makers (`81` default,
`85` programming, `92` extended in many). Flashing over KWP2000 is maker-specific and not offered. In Python:
`nervus.kwp.KwpClient`, with the same methods as the UDS client.

**The K-line.** Cars from before CAN (roughly 1996 to 2008) have one diagnostic wire, the K-line (OBD pin 7).
Choose **K-line (KKL cable)** as the source (KWP2000 is chosen with it), the cable's serial port, the ECU's
address and the **init**: *fast* (most KWP2000 ECUs) or *slow* (5 baud: older ECUs, and ones that refuse the fast
init). The address is the maker's choice (`01` or `10` for the engine on many cars, `33` answers OBD on some);
the log says when the ECU woke up and its key bytes. The cable is a **KKL** or **VAG-COM** USB cable (an FTDI
chip that switches the K-line; 100–250 kr), not an ELM327: an ELM327 does the init itself and is used through
the OBD window. Nervus sends *tester present* while connected, since the ECU ends the session after 5 quiet
seconds. In Python:

```python
from nervus.kline import KLineTransport
from nervus.kwp import KwpClient

ecu = KwpClient(KLineTransport("/dev/cu.usbserial-A10KZ1", target=0x01, init="fast"))
ecu.read_did(0xF190)
```

`SimulatedKLine(KwpServer(...))` in place of the port name is a cable with a simulated ECU on it.

## The ECU's description (ODX)

An ECU's maker describes its diagnostics in an **ODX** file (`.odx`, `.odx-d`) or a **PDX** package (a zip of them):
the data identifiers with their names and how to read their values, and the trouble codes with their texts. With
**Description…** (on the data tab) the window uses it: data is shown by name and decoded (`Coolant temperature =
90 °C, Fan = fast`), trouble codes get the maker's texts, and **Read all described** reads every identifier the
file has. `examples/data/engine_ecu.odx` is a small made-up one to try with the simulated ECU. An ODX file is
XML and is read as data; nothing in it runs. In Python: `nervus.odx.load_odx("ecu.pdx")`.

**Services…** lists every service of the description and sends one with its parameters given by name: a routine
with its options (*Radiator fan test*: fan speed *fast*, duration 5 s), a value to write (*Idle speed target*:
850 rpm), a read. Each parameter is a choice when the description gives texts, else a number in its unit; the
request's bytes are shown as you fill it in, and the answer is decoded by name (*Result: passed*). Services that
change the ECU (writes, routines, resets, clearing codes, outputs; marked ⚠) are asked about before they are sent,
and the ECU's own rules still hold: most want the extended session, and some security access first.

![A routine of the description, sent with its parameters by name; the answer decoded](images/uds-services.png)

```python
db = load_odx("examples/data/engine_ecu.odx")
fan = db.services["Fan_Test"]
answer = client.request(fan.request_bytes({"Fan speed": "fast", "Duration": 5}))  # 31 01 02 04 02 05
fan.decode(answer)  # [('Result', 'passed', '')]
```

## Over Ethernet (DoIP)

Newer cars (most from about 2016 on, and every electric car) speak UDS over Ethernet: **DoIP** (ISO 13400), through
an Ethernet cable from the OBD connector (an "ENET" cable: OBD pins 3, 11, 12 and 13 with pin 8 to switch it on).
Choose **Ethernet (DoIP)** as the source, press **Find** to ask the network which cars answer, and **Connect**. The
car usually has an address such as `169.254.x.x`: give the computer's Ethernet port an address in the same range
(or let it pick one by itself). *ECU* is the logical address to send to (the gateway's, filled in by *Find*, or an
ECU behind it); *Tester* is Nervus's own (0E00).

**Over TLS.** Cars made to ISO 13400-2:2019 accept diagnostics only over TLS, on TCP port 3496, and refuse a
plain connection with "a secured connection (TLS) needed". Tick **TLS** and choose **Certificates…**: the maker's
CA certificate (the car's certificate must be signed by it) and, if the car asks for one, the tester's own
certificate and key. The log says which TLS version and cipher were agreed and whose certificate the car showed.
The certificates come from the car maker's diagnostic PKI (through their service portal, or a dealer tool's
installation); Nervus neither makes them nor goes around them.

From Python:

```python
from nervus.doip import DoipTransport, discover
from nervus.uds import UdsClient

car = discover()[0]  # VIN, address and logical address
client = UdsClient(DoipTransport(car.ip, target=car.address))
client.read_did(0xF190)
```

Over TLS:

```python
from nervus.doip import DoipTransport, TlsOptions

tls = TlsOptions(ca="maker_ca.pem", cert="tester.pem", key="tester.key")
client = UdsClient(DoipTransport(car.ip, target=car.address, tls=tls))  # port 3496
```

`DoipServer(UdsServer(...))` puts a simulated ECU on the network, to try a tester without a car; with
`tls_cert`, `tls_key` (and `tls_ca` to ask for the tester's certificate, `tls_only` to refuse plain connections)
it behaves like a car that wants TLS.

## From the command line

```sh
python -m nervus.uds --interface pcan --channel PCAN_USBBUS1 info      # VIN, part and software numbers
python -m nervus.uds --interface pcan --channel PCAN_USBBUS1 dtc       # the trouble codes with their status
python -m nervus.uds --interface pcan --channel PCAN_USBBUS1 read F190 F195 F40C
python -m nervus.uds --interface pcan --channel PCAN_USBBUS1 clear     # in the extended session
```

The tester sends to `--tx` (default 7E0, the engine ECU) and the ECU answers on `--rx` (7E8); a gearbox or a
body ECU has other identifiers (7E1/7E9, or those in its documentation). `F190` is the VIN, `F187`–`F195` the
part, software and hardware numbers, and `F400`–`F4FF` the OBD-II PIDs (`F40C`: engine speed).

A trouble code is shown as a scan tool shows it, with its failure type and status:

```text
P0171-00 test failed, confirmed  System too lean (bank 1)
P0302-00 pending  Cylinder 2 misfire detected
```

*Confirmed* codes light the warning lamp; *pending* ones failed once but are not confirmed yet; *test failed*
means failing right now.

## From Python

```python
import can
from nervus.uds import EXTENDED, CanTransport, UdsClient

bus = can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000)
ecu = UdsClient(CanTransport(bus, tx_id=0x7E0, rx_id=0x7E8))
ecu.vin()  # 'WVWZZZ1KZAW123456'
ecu.read_did(0xF195)  # the software version, as bytes
for dtc in ecu.dtcs():  # every stored code (ecu.dtcs(mask=0x08): only confirmed ones)
    print(dtc.code, dtc.flags)
ecu.session(EXTENDED)
ecu.unlock(lambda seed: my_key(seed))  # security access: the key function comes from the ECU's supplier
ecu.write_did(0x0100, b"\x00\x20")
ecu.routine(0x0203)  # start a routine
ecu.io_control(0xD001, ADJUST, b"\x01")  # take over an output (from nervus.uds import ADJUST)
ecu.clear_dtcs()
ecu.reset()
```

A negative answer raises `UdsError` with the reason (*security access denied*, *request out of range*, ...) and
its code. An ECU that answers *response pending* (it needs more time) is waited for. Long messages are split
and joined by ISO-TP (first frame, flow control, consecutive frames) in both directions.

## A simulated ECU

`UdsServer` answers UDS like an ECU, so a tester (Nervus, or another tool on the same CAN interface) can be
tried without a car. It serves the trouble codes and values of a simulated OBD ECU, the one an
[OBD Responder](obd.md) block of a model fills from its Diagnostic Monitors, so a model's diagnostics can be read
with UDS as well as with OBD-II:

```sh
python -m nervus.uds --interface virtual --channel bench simulate      # in one terminal
python -m nervus.uds --interface virtual --channel bench dtc           # in another
```

```python
from nervus.obd_sim import SimulatedEcu
from nervus.uds import DirectTransport, UdsClient, UdsServer

server = UdsServer(
    SimulatedEcu({"rpm": 800}, {"P0171": 0x09}),
    dids={0xF195: b"1.0"},
    writable={0x0100},
    seed_key=lambda seed: bytes(b ^ 0x5A for b in seed),
)
ecu = UdsClient(DirectTransport(server))
```

Clearing codes, writing data and routines need the extended session, and security access when the server has
a seed-and-key function, as in a real ECU.
