"""Exception types raised by Nervus."""

from __future__ import annotations


class NervusError(Exception):
    """Base class for all Nervus errors."""


class ParameterError(NervusError, ValueError):
    """A block parameter has an invalid value."""


class ModelError(NervusError):
    """The diagram is structurally invalid (bad connections, widths, sample times, ...).

    ``blocks`` names the blocks involved, so a GUI can highlight them.
    """

    def __init__(self, message: str, blocks: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.blocks = blocks


class AlgebraicLoopError(ModelError):
    """A cycle of direct-feedthrough blocks without any state to break it."""


class SimulationError(NervusError):
    """An error that occurred while the simulation was running."""

    def __init__(self, message: str, blocks: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.blocks = blocks


class MissingDependencyError(ParameterError):
    """An optional package that a block needs is not installed (see :func:`install_hint`)."""


def install_hint(extra: str) -> str:
    """How to install an optional part of Nervus into the Python that runs it: ``uv sync --all-extras`` in a
    source checkout (``uv sync --extra obd`` alone would take the other extras, such as the GUI, away again),
    else pip of this very Python (a plain ``pip`` may belong to another one)."""
    import sys
    from pathlib import Path

    package = Path(__file__).resolve().parents[1]
    if package.parent.name == "src" and (package.parents[1] / "pyproject.toml").is_file():
        return "in the Nervus folder, run: uv sync --all-extras  (then start Nervus again)"
    return f'run: "{sys.executable}" -m pip install "nervus[{extra}]"  (then start Nervus again)'
