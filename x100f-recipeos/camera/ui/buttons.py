"""Physical-style controls for the simulated menu. There is no touchscreen."""

from __future__ import annotations

from enum import Enum


class Button(Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    OK = "ok"
    BACK = "back"
    MENU = "menu"
