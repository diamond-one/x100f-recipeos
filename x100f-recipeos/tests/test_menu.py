"""Button-driven menu workflows. No touchscreen events."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from camera.ui.buttons import Button
from camera.ui.menu import Menu
from core.settings.session import Session
from core.storage.library import Library
from emulator.harness import OfflineHarness
from tests.support import make_recipe, press_until


def _card_with_recipes(tmp_path: Path) -> tuple[Path, Library]:
    card = tmp_path / "card"
    library = Library.create(card)
    library.add_document(make_recipe(id="alpha", name="Alpha", white_balance={"red_shift": 1}))
    library.add_document(
        make_recipe(id="beta", name="Beta", film_simulation="provia_standard", white_balance={"red_shift": -2})
    )
    return card, library


def test_menu_rejects_touch_and_lists_the_spec_entries(tmp_path: Path) -> None:
    card, _library = _card_with_recipes(tmp_path)
    harness = OfflineHarness(card)
    assert harness.hardware_safe is False
    menu = harness.menu
    with pytest.raises(TypeError):
        menu.press("tap")  # type: ignore[arg-type]
    assert not hasattr(menu, "touch")
    menu.press(Button.MENU)
    rendered = menu.render()
    assert "RECIPES" in rendered
    assert "Buttons only. No touchscreen." in rendered
    assert menu.item_labels() == [
        "Quick Access (10)",
        "Browse Library",
        "Save Current as New",
        "Edit Current Recipe",
        "Import / Export",
        "Library Settings",
    ]


def test_quick_access_load_edit_save_and_save_as_new(tmp_path: Path) -> None:
    card, library = _card_with_recipes(tmp_path)
    library.favorites.pin("alpha", slot=1)
    alpha = library.recipes_dir / "alpha.json"
    beta = (library.recipes_dir / "beta.json").read_bytes()
    before = alpha.read_bytes()
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    menu.press(Button.OK)
    assert menu.current_label().startswith("C1 Alpha")
    menu.press(Button.OK)
    assert "Saved recipe unchanged" in (menu.alert or "")
    assert alpha.read_bytes() == before
    assert session.bound_id == "alpha"
    assert session.dirty is False

    menu.press(Button.MENU)
    menu.press(Button.MENU)
    press_until(menu, "Edit Current Recipe")
    menu.press(Button.OK)
    press_until(menu, "Highlight Tone")
    menu.press(Button.RIGHT)
    assert session.working["jpeg"]["highlight_tone"] == 1
    assert session.dirty is True
    assert alpha.read_bytes() == before
    press_until(menu, "Discard")
    menu.press(Button.OK)
    assert session.dirty is False
    assert session.working["jpeg"]["highlight_tone"] == 0

    menu.press(Button.MENU)
    menu.press(Button.MENU)
    press_until(menu, "Edit Current Recipe")
    menu.press(Button.OK)
    press_until(menu, "Highlight Tone")
    menu.press(Button.RIGHT)
    press_until(menu, "Save Changes")
    menu.press(Button.OK)
    assert session.dirty is False
    assert json.loads(alpha.read_text(encoding="utf-8"))["jpeg"]["highlight_tone"] == 1
    assert beta == (library.recipes_dir / "beta.json").read_bytes()

    saved = alpha.read_bytes()
    menu.press(Button.MENU)
    menu.press(Button.MENU)
    press_until(menu, "Save Current as New")
    menu.press(Button.OK)
    press_until(menu, "Save", exact=True)
    menu.press(Button.OK)
    assert alpha.read_bytes() == saved
    assert session.bound_id != "alpha"
    assert session.library.read_recipe(session.bound_id)["jpeg"]["highlight_tone"] == 1
    assert "Saved new recipe" in (menu.alert or "")


def test_text_entry_save_as_new_uses_buttons_only(tmp_path: Path) -> None:
    card, library = _card_with_recipes(tmp_path)
    original = (library.recipes_dir / "alpha.json").read_bytes()
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    press_until(menu, "Save Current as New")
    menu.press(Button.OK)
    press_until(menu, "Edit Name")
    menu.press(Button.OK)
    press_until(menu, "Backspace")
    for _ in range(80):
        if menu.render().splitlines()[0].strip() == "NAME":
            break
        menu.press(Button.OK)
    else:
        raise AssertionError(menu.render())
    menu.press(Button.UP)
    menu.press(Button.OK)
    menu.press(Button.RIGHT)
    menu.press(Button.OK)
    menu.press(Button.DOWN)
    menu.press(Button.DOWN)
    menu.press(Button.OK)
    assert "Name  AB" in menu.render()
    press_until(menu, "Save", exact=True)
    menu.press(Button.OK)
    assert session.working["name"] == "AB"
    assert (library.recipes_dir / "alpha.json").read_bytes() == original
    assert session.library.read_recipe(session.bound_id)["name"] == "AB"


def test_pin_unpin_and_replacement_are_confirmed(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    for index in range(10):
        recipe_id = f"slot{index}"
        library.add_document(make_recipe(id=recipe_id, name=f"Slot {index:02d}"))
        library.favorites.pin(recipe_id, slot=index + 1)
    library.add_document(make_recipe(id="extra", name="AAA Extra"))
    before = list(library.favorites.slots)
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    press_until(menu, "Browse Library")
    menu.press(Button.OK)
    assert menu.current_label().startswith("AAA Extra")
    menu.press(Button.OK)
    press_until(menu, "Pin")
    menu.press(Button.OK)
    assert "FAVORITES FULL" in menu.render()
    menu.press(Button.BACK)
    assert session.library.favorites.slots == before

    press_until(menu, "Pin")
    menu.press(Button.OK)
    menu.press(Button.OK)
    assert "Replace C1?" in menu.render()
    menu.press(Button.BACK)
    assert session.library.favorites.slots == before
    menu.press(Button.OK)
    menu.press(Button.OK)
    menu.press(Button.OK)
    assert session.library.favorites.slots[0] == "extra"
    assert session.library.favorites.slots[1:] == before[1:]

    menu.press(Button.MENU)
    menu.press(Button.MENU)
    menu.press(Button.OK)
    menu.press(Button.RIGHT)
    press_until(menu, "Unpin")
    menu.press(Button.OK)
    assert session.library.favorites.slots[0] is None
    assert session.library.favorites.slots[1] == before[1]


def test_import_export_and_pinned_delete(tmp_path: Path) -> None:
    card, library = _card_with_recipes(tmp_path)
    library.favorites.pin("alpha", slot=4)
    incoming = make_recipe(id="inbox", name="Inbox")
    inbox = library.root / "import" / "inbox.json"
    inbox.write_text(json.dumps(incoming), encoding="utf-8")
    duplicate = library.root / "import" / "alpha.json"
    duplicate.write_text((library.recipes_dir / "alpha.json").read_text(encoding="utf-8"), encoding="utf-8")
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    press_until(menu, "Import / Export")
    menu.press(Button.OK)
    menu.press(Button.OK)
    # import lists alpha.json then inbox.json
    assert "alpha.json" in menu.current_label()
    menu.press(Button.OK)
    assert "duplicate" in (menu.alert or "")
    assert session.library.read_recipe("alpha")["name"] == "Alpha"
    menu.press(Button.DOWN)
    menu.press(Button.OK)
    assert session.library.read_recipe("inbox")["name"] == "Inbox"

    menu.press(Button.BACK)
    menu.press(Button.BACK)
    menu.press(Button.MENU)
    menu.press(Button.MENU)
    menu.press(Button.OK)
    press_until(menu, "C4 Alpha")
    menu.press(Button.OK)
    menu.press(Button.MENU)
    menu.press(Button.MENU)
    press_until(menu, "Import / Export")
    menu.press(Button.OK)
    press_until(menu, "Export current")
    menu.press(Button.OK)
    exported = library.root / "export" / "alpha.json"
    assert exported.is_file()
    assert json.loads(exported.read_text(encoding="utf-8"))["id"] == "alpha"

    menu.press(Button.BACK)
    press_until(menu, "Browse Library")
    menu.press(Button.OK)
    press_until(menu, "Alpha")
    menu.press(Button.OK)
    press_until(menu, "Delete")
    menu.press(Button.OK)
    assert "favorite reference is kept" in menu.render().lower() or "Pinned at C4" in menu.render()
    menu.press(Button.BACK)
    assert (library.recipes_dir / "alpha.json").is_file()
    menu.press(Button.OK)
    menu.press(Button.OK)
    assert not (library.recipes_dir / "alpha.json").exists()
    assert session.library.favorites.slots[3] == "alpha"


def test_library_unavailable_menu_keeps_stock(tmp_path: Path) -> None:
    session = Session.open(tmp_path / "missing")
    menu = Menu(session)
    rendered = menu.render()
    assert "shooting: ready" in rendered
    assert "source: stock" in rendered
    assert "library: unavailable" in rendered
    assert "provia_standard" in rendered
    menu.press(Button.MENU)
    press_until(menu, "Browse Library")
    menu.press(Button.OK)
    assert "Library unavailable" in (menu.alert or "")
    assert session.shooting_settings()["source"] == "stock"
    assert session.can_shoot()
    press_until(menu, "Library Settings")
    menu.press(Button.OK)
    assert menu.current_label().startswith("Auto-update: Off")


def test_malformed_favorites_menu_does_not_crash(tmp_path: Path) -> None:
    card, library = _card_with_recipes(tmp_path)
    path = library.favorites.path
    path.write_text("{{{", encoding="utf-8")
    original = path.read_bytes()
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    menu.press(Button.OK)
    for button in (Button.DOWN, Button.OK, Button.UP, Button.BACK, Button.OK):
        menu.press(button)
    assert "unreadable" in menu.render() or "not overwritten" in menu.render()
    assert path.read_bytes() == original
    assert session.can_shoot()
    assert session.shooting_settings()["source"] == "stock"


def test_settings_show_auto_update_off(tmp_path: Path) -> None:
    card, _library = _card_with_recipes(tmp_path)
    session = Session.open(card)
    menu = Menu(session)
    menu.press(Button.MENU)
    press_until(menu, "Library Settings")
    menu.press(Button.OK)
    assert menu.current_label().startswith("Auto-update: Off")
    stored = json.loads((card / "FUJI-RECIPEOS" / "config" / "settings.json").read_text(encoding="utf-8"))
    assert stored["auto_update"] is False
