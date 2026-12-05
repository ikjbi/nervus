"""Record the public Python API in tests/api/public_api.txt (see nervus.api and docs/python-api.md).

Run it when tests/test_public_api.py reports new names (or a deliberate, documented change):

    uv run python scripts/api_snapshot.py            # shows what changes, then writes the file
"""

from __future__ import annotations

import difflib
import sys
from pathlib import Path

from nervus.api import snapshot

FILE = Path(__file__).resolve().parent.parent / "tests" / "api" / "public_api.txt"


def main() -> int:
    new = snapshot()
    old = FILE.read_text(encoding="utf-8").splitlines() if FILE.exists() else []
    for line in difflib.unified_diff(old, new, "accepted", "now", lineterm="", n=0):
        print(line)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text("\n".join(new) + "\n", encoding="utf-8")
    print(f"{len(new)} lines in {FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
