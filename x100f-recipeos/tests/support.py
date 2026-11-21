"""Recipe fixtures for the offline engine tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from camera.ui.buttons import Button
from camera.ui.menu import Menu


def make_recipe(**overrides: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "schema_version": "1.0.0",
        "id": "recipe-a",
        "name": "Porta 400",
        "description": "daylight portrait",
        "author": "tester",
        "source_url": None,
        "film_simulation": "classic_chrome",
        "jpeg": {
            "dynamic_range": "200",
            "highlight_tone": 0,
            "shadow_tone": 0,
            "color": 1,
            "sharpness": 1,
            "noise_reduction": -1,
            "grain_effect": "weak",
        },
        "white_balance": {
            "mode": "daylight",
            "red_shift": 2,
            "blue_shift": -1,
            "kelvin": 5200,
            "custom_reference": {"status": "not_applicable"},
        },
        "feature_flags": {},
        "source_camera_generation": "x100f",
        "compatibility": {"unsupported_features": [], "warnings": []},
        "favorite_slot": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    for key, value in overrides.items():
        if key in {"jpeg", "white_balance", "compatibility", "feature_flags"} and isinstance(value, dict):
            document[key].update(value)
        else:
            document[key] = value
    return document


def write_recipe(path: Path, document: dict[str, Any]) -> None:
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def snapshot(path: Path) -> bytes:
    return path.read_bytes()


def press_until(menu: Menu, label: str, *, exact: bool = False) -> None:
    def matched() -> bool:
        current = menu.current_label()
        return current == label if exact else current.startswith(label)

    if matched():
        return
    for _ in range(40):
        menu.press(Button.DOWN)
        if matched():
            return
    for _ in range(40):
        menu.press(Button.UP)
        if matched():
            return
    raise AssertionError(menu.render())


def copied(document: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(document)
