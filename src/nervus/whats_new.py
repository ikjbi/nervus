"""What changed in each release, read from ``CHANGELOG.md`` (the repository's in a source checkout, the copy in the
package in an installed Nervus): for **Help ▸ What's New** and the window shown once after an update.

>>> notes = releases(changelog_text())
>>> notes[0].version, notes[0].date        # the newest first ("Unreleased" on a checkout with changes)
>>> news_since("0.4.1", "0.4.3", notes)    # what an update from 0.4.1 to 0.4.3 brought
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

RELEASES_URL = "https://github.com/ikjbi/nervus/releases"
UNRELEASED = "Unreleased"


@dataclass(frozen=True)
class Release:
    version: str
    """``0.4.3``, or ``Unreleased``."""
    date: str
    body: str
    """The release's notes (Markdown), without its heading."""

    @property
    def title(self) -> str:
        if self.version == UNRELEASED:
            return "Not released yet"
        return f"Nervus {self.version}" + (f" ({self.date})" if self.date else "")

    def markdown(self) -> str:
        return f"## {self.title}\n\n{self.body}"


def changelog_file() -> Path:
    here = Path(__file__).resolve().parent
    checkout = here.parent.parent / "CHANGELOG.md"
    return checkout if checkout.exists() else here / "CHANGELOG.md"


def changelog_text() -> str:
    try:
        return changelog_file().read_text(encoding="utf-8")
    except OSError:
        return ""


def releases(text: str) -> list[Release]:
    """The releases in a Keep a Changelog file, newest first (an empty Unreleased section is left out)."""
    out: list[Release] = []
    parts = re.split(r"^## \[([^\]]+)\][^\S\n]*(?:-[^\S\n]*([^\n]*))?\n", text, flags=re.MULTILINE)
    for k in range(1, len(parts) - 2, 3):
        version, date, body = parts[k].strip(), (parts[k + 1] or "").strip(), parts[k + 2].strip()
        if version == UNRELEASED and not body:
            continue
        out.append(Release(version, date, body))
    return out


def version_key(version: str) -> tuple[int, ...]:
    """``0.4.10`` > ``0.4.9``; text after the numbers is ignored."""
    return tuple(int(x) for x in re.findall(r"\d+", version.split("+")[0])[:3])


def news_since(seen: str, current: str, notes: list[Release]) -> list[Release]:
    """The releases after *seen* up to *current*, newest first (none when *current* is not newer)."""
    if not seen or version_key(current) <= version_key(seen):
        return []
    return [r for r in notes
            if r.version != UNRELEASED and version_key(seen) < version_key(r.version) <= version_key(current)]  # fmt: skip


def current_notes(current: str, notes: list[Release]) -> list[Release]:
    """What Help ▸ What's New shows: this version's notes, and those not released yet on a source checkout."""
    mine = [r for r in notes if r.version == current]
    unreleased = [r for r in notes if r.version == UNRELEASED]
    return unreleased + mine if unreleased else mine or notes[:1]
