"""The public Python API (nervus.api) does not change by accident: it is compared with tests/api/public_api.txt.

New names: accept them with ``uv run python scripts/api_snapshot.py``. A removed or changed name breaks scripts:
deprecate it first (nervus.deprecation), say so in the changelog, and accept the change the same way.
"""

import importlib
import warnings
from pathlib import Path

import pytest

from nervus.api import PUBLIC_MODULES, public_names, snapshot

ACCEPTED = Path(__file__).parent / "api" / "public_api.txt"


def _name(line: str) -> str:
    """The name a snapshot line is about (without its signature)."""
    for stop in ("(", ":", " ", "["):
        line = line.split(stop, 1)[0]
    return line


def test_the_public_api_is_as_accepted() -> None:
    accepted = ACCEPTED.read_text(encoding="utf-8").splitlines()
    now = snapshot()
    gone = sorted(set(accepted) - set(now))
    new = sorted(set(now) - set(accepted))
    removed = [line for line in gone if _name(line) not in {_name(n) for n in new}]
    changed = [line for line in gone if line not in removed]
    added = [line for line in new if _name(line) not in {_name(g) for g in gone}]
    message = []
    if removed:
        message.append("REMOVED (scripts that use them break; deprecate first, see nervus.deprecation):\n  "
                       + "\n  ".join(removed))  # fmt: skip
    if changed:
        message.append("CHANGED (check that old calls still work; else deprecate):\n  " + "\n  ".join(
            f"{g}\n   now: {next(n for n in new if _name(n) == _name(g))}" for g in changed))  # fmt: skip
    if added:
        message.append("ADDED:\n  " + "\n  ".join(added))
    assert not message, ("\n\n".join(message) + "\n\nIf this is meant: uv run python scripts/api_snapshot.py, and "
                         "say so in CHANGELOG.md (Changed / Deprecated / Removed for anything not added).")  # fmt: skip


def test_every_public_module_imports_and_its_names_exist() -> None:
    for module_name, what in PUBLIC_MODULES:
        module = importlib.import_module(module_name)
        assert what and module.__doc__, f"{module_name} needs a docstring"
        for name in public_names(module):
            assert hasattr(module, name), f"{module_name}.{name} is public but not there"


def test_internal_code_is_not_public() -> None:
    modules = [m for m, _w in PUBLIC_MODULES]
    assert not any(m.startswith("nervus.gui") for m in modules)
    for line in snapshot():
        module = max((m for m in modules if line.startswith(m + ".")), key=len)
        top = line[len(module) + 1 :].split(".")[0].split("(")[0].split(":")[0].split(" ")[0]
        assert not top.startswith("_") or top == "__version__", line


def test_an_old_name_keeps_working_with_a_warning() -> None:
    from nervus.deprecation import deprecated, moved

    def new_function(x: int) -> int:
        return 2 * x

    class NewClass:
        def __init__(self, x: int) -> None:
            self.x = x

    old_function = deprecated(new_function, "old_function", since="0.4", remove_in="0.6")
    old_class = deprecated(NewClass, "OldClass", since="0.4", remove_in="0.6")
    with pytest.warns(DeprecationWarning, match="old_function is deprecated since Nervus 0.4 and goes in 0.6"):
        assert old_function(3) == 6
    with pytest.warns(DeprecationWarning, match="OldClass"):
        obj = old_class(4)
    assert isinstance(obj, NewClass) and obj.x == 4
    getattr_ = moved({"OLD_PIDS": ("nervus.obd", "PIDS", "0.4", "0.6")})
    with pytest.warns(DeprecationWarning, match="use nervus.obd.PIDS"):
        assert "rpm" in getattr_("OLD_PIDS")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(AttributeError):
            getattr_("NOT_THERE")


def test_the_reference_page_is_made_from_the_code() -> None:
    from nervus.api import reference_markdown

    page = Path(__file__).parents[1] / "docs" / "api-reference.md"
    assert page.read_text(encoding="utf-8") == reference_markdown(), "run uv run python scripts/gen_block_reference.py"
