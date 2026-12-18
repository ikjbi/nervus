"""Nervus's public Python API: which modules and names scripts may rely on.

The modules in :data:`PUBLIC_MODULES` are public. In each, the names in its ``__all__`` (or, without one, the
classes, functions and constants it defines whose names do not start with ``_``) are public, with the public
methods and attributes of the classes. Everything else is internal: ``nervus.gui``, names with a leading ``_``,
and the modules not listed here. Internal code can change in any release.

Public names follow the rules in the *Python API* guide (``docs/python-api.md``): a name is not removed or
changed incompatibly without first being deprecated (it keeps working with a :class:`DeprecationWarning` for at
least one minor release, see :mod:`nervus.deprecation`), and from 1.0 on Nervus follows semantic versioning.

:func:`snapshot` describes the API as text, one line per name with its signature; ``tests/api/public_api.txt``
keeps the last accepted one, and a test compares the two (``scripts/api_snapshot.py`` accepts a change).
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import re
from collections.abc import Iterator
from types import ModuleType
from typing import Any

PUBLIC_MODULES: tuple[tuple[str, str], ...] = (
    ("nervus", "models: load, save, simulate; the main classes"),
    ("nervus.core", "diagrams, blocks, the workspace, test cases, requirements, the data dictionary"),
    ("nervus.blocks", "the block library"),
    ("nervus.io", "model files"),
    ("nervus.sim", "simulation and its results"),
    ("nervus.testing", "running test cases, suites and reports"),
    ("nervus.sweep", "parameter sweeps and Monte Carlo runs"),
    ("nervus.analysis", "linearisation, Bode, step response, PID tuning"),
    ("nervus.coverage", "model coverage"),
    ("nervus.library", "component libraries"),
    ("nervus.interface", "the interface of a component: its ports, rates and parameters"),
    ("nervus.profiler", "the time of each block in a run"),
    ("nervus.templates", "model templates to start from"),
    ("nervus.trace", "tracing a signal through subsystems, Goto/From, buses and data stores"),
    ("nervus.codegen", "C code generation"),
    ("nervus.circuit", "electric circuits"),
    ("nervus.spice", "SPICE netlists"),
    ("nervus.cycles", "drive cycles"),
    ("nervus.obd", "OBD-II: adapters, the standard values, recording"),
    ("nervus.obd_custom", "manufacturer PIDs (.nervpid files)"),
    ("nervus.pid_discovery", "finding a car's manufacturer PIDs"),
    ("nervus.car_file", "car profiles (.nervcar): PIDs, CAN messages and the car in one file"),
    ("nervus.car", "the car's fuel, engine size and mass: fuel and power estimates"),
    ("nervus.obd_link", "connections to OBD adapters (serial, Bluetooth LE, WiFi)"),
    ("nervus.obd_can", "OBD-II over a CAN interface"),
    ("nervus.obd_sim", "a simulated car that answers OBD-II"),
    ("nervus.can", "DBC files, packing and unpacking"),
    ("nervus.canbus", "simulated CAN buses"),
    ("nervus.can_monitor", "monitoring, recording and replaying a real bus"),
    ("nervus.can_elm", "an OBD adapter as a CAN listener"),
    ("nervus.can_reverse", "finding a car's messages (reverse engineering)"),
    ("nervus.practice_car", "the made-up car of the sniffing tutorial"),
    ("nervus.j1939", "J1939 (trucks and machines)"),
    ("nervus.lin", "LIN"),
    ("nervus.someip", "SOME/IP"),
    ("nervus.uds", "UDS diagnostics"),
    ("nervus.kwp", "KWP2000 diagnostics"),
    ("nervus.doip", "diagnostics over IP"),
    ("nervus.kline", "the K-line"),
    ("nervus.flashing", "flashing an ECU safely"),
    ("nervus.xcp", "XCP measurement and calibration"),
    ("nervus.ccp", "CCP measurement and calibration"),
    ("nervus.a2l", "A2L files"),
    ("nervus.datasets", "calibration data sets: HEX, S-records, DCM, CDF"),
    ("nervus.cal_history", "the history of a calibration: who changed what, when and why"),
    ("nervus.mdf", "MDF4 measurement files"),
    ("nervus.logs", "vehicle logs: CSV, CAN logs, GPS"),
    ("nervus.inspector_project", "Data Inspector projects"),
    ("nervus.dashboard", "dashboards"),
    ("nervus.experiment", "calibration experiments"),
    ("nervus.triggers", "recording triggers"),
    ("nervus.deprecation", "keeping old names working while they are replaced"),
)
"""(module, what it is for): the modules whose public names scripts may rely on."""


def public_names(module: ModuleType) -> list[str]:
    """The public names of *module*: its ``__all__``, or what it defines itself without a leading ``_``."""
    declared = getattr(module, "__all__", None)
    if declared is not None:
        return sorted(str(n) for n in declared if not str(n).startswith("_") or n == "__version__")
    names = []
    for name, value in list(vars(module).items()):
        if name.startswith("_") or inspect.ismodule(value):
            continue
        if inspect.isclass(value) or inspect.isfunction(value):
            if getattr(value, "__module__", None) != module.__name__:
                continue  # imported from elsewhere
        elif name in getattr(module, "__annotations__", {}) or name.isupper():
            pass  # a constant
        else:
            continue  # an imported or helper object
        names.append(name)
    return sorted(names)


_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")


def _signature(obj: Any) -> str:
    try:
        text = str(inspect.signature(obj))
    except (TypeError, ValueError):
        return "(…)"
    return _ADDRESS.sub("", text)


def _members(cls: type) -> Iterator[str]:
    """The public methods, properties and fields of a class, as snapshot lines (after the class itself)."""
    if dataclasses.is_dataclass(cls):
        for f in dataclasses.fields(cls):
            if not f.name.startswith("_"):
                yield f".{f.name}: {f.type if isinstance(f.type, str) else getattr(f.type, '__name__', f.type)}"
    if issubclass(cls, enum.Enum):
        for member in cls:
            yield f".{member.name} = {member.value!r}"
        return
    for name, value in sorted(list(vars(cls).items())):
        if name.startswith("_"):
            continue
        if isinstance(value, property):
            yield f".{name}: property"
        elif isinstance(value, staticmethod | classmethod):
            yield f".{name}{_signature(value.__func__)} [{type(value).__name__}]"
        elif inspect.isfunction(value):
            yield f".{name}{_signature(value)}"


def describe(module_name: str) -> list[str]:
    """The snapshot lines of one public module."""
    module = importlib.import_module(module_name)
    lines = []
    for name in public_names(module):
        if not hasattr(module, name):
            lines.append(f"{module_name}.{name}  MISSING (in __all__ but not defined)")
            continue
        value = getattr(module, name)
        where = f"{module_name}.{name}"
        if inspect.isclass(value) and issubclass(value, enum.Enum):  # (its signature differs between Pythons)
            lines.append(f"{where} [enum]")
            lines.extend(f"{where}{member}" for member in _members(value))
        elif inspect.isclass(value):
            lines.append(f"{where}{_signature(value)} [class]")
            lines.extend(f"{where}{member}" for member in _members(value))
        elif callable(value) and not inspect.ismodule(value):
            lines.append(f"{where}{_signature(value)}")
        elif inspect.ismodule(value):
            lines.append(f"{where} [module]")
        else:
            lines.append(f"{where}: {type(value).__name__}")
    return lines


def snapshot() -> list[str]:
    """The whole public API, one line per name (and per method or field of a class), sorted."""
    return sorted(line for module_name, _what in PUBLIC_MODULES for line in describe(module_name))


def _summary(obj: Any) -> str:
    """The first paragraph of a docstring, on one line."""
    doc = inspect.getdoc(obj) or ""
    return " ".join(doc.split("\n\n")[0].split())


def reference_markdown() -> str:
    """The API reference page (``docs/api-reference.md``): every public module with its names, signatures and
    the first paragraph of their docstrings, a section per module and per name (so the help's search finds
    them)."""
    out = ["# Python API reference", "",
           "Every public module and name of Nervus (see [Python API](python-api.md) for what *public* promises), "
           "made from the code's own documentation. `help(name)` in Python shows the whole of it.", ""]  # fmt: skip
    for module_name, what in PUBLIC_MODULES:
        module = importlib.import_module(module_name)
        out += [f"## {module_name}", "", f"*{what[0].upper()}{what[1:]}.* {_summary(module)}", ""]
        for name in public_names(module):
            value = getattr(module, name, None)
            if value is None or inspect.ismodule(value):
                continue
            if inspect.isclass(value) and issubclass(value, enum.Enum):
                out += [f"### {name}", "", f"`{module_name}.{name}`: " + ", ".join(m.name for m in value), ""]
            elif inspect.isclass(value) or callable(value):
                sig = "" if inspect.isclass(value) and issubclass(value, BaseException) else _signature(value)
                sig = re.sub(r"(: |-> )'([^']*)'", r"\1\2", sig)  # the annotations without their quotes
                out += [f"### {name}", "", f"`{module_name}.{name}{sig}`", "", _summary(value) or "", ""]
                if inspect.isclass(value) and not issubclass(value, BaseException):
                    members = [m for m in _members(value) if "(" in m or ": property" in m]
                    if members:
                        out += [f"- `{m.split('(')[0].split(':')[0].lstrip('.')}`" + (
                            f": {_summary(getattr(value, m.split('(')[0].split(':')[0].lstrip('.'), None))}"
                            if _summary(getattr(value, m.split('(')[0].split(':')[0].lstrip('.'), None)) else "")
                            for m in members]  # fmt: skip
                        out.append("")
            else:
                out += [f"### {name}", "", f"`{module_name}.{name}`: {type(value).__name__}", ""]
    return "\n".join(out).rstrip() + "\n"
