"""Seed and key: the function that turns an ECU's seed into the key that unlocks it, from a Python file
(``key(seed) -> bytes``) or from the supplier's library (a Windows ``.dll``, or ``.so`` / ``.dylib``)::

    key = load_seed_key("SeedKey.dll", level=0x11)
    client.unlock(key, 0x11)

A library is a program: loading it runs its code with your rights, so load only the one the ECU's supplier gave
you. These interfaces are known:

- Vector's KeyGen (CANoe, CANape, many testers): ``GenerateKeyEx`` and ``GenerateKeyExOpt``;
- ASAM's for XCP (``XCP_ComputeKeyFromSeed``) and CCP (``ASAP1A_CCP_ComputeKeyFromSeed``).

A 32-bit DLL cannot be loaded by a 64-bit Python (and the other way round): the error says so.
"""

from __future__ import annotations

import ctypes
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nervus.core.errors import NervusError

LIBRARY_SUFFIXES = (".dll", ".so", ".dylib")
MAX_KEY = 64


class SeedKeyError(NervusError):
    pass


def load_seed_key(path: str | Path, level: int = 0x01, variant: str = "") -> Callable[[bytes], bytes]:
    """The key function of a Python file or a library (see the module docs). *level* is the security level a
    library computes keys for (change it later with ``key.level``); *variant* is passed to KeyGen libraries."""
    p = Path(path)
    if p.suffix.lower() in LIBRARY_SUFFIXES:
        return LibrarySeedKey(p, level, variant)
    namespace: dict[str, Any] = {}
    exec(compile(p.read_text(encoding="utf-8"), str(p), "exec"), namespace)
    fn = namespace.get("key")
    if not callable(fn):
        raise ValueError(f"{p} must define key(seed) -> bytes")
    return fn


class LibrarySeedKey:
    """The key function of a supplier's library (called like a Python one: ``key(seed) -> bytes``)."""

    def __init__(self, path: Path, level: int = 0x01, variant: str = "") -> None:
        self.path, self.level, self.variant = Path(path), level, variant
        try:
            self.lib = ctypes.CDLL(str(self.path.resolve()))
        except OSError as exc:
            bits = struct.calcsize("P") * 8
            raise SeedKeyError(f"{self.path.name} could not be loaded: {exc}. Nervus runs as {bits}-bit: the "
                               f"library must be {bits}-bit too (a 32-bit DLL needs a 32-bit Python).") from exc  # fmt: skip
        self.interface = next((n for n in ("GenerateKeyExOpt", "GenerateKeyEx", "XCP_ComputeKeyFromSeed",
                                           "ASAP1A_CCP_ComputeKeyFromSeed") if hasattr(self.lib, n)), None)  # fmt: skip
        if self.interface is None:
            raise SeedKeyError(f"{self.path.name} has none of the known functions (GenerateKeyEx, "
                               "GenerateKeyExOpt, XCP_ComputeKeyFromSeed, ASAP1A_CCP_ComputeKeyFromSeed)")  # fmt: skip

    def __repr__(self) -> str:
        return f"LibrarySeedKey({self.path.name!r}, {self.interface}, level=0x{self.level:02X})"

    def __call__(self, seed: bytes) -> bytes:
        seed = bytes(seed)
        seed_buf = (ctypes.c_ubyte * max(1, len(seed))).from_buffer_copy(seed or b"\0")
        key_buf = (ctypes.c_ubyte * MAX_KEY)()
        name = self.interface
        fn = getattr(self.lib, str(name))
        if name in ("GenerateKeyEx", "GenerateKeyExOpt"):
            size = ctypes.c_uint(0)
            args: list[Any] = [seed_buf, ctypes.c_uint(len(seed)), ctypes.c_uint(self.level),
                               ctypes.c_char_p(self.variant.encode())]  # fmt: skip
            if name == "GenerateKeyExOpt":
                args.append(ctypes.c_char_p(b""))
            args += [key_buf, ctypes.c_uint(MAX_KEY), ctypes.byref(size)]
            fn.restype = ctypes.c_int
            result = fn(*args)
            if result != 0:
                raise SeedKeyError(f"{self.path.name}: {name} failed (result {result}) for level 0x{self.level:02X}")
            return bytes(key_buf[: size.value])
        if name == "XCP_ComputeKeyFromSeed":
            size8 = ctypes.c_ubyte(MAX_KEY)
            fn.restype = ctypes.c_uint32
            result = fn(ctypes.c_ubyte(self.level), ctypes.c_ubyte(len(seed)), seed_buf, ctypes.byref(size8), key_buf)
            if result != 0:
                raise SeedKeyError(f"{self.path.name}: XCP_ComputeKeyFromSeed failed (result {result})")
            return bytes(key_buf[: size8.value])
        size16 = ctypes.c_ushort(0)
        fn.restype = ctypes.c_int
        ok = fn(seed_buf, ctypes.c_ushort(len(seed)), key_buf, ctypes.c_ushort(MAX_KEY), ctypes.byref(size16))
        if not ok:
            raise SeedKeyError(f"{self.path.name}: ASAP1A_CCP_ComputeKeyFromSeed failed")
        return bytes(key_buf[: size16.value])


LIBRARY_WARNING = ("{name} is a program library: loading it runs its code on this computer, with your rights. "
                   "Load it only if it comes from the ECU's supplier and you trust it.")  # fmt: skip
"""What the windows ask before loading a library."""
