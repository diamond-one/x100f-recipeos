"""Card settings. Auto-update is off unless a valid file says otherwise."""

from __future__ import annotations

import json
from typing import Any

from camera.x100f.capabilities import is_int
from core.documents import pretty_bytes
from core.safety import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, SCHEMA_VERSION, SettingsBlocked
from core.storage.atomic import atomic_write_bytes
from core.storage.library import clamp_page_size

SORTS = ("name", "simulation", "author")


class SettingsStore:
    def __init__(self, library: Any) -> None:
        self.library = library
        self.auto_update = False
        self.sort = "name"
        self.page_size = DEFAULT_PAGE_SIZE
        self.warnings: list[str] = []
        self.blocked = False
        self.unknown: dict[str, Any] = {}
        self.load()

    @property
    def path(self) -> Any:
        return self.library.root / "config" / "settings.json"

    def load(self) -> None:
        # A missing or broken file uses safe defaults. Auto-update stays off.
        self.auto_update = False
        self.sort = "name"
        self.page_size = DEFAULT_PAGE_SIZE
        self.warnings = []
        self.blocked = False
        self.unknown = {}
        path = self.path
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            self.blocked = True
            self.warnings.append(
                "settings.json is unreadable "
                f"({exc}). Using defaults. auto-update remains off. File not overwritten."
            )
            return
        if not isinstance(data, dict):
            self.blocked = True
            self.warnings.append(
                "settings.json is not an object. Using defaults. "
                "auto-update remains off. File not overwritten."
            )
            return
        self.unknown = {
            key: value
            for key, value in data.items()
            if key not in {"schema_version", "auto_update", "sort", "page_size"}
        }
        auto = data.get("auto_update", False)
        if not isinstance(auto, bool):
            self.warnings.append("auto_update is not a boolean. Treating it as off.")
            auto = False
        self.auto_update = auto
        sort = data.get("sort", "name")
        if sort not in SORTS:
            self.warnings.append(f"Unknown sort {sort!r}. Using name.")
            sort = "name"
        self.sort = sort
        page_size = data.get("page_size", DEFAULT_PAGE_SIZE)
        if not is_int(page_size):
            self.warnings.append("page_size is not an integer. Using 20.")
            page_size = DEFAULT_PAGE_SIZE
        self.page_size = clamp_page_size(int(page_size))
        if self.unknown:
            self.warnings.append(
                "preserved unknown settings fields: " + ", ".join(sorted(map(str, self.unknown)))
            )

    def save(self) -> None:
        if self.blocked:
            raise SettingsBlocked(
                "Settings file is malformed and will not be overwritten. auto-update remains off."
            )
        payload: dict[str, Any] = {
            "auto_update": self.auto_update,
            "page_size": self.page_size,
            "schema_version": SCHEMA_VERSION,
            "sort": self.sort,
        }
        payload.update(self.unknown)
        atomic_write_bytes(
            self.path,
            pretty_bytes(payload),
            policy=self.library.policy,
            before_replace=self.library.before_replace,
        )

    def set_auto_update(self, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("auto_update must be a boolean")
        self.auto_update = enabled
        self.save()

    def set_sort(self, sort: str) -> None:
        if sort not in SORTS:
            raise ValueError("sort must be name, simulation, or author")
        self.sort = sort
        self.save()
