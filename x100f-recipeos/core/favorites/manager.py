"""Exactly ten favorite slots.

Pinning uses the first free slot. When every slot is full, the caller must
choose a replacement. A malformed favorites file is shown as a warning and is
not overwritten, so a bad file cannot drop a shortcut and cannot crash the menu.
Missing recipe ids stay in their slot until the user unpins them.
"""

from __future__ import annotations

import json
from typing import Any

from camera.x100f.capabilities import is_int
from core.documents import pretty_bytes
from core.safety import (
    SCHEMA_VERSION,
    FavoritesBlocked,
    RecipeNotFound,
    RecipeOSError,
    ReplacementRequired,
)
from core.storage.atomic import atomic_write_bytes


class FavoritesManager:
    COUNT = 10

    def __init__(self, library: Any) -> None:
        self.library = library
        self.slots: list[str | None] = [None] * self.COUNT
        self.warnings: list[str] = []
        self.blocked = False
        self.unknown: dict[str, Any] = {}
        self.extras: list[dict[str, Any]] = [{} for _ in range(self.COUNT)]
        self.load()

    @property
    def path(self) -> Any:
        return self.library.root / "config" / "favorites.json"

    def load(self) -> None:
        self.slots = [None] * self.COUNT
        self.warnings = []
        self.blocked = False
        self.unknown = {}
        self.extras = [{} for _ in range(self.COUNT)]
        path = self.path
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            self._block(f"favorites.json is unreadable ({exc}). It was not overwritten.")
            return
        if not isinstance(data, dict) or not isinstance(data.get("slots"), list):
            self._block("favorites.json has an unexpected shape. It was not overwritten.")
            return
        slots = data["slots"]
        self.unknown = {
            key: value
            for key, value in data.items()
            if key not in {"schema_version", "slots"}
        }
        if len(slots) != self.COUNT:
            self._block(
                f"favorites.json has {len(slots)} slots; expected {self.COUNT}. "
                "The file was not overwritten."
            )
        self._parse_slots(slots)
        if self.unknown:
            self.warnings.append(
                "preserved unknown favorites fields: " + ", ".join(sorted(map(str, self.unknown)))
            )

    def save(self) -> None:
        if self.blocked:
            raise FavoritesBlocked(
                "Favorites file is malformed and will not be overwritten. Nothing was changed."
            )
        slots = []
        for index, recipe_id in enumerate(self.slots, start=1):
            item: dict[str, Any] = {"recipe_id": recipe_id, "slot": index}
            item.update(self.extras[index - 1])
            slots.append(item)
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "slots": slots,
        }
        payload.update(self.unknown)
        atomic_write_bytes(
            self.path,
            pretty_bytes(payload),
            policy=self.library.policy,
            before_replace=self.library.before_replace,
        )

    def slot_of(self, recipe_id: str) -> int | None:
        for index, stored in enumerate(self.slots, start=1):
            if stored == recipe_id:
                return index
        return None

    def first_free(self) -> int | None:
        for index, recipe_id in enumerate(self.slots, start=1):
            if recipe_id is None:
                return index
        return None

    def public_slots(self) -> list[dict[str, Any]]:
        return [
            {"recipe_id": recipe_id, "slot": index}
            for index, recipe_id in enumerate(self.slots, start=1)
        ]

    def pin(self, recipe_id: str, slot: int | None = None) -> int:
        if self.blocked:
            raise FavoritesBlocked(
                "Favorites file is malformed and will not be overwritten. Nothing was changed."
            )
        if self.library._valid_entry(recipe_id) is None:
            raise RecipeNotFound(recipe_id)
        existing = self.slot_of(recipe_id)
        if slot is None:
            if existing is not None:
                return existing
            free = self.first_free()
            if free is None:
                raise ReplacementRequired(self.public_slots())
            slot = free
        else:
            if not is_int(slot) or not 1 <= int(slot) <= self.COUNT:
                raise ValueError("slot must be an integer from 1 to 10")
            slot = int(slot)
            if existing is not None and existing != slot:
                self.slots[existing - 1] = None
        previous = self.slots[slot - 1]
        self.slots[slot - 1] = recipe_id
        self.save()
        self._mirror(recipe_id, self.slot_of(recipe_id))
        if previous and previous != recipe_id and self.slot_of(previous) is None:
            self._mirror(previous, None)
        return slot

    def unpin(self, slot: int) -> str | None:
        if self.blocked:
            raise FavoritesBlocked(
                "Favorites file is malformed and will not be overwritten. Nothing was changed."
            )
        if not is_int(slot) or not 1 <= int(slot) <= self.COUNT:
            raise ValueError("slot must be an integer from 1 to 10")
        slot = int(slot)
        previous = self.slots[slot - 1]
        self.slots[slot - 1] = None
        self.save()
        if previous and self.slot_of(previous) is None:
            self._mirror(previous, None)
        return previous

    def swap(self, slot_a: int, slot_b: int) -> None:
        if self.blocked:
            raise FavoritesBlocked(
                "Favorites file is malformed and will not be overwritten. Nothing was changed."
            )
        for slot in (slot_a, slot_b):
            if not is_int(slot) or not 1 <= int(slot) <= self.COUNT:
                raise ValueError("slot must be an integer from 1 to 10")
        left = int(slot_a)
        right = int(slot_b)
        self.slots[left - 1], self.slots[right - 1] = (
            self.slots[right - 1],
            self.slots[left - 1],
        )
        self.save()
        for slot in (left, right):
            recipe_id = self.slots[slot - 1]
            if recipe_id and self.slot_of(recipe_id) == slot:
                self._mirror(recipe_id, slot)

    def display(self, slot: int) -> dict[str, Any]:
        if not is_int(slot) or not 1 <= int(slot) <= self.COUNT:
            raise ValueError("slot must be an integer from 1 to 10")
        recipe_id = self.slots[int(slot) - 1]
        if recipe_id is None:
            return {"slot": int(slot), "recipe_id": None, "state": "empty", "name": ""}
        entry = self.library._valid_entry(recipe_id)
        if entry is None:
            return {
                "slot": int(slot),
                "recipe_id": recipe_id,
                "state": "missing",
                "name": "",
            }
        return {
            "slot": int(slot),
            "recipe_id": recipe_id,
            "state": "ok",
            "name": entry.name,
        }

    def _parse_slots(self, slots: list[Any]) -> None:
        seen_slots: set[int] = set()
        for item in slots:
            if not isinstance(item, dict):
                self._block("A favorite entry is not an object. The file was not overwritten.")
                continue
            slot_value = item.get("slot")
            if not is_int(slot_value):
                self._block("A favorite entry has a non-integer slot. The file was not overwritten.")
                continue
            slot = int(slot_value)
            if not 1 <= slot <= self.COUNT:
                self._block(
                    f"Favorite slot {slot} is outside 1-10. The file was not overwritten."
                )
                continue
            if slot in seen_slots:
                self._block(f"Favorite slot {slot} is duplicated. The file was not overwritten.")
                continue
            seen_slots.add(slot)
            recipe_id = item.get("recipe_id")
            if recipe_id is None:
                parsed = None
            elif isinstance(recipe_id, str) and recipe_id:
                parsed = recipe_id
            else:
                self._block(f"C{slot} has a malformed recipe id. The file was not overwritten.")
                continue
            self.slots[slot - 1] = parsed
            self.extras[slot - 1] = {
                key: value
                for key, value in item.items()
                if key not in {"slot", "recipe_id"}
            }
        owners: dict[str, int] = {}
        for index, recipe_id in enumerate(self.slots, start=1):
            if not recipe_id:
                continue
            if recipe_id in owners:
                self.warnings.append(
                    f"{recipe_id} is referenced by C{owners[recipe_id]} and C{index}. "
                    "Both references are kept."
                )
            else:
                owners[recipe_id] = index

    def _block(self, message: str) -> None:
        self.blocked = True
        if message not in self.warnings:
            self.warnings.append(message)

    def _mirror(self, recipe_id: str, slot: int | None) -> None:
        try:
            self.library.set_favorite_slot(recipe_id, slot)
        except RecipeOSError as exc:
            self.library.warnings.append(
                f"Favorite slot was saved. The recipe file hint was not updated ({exc})."
            )
