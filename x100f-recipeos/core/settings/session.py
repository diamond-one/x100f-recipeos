"""Active shooting state.

Loading a recipe copies it into the working set and does not write the file.
Later edits stay temporary until Save Changes, Save As New, or Discard.
Auto-update writes through only when settings say so, and that option is off
by default. If the library cannot be opened, stock settings still shoot.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from camera.x100f.capabilities import FILM_SIMULATIONS, WHITE_BALANCE_MODES
from core.documents import (
    apply_edit,
    blank_recipe,
    now_iso,
    same_photo_state,
    stock_working,
)
from core.safety import (
    LibraryUnavailable,
    RecipeOSError,
    UnsavedEdits,
    ValidationFailed,
)
from core.storage.library import Library


class Session:
    def __init__(self, *, library: Library | None, warning: str | None) -> None:
        self.library = library
        self.library_ok = library is not None
        self.warning = warning
        self._stock_snapshot = stock_working()
        self.working = copy.deepcopy(self._stock_snapshot)
        self.saved: dict[str, Any] | None = None
        self.bound_id: str | None = None
        self.source = "stock"
        self._dirty = False
        self.notes: list[str] = []

    @classmethod
    def open(cls, sd_root: Path) -> Session:
        try:
            library = Library.open(sd_root)
        except RecipeOSError as exc:
            return cls(library=None, warning=str(exc))
        warning = None
        if library.warnings:
            warning = library.warnings[0]
        return cls(library=library, warning=warning)

    @property
    def dirty(self) -> bool:
        return self._dirty

    @property
    def auto_update(self) -> bool:
        if self.library is None or self.library.settings is None:
            return False
        return bool(self.library.settings.auto_update)

    def can_shoot(self) -> bool:
        return True

    def shooting_settings(self) -> dict[str, Any]:
        film = self.working.get("film_simulation")
        wb = self.working.get("white_balance") or {}
        mode = wb.get("mode")
        return {
            "auto_update": self.auto_update,
            "can_shoot": True,
            "dirty": self.dirty,
            "film_simulation": film,
            "film_simulation_supported": film in FILM_SIMULATIONS,
            "jpeg": copy.deepcopy(self.working.get("jpeg")),
            "library_ok": self.library_ok,
            "name": self.working.get("name"),
            "recipe_id": self.bound_id,
            "render_supported": film in FILM_SIMULATIONS and mode in WHITE_BALANCE_MODES,
            "source": self.source,
            "warning": self.warning,
            "white_balance": copy.deepcopy(wb),
        }

    def load_recipe(
        self,
        recipe_id: str,
        *,
        discard_temporary: bool = False,
        save_first: bool = False,
    ) -> None:
        library = self.require_library()
        if self.dirty and not discard_temporary and not save_first:
            raise UnsavedEdits(
                "Save Changes, Save As New, or Discard before loading another recipe."
            )
        if self.dirty and save_first:
            self.save_changes()
        if self.dirty and discard_temporary:
            self.discard()
        self._bind(library.read_recipe(recipe_id))

    def edit(self, **changes: Any) -> list[str]:
        proposed = copy.deepcopy(self.working)
        notes = apply_edit(proposed, changes)
        self.working = proposed
        self.notes.extend(notes)
        self._recompute_dirty()
        if self.auto_update and self.dirty and self.bound_id and self.library_ok:
            self.save_changes()
        return notes

    def discard(self) -> None:
        if self.source == "recipe" and self.saved is not None:
            self.working = copy.deepcopy(self.saved)
        else:
            self.working = copy.deepcopy(self._stock_snapshot)
            self.source = "stock"
            self.bound_id = None
            self.saved = None
        self._dirty = False

    def save_changes(self) -> None:
        library = self.require_library()
        if not self.bound_id or self.saved is None:
            raise RecipeOSError("No saved recipe to update. Use Save As New.")
        updated = copy.deepcopy(self.saved)
        _overlay_photo(updated, self.working)
        if library.favorites is not None and not library.favorites.blocked:
            updated["favorite_slot"] = library.favorites.slot_of(self.bound_id)
        stored = library.replace_document(updated, touch_updated=True)
        self._bind(stored)

    def save_as_new(self, name: str | None = None) -> str:
        library = self.require_library()
        chosen = (name or self.suggested_name()).strip()
        if not chosen or len(chosen) > 64:
            raise ValidationFailed(["name must be 1..64 characters"])
        document = self._materialize(chosen)
        plan = library.import_documents(
            [("save-as-new", document)],
            allow_duplicate_content=True,
        )[0]
        if plan.action != "add":
            raise ValidationFailed([plan.reason or "could not save a new recipe"])
        self._bind(library.read_recipe(document["id"]))
        return document["id"]

    def suggested_name(self) -> str:
        base = str(self.working.get("name") or "Recipe")
        if base == "Stock":
            return "New recipe"
        suffix = " copy"
        return f"{base[: 64 - len(suffix)]}{suffix}"

    def pin(self, recipe_id: str, slot: int | None = None) -> int:
        library = self.require_library()
        chosen = library.favorites.pin(recipe_id, slot=slot)
        self._sync_bound_favorite()
        return chosen

    def unpin(self, slot: int) -> str | None:
        library = self.require_library()
        previous = library.favorites.unpin(slot)
        self._sync_bound_favorite()
        return previous

    def swap_favorites(self, slot_a: int, slot_b: int) -> None:
        library = self.require_library()
        library.favorites.swap(slot_a, slot_b)
        self._sync_bound_favorite()

    def delete_recipe(self, recipe_id: str, *, confirm: bool = False) -> int | None:
        library = self.require_library()
        slot = library.delete(recipe_id, confirm=confirm)
        if self.bound_id == recipe_id:
            self.saved = None
            self.bound_id = None
            self.source = "stock"
            self.working = copy.deepcopy(self._stock_snapshot)
            self._dirty = False
        return slot

    def duplicate_recipe(self, recipe_id: str) -> str:
        library = self.require_library()
        source = library.read_recipe(recipe_id)
        copy_doc = copy.deepcopy(source)
        from core.documents import new_id

        copy_doc["id"] = new_id()
        copy_doc["name"] = _copy_name(str(source.get("name") or "Recipe"))
        copy_doc["favorite_slot"] = None
        now = now_iso()
        copy_doc["created_at"] = now
        copy_doc["updated_at"] = now
        plan = library.import_documents(
            [("duplicate", copy_doc)],
            allow_duplicate_content=True,
        )[0]
        if plan.action != "add":
            raise ValidationFailed([plan.reason or "could not duplicate"])
        return copy_doc["id"]

    def export_recipe(self, recipe_id: str) -> Path:
        return self.require_library().export_recipe(recipe_id)

    def import_file(self, path: Path, *, dry_run: bool = False) -> Any:
        return self.require_library().import_file(path, dry_run=dry_run)

    def set_auto_update(self, enabled: bool) -> None:
        self.require_library().settings.set_auto_update(enabled)

    def set_sort(self, sort: str) -> None:
        self.require_library().settings.set_sort(sort)

    def favorite_display(self, slot: int) -> dict[str, Any]:
        library = self.require_library()
        return library.favorites.display(slot)

    def require_library(self) -> Library:
        if self.library is None:
            raise LibraryUnavailable(
                self.warning
                or "Recipe library cannot be loaded. Stock shooting settings remain usable."
            )
        return self.library

    def _bind(self, document: dict[str, Any]) -> None:
        self.bound_id = str(document["id"])
        self.source = "recipe"
        self.saved = copy.deepcopy(document)
        self.working = copy.deepcopy(document)
        self._dirty = False

    def _recompute_dirty(self) -> None:
        self._dirty = not same_photo_state(self.working, self._baseline())

    def _baseline(self) -> dict[str, Any]:
        if self.source == "recipe" and self.saved is not None:
            return self.saved
        return self._stock_snapshot

    def _materialize(self, name: str) -> dict[str, Any]:
        document = blank_recipe(name, self.working)
        if self.saved is not None:
            for key, value in self.saved.items():
                if key not in document:
                    document[key] = copy.deepcopy(value)
        document["name"] = name
        document["favorite_slot"] = None
        return document

    def _sync_bound_favorite(self) -> None:
        if not self.bound_id or self.library is None or self.library.favorites is None:
            return
        slot = self.library.favorites.slot_of(self.bound_id)
        for holder in (self.saved, self.working):
            if isinstance(holder, dict) and holder.get("id") == self.bound_id:
                holder["favorite_slot"] = slot


def _overlay_photo(target: dict[str, Any], working: dict[str, Any]) -> None:
    for key in ("name", "description", "author", "film_simulation", "source_url"):
        if key in working:
            target[key] = copy.deepcopy(working[key])
    if "jpeg" in working:
        target["jpeg"] = copy.deepcopy(working["jpeg"])
    if "white_balance" in working:
        target["white_balance"] = copy.deepcopy(working["white_balance"])
    if "feature_flags" in working:
        target["feature_flags"] = copy.deepcopy(working["feature_flags"])


def _copy_name(name: str) -> str:
    suffix = " copy"
    return f"{name[: 64 - len(suffix)]}{suffix}"
