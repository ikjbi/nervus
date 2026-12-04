import socket

import pytest

from nervus.doip import ALIVE_REQUEST, DoipServer, DoipTransport, discover, message
from nervus.uds import UdsClient, UdsError, UdsServer


@pytest.fixture
def gateway():  # type: ignore[no-untyped-def]
    srv = DoipServer(UdsServer(dids={0xF190: b"WVWZZZ1KZAW000001"}), vin="WVWZZZ1KZAW000001", port=0)
    yield srv
    srv.close()


def test_uds_over_doip(gateway) -> None:  # type: ignore[no-untyped-def]
    transport = DoipTransport("127.0.0.1", target=0x1001, port=gateway.port)
    try:
        client = UdsClient(transport)
        assert client.read_did(0xF190) == b"WVWZZZ1KZAW000001"
        assert transport.entity == 0x1001
    finally:
        transport.close()


def test_an_unknown_target_is_refused(gateway) -> None:  # type: ignore[no-untyped-def]
    transport = DoipTransport("127.0.0.1", target=0x2002, port=gateway.port)
    try:
        with pytest.raises(UdsError, match="unknown target"):
            UdsClient(transport).read_did(0xF190)
    finally:
        transport.close()


def test_discovery(gateway) -> None:  # type: ignore[no-untyped-def]
    found = discover(timeout=0.5, broadcast="127.0.0.1", port=gateway.port)
    assert [(v.vin, v.address) for v in found] == [("WVWZZZ1KZAW000001", 0x1001)]


def test_alive_checks_are_answered() -> None:
    # a gateway that asks "alive?" before it answers
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    import threading

    got: list[bytes] = []

    def gateway() -> None:
        conn, _ = server.accept()
        conn.recv(4096)  # routing activation
        conn.sendall(message(0x0006, bytes([0x0E, 0x00, 0x10, 0x01, 0x10]) + bytes(4)))
        conn.recv(4096)  # the diagnostic request
        conn.sendall(message(ALIVE_REQUEST))
        got.append(conn.recv(4096))
        conn.sendall(message(0x8001, bytes([0x10, 0x01, 0x0E, 0x00, 0x62, 0xF1, 0x90, 0x41])))
        conn.close()

    threading.Thread(target=gateway, daemon=True).start()
    t = DoipTransport("127.0.0.1", port=port)
    try:
        assert UdsClient(t).read_did(0xF190) == b"A"
        assert got and got[0][2:4] == b"\x00\x08"  # an alive check response
    finally:
        t.close()
        server.close()


def test_doip_over_tls(tmp_path, make_pki) -> None:  # type: ignore[no-untyped-def]
    from nervus.doip import TlsOptions

    pki = make_pki(tmp_path)
    gateway = DoipServer(UdsServer(dids={0xF190: b"WVWZZZ1KZAW000001"}), port=0, tls_port=0, tls_only=True,
                         tls_cert=pki["vehicle"], tls_key=pki["vehicle_key"], tls_ca=pki["ca"])  # fmt: skip
    try:
        with pytest.raises(UdsError, match="TLS"):  # a plain connection: refused, with a hint
            DoipTransport("127.0.0.1", port=gateway.port)
        with pytest.raises(UdsError, match="TLS"):  # the vehicle wants the tester's certificate
            DoipTransport("127.0.0.1", port=gateway.tls_port, tls=TlsOptions(ca=pki["ca"]))
        options = TlsOptions(ca=pki["ca"], cert=pki["tester"], key=pki["tester_key"])
        transport = DoipTransport("127.0.0.1", port=gateway.tls_port, tls=options)
        try:
            assert transport.secure.startswith("TLSv1.") and "Test vehicle" in transport.secure
            assert UdsClient(transport).read_did(0xF190) == b"WVWZZZ1KZAW000001"
        finally:
            transport.close()
    finally:
        gateway.close()

    (tmp_path / "other").mkdir()
    other = make_pki(tmp_path / "other")
    gateway = DoipServer(UdsServer(), port=0, tls_port=0, tls_cert=other["vehicle"], tls_key=other["vehicle_key"])
    try:
        with pytest.raises(UdsError, match="no TLS connection"):  # a vehicle certificate of another maker
            DoipTransport("127.0.0.1", port=gateway.tls_port, tls=TlsOptions(ca=pki["ca"]))
        unchecked = DoipTransport("127.0.0.1", port=gateway.tls_port, tls=TlsOptions(verify=False))
        assert "not checked" in unchecked.secure
        unchecked.close()
    finally:
        gateway.close()
