"""Library integrity, favorites, and saved-versus-temporary edits."""

from __future__ import annotations

import gc
import json
import shutil
from pathlib import Path

import pytest

from core.safety import (
    CardFull,
    ConfirmationRequired,
    CorruptRecipe,
    FavoritesBlocked,
    ReadOnlyCard,
    ReplacementRequired,
)
from core.settings.session import Session
from core.storage.atomic import CardPolicy
from core.storage.library import Library
from tests.support import make_recipe


def _fill(library: Library, count: int) -> None:
    documents = []
    for index in range(count):
        documents.append(
            (
                f"r{index:04d}",
                make_recipe(
                    id=f"r{index:04d}",
                    name=f"Recipe {index:04d}",
                    author="batch" if index % 2 == 0 else "other",
                    description=f"item {index:04d}",
                    film_simulation="acros" if index % 3 == 0 else "provia_standard",
                    white_balance={
                        "mode": "daylight",
                        "red_shift": (index % 19) - 9,
                        "blue_shift": ((index * 3) % 19) - 9,
                        "kelvin": 2500 + (index % 75) * 100,
                    },
                ),
            )
        )
    plans = library.import_documents(documents)
    assert all(plan.action == "add" for plan in plans)


def test_library_of_1000_paginates_without_loading_every_body(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    _fill(library, 1000)
    gc.collect()
    assert library.tracker.live == 0
    assert library.tracker.peak <= 1

    reopened = Library.open(card)
    assert reopened.body_parses == 0
    assert len(reopened.iter_metadata()) == 1000
    reopened.body_parses = 0
    reopened.tracker.reset()
    assert reopened.search("recipe 0001")
    assert reopened.body_parses == 0
    page = reopened.page(page=2, page_size=20)
    assert page.total == 1000
    assert len(page.documents) == 20
    assert reopened.body_parses <= 20
    assert reopened.tracker.peak <= 20
    assert reopened.tracker.live == 20
    del page
    gc.collect()
    assert reopened.tracker.live == 0

    huge = reopened.page(page=1, page_size=10_000)
    assert huge.page_size == 50
    assert len(huge.documents) <= 50

    (reopened.recipes_dir / "broken.json").write_text(
        json.dumps({"id": "broken", "schema_version": "nope"}),
        encoding="utf-8",
    )
    damaged = Library.open(card)
    assert len(damaged.iter_metadata()) == 1000
    assert any(entry.filename == "broken.json" for entry in damaged.quarantine())
    session = Session.open(card)
    assert session.can_shoot()
    assert session.shooting_settings()["source"] == "stock"
    session.load_recipe("r0001")
    assert session.shooting_settings()["recipe_id"] == "r0001"
    with pytest.raises(CorruptRecipe):
        damaged.read_recipe("broken")


def test_corrupt_recipe_and_bad_index_do_not_block_startup(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    library.add_document(make_recipe(id="good", name="Good"))
    library.add_document(make_recipe(id="also", name="Also"))
    (library.recipes_dir / "torn.json").write_text('{"id": ', encoding="utf-8")
    index = library.index_path
    index.write_text("{{{", encoding="utf-8")
    reopened = Library.open(card)
    ids = {entry.recipe_id for entry in reopened.iter_metadata()}
    assert ids == {"good", "also"}
    assert any(entry.filename == "torn.json" for entry in reopened.quarantine())
    log = (reopened.root / "logs" / "diagnostic.log").read_text(encoding="utf-8")
    assert "torn.json" in log
    session = Session.open(card)
    assert session.can_shoot()
    session.load_recipe("good")
    assert session.shooting_settings()["name"] == "Good"
    assert session.shooting_settings()["film_simulation"] == "classic_chrome"


def test_interrupted_write_keeps_the_previous_recipe(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    library.add_document(make_recipe(id="kept", name="Kept"))
    original = (library.recipes_dir / "kept.json").read_bytes()

    def power_loss() -> None:
        raise RuntimeError("power loss before replace")

    library.before_replace = power_loss
    with pytest.raises(RuntimeError, match="power loss"):
        library.add_document(make_recipe(id="newcomer", name="Newcomer"))
    assert original == (library.recipes_dir / "kept.json").read_bytes()
    assert not (library.recipes_dir / "newcomer.json").exists()
    assert (library.recipes_dir / "newcomer.json.partial").is_file()

    library.before_replace = None
    reopened = Library.open(card)
    assert reopened.read_recipe("kept")["name"] == "Kept"
    assert "newcomer" not in {entry.recipe_id for entry in reopened.iter_metadata()}
    assert list(reopened.recipes_dir.glob("*.partial"))

    session = Session.open(card)
    session.load_recipe("kept")
    session.edit(name="Changed")
    session.library.before_replace = power_loss
    with pytest.raises(RuntimeError, match="power loss"):
        session.save_changes()
    assert (library.recipes_dir / "kept.json").read_bytes() == original
    assert session.dirty
    assert session.working["name"] == "Changed"


def test_power_loss_after_recipe_write_is_recovered_from_files(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    calls = {"count": 0}

    def fail_second_replace() -> None:
        calls["count"] += 1
        if calls["count"] >= 2:
            raise RuntimeError("power loss during index replace")

    library.before_replace = fail_second_replace
    with pytest.raises(RuntimeError, match="index replace"):
        library.add_document(make_recipe(id="late", name="Late"))
    assert (library.recipes_dir / "late.json").is_file()
    reopened = Library.open(card)
    assert reopened.read_recipe("late")["name"] == "Late"


def test_read_only_and_full_cards_fail_without_damage(tmp_path: Path) -> None:
    card = tmp_path / "card"
    policy = CardPolicy()
    library = Library.create(card, policy=policy)
    library.add_document(make_recipe(id="safe", name="Safe"))
    original = (library.recipes_dir / "safe.json").read_bytes()
    policy.read_only = True
    with pytest.raises(ReadOnlyCard):
        library.add_document(make_recipe(id="nope", name="Nope"))
    assert not (library.recipes_dir / "nope.json").exists()
    assert not (library.recipes_dir / "nope.json.partial").exists()
    assert (library.recipes_dir / "safe.json").read_bytes() == original
    policy.read_only = False
    policy.full = True
    with pytest.raises(CardFull):
        library.add_document(make_recipe(id="full", name="Full"))
    assert not (library.recipes_dir / "full.json").exists()
    assert (library.recipes_dir / "safe.json").read_bytes() == original


def test_library_does_not_touch_dcim_or_boot_payloads(tmp_path: Path) -> None:
    card = tmp_path / "card"
    dcim = card / "DCIM" / "100_FUJI"
    dcim.mkdir(parents=True)
    photo = dcim / "DSCF0001.JPG"
    photo.write_bytes(b"not-a-recipe")
    library = Library.create(card)
    boot = (library.root / "boot" / "current" / "README.txt").read_bytes()
    library.add_document(make_recipe(id="only-data", name="Only Data"))
    library.backup()
    assert photo.read_bytes() == b"not-a-recipe"
    assert (library.root / "boot" / "current" / "README.txt").read_bytes() == boot
    names = {path.name.upper() for path in card.rglob("*") if path.is_file()}
    assert "FPUPDATE.DAT" not in names
    assert "UNVERIFIED" in boot.decode("utf-8") or "unverified" in boot.decode("utf-8").lower()


def test_exactly_ten_favorites_require_replacement(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    ids = []
    for index in range(11):
        recipe_id = f"fav{index}"
        ids.append(recipe_id)
        library.add_document(make_recipe(id=recipe_id, name=f"Fav {index:02d}"))
    for index in range(10):
        slot = library.favorites.pin(ids[index])
        assert slot == index + 1
    before = library.favorites.public_slots()
    with pytest.raises(ReplacementRequired) as caught:
        library.favorites.pin(ids[10])
    assert library.favorites.public_slots() == before
    assert len(caught.value.slots) == 10
    library.favorites.pin(ids[10], slot=3)
    assert library.favorites.slots[2] == ids[10]
    assert library.favorites.slots[0] == ids[0]
    assert library.favorites.slots[3] == ids[3]
    library.favorites.unpin(3)
    assert library.favorites.slots[2] is None
    assert library.favorites.pin("fav0") == 1
    freed = library.favorites.first_free()
    assert freed == 3
    library.favorites.swap(1, 2)
    assert library.favorites.slots[0] == ids[1]
    assert library.favorites.slots[1] == ids[0]

    reopened = Library.open(card)
    assert reopened.favorites.slots[0] == ids[1]
    other = tmp_path / "other"
    shutil.copytree(card, other)
    swapped = Library.open(other)
    assert swapped.favorites.slots == reopened.favorites.slots


def test_malformed_favorites_do_not_crash_or_get_overwritten(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    library.add_document(make_recipe(id="real", name="Real"))
    path = library.favorites.path
    path.write_text("{{{", encoding="utf-8")
    original = path.read_bytes()
    reopened = Library.open(card)
    assert reopened.favorites.blocked
    assert any("unreadable" in warning for warning in reopened.favorites.warnings)
    with pytest.raises(FavoritesBlocked):
        reopened.favorites.pin("real")
    assert path.read_bytes() == original
    session = Session.open(card)
    assert session.can_shoot()
    assert session.shooting_settings()["source"] == "stock"
    session.load_recipe("real")
    assert session.shooting_settings()["name"] == "Real"

    short = {
        "schema_version": "1.0.0",
        "slots": [{"slot": 99, "recipe_id": "nope"}],
    }
    path.write_text(json.dumps(short), encoding="utf-8")
    short_bytes = path.read_bytes()
    again = Library.open(card)
    assert again.favorites.blocked
    assert path.read_bytes() == short_bytes
    with pytest.raises(FavoritesBlocked):
        again.favorites.pin("real", slot=1)
    assert path.read_bytes() == short_bytes

    slots = [{"slot": index, "recipe_id": None} for index in range(1, 11)]
    slots[0]["recipe_id"] = "missing-id"
    slots[1]["recipe_id"] = "same-id"
    slots[2]["recipe_id"] = "same-id"
    payload = {"schema_version": "1.0.0", "note": "keep", "slots": slots}
    path.write_text(json.dumps(payload), encoding="utf-8")
    kept = path.read_bytes()
    referenced = Library.open(card)
    assert referenced.favorites.slots[0] == "missing-id"
    assert referenced.favorites.slots[1] == "same-id"
    assert referenced.favorites.slots[2] == "same-id"
    assert any("kept" in warning for warning in referenced.favorites.warnings)
    assert path.read_bytes() == kept
    referenced.favorites.pin("real", slot=4)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["note"] == "keep"
    assert stored["slots"][0]["recipe_id"] == "missing-id"
    assert stored["slots"][3]["recipe_id"] == "real"


def test_delete_pinned_recipe_requires_confirm_and_keeps_the_favorite(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    library.add_document(make_recipe(id="pinned", name="Pinned"))
    library.add_document(make_recipe(id="loose", name="Loose"))
    library.favorites.pin("pinned", slot=2)
    with pytest.raises(ConfirmationRequired) as caught:
        library.delete("pinned")
    assert caught.value.slot == 2
    assert (library.recipes_dir / "pinned.json").is_file()
    library.delete("pinned", confirm=True)
    assert not (library.recipes_dir / "pinned.json").exists()
    assert library.favorites.slots[1] == "pinned"
    with pytest.raises(ConfirmationRequired):
        library.delete("loose")
    library.delete("loose", confirm=True)
    assert not (library.recipes_dir / "loose.json").exists()


def test_auto_update_defaults_off_and_edits_stay_temporary(tmp_path: Path) -> None:
    card = tmp_path / "card"
    library = Library.create(card)
    settings = json.loads((library.root / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["auto_update"] is False
    library.add_document(make_recipe(id="alpha", name="Alpha", white_balance={"red_shift": 1}))
    library.add_document(make_recipe(id="beta", name="Beta", white_balance={"red_shift": -3, "mode": "shade"}))
    alpha_path = library.recipes_dir / "alpha.json"
    beta_bytes = (library.recipes_dir / "beta.json").read_bytes()
    before = alpha_path.read_bytes()

    session = Session.open(card)
    assert session.auto_update is False
    assert session.can_shoot()
    assert session.shooting_settings()["source"] == "stock"
    assert session.shooting_settings()["film_simulation"] == "provia_standard"
    session.load_recipe("alpha")
    assert alpha_path.read_bytes() == before
    assert session.dirty is False
    assert session.shooting_settings()["white_balance"]["red_shift"] == 1
    session.edit(red_shift=4, name="Alpha draft")
    assert session.dirty is True
    assert alpha_path.read_bytes() == before
    assert (library.recipes_dir / "beta.json").read_bytes() == beta_bytes
    session.load_recipe("beta", discard_temporary=True)
    assert session.shooting_settings()["white_balance"]["mode"] == "shade"
    assert session.shooting_settings()["white_balance"]["red_shift"] == -3
    assert session.dirty is False
    session.load_recipe("alpha")
    assert session.working["white_balance"]["red_shift"] == 1
    session.edit(red_shift=4)
    session.discard()
    assert session.working["white_balance"]["red_shift"] == 1
    assert session.dirty is False
    session.edit(red_shift=4, name="Alpha saved")
    session.save_changes()
    assert session.dirty is False
    stored = library.read_recipe("alpha")
    assert stored["name"] == "Alpha saved"
    assert stored["white_balance"]["red_shift"] == 4
    assert stored["id"] == "alpha"
    assert stored["created_at"] == "2026-01-01T00:00:00+00:00"
    assert (library.recipes_dir / "beta.json").read_bytes() == beta_bytes

    fresh = Session.open(card)
    fresh.load_recipe("alpha")
    original_alpha = (library.recipes_dir / "alpha.json").read_bytes()
    new_id = fresh.save_as_new(name="Alpha copy")
    assert new_id != "alpha"
    assert (library.recipes_dir / "alpha.json").read_bytes() == original_alpha
    assert fresh.bound_id == new_id
    assert fresh.dirty is False
    assert fresh.library.read_recipe(new_id)["white_balance"]["red_shift"] == 4

    (library.root / "config" / "settings.json").write_text("{", encoding="utf-8")
    broken = Session.open(card)
    assert broken.auto_update is False
    assert (library.root / "config" / "settings.json").read_text(encoding="utf-8") == "{"

    Library.create(tmp_path / "clean")
    enabled = Library.open(tmp_path / "clean")
    enabled.add_document(make_recipe(id="live", name="Live", white_balance={"red_shift": 0}))
    enabled.settings.set_auto_update(True)
    writing = Session.open(tmp_path / "clean")
    assert writing.auto_update is True
    writing.load_recipe("live")
    other = enabled.recipes_dir / "live.json"
    writing.edit(red_shift=-2)
    assert writing.dirty is False
    assert writing.library.read_recipe("live")["white_balance"]["red_shift"] == -2
    assert other.is_file()


def test_missing_library_leaves_stock_settings_usable(tmp_path: Path) -> None:
    missing = tmp_path / "no-card"
    session = Session.open(missing)
    assert session.library_ok is False
    assert session.can_shoot()
    settings = session.shooting_settings()
    assert settings["source"] == "stock"
    assert settings["film_simulation"] == "provia_standard"
    assert settings["white_balance"]["mode"] == "auto"
    assert settings["white_balance"]["red_shift"] == 0
    assert settings["auto_update"] is False
    assert settings["can_shoot"] is True
    with pytest.raises(Exception):
        session.load_recipe("anything")
    assert session.shooting_settings()["source"] == "stock"

    not_a_directory = tmp_path / "file-card"
    not_a_directory.write_text("nope", encoding="utf-8")
    blocked = Session.open(not_a_directory)
    assert blocked.can_shoot()
    assert blocked.shooting_settings()["film_simulation"] == "provia_standard"
