# Hardware: what to buy

You don't need any hardware to use Nervus: models, simulation, tests and code generation run on the laptop.
Hardware comes in when the generated code should run on a real microcontroller, like an ECU, or when Nervus talks to
a real car or truck. This page says what to buy for each step. Nervus will support **several development
boards**, so you can use the board you have (see the [roadmap](https://ikjbi.github.io/nervus/latest/roadmap/)).

## A CAN adapter for the laptop

To see and talk to a CAN bus (a car, a truck, a development board), the laptop needs a USB-to-CAN adapter. Nervus
uses [python-can](https://python-can.readthedocs.io), which supports most adapters.

| Adapter | About | Notes |
|---|---|---|
| **CANable 2.0** (or another *candleLight* adapter) | €35 | CAN and CAN FD, open source; python-can interface `gs_usb` or `slcan` |
| PEAK PCAN-USB | €250 | professional; drivers for Windows, macOS (via MacCAN) and Linux |
| Kvaser Leaf | €300 | professional |
| ELM327 (OBD-II only) | €10–30 | reads OBD-II values from a car, but is not a general CAN adapter |

## A development board

A development board runs the generated C code like an ECU and talks CAN. Two kinds will be supported first:

| | **STM32 Nucleo-G474RE** | **ESP32 development board** |
|---|---|---|
| Price | about €25 | about €8 |
| CAN | 3 controllers, **CAN FD** (needed for newer cars) | 1 controller (TWAI), classic CAN only (fine for trucks/J1939 and most cars) |
| Like a real ECU | yes: the same kind of chip, fixed timing | less: timing varies more |
| Flashing and debugging | a debugger is built in: one USB cable flashes and steps through the code | flashing over USB; debugging is more limited |
| Extras | | Wi-Fi and Bluetooth |
| Best for | learning real ECU work | cheap experiments, wireless projects |

**If you buy one, take the Nucleo-G474RE.** Projects for both are made with **Code → Board Project…**
([Development boards](boards.md)).

What to look at when you choose a board:

- **CAN FD or classic CAN.** Newer cars use CAN FD; trucks (J1939) and older cars use classic CAN.
- **A built-in debugger**, so you can step through the code on the board.
- **3.3 V.** The CAN transceiver must work at the board's voltage (3.3 V for both boards above).
- **Documentation and community**: both boards above are widely used.

## The rest of the shopping list

1. **A CAN transceiver module, 3.3 V (about €5–10)**, for example an SN65HVD230 board. The microcontroller
   speaks CAN but cannot drive the bus wires; the transceiver does. Some boards have one built in (for example
   the LilyGO T-CAN485 with an ESP32): check the listing.
2. **A USB data cable that fits the board.** Some cables only charge, and those won't work.
3. **Jumper wires** (female to female). Two of them, CAN-H and CAN-L, connect the board's transceiver to the
   laptop's adapter, plus a ground wire.
4. **Two 120 Ω resistors**, one at each end of the bus. Most transceiver modules have one fitted, and the
   CANable has a switch for its own, so check before you buy.
5. Later, for the bench tutorials: a potentiometer (as a pedal), and a small DC motor with a motor driver board.

That comes to about **€75 with the Nucleo** or about **€55 with an ESP32**, adapter included. The compilers and
flashing tools are free.

```
laptop ──USB── CANable ──CAN-H/CAN-L/GND── transceiver ──── development board ──USB── laptop
                (120 Ω)                     (120 Ω)                             (power, flashing)
```

## Connecting to a car or truck

To read OBD-II from a car, an **ELM327** adapter is enough: USB, Bluetooth, Bluetooth LE (the iPhone kind) or
WiFi all work (see [Connecting the adapter](obd.md#connecting-the-adapter)). To log the raw CAN bus, a
CAN adapter with an **OBD-II to DB9 cable** (cars) or a **J1939 9-pin Deutsch cable** (trucks) works; check which
pins the adapter uses for CAN-H and CAN-L before you buy the cable. In a vehicle Nervus reads; clearing codes,
writing calibrations and flashing are for a bench or a test vehicle, behind warnings (see
[Safety and the law](https://ikjbi.github.io/nervus/latest/roadmap/#safety-and-the-law)).

## Three budgets, for a Mac

What to buy for a MacBook (Apple silicon or Intel), in three budgets. The prices are in Swedish kronor with VAT,
roughly as in Swedish and European shops at the end of 2026: check the shop, they move. Each budget includes the
one below it; buy the cheap tier first, it covers most of what Nervus does.

**What works on a Mac.** macOS has no drivers for Vector interfaces and no official ones for Kvaser, so leave them
out. These work:

- **Bluetooth LE, USB and WiFi OBD adapters.** Classic Bluetooth (SPP) adapters are unreliable on recent macOS:
  prefer Bluetooth LE (made for iPhones) or USB.
- **candleLight and CANable adapters**: python-can's `gs_usb` (install libusb with `brew install libusb`) or
  `slcan` (a serial port, no driver at all).
- **PEAK PCAN adapters**, through the free MacCAN *PCBUSB* library (free for non-commercial use): python-can's
  `pcan` interface.
- **Ethernet (DoIP)** through any USB-C Ethernet adapter.

**Speed.** How many values per second you get depends most on the path:

| Path | Requests per second (about) | What it can do |
|---|---|---|
| Cheap ELM327 clone ("v1.5", "v2.1"), Bluetooth | 5–10 | OBD-II values, slowly; some answer wrongly |
| Good ELM327-type adapter (vLinker, OBDLink), Bluetooth LE | 15–30 | OBD-II and manufacturer PIDs; several PIDs per request |
| The same over USB | 25–50 | as above, with less delay than Bluetooth |
| A CAN interface on the OBD port | 200 and more | OBD-II and UDS directly, every frame on the bus (thousands per second), the CAN Monitor and gateway |
| XCP on CAN or Ethernet to an ECU | as fast as the ECU samples (1–10 ms per value) | measurement (DAQ) and calibration |

Bluetooth LE adds 15–30 ms per request, WiFi about 5–15 ms, USB a few. On a CAN interface the bus is the limit:
classic CAN at 500 kbit/s carries about 4000 frames a second, CAN FD several times that.

### Under 1000 kr: read the car, a bench ECU of your own

| What | About | Why |
|---|---|---|
| **vLinker MC+** (the Bluetooth LE version for iOS) or **Veepeak OBDCheck BLE+** | 300–500 kr | OBD-II in the car without cables, with the Mac or a phone |
| or **vLinker FS USB** | 300–400 kr | the same over USB: faster, nothing to pair |
| **CANable 2.0** or **Inno-maker USB2CAN** (candleLight) | 350–500 kr | the CAN Monitor, OBD and UDS over CAN, XCP on CAN, a bench |
| **OBD-II to DB9 cable** (check the pinout against the adapter) | 100–200 kr | the CAN adapter on the car's OBD port |
| **STM32 Nucleo-G474RE** + **SN65HVD230** transceiver, jumper wires, 120 Ω resistors | 300–400 kr | an ECU of your own: generated code, XCP and UDS on the bench |
| **12 V mains adapter** (2–5 A) | 150–250 kr | to power a bench ECU |
| for BMW (F and G series) and other DoIP cars: **ENET cable** + USB-C Ethernet adapter | 250–400 kr | UDS over Ethernet (DoIP) |
| for cars from before CAN (about 1996–2008): **KKL / VAG-COM USB cable** (FTDI chip) | 100–250 kr | KWP2000 over the K-line in the Diagnostics window |

That is a working kit: about 900 kr with a vLinker, a CANable and the cable; the Nucleo kit about 650 kr on top
if you want the bench too. Avoid the cheapest ELM327 clones (under 100 kr): they drop requests, answer slowly
and some are not ELM327s inside at all.

### 1000–3000 kr: faster, sturdier, and flashing safely

| What | About | Why |
|---|---|---|
| **OBDLink CX** (Bluetooth LE) or **OBDLink EX** (USB) | 700–1100 kr | the quickest ELM327-type adapters (an STN chip: Nervus waits for just the one answering ECU, and listens to the bus with `STMA`) |
| **A second CANable** | 350–500 kr | the gateway (`python -m nervus.can_gateway`): Nervus between an ECU and the car |
| **Macchina M2** | 1500–2000 kr | two CAN channels, single-wire CAN and LIN on one board: for experiments with buses |
| **Lab power supply** 0–30 V, 5 A (Korad, Owon, RD6006) | 800–1500 kr | a real ECU on the bench: set the current limit, watch what it draws |
| **Battery support charger with a supply mode** (CTEK MXS 10 or similar) | 1200–1600 kr | keeps the car's voltage up while flashing or coding in the car: a voltage dip in the middle of flashing can leave an ECU dead |
| **A used ECU** from a breaker (the same part number as the car) | 300–1500 kr | to practise reading, UDS and flashing on the bench, not on the car |
| **USB logic analyzer** (8 channels, 24 MHz) | 100–200 kr | to see CAN and LIN at the pin, free software (PulseView) |

### 3000–5000 kr: professional CAN, CAN FD and an oscilloscope

| What | About | Why |
|---|---|---|
| **PEAK PCAN-USB** (classic CAN, isolated version also) | 2500–3500 kr | the interface the industry uses, with exact time stamps; works on a Mac through PCBUSB |
| or **PEAK PCAN-USB FD** | 3500–4500 kr | **CAN FD** (newer cars from about 2020); the safe choice for FD on a Mac |
| **An oscilloscope with CAN and LIN decoding** (Rigol DHO804, Siglent SDS800X HD) | 4000–5000 kr | the bus's signal itself: termination, noise, a node that disturbs |

A PCAN-USB and a CANable together make a gateway with one professional side. Two PCAN-USB FD (about 8000 kr) is
the next step, beyond these budgets.

**Not needed with Nervus.** J2534 pass-through devices (Tactrix OpenPort, Mongoose) and the makers' own tools
(VAS, ISTA, GDS) have drivers only for Windows. ECU flashing tools that open the ECU or use its boot mode (KESS,
KTAG, bench flashers) are outside what Nervus does, and are the way that ECUs get broken.

## Tell us what works

Nervus is tested against simulated cars, ECUs and buses; real adapters, interfaces and boards differ. If you try
one, run the hardware check and send the report it writes (an issue on GitHub is fine):

```bash
uv run python -m nervus.hwcheck obd --ble vLinker
uv run python -m nervus.hwcheck can --interface socketcan --channel can0 --bitrate 500000
```

The reports leave out the VIN and the trouble codes. For a whole drive, follow the
[checklist](https://ikjbi.github.io/nervus/latest/developer/help-wanted/#a-drive-with-your-obd-ii-adapter). What has been tried is listed here as
reports come in.
