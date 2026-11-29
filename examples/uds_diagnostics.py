"""Reading a model's trouble codes with UDS, as a workshop tester does, on a (virtual) CAN bus.

``examples/obd_ecu.nervus`` (the tutorial *On-board diagnostics and trouble codes*) is an engine ECU whose
Diagnostic Monitors set P0302 when cylinder 2 misfires. Its OBD Responder block publishes the codes and live
values into a simulated ECU. This script

1. runs the model for 90 s, so the misfire code becomes pending and then confirmed (two key cycles);
2. puts a **UDS server** for that simulated ECU on a virtual CAN bus (requests on 0x7E0, answers on 0x7E8), with
   a software version, a writable idle-speed setting protected by seed and key, and a self-test routine;
3. talks to it with the **UDS tester**: reads the VIN (a long answer: ISO-TP first frame, flow control,
   consecutive frames), the software version and the engine speed (DID F40C, the OBD-II PID 0C), the trouble
   codes with their status; then opens the extended session, unlocks with seed and key, writes the idle speed,
   runs the self-test and clears the codes.

With a real CAN interface, the tester part works against a real ECU: replace the virtual bus by
``can.Bus(interface="pcan", channel="PCAN_USBBUS1", bitrate=500000)``. Run ``uv run python examples/uds_diagnostics.py``
(needs python-can: ``uv sync --extra can``).
"""

from __future__ import annotations

from pathlib import Path

from nervus import load, simulate
from nervus.obd_sim import ecu
from nervus.uds import EXTENDED, CanTransport, UdsClient, UdsServer, serve_can


def seed_key(seed: bytes) -> bytes:
    """The ECU supplier's secret: here, every seed byte XOR 0x5A."""
    return bytes(b ^ 0x5A for b in seed)


def main() -> dict[str, object]:
    import can

    simulate(load(Path(__file__).parent / "obd_ecu.nervus"))  # the monitors set P0302
    server = UdsServer(ecu("ecu"), dids={0xF195: b"ECU sw 2.1.0", 0x0101: (800).to_bytes(2, "big")},
                       writable={0x0101}, routines={0x0203: lambda _data: b"\x00"},  # self-test: 0 = passed
                       seed_key=seed_key)  # fmt: skip
    ecu_side = can.Bus(interface="virtual", channel="uds_example")
    tester_side = can.Bus(interface="virtual", channel="uds_example")
    stop = serve_can(server, ecu_side)
    found: dict[str, object] = {}
    try:
        tester = UdsClient(CanTransport(tester_side, tx_id=0x7E0, rx_id=0x7E8))
        found["vin"] = tester.vin()
        found["software"] = tester.read_did(0xF195).decode()
        found["rpm"] = int.from_bytes(tester.read_did(0xF40C), "big") / 4
        found["codes"] = [str(d) for d in tester.dtcs()]
        tester.session(EXTENDED)
        tester.unlock(seed_key)
        tester.write_did(0x0101, (850).to_bytes(2, "big"))
        found["idle"] = int.from_bytes(tester.read_did(0x0101), "big")
        found["self_test"] = tester.routine(0x0203)
        tester.clear_dtcs()
        found["after_clear"] = [str(d) for d in tester.dtcs(mask=0x08)]  # confirmed codes left
    finally:
        stop()
        tester_side.shutdown()
        ecu_side.shutdown()
    return found


if __name__ == "__main__":
    out = main()
    print(f"VIN {out['vin']}, software {out['software']!r}, engine speed {out['rpm']:.0f} rpm")
    print("trouble codes:")
    for line in out["codes"]:  # type: ignore[attr-defined]
        print("  ", line)
    print(f"idle speed written: {out['idle']} rpm; self-test result {out['self_test']!r}")
    print(f"confirmed codes after clearing: {out['after_clear'] or 'none'}")
