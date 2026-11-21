"""Wires the library, shooting session, and button menu.

The harness does not load camera code, claim a memory map, or authorize a
hardware install. It only exercises the offline recipe workflows.
"""

from __future__ import annotations

from pathlib import Path

from camera.ui.menu import Menu
from core.settings.session import Session


class OfflineHarness:
    def __init__(self, sd_root: Path) -> None:
        self.session = Session.open(sd_root)
        self.menu = Menu(self.session)

    @property
    def hardware_safe(self) -> bool:
        return False
