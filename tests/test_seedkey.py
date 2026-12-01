import shutil
import subprocess
import sys

import pytest

from nervus.seedkey import LibrarySeedKey, SeedKeyError, load_seed_key

KEYGEN = r"""
#include <string.h>
int GenerateKeyEx(const unsigned char *seed, unsigned int n, const unsigned int level, const char *variant,
                  unsigned char *key, unsigned int max, unsigned int *size) {
    if (level != 0x11 || n > max) return 1;
    for (unsigned int k = 0; k < n; k++) key[k] = seed[k] ^ 0x5A ^ (unsigned char)strlen(variant);
    *size = n;
    return 0;
}
"""
XCP = r"""
unsigned int XCP_ComputeKeyFromSeed(unsigned char privilege, unsigned char n, unsigned char *seed,
                                    unsigned char *n_key, unsigned char *key) {
    for (unsigned char k = 0; k < n; k++) key[k] = (unsigned char)(seed[k] + privilege);
    *n_key = n;
    return 0;
}
"""


def _library(tmp_path, name: str, source: str):  # type: ignore[no-untyped-def]
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None or sys.platform == "win32":
        pytest.skip("no C compiler to build a test library")
    c = tmp_path / f"{name}.c"
    c.write_text(source)
    lib = tmp_path / f"{name}{'.dylib' if sys.platform == 'darwin' else '.so'}"
    subprocess.run([cc, "-shared", "-fPIC", "-o", str(lib), str(c)], check=True)
    return lib


def test_a_vector_keygen_library(tmp_path) -> None:  # type: ignore[no-untyped-def]
    key = load_seed_key(_library(tmp_path, "keygen", KEYGEN), level=0x11)
    assert isinstance(key, LibrarySeedKey) and key.interface == "GenerateKeyEx"
    assert key(b"\x01\x02\x03\x04") == bytes(b ^ 0x5A for b in b"\x01\x02\x03\x04")
    key.level = 0x01
    with pytest.raises(SeedKeyError, match="failed"):
        key(b"\x01\x02")


def test_an_xcp_key_library_unlocks_a_uds_ecu(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from nervus.uds import EXTENDED, DirectTransport, UdsClient, UdsServer

    key = load_seed_key(_library(tmp_path, "xcpkey", XCP), level=3)
    assert key(b"\x10\x20") == b"\x13\x23"
    server = UdsServer(seed_key=lambda seed: bytes((b + 3) & 0xFF for b in seed))
    client = UdsClient(DirectTransport(server))
    client.session(EXTENDED)
    client.unlock(key)
    assert server.unlocked


def test_libraries_without_a_known_function(tmp_path) -> None:  # type: ignore[no-untyped-def]
    lib = _library(tmp_path, "other", "int something(void) { return 1; }")
    with pytest.raises(SeedKeyError, match="none of the known functions"):
        load_seed_key(lib)
    (tmp_path / "broken.dll").write_bytes(b"MZ not really")
    with pytest.raises(SeedKeyError, match="could not be loaded"):
        load_seed_key(tmp_path / "broken.dll")
