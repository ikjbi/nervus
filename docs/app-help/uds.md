# Diagnostics over UDS

OBD-II ([OBD-II live data](obd.md)) is the small, standard part of diagnostics that every car answers. The
manufacturers' workshop testers use **UDS** (Unified Diagnostic Services, ISO 14229) on CAN: diagnostic
sessions, security access, reading and writing data by identifier (the VIN, part numbers, software versions),
every trouble code with its status, clearing them, routines (a self-test, an actuator test) and resetting the
ECU. Nervus speaks UDS from Python and the command line, through any CAN interface python-can supports (PEAK,
Kvaser, Vector, SocketCAN, CANable; see [Hardware](https://ikjbi.github.io/nervus/latest/hardware/)).

> **Reading is safe; writing changes the ECU:** Reading data and trouble codes is always safe. Writing data, clearing codes, routines and resets change the ECU: do them on a bench or a test vehicle, never on a car in traffic.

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
