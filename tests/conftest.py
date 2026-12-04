import os

import pytest

from nervus import Diagram
from nervus.blocks import Gain, Integrator, Scope, Step, Sum


@pytest.fixture
def first_order() -> Diagram:
    """dy/dt = (u - y) / tau with tau = 0.5 and a unit step at t = 0."""
    d = Diagram("first_order")
    u = d.add(Step(time=0.0, final=1.0), name="u")
    err = d.add(Sum(signs="+-"), name="err")
    k = d.add(Gain(gain=2.0), name="k")
    y = d.add(Integrator(), name="y")
    scope = d.add(Scope(num_inputs=2), name="scope")
    d.connect(u, err.in_port(0))
    d.connect(y, err.in_port(1))
    d.chain(err, k, y)
    d.connect(u, scope.in_port(0))
    d.connect(y, scope.in_port(1))
    return d


_EXIT_STATUS = 0


def pytest_sessionfinish(session, exitstatus) -> None:  # type: ignore[no-untyped-def]
    global _EXIT_STATUS
    _EXIT_STATUS = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config) -> None:  # type: ignore[no-untyped-def]
    """In CI, skip Python's interpreter teardown once results (and coverage) are reported.

    PySide6 can crash while Python deallocates its objects at exit ("none_dealloc"), which turns a green run
    red. The exit status of the test session is preserved.
    """
    if os.environ.get("NERVUS_HARD_EXIT") == "1":
        import sys

        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_EXIT_STATUS)


@pytest.fixture
def make_pki():  # type: ignore[no-untyped-def]
    """make_pki(folder): a made-up maker's CA, a vehicle certificate and a tester certificate signed by it
    (openssl, EC keys), for DoIP over TLS: a dict of their files."""

    def make(folder):  # type: ignore[no-untyped-def]
        """A made-up maker's CA, a vehicle certificate and a tester certificate signed by it (openssl, EC keys)."""
        import shutil
        import subprocess

        if shutil.which("openssl") is None:
            pytest.skip("no openssl to make test certificates")

        def run(*args: str) -> None:
            subprocess.run(["openssl", *args], cwd=folder, check=True, capture_output=True)

        ec = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes"]
        run(
            "req",
            "-x509",
            *ec,
            "-keyout",
            "ca.key",
            "-out",
            "ca.pem",
            "-days",
            "2",
            "-subj",
            "/CN=Test maker CA",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
        )
        for name, usage in (("vehicle", "serverAuth"), ("tester", "clientAuth")):
            (folder / f"{name}.ext").write_text(
                "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                f"extendedKeyUsage={usage}\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
                "subjectAltName=IP:127.0.0.1\n")  # fmt: skip
            run("req", *ec, "-keyout", f"{name}.key", "-out", f"{name}.csr", "-subj", f"/CN=Test {name}")
            run(
                "x509",
                "-req",
                "-in",
                f"{name}.csr",
                "-CA",
                "ca.pem",
                "-CAkey",
                "ca.key",
                "-CAcreateserial",
                "-out",
                f"{name}.pem",
                "-days",
                "2",
                "-extfile",
                f"{name}.ext",
            )
        return {k: str(folder / f"{k}.pem") for k in ("ca", "vehicle", "tester")} | {
            "vehicle_key": str(folder / "vehicle.key"), "tester_key": str(folder / "tester.key")}  # fmt: skip

    return make
