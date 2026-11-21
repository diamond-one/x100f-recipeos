"""Simulated X100F recipe menu.

Drive it with Button events only. Loading a recipe does not write it back.
Pinning never replaces a full quick-access bank unless the user picks a slot
and confirms. A missing or malformed favorite is a message, not a crash.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from camera.ui.buttons import Button
from camera.x100f.capabilities import (
    COLOR,
    DYNAMIC_RANGE,
    FILM_SIMULATIONS,
    GRAIN_EFFECT,
    HIGHLIGHT_TONE,
    KELVIN_RANGE,
    NOISE_REDUCTION,
    SHADOW_TONE,
    SHARPNESS,
    WB_SHIFT,
    WHITE_BALANCE_MODES,
    film_label,
    is_int,
    wb_label,
)
from core.safety import EDITOR_DEFAULT_KELVIN, RecipeOSError
from core.settings.session import Session

CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_."

MAIN_ITEMS = (
    ("Quick Access (10)", "quick"),
    ("Browse Library", "library"),
    ("Save Current as New", "save_new"),
    ("Edit Current Recipe", "edit"),
    ("Import / Export", "io"),
    ("Library Settings", "settings"),
)

NUMERIC_FIELDS = {
    "highlight_tone": HIGHLIGHT_TONE,
    "shadow_tone": SHADOW_TONE,
    "color": COLOR,
    "sharpness": SHARPNESS,
    "noise_reduction": NOISE_REDUCTION,
    "red_shift": WB_SHIFT,
    "blue_shift": WB_SHIFT,
}

ENUM_FIELDS = {
    "film_simulation": tuple(FILM_SIMULATIONS),
    "dynamic_range": DYNAMIC_RANGE,
    "grain_effect": GRAIN_EFFECT,
    "wb_mode": tuple(WHITE_BALANCE_MODES),
}


class Menu:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.stack: list[dict[str, Any]] = []
        self.alert: str | None = None

    def press(self, button: Button) -> None:
        if not isinstance(button, Button):
            raise TypeError("Menu accepts camera buttons only, not a touchscreen event")
        self.alert = None
        if not self.stack:
            if button is Button.MENU:
                self._push("main")
            return
        if button is Button.UP:
            self._move(-1)
            return
        if button is Button.DOWN:
            self._move(1)
            return
        if button is Button.LEFT:
            self._adjust(-1)
            return
        if button is Button.RIGHT:
            self._adjust(1)
            return
        if button is Button.BACK:
            self._back()
            return
        if button is Button.MENU:
            self._menu_key()
            return
        if button is Button.OK:
            self._activate()

    def render(self) -> str:
        if not self.stack:
            return self._render_shooting()
        self._clamp_cursor()
        frame = self.frame
        lines = [str(frame.get("title") or frame["mode"].upper())]
        if frame.get("notice"):
            lines.append(str(frame["notice"]))
        if self.alert:
            lines.append(f"! {self.alert}")
        for banner in self._banners():
            lines.append(f"! {banner}")
        for index, (label, _action) in enumerate(self._items()):
            mark = ">" if index == frame["cursor"] else " "
            lines.append(f"{mark} {label}")
        lines.append("Buttons only. No touchscreen.")
        return "\n".join(lines)

    def current_label(self) -> str:
        if not self.stack:
            return "MENU Recipes"
        self._clamp_cursor()
        items = self._items()
        if not items:
            return ""
        return items[self.frame["cursor"]][0]

    def item_labels(self) -> list[str]:
        if not self.stack:
            return ["MENU Recipes"]
        return [label for label, _action in self._items()]

    @property
    def frame(self) -> dict[str, Any]:
        return self.stack[-1]

    def _render_shooting(self) -> str:
        settings = self.session.shooting_settings()
        white_balance = settings["white_balance"] or {}
        lines = [
            "SHOOTING",
            "shooting: ready",
            f"source: {settings['source']}",
            f"simulation: {settings['film_simulation']}",
            (
                f"wb: {white_balance.get('mode')} "
                f"R{white_balance.get('red_shift')} "
                f"B{white_balance.get('blue_shift')} "
                f"K{white_balance.get('kelvin')}"
            ),
            f"dirty: {'yes' if settings['dirty'] else 'no'}",
            f"library: {'ok' if settings['library_ok'] else 'unavailable'}",
            f"auto-update: {'on' if settings['auto_update'] else 'off'}",
        ]
        if not settings["film_simulation_supported"]:
            lines.append("simulation unsupported and not substituted")
        if self.alert:
            lines.append(f"! {self.alert}")
        for banner in self._banners():
            lines.append(f"! {banner}")
        lines.append("> MENU Recipes")
        lines.append("Buttons only. No touchscreen.")
        return "\n".join(lines)

    def _banners(self) -> list[str]:
        lines: list[str] = []
        if self.session.warning:
            lines.append(self.session.warning)
        library = self.session.library
        if library is None:
            return lines
        if library.favorites is not None:
            lines.extend(library.favorites.warnings[:3])
        if library.settings is not None:
            lines.extend(library.settings.warnings[:2])
        lines.extend(library.warnings[:2])
        return lines

    def _push(self, mode: str, **extra: Any) -> None:
        frame: dict[str, Any] = {"cursor": 0, "mode": mode}
        frame.update(extra)
        self.stack.append(frame)

    def _pop(self) -> None:
        if self.stack:
            self.stack.pop()

    def _pop_modes(self, modes: tuple[str, ...]) -> None:
        while self.stack and self.frame["mode"] in modes:
            self.stack.pop()

    def _move(self, delta: int) -> None:
        count = len(self._items())
        if count == 0:
            return
        cursor = self.frame.get("cursor", 0) + delta
        self.frame["cursor"] = max(0, min(count - 1, cursor))

    def _clamp_cursor(self) -> None:
        count = len(self._items())
        if count == 0:
            self.frame["cursor"] = 0
            return
        self.frame["cursor"] = max(0, min(count - 1, int(self.frame.get("cursor", 0))))

    def _activate(self) -> None:
        self._clamp_cursor()
        items = self._items()
        if not items:
            return
        _label, action = items[self.frame["cursor"]]
        try:
            getattr(self, f"_act_{self.frame['mode']}")(action)
        except RecipeOSError as exc:
            self.alert = str(exc)

    def _back(self) -> None:
        if self.frame["mode"] == "edit" and self.session.dirty:
            self._push("unsaved")
            return
        self._pop()

    def _menu_key(self) -> None:
        if self.session.dirty and self.frame["mode"] != "unsaved":
            self._push("unsaved")
            return
        self.stack.clear()

    def _adjust(self, direction: int) -> None:
        mode = self.frame["mode"]
        if mode == "library":
            self._change_library_page(direction)
            return
        if mode == "text":
            self.frame["letter_index"] = (int(self.frame.get("letter_index", 0)) + direction) % len(
                CHARSET
            )
            return
        if mode == "quick" and direction > 0 and self.session.library_ok:
            self._push("slot_actions", slot=self.frame["cursor"] + 1)
            return
        if mode == "settings":
            self._adjust_settings(direction)
            return
        if mode == "edit":
            self._adjust_edit(direction)

    def _items(self) -> list[tuple[str, str]]:
        return getattr(self, f"_items_{self.frame['mode']}")()

    def _items_main(self) -> list[tuple[str, str]]:
        self.frame["title"] = "RECIPES"
        return list(MAIN_ITEMS)

    def _act_main(self, action: str) -> None:
        if action == "quick":
            self._push("quick")
        elif action == "library":
            if self._need_library():
                self._push("library", page=1)
        elif action == "save_new":
            if self._need_library():
                self._push("save_new", name=self.session.suggested_name())
        elif action == "edit":
            self._push("edit")
        elif action == "io":
            if self._need_library():
                self._push("io")
        elif action == "settings":
            self._push("settings")

    def _items_quick(self) -> list[tuple[str, str]]:
        self.frame["title"] = "QUICK ACCESS"
        if not self.session.library_ok:
            return [("Library unavailable", "noop"), ("Back", "back")]
        rows = []
        for slot in range(1, 11):
            info = self.session.favorite_display(slot)
            if info["state"] == "empty":
                label = f"C{slot} (empty)"
            elif info["state"] == "missing":
                label = f"C{slot} (missing) {info['recipe_id']}"
            else:
                label = f"C{slot} {info['name']}"
            rows.append((label, str(slot)))
        return rows

    def _act_quick(self, action: str) -> None:
        if action in {"noop", "back"}:
            if action == "back":
                self._pop()
            return
        info = self.session.favorite_display(int(action))
        if info["state"] == "ok":
            self._load_recipe(str(info["recipe_id"]))
        elif info["state"] == "missing":
            self.alert = f"Missing recipe {info['recipe_id']}. Favorite kept."
        else:
            self.alert = "Empty slot"

    def _items_slot_actions(self) -> list[tuple[str, str]]:
        slot = int(self.frame["slot"])
        info = self.session.favorite_display(slot)
        self.frame["title"] = f"C{slot}"
        rows = []
        if info["state"] == "ok":
            rows.append(("Load", "load"))
        if info["state"] != "empty":
            rows.append(("Unpin", "unpin"))
        rows.append(("Swap", "swap"))
        rows.append(("Back", "back"))
        return rows

    def _act_slot_actions(self, action: str) -> None:
        slot = int(self.frame["slot"])
        info = self.session.favorite_display(slot)
        if action == "back":
            self._pop()
        elif action == "load" and info["recipe_id"]:
            self._load_recipe(str(info["recipe_id"]))
        elif action == "unpin":
            self.session.unpin(slot)
            self.alert = f"Unpinned C{slot}. Slot is empty."
        elif action == "swap":
            self._push("swap_target", slot=slot)

    def _items_swap_target(self) -> list[tuple[str, str]]:
        self.frame["title"] = f"SWAP C{self.frame['slot']}"
        rows = []
        for slot in range(1, 11):
            info = self.session.favorite_display(slot)
            name = info["name"] or info["recipe_id"] or "(empty)"
            rows.append((f"C{slot} {name}", str(slot)))
        rows.append(("Cancel", "cancel"))
        return rows

    def _act_swap_target(self, action: str) -> None:
        if action == "cancel":
            self._pop()
            return
        self.session.swap_favorites(int(self.frame["slot"]), int(action))
        self.alert = "Swapped favorites"
        self._pop()

    def _items_library(self) -> list[tuple[str, str]]:
        rows, page, pages, _total = self._library_window()
        sort_name = self.session.library.settings.sort if self.session.library else "name"
        self.frame["title"] = f"LIBRARY {page}/{pages} sort {sort_name}"
        if not rows:
            return [("No recipes", "noop"), ("Back", "back")]
        items = [(entry.name, entry.recipe_id) for entry in rows]
        items.append(("Back", "back"))
        return items

    def _act_library(self, action: str) -> None:
        if action == "back":
            self._pop()
            return
        if action == "noop":
            return
        self._push("actions", recipe_id=action)

    def _change_library_page(self, direction: int) -> None:
        _rows, page, pages, _total = self._library_window()
        new_page = page + direction
        if 1 <= new_page <= pages:
            self.frame["page"] = new_page
            self.frame["cursor"] = 0

    def _library_window(self) -> tuple[list[Any], int, int, int]:
        library = self.session.require_library()
        size = library.settings.page_size
        rows = library.iter_metadata(sort=library.settings.sort)
        pages = max(1, (len(rows) + size - 1) // size)
        page = int(self.frame.get("page", 1))
        page = min(max(1, page), pages)
        self.frame["page"] = page
        start = (page - 1) * size
        return rows[start : start + size], page, pages, len(rows)

    def _items_actions(self) -> list[tuple[str, str]]:
        recipe_id = str(self.frame["recipe_id"])
        name = recipe_id
        library = self.session.library
        if library is not None:
            entry = library._valid_entry(recipe_id)
            if entry is not None and entry.name:
                name = entry.name
        self.frame["title"] = f"RECIPE {name}"
        return [
            ("Load", "load"),
            ("Pin", "pin"),
            ("Unpin", "unpin"),
            ("Edit", "edit"),
            ("Duplicate", "duplicate"),
            ("Export", "export"),
            ("Delete", "delete"),
            ("Back", "back"),
        ]

    def _act_actions(self, action: str) -> None:
        recipe_id = str(self.frame["recipe_id"])
        if action == "back":
            self._pop()
        elif action == "load":
            self._load_recipe(recipe_id)
        elif action == "pin":
            self._start_pin(recipe_id)
        elif action == "unpin":
            favorites = self.session.require_library().favorites
            slot = favorites.slot_of(recipe_id)
            if slot is None:
                self.alert = "Recipe is not pinned"
                return
            self.session.unpin(slot)
            self.alert = f"Unpinned C{slot}"
        elif action == "edit":
            self._load_recipe(recipe_id, then_edit=True)
        elif action == "duplicate":
            new_id = self.session.duplicate_recipe(recipe_id)
            self.alert = f"Duplicated {new_id}"
        elif action == "export":
            path = self.session.export_recipe(recipe_id)
            self.alert = f"Exported {path.name}"
        elif action == "delete":
            favorites = self.session.require_library().favorites
            slot = favorites.slot_of(recipe_id)
            if slot is None:
                notice = "Delete this recipe?"
            else:
                notice = (
                    f"Pinned at C{slot}. The recipe file will be removed. "
                    "The favorite reference is kept until you unpin it."
                )
            self._push("delete", recipe_id=recipe_id, slot=slot, notice=notice)

    def _items_delete(self) -> list[tuple[str, str]]:
        slot = self.frame.get("slot")
        self.frame["title"] = "DELETE" if not slot else f"DELETE pinned C{slot}"
        return [("Confirm delete", "confirm"), ("Cancel", "cancel")]

    def _act_delete(self, action: str) -> None:
        if action == "cancel":
            self._pop()
            return
        recipe_id = str(self.frame["recipe_id"])
        slot = self.session.delete_recipe(recipe_id, confirm=True)
        if slot is None:
            self.alert = "Deleted recipe"
        else:
            self.alert = f"Deleted recipe. C{slot} still references it until you unpin."
        self._pop_modes(("delete", "actions"))

    def _start_pin(self, recipe_id: str) -> None:
        favorites = self.session.require_library().favorites
        if favorites.blocked:
            self.alert = (
                favorites.warnings[0]
                if favorites.warnings
                else "Favorites file is malformed and was not changed."
            )
            return
        existing = favorites.slot_of(recipe_id)
        if existing is not None:
            self.alert = f"Already pinned at C{existing}"
            return
        free = favorites.first_free()
        if free is None:
            self._push("replace", recipe_id=recipe_id)
            return
        self._push("pin_confirm", recipe_id=recipe_id, slot=free)

    def _items_replace(self) -> list[tuple[str, str]]:
        self.frame["title"] = "FAVORITES FULL"
        self.frame["notice"] = "Choose a slot to replace. Nothing changes until you confirm."
        rows = []
        for slot in range(1, 11):
            info = self.session.favorite_display(slot)
            name = info["name"] or info["recipe_id"] or "(empty)"
            rows.append((f"Replace C{slot} {name}", str(slot)))
        rows.append(("Cancel", "cancel"))
        return rows

    def _act_replace(self, action: str) -> None:
        if action == "cancel":
            self._pop()
            return
        self._push("pin_confirm", recipe_id=self.frame["recipe_id"], slot=int(action))

    def _items_pin_confirm(self) -> list[tuple[str, str]]:
        slot = int(self.frame["slot"])
        recipe_id = str(self.frame["recipe_id"])
        current = self.session.require_library().favorites.slots[slot - 1]
        if current and current != recipe_id:
            self.frame["title"] = f"Replace C{slot}?"
            return [("Confirm replacement", "confirm"), ("Cancel", "cancel")]
        self.frame["title"] = f"Pin to C{slot}?"
        return [(f"Confirm pin to C{slot}", "confirm"), ("Cancel", "cancel")]

    def _act_pin_confirm(self, action: str) -> None:
        if action == "cancel":
            self._pop()
            return
        slot = int(self.frame["slot"])
        recipe_id = str(self.frame["recipe_id"])
        chosen = self.session.pin(recipe_id, slot=slot)
        self.alert = f"Pinned to C{chosen}"
        self._pop_modes(("pin_confirm", "replace", "actions"))

    def _items_edit(self) -> list[tuple[str, str]]:
        working = self.session.working
        jpeg = working.get("jpeg") or {}
        white_balance = working.get("white_balance") or {}
        state = "unsaved" if self.session.dirty else "saved"
        self.frame["title"] = f"EDIT {state}"
        film = str(working.get("film_simulation"))
        return [
            (f"Name  {working.get('name')}", "name"),
            (f"Film Simulation  {film_label(film)}", "film_simulation"),
            (f"Dynamic Range  {jpeg.get('dynamic_range')}", "dynamic_range"),
            (f"Highlight Tone  {_signed(jpeg.get('highlight_tone'))}", "highlight_tone"),
            (f"Shadow Tone  {_signed(jpeg.get('shadow_tone'))}", "shadow_tone"),
            (f"Color  {_signed(jpeg.get('color'))}", "color"),
            (f"Sharpness  {_signed(jpeg.get('sharpness'))}", "sharpness"),
            (f"Noise Reduction  {_signed(jpeg.get('noise_reduction'))}", "noise_reduction"),
            (f"Grain  {jpeg.get('grain_effect')}", "grain_effect"),
            (f"WB Mode  {wb_label(str(white_balance.get('mode')))}", "wb_mode"),
            (f"Red Shift  {_signed(white_balance.get('red_shift'))}", "red_shift"),
            (f"Blue Shift  {_signed(white_balance.get('blue_shift'))}", "blue_shift"),
            (f"Kelvin  {white_balance.get('kelvin')}", "kelvin"),
            ("Save Changes", "save"),
            ("Save As New", "save_new"),
            ("Discard", "discard"),
            ("Back", "back"),
        ]

    def _act_edit(self, action: str) -> None:
        if action == "name":
            self._push(
                "text",
                buffer=str(self.session.working.get("name") or ""),
                letter_index=0,
                apply="edit_name",
            )
        elif action == "save":
            self._save_changes()
        elif action == "save_new":
            if self._need_library():
                self._push("save_new", name=self.session.suggested_name())
        elif action == "discard":
            self.session.discard()
            self.alert = "Discarded temporary edits"
        elif action == "back":
            self._back()

    def _adjust_edit(self, direction: int) -> None:
        _label, action = self._current_item()
        if action in NUMERIC_FIELDS:
            self._nudge_number(action, direction, NUMERIC_FIELDS[action])
        elif action in ENUM_FIELDS:
            self._cycle(action, ENUM_FIELDS[action], direction)
        elif action == "kelvin":
            self._nudge_kelvin(direction)

    def _items_text(self) -> list[tuple[str, str]]:
        index = int(self.frame.get("letter_index", 0)) % len(CHARSET)
        self.frame["letter_index"] = index
        character = CHARSET[index]
        shown = "space" if character == " " else character
        self.frame["title"] = f"NAME {self.frame.get('buffer') or ''}"
        return [
            (f"Append {shown}", "append"),
            ("Backspace", "backspace"),
            ("Done", "done"),
            ("Cancel", "cancel"),
        ]

    def _act_text(self, action: str) -> None:
        buffer = str(self.frame.get("buffer") or "")
        if action == "append":
            if len(buffer) >= 64:
                self.alert = "Name is full"
                return
            character = CHARSET[int(self.frame["letter_index"])]
            self.frame["buffer"] = buffer + character
        elif action == "backspace":
            self.frame["buffer"] = buffer[:-1]
        elif action == "cancel":
            self._pop()
        elif action == "done":
            name = buffer.strip()
            if not name:
                self.alert = "Name is empty"
                return
            apply = self.frame.get("apply")
            self._pop()
            if apply == "save_name" and self.stack:
                self.frame["name"] = name
            elif apply == "edit_name":
                notes = self.session.edit(name=name)
                self.alert = notes[-1] if notes else f"Name set to {name}"

    def _items_save_new(self) -> list[tuple[str, str]]:
        self.frame["title"] = "SAVE AS NEW"
        return [
            (f"Name  {self.frame.get('name') or ''}", "name"),
            ("Save", "save"),
            ("Edit Name", "edit_name"),
            ("Cancel", "cancel"),
        ]

    def _act_save_new(self, action: str) -> None:
        if action in {"name", "edit_name"}:
            self._push(
                "text",
                buffer=str(self.frame.get("name") or ""),
                letter_index=0,
                apply="save_name",
            )
        elif action == "cancel":
            self._pop()
        elif action == "save":
            self._commit_save_new()

    def _items_unsaved(self) -> list[tuple[str, str]]:
        self.frame["title"] = "UNSAVED CHANGES"
        return [
            ("Save Changes", "save"),
            ("Save As New", "save_new"),
            ("Discard", "discard"),
            ("Cancel", "cancel"),
        ]

    def _act_unsaved(self, action: str) -> None:
        then_load = self.frame.get("then_load")
        then_edit = bool(self.frame.get("then_edit"))
        if action == "cancel":
            self._pop()
            return
        if action == "save_new":
            if self._need_library():
                self._push("save_new", name=self.session.suggested_name())
            return
        if action == "save":
            if not self._save_changes():
                return
        elif action == "discard":
            self.session.discard()
            self.alert = "Discarded temporary edits"
        self._pop()
        if then_load:
            try:
                self.session.load_recipe(str(then_load))
            except RecipeOSError as exc:
                self.alert = str(exc)
                return
            self.alert = (
                f"Loaded {self.session.working.get('name')} (temporary). Saved recipe unchanged."
            )
            if then_edit:
                self._push("edit")
            return
        if action in {"save", "discard"}:
            self._pop_modes(("edit",))

    def _items_io(self) -> list[tuple[str, str]]:
        self.frame["title"] = "IMPORT / EXPORT"
        return [
            ("Import from card", "import"),
            ("Export current", "export"),
            ("Back", "back"),
        ]

    def _act_io(self, action: str) -> None:
        if action == "back":
            self._pop()
        elif action == "import":
            self._push("import_list")
        elif action == "export":
            self._export_current()

    def _items_import_list(self) -> list[tuple[str, str]]:
        self.frame["title"] = "IMPORT"
        library = self.session.require_library()
        folder = library.root / "import"
        files = sorted(folder.glob("*.json")) if folder.is_dir() else []
        if not files:
            return [("No files", "noop"), ("Back", "back")]
        rows = [(path.name, str(path)) for path in files]
        rows.append(("Back", "back"))
        return rows

    def _act_import_list(self, action: str) -> None:
        if action == "noop":
            return
        if action == "back":
            self._pop()
            return
        plan = self.session.import_file(Path(action))
        if plan.action == "add":
            self.alert = f"Imported {plan.recipe_id}"
        else:
            self.alert = plan.reason or plan.action

    def _items_settings(self) -> list[tuple[str, str]]:
        auto = "On" if self.session.auto_update else "Off"
        sort_name = "name"
        if self.session.library is not None and self.session.library.settings is not None:
            sort_name = self.session.library.settings.sort
        self.frame["title"] = "LIBRARY SETTINGS"
        return [
            (f"Auto-update: {auto}", "auto"),
            (f"Sort: {sort_name}", "sort"),
            ("Back", "back"),
        ]

    def _act_settings(self, action: str) -> None:
        if action == "back":
            self._pop()
        elif action == "auto":
            self._set_auto(not self.session.auto_update)
        elif action == "sort":
            self._cycle_sort(1)

    def _adjust_settings(self, direction: int) -> None:
        _label, action = self._current_item()
        if action == "auto":
            self._set_auto(direction > 0)
        elif action == "sort":
            self._cycle_sort(direction)

    def _load_recipe(self, recipe_id: str, *, then_edit: bool = False) -> None:
        if not self._need_library():
            return
        if self.session.dirty:
            self._push("unsaved", then_load=recipe_id, then_edit=then_edit)
            return
        self.session.load_recipe(recipe_id)
        self.alert = (
            f"Loaded {self.session.working.get('name')} (temporary). Saved recipe unchanged."
        )
        if then_edit:
            self._push("edit")

    def _save_changes(self) -> bool:
        try:
            self.session.save_changes()
        except RecipeOSError as exc:
            self.alert = str(exc)
            return False
        self.alert = "Saved changes"
        return True

    def _commit_save_new(self) -> None:
        then_load = None
        then_edit = False
        for frame in self.stack:
            if frame.get("mode") == "unsaved":
                then_load = frame.get("then_load")
                then_edit = bool(frame.get("then_edit"))
        try:
            new_id = self.session.save_as_new(name=str(self.frame.get("name") or ""))
        except RecipeOSError as exc:
            self.alert = str(exc)
            return
        self._pop_modes(("save_new", "unsaved", "edit"))
        self.alert = f"Saved new recipe {new_id}"
        if not then_load:
            return
        try:
            self.session.load_recipe(str(then_load))
        except RecipeOSError as exc:
            self.alert = str(exc)
            return
        self.alert = (
            f"Loaded {self.session.working.get('name')} (temporary). Saved recipe unchanged."
        )
        if then_edit:
            self._push("edit")

    def _export_current(self) -> None:
        if self.session.dirty:
            self.alert = "Save or discard temporary edits before export."
            return
        if not self.session.bound_id:
            self.alert = "No saved recipe to export."
            return
        path = self.session.export_recipe(self.session.bound_id)
        self.alert = f"Exported {path.name}"

    def _nudge_number(self, field: str, direction: int, bounds: tuple[int, int]) -> None:
        current = self._value(field)
        if not is_int(current):
            return
        new_value = int(current) + direction
        low, high = bounds
        if new_value < low or new_value > high:
            self.alert = f"{field} stays within {low}..{high}"
            return
        notes = self.session.edit(**{field: new_value})
        if notes:
            self.alert = notes[-1]

    def _nudge_kelvin(self, direction: int) -> None:
        current = self._value("kelvin")
        if current is None:
            if direction > 0:
                notes = self.session.edit(kelvin=EDITOR_DEFAULT_KELVIN)
                if notes:
                    self.alert = notes[-1]
            return
        if not is_int(current):
            return
        new_value = int(current) + (direction * 100)
        low, high = KELVIN_RANGE
        if new_value < low or new_value > high:
            self.alert = f"kelvin stays within {low}..{high}"
            return
        notes = self.session.edit(kelvin=new_value)
        if notes:
            self.alert = notes[-1]

    def _cycle(self, field: str, options: tuple[str, ...], direction: int) -> None:
        current = self._value(field)
        if current not in options:
            new_value = options[0] if direction > 0 else options[-1]
        else:
            index = options.index(str(current))
            new_value = options[(index + direction) % len(options)]
        key = "wb_mode" if field == "wb_mode" else field
        notes = self.session.edit(**{key: new_value})
        if notes:
            self.alert = notes[-1]

    def _value(self, field: str) -> Any:
        working = self.session.working
        if field == "film_simulation":
            return working.get("film_simulation")
        if field == "wb_mode":
            return (working.get("white_balance") or {}).get("mode")
        if field in {"red_shift", "blue_shift", "kelvin"}:
            return (working.get("white_balance") or {}).get(field)
        return (working.get("jpeg") or {}).get(field)

    def _set_auto(self, enabled: bool) -> None:
        if not self.session.library_ok:
            self.alert = "Library unavailable. Stock settings remain active."
            return
        try:
            self.session.set_auto_update(enabled)
        except RecipeOSError as exc:
            self.alert = str(exc)

    def _cycle_sort(self, direction: int) -> None:
        if not self.session.library_ok or self.session.library is None:
            self.alert = "Library unavailable. Stock settings remain active."
            return
        options = ["name", "simulation", "author"]
        current = self.session.library.settings.sort
        index = options.index(current) if current in options else 0
        try:
            self.session.set_sort(options[(index + direction) % len(options)])
        except RecipeOSError as exc:
            self.alert = str(exc)

    def _current_item(self) -> tuple[str, str]:
        self._clamp_cursor()
        return self._items()[self.frame["cursor"]]

    def _need_library(self) -> bool:
        if self.session.library_ok:
            return True
        self.alert = "Library unavailable. Stock settings remain active."
        return False


def _signed(value: object) -> str:
    if is_int(value) and int(value) > 0:
        return f"+{value}"
    return str(value)
