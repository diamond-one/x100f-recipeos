"""Desktop CLI, SD package builder, and the firmware hard stop."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from camera.integration.guard import phase_status
from cli import main
from core.storage.library import Library
from tests.support import make_recipe, write_recipe

ROOT = Path(__file__).resolve().parents[1]


def run_cli(args: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(args)
    return code, stdout.getvalue(), stderr.getvalue()


def test_validate_list_add_pin_backup_and_dry_run(tmp_path: Path) -> None:
    card = tmp_path / "card"
    recipe = tmp_path / "one.json"
    write_recipe(recipe, make_recipe(id="one", name="One Recipe"))
    code, out, _err = run_cli(["validate", str(recipe)])
    assert code == 0
    assert "ok: yes" in out

    bad = tmp_path / "bad.json"
    document = make_recipe(id="bad")
    document["white_balance"]["red_shift"] = 40
    write_recipe(bad, document)
    code, out, _err = run_cli(["validate", str(bad)])
    assert code == 1
    assert "red_shift" in out

    unsupported = tmp_path / "neg.json"
    write_recipe(unsupported, make_recipe(id="neg", name="Neg", film_simulation="nostalgic_neg"))
    code, out, _err = run_cli(["validate", str(unsupported)])
    assert code == 0
    assert "unsupported:" in out
    assert "not substituted" in out

    code, out, _err = run_cli(["add", str(recipe), "--sd", str(card), "--dry-run"])
    assert code == 0
    assert "dry-run: yes" in out
    assert "ADD" in out
    assert "firmware update: no" in out
    assert not (card / "FUJI-RECIPEOS").exists()

    code, out, _err = run_cli(["add", str(recipe), str(recipe), "--sd", str(card)])
    assert code == 1
    assert "duplicate_id" in out
    library = Library.open(card)
    assert library.read_recipe("one")["name"] == "One Recipe"
    assert len(list(library.recipes_dir.glob("*.json"))) == 1
    boot = (library.root / "boot" / "current" / "README.txt").read_bytes()

    code, out, _err = run_cli(["add", str(unsupported), "--sd", str(card)])
    assert code == 0
    assert Library.open(card).read_recipe("neg")["film_simulation"] == "nostalgic_neg"
    assert (library.root / "boot" / "current" / "README.txt").read_bytes() == boot

    code, out, _err = run_cli(["list", "--sd", str(card), "--page-size", "10000"])
    assert code == 0
    assert "page size clamped to 50" in out
    assert "One Recipe" in out
    assert "Neg" in out

    code, out, err = run_cli(["pin", "one", "--slot", "3", "--sd", str(card), "--dry-run"])
    assert code == 0
    assert "wrote: 0" in out
    assert Library.open(card).favorites.slots[2] is None
    code, out, _err = run_cli(["pin", "one", "--slot", "3", "--sd", str(card)])
    assert code == 0
    assert "C3" in out
    assert Library.open(card).favorites.slots[2] == "one"
    code, _out, _err = run_cli(["unpin", "--slot", "3", "--sd", str(card)])
    assert code == 0
    assert Library.open(card).favorites.slots[2] is None

    for index in range(10):
        recipe_id = f"p{index}"
        path = tmp_path / f"{recipe_id}.json"
        write_recipe(path, make_recipe(id=recipe_id, name=f"Pin {index}"))
        assert run_cli(["add", str(path), "--sd", str(card)])[0] == 0
        assert run_cli(["pin", recipe_id, "--sd", str(card)])[0] == 0
    extra = tmp_path / "extra.json"
    write_recipe(extra, make_recipe(id="extra", name="Extra"))
    assert run_cli(["add", str(extra), "--sd", str(card)])[0] == 0
    code, _out, err = run_cli(["pin", "extra", "--sd", str(card)])
    assert code == 2
    assert "replacement" in err
    assert Library.open(card).favorites.slot_of("extra") is None

    backup = card / "FUJI-RECIPEOS" / "backups" / "recipes-backup.json"
    code, out, _err = run_cli(["backup", "--sd", str(card), "--dry-run"])
    assert code == 0
    assert "wrote: 0" in out
    assert not backup.exists()
    code, out, _err = run_cli(["backup", "--sd", str(card)])
    assert code == 0
    payload = json.loads(backup.read_text(encoding="utf-8"))
    assert payload["kind"] == "recipes-backup"
    assert any(item["id"] == "one" for item in payload["recipes"])
    names = {path.name.upper() for path in card.rglob("*") if path.is_file()}
    assert "FPUPDATE.DAT" not in names


def test_build_sd_package_writes_no_firmware(tmp_path: Path) -> None:
    output = tmp_path / "package"
    dcim = output / "DCIM" / "100_FUJI" / "DSCF0001.JPG"
    dcim.parent.mkdir(parents=True)
    dcim.write_bytes(b"photo")
    code, out, _err = run_cli(["build-sd-package", "--output", str(output), "--dry-run"])
    assert code == 0
    assert "FPUPDATE.DAT: not written" in out
    assert "hardware safe: no" in out
    assert "firmware update: no" in out
    assert not (output / "FUJI-RECIPEOS").exists()
    assert dcim.read_bytes() == b"photo"

    recipe = tmp_path / "packed.json"
    write_recipe(recipe, make_recipe(id="packed", name="Packed"))
    code, out, _err = run_cli(
        ["build-sd-package", "--output", str(output), "--with-recipes", str(recipe)]
    )
    assert code == 0
    root = output / "FUJI-RECIPEOS"
    assert (root / "recipes" / "packed.json").is_file()
    assert (root / "config" / "favorites.json").is_file()
    assert (root / "config" / "settings.json").is_file()
    settings = json.loads((root / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["auto_update"] is False
    readme = (root / "boot" / "current" / "README.txt").read_text(encoding="utf-8")
    assert "FPUPDATE.DAT" in readme
    assert "UNVERIFIED" in readme or "unverified" in readme.lower()
    assert dcim.read_bytes() == b"photo"
    assert not any(path.name.upper() == "FPUPDATE.DAT" for path in output.rglob("*"))
    notice = (root / "NOT_SAFE.txt").read_text(encoding="utf-8")
    assert "NOT SAFE" in notice


def _firmware_shaped(root: Path) -> list[str]:
    if not root.exists():
        return []
    found = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name.upper() == "FPUPDATE.DAT" or path.suffix.lower() in {".bin", ".dat"}:
            found.append(str(path))
    return found


def test_cli_and_package_builder_do_not_emit_firmware(tmp_path: Path) -> None:
    """A firmware-named input is recipe text or a rejection, never an output image."""

    card = tmp_path / "card"
    output = tmp_path / "package"
    recipe = tmp_path / "FPUPDATE.DAT"
    write_recipe(recipe, make_recipe(id="kept", name="Kept From Misnamed File"))
    binary = tmp_path / "camera.bin"
    binary.write_bytes(b"\x00not-a-firmware-image")

    code, out, err = run_cli(
        ["build-sd-package", "--output", str(output), "--with-recipes", str(recipe), str(binary)]
    )
    assert code == 0
    assert "FPUPDATE.DAT: not written" in out
    assert "firmware update: no" in out
    assert "REJECT" in out
    stored = output / "FUJI-RECIPEOS" / "recipes" / "kept.json"
    assert stored.is_file()
    assert json.loads(stored.read_text(encoding="utf-8"))["name"] == "Kept From Misnamed File"
    assert _firmware_shaped(output) == []
    assert b"\x00not-a-firmware-image" not in stored.read_bytes()

    blocked = tmp_path / "dest" / "FPUPDATE.DAT"
    code, _out, err = run_cli(["build-sd-package", "--output", str(blocked), "--dry-run"])
    assert code == 1
    assert "FPUPDATE.DAT" in err
    assert not blocked.exists()

    code, out, err = run_cli(["add", str(binary), "--sd", str(card)])
    assert code == 1
    assert "REJECT" in out
    assert _firmware_shaped(card) == []
    assert not any(path.name.upper() == "FPUPDATE.DAT" for path in card.rglob("*"))

    code, _out, err = run_cli(["add", str(recipe), "--sd", str(blocked), "--dry-run"])
    assert code == 1
    assert "FPUPDATE.DAT" in err
    assert not blocked.exists()


def test_repository_has_no_firmware_payload_and_hardware_is_not_safe() -> None:
    status = phase_status()
    assert status["hardware_testing_safe"] is False
    assert status["phase_3_started"] is False
    assert status["phase_4_started"] is False
    assert status["phase_5_started"] is False
    assert status["phase_6_started"] is False
    assert status["phase_8_started"] is False
    assert status["memory_addresses_claimed"] is False
    assert status["sd_boot_verified"] is False
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        assert path.name.upper() != "FPUPDATE.DAT"
        assert path.suffix.lower() not in {".bin", ".dat"}
        assert path.stat().st_size < 1_000_000
    for path in ROOT.rglob("*.py"):
        if "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert "urlopen" not in text
        assert "urlretrieve" not in text
