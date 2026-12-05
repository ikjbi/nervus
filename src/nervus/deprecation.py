"""Keeping old names working while they are replaced: the deprecation rules of Nervus's public API.

A public function, class or constant (see :mod:`nervus.api`) is not removed or renamed at once. It keeps working
under its old name for at least one minor release, and using it warns (:class:`DeprecationWarning`, which says
what to use instead and from when it will be gone)::

    # in the module that had it
    from nervus.deprecation import deprecated, moved

    old_name = deprecated(new_name, "old_name", since="0.4", remove_in="0.6")   # a function or class
    __getattr__ = moved({"OLD_CONSTANT": ("nervus.other", "NEW_CONSTANT", "0.4", "0.6")})  # a module attribute

The changelog lists every deprecation under *Deprecated*, and its removal under *Removed*.
"""

from __future__ import annotations

import functools
import importlib
import warnings
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")


def _message(old: str, new: str, since: str, remove_in: str) -> str:
    return f"{old} is deprecated since Nervus {since} and goes in {remove_in}: use {new}"


def deprecated(new: T, old_name: str, since: str, remove_in: str) -> T:
    """*new* (a function or class) under its old name, warning on every use."""
    message = _message(old_name, getattr(new, "__qualname__", str(new)), since, remove_in)
    if isinstance(new, type):
        cls = new

        class Old(cls):  # type: ignore[valid-type, misc]
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                warnings.warn(message, DeprecationWarning, stacklevel=2)
                super().__init__(*args, **kwargs)

        Old.__name__ = Old.__qualname__ = old_name
        Old.__doc__ = f"Deprecated: {message}."
        return Old  # type: ignore[return-value]
    function: Callable[..., Any] = new  # type: ignore[assignment]

    @functools.wraps(function)
    def old(*args: Any, **kwargs: Any) -> Any:
        warnings.warn(message, DeprecationWarning, stacklevel=2)
        return function(*args, **kwargs)

    old.__name__ = old.__qualname__ = old_name
    old.__doc__ = f"Deprecated: {message}."
    return old  # type: ignore[return-value]


def moved(names: dict[str, tuple[str, str, str, str]]) -> Callable[[str], Any]:
    """A module ``__getattr__`` for attributes that moved or were renamed: {old name: (module, new name, since,
    removed in)}. The old name still gives the new object, with a warning."""

    def module_getattr(name: str) -> Any:
        if name not in names:
            raise AttributeError(name)
        module, new, since, remove_in = names[name]
        warnings.warn(_message(name, f"{module}.{new}", since, remove_in), DeprecationWarning, stacklevel=2)
        return getattr(importlib.import_module(module), new)

    return module_getattr


__all__ = ["deprecated", "moved"]
