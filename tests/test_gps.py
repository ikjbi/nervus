import socket
import threading
import time

import numpy as np
import pytest

from nervus.gps import GpsReader, parse_nmea


def _sentence(body: str) -> str:
    check = 0
    for ch in body:
        check ^= ord(ch)
    return f"${body}*{check:02X}"


RMC = _sentence("GPRMC,123519,A,5919.800,N,01803.600,E,021.6,084.4,230394,003.1,W")
GGA = _sentence("GNGGA,123520,5919.900,N,01803.700,E,1,08,0.9,545.4,M,46.9,M,,")


def test_parsing_nmea() -> None:
    fix = parse_nmea(RMC, 1.0)
    assert fix is not None and fix.latitude == pytest.approx(59.33) and fix.longitude == pytest.approx(18.06)
    assert fix.speed == pytest.approx(21.6 * 1.852)
    g = parse_nmea(GGA, 1.0)
    assert g is not None and g.latitude == pytest.approx(59 + 19.9 / 60) and np.isnan(g.speed)
    assert parse_nmea(RMC.replace("*", "0*"), 1.0) is None  # a wrong checksum
    assert parse_nmea(_sentence("GPRMC,123519,V,,,,,,,230394,,"), 1.0) is None  # no fix yet


def test_a_phone_app_over_tcp() -> None:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def app() -> None:
        conn, _ = server.accept()
        try:
            for _ in range(20):
                conn.sendall((RMC + "\r\n").encode())
                time.sleep(0.02)
        except OSError:
            pass  # the reader closed first
        finally:
            conn.close()

    threading.Thread(target=app, daemon=True).start()
    gps = GpsReader(f"tcp:127.0.0.1:{port}")
    try:
        deadline = time.monotonic() + 3
        while gps.fix is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert gps.values()["Latitude"] == pytest.approx(59.33)
    finally:
        gps.close()
        server.close()


def test_recording_with_a_position() -> None:
    from nervus.obd import Elm327, record
    from nervus.obd_sim import SimulatedEcu

    elm = Elm327(SimulatedEcu({"rpm": 900.0}))
    elm.initialize()
    clock = iter(x * 0.1 for x in range(1000))
    res = record(elm, ["rpm"], 1.0, clock=lambda: next(clock), sleep=lambda _s: None,
                 extra=lambda: {"Latitude": 59.33, "Longitude": 18.06, "Speed (GPS)": 40.0},
                 extra_units={"Latitude": "°", "Longitude": "°", "Speed (GPS)": "km/h"})  # fmt: skip
    assert set(res["Latitude"]) == {59.33} and res.unit("Speed (GPS)") == "km/h"


def test_the_shortcuts_for_a_phone() -> None:
    from nervus.gps import resolve_source

    assert resolve_source("hotspot") == "tcp:172.20.10.1:11123"  # an iPhone on its own hotspot, GPS2IP
    assert resolve_source("iPhone:5000") == "tcp:172.20.10.1:5000"
    assert resolve_source("udp") == "udp:11123"
    assert resolve_source(" COM4 ") == "COM4"


def _wait_for(check, seconds: float = 3.0) -> bool:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + seconds
    while not check() and time.monotonic() < deadline:
        time.sleep(0.02)
    return bool(check())


def test_a_phone_that_pushes_over_udp() -> None:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    gps = GpsReader(f"udp:{port}")
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        assert _wait_for(lambda: sender.sendto((RMC + "\r\n").encode(), ("127.0.0.1", port)) and gps.fix is not None)
        assert gps.values()["Longitude"] == pytest.approx(18.06)
    finally:
        sender.close()
        gps.close()


def test_a_dropped_phone_link_is_opened_again() -> None:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(2)
    port = server.getsockname()[1]
    second = threading.Event()

    def app() -> None:
        conn, _ = server.accept()
        conn.sendall((RMC + "\r\n").encode())
        time.sleep(0.1)
        conn.close()  # the phone locks: the link drops
        conn, _ = server.accept()  # and the reader comes back
        second.set()
        try:
            for _ in range(50):
                conn.sendall((GGA + "\r\n").encode())
                time.sleep(0.02)
        except OSError:
            pass
        finally:
            conn.close()

    threading.Thread(target=app, daemon=True).start()
    gps = GpsReader(f"tcp:127.0.0.1:{port}")
    try:
        assert _wait_for(second.is_set, 5.0)
        assert _wait_for(lambda: gps.fix is not None and gps.fix.latitude == pytest.approx(59 + 19.9 / 60), 3.0)
        assert gps.problem == ""
    finally:
        gps.close()
        server.close()


def test_nothing_at_the_address_says_what_to_check() -> None:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    with pytest.raises(OSError, match="nothing listens on port"):
        GpsReader(f"tcp:127.0.0.1:{port}")


def test_each_failure_says_what_to_check() -> None:
    import errno

    from nervus.gps import explain

    assert "Local Network" in explain("172.20.10.1", 11123, OSError(errno.EHOSTUNREACH, "No route to host"))
    assert "switch the GPS app on" in explain("172.20.10.1", 11123, ConnectionRefusedError(errno.ECONNREFUSED, "x"))
    assert "same network" in explain("172.20.10.1", 11123, TimeoutError())


def _free_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return int(port)


def test_a_phone_that_comes_later_is_found() -> None:
    """While recording, the GPS may be switched on after the recording started."""
    port = _free_port()
    gps = GpsReader(f"tcp:127.0.0.1:{port}", keep_trying=True)
    server = socket.socket()
    try:
        assert _wait_for(lambda: "nothing listens" in gps.problem) and gps.fix is None
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", port))
        server.listen(1)

        def app() -> None:
            conn, _ = server.accept()
            try:
                for _ in range(100):
                    conn.sendall((RMC + "\r\n").encode())
                    time.sleep(0.03)
            except OSError:
                pass
            finally:
                conn.close()

        threading.Thread(target=app, daemon=True).start()
        assert _wait_for(lambda: gps.fix is not None, 6.0) and gps.problem == ""
    finally:
        gps.close()
        server.close()


def test_try_a_source() -> None:
    from nervus.gps import try_source

    ok, text = try_source(f"tcp:127.0.0.1:{_free_port()}", wait=1.0)
    assert not ok and "nothing listens" in text
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)

    def app() -> None:
        conn, _ = server.accept()
        try:
            for _ in range(50):
                conn.sendall((RMC + "\r\n").encode())
                time.sleep(0.03)
        except OSError:
            pass
        finally:
            conn.close()

    threading.Thread(target=app, daemon=True).start()
    try:
        ok, text = try_source(f"tcp:127.0.0.1:{server.getsockname()[1]}", wait=3.0)
        assert ok and "59.33000" in text
    finally:
        server.close()
