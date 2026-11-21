"""Make the source tree importable when pytest is launched from this directory."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "tools" / "recipe-cli", ROOT / "tools" / "sd-package-builder"):
    entry = str(extra)
    if entry not in sys.path:
        sys.path.insert(0, entry)
