"""Schema contract, ranges, and per-recipe white balance."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from camera.x100f.capabilities import (
    COLOR,
    CUSTOM_WB_WARNING,
    DYNAMIC_RANGE,
    FILM_SIMULATIONS,
    GRAIN_EFFECT,
    HIGHLIGHT_TONE,
    KELVIN_RANGE,
    NOISE_REDUCTION,
    SHADOW_TONE,
    SHARPNESS,
    WB_SHIFT,
)
from core.safety import ValidationFailed
from core.storage.library import Library
from core.validation.validator import REQUIRED, load_schema, validate
from tests.support import make_recipe

EXAMPLES = Path(__file__).resolve().parents[1] / "recipes" / "examples"


def test_schema_matches_validator_and_published_ranges() -> None:
    schema = load_schema()
    assert schema["properties"]["schema_version"]["const"] == "1.0.0"
    assert schema["required"] == list(REQUIRED)
    assert schema["additionalProperties"] is True
    assert "enum" not in schema["properties"]["film_simulation"]
    jpeg = schema["properties"]["jpeg"]["properties"]
    white_balance = schema["properties"]["white_balance"]["properties"]
    assert (jpeg["highlight_tone"]["minimum"], jpeg["highlight_tone"]["maximum"]) == HIGHLIGHT_TONE
    assert (jpeg["shadow_tone"]["minimum"], jpeg["shadow_tone"]["maximum"]) == SHADOW_TONE
    assert (jpeg["color"]["minimum"], jpeg["color"]["maximum"]) == COLOR
    assert (jpeg["sharpness"]["minimum"], jpeg["sharpness"]["maximum"]) == SHARPNESS
    assert (jpeg["noise_reduction"]["minimum"], jpeg["noise_reduction"]["maximum"]) == NOISE_REDUCTION
    assert tuple(jpeg["dynamic_range"]["enum"]) == DYNAMIC_RANGE
    assert tuple(jpeg["grain_effect"]["enum"]) == GRAIN_EFFECT
    assert (white_balance["red_shift"]["minimum"], white_balance["red_shift"]["maximum"]) == WB_SHIFT
    assert (white_balance["blue_shift"]["minimum"], white_balance["blue_shift"]["maximum"]) == WB_SHIFT
    assert (white_balance["kelvin"]["minimum"], white_balance["kelvin"]["maximum"]) == KELVIN_RANGE
    assert set(FILM_SIMULATIONS) >= {
        "provia_standard",
        "velvia_vivid",
        "astia_soft",
        "classic_chrome",
        "pro_neg_hi",
        "pro_neg_std",
        "acros",
        "monochrome",
        "sepia",
    }


def test_examples_validate_and_custom_wb_is_not_restored() -> None:
    for path in sorted(EXAMPLES.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        before = copy.deepcopy(document)
        report = validate(document)
        assert document == before
        assert report.errors == [], path.name
    custom = json.loads((EXAMPLES / "custom-wb-not-stored.json").read_text(encoding="utf-8"))
    report = validate(custom)
    assert any("not restored" in warning.lower() or "was not restored" in warning for warning in report.warnings)
    assert custom["white_balance"]["custom_reference"]["status"] == "not_stored"
    restored = make_recipe(id="restored", white_balance={"mode": "custom_1"})
    restored["white_balance"]["custom_reference"] = {"status": "restored", "rg": [1, 1, 1]}
    report = validate(restored)
    assert any("restored" in error for error in report.errors)


def test_unknown_fields_are_preserved_and_out_of_range_is_not_clamped(tmp_path: Path) -> None:
    library = Library.create(tmp_path / "card")
    document = make_recipe(id="kept", lab_note="keep me")
    document["jpeg"]["lab_curve"] = 3
    original = copy.deepcopy(document)
    report = validate(document)
    assert document == original
    assert report.ok
    assert "lab_note" in report.unknown_fields
    assert "jpeg.lab_curve" in report.unknown_fields
    library.add_document(document)
    stored = library.read_recipe("kept")
    assert stored["lab_note"] == "keep me"
    assert stored["jpeg"]["lab_curve"] == 3
    assert stored["film_simulation"] == "classic_chrome"

    rejected = make_recipe(id="too-red")
    rejected["white_balance"]["red_shift"] = 99
    with pytest.raises(ValidationFailed):
        library.add_document(rejected)
    assert rejected["white_balance"]["red_shift"] == 99
    assert not (library.recipes_dir / "too-red.json").exists()


def test_unsupported_simulation_is_not_substituted(tmp_path: Path) -> None:
    library = Library.create(tmp_path / "card")
    document = make_recipe(id="neg", film_simulation="classic_negative")
    plan = library.add_document(document)
    assert "classic_negative" in plan.unsupported
    stored = library.read_recipe("neg")
    assert stored["film_simulation"] == "classic_negative"
    assert "classic_negative" in stored["compatibility"]["unsupported_features"]
    joined = " ".join(stored["compatibility"]["warnings"])
    assert "not substituted" in joined


def test_white_balance_is_independent_per_recipe(tmp_path: Path) -> None:
    library = Library.create(tmp_path / "card")
    first = make_recipe(
        id="day-a",
        name="Day A",
        white_balance={"mode": "daylight", "red_shift": 3, "blue_shift": -2, "kelvin": 5000},
    )
    second = make_recipe(
        id="day-b",
        name="Day B",
        white_balance={"mode": "daylight", "red_shift": -4, "blue_shift": 5, "kelvin": 6500},
    )
    custom_a = make_recipe(
        id="cus-a",
        name="Custom A",
        white_balance={"mode": "custom_1", "red_shift": 1, "blue_shift": -1, "kelvin": 4800},
    )
    custom_b = make_recipe(
        id="cus-b",
        name="Custom B",
        white_balance={"mode": "custom_1", "red_shift": -6, "blue_shift": 4, "kelvin": 7200},
    )
    custom_a["white_balance"]["custom_reference"] = {"status": "not_stored"}
    custom_b["white_balance"]["custom_reference"] = {"status": "not_stored"}
    for document in (first, second, custom_a, custom_b):
        library.add_document(document)

    loaded_a = library.read_recipe("day-a")
    loaded_b = library.read_recipe("day-b")
    assert loaded_a["white_balance"] is not loaded_b["white_balance"]
    assert loaded_a["white_balance"]["red_shift"] == 3
    assert loaded_b["white_balance"]["red_shift"] == -4
    assert loaded_a["white_balance"]["kelvin"] == 5000
    assert loaded_b["white_balance"]["kelvin"] == 6500
    loaded_a["white_balance"]["red_shift"] = 9
    assert library.read_recipe("day-b")["white_balance"]["red_shift"] == -4

    stored_custom_a = library.read_recipe("cus-a")
    stored_custom_b = library.read_recipe("cus-b")
    assert stored_custom_a["white_balance"]["red_shift"] == 1
    assert stored_custom_b["white_balance"]["blue_shift"] == 4
    assert stored_custom_a["white_balance"]["kelvin"] == 4800
    assert stored_custom_b["white_balance"]["kelvin"] == 7200
    for stored in (stored_custom_a, stored_custom_b):
        reference = stored["white_balance"]["custom_reference"]
        assert reference["status"] == "not_stored"
        assert "not restored" in reference["warning"].lower() or "was not restored" in reference["warning"]
        assert CUSTOM_WB_WARNING == reference["warning"]


LIBRARY = Path(__file__).resolve().parents[1] / "recipes" / "library"

UNSUPPORTED_SIMULATIONS = {
    "classic_negative",
    "eterna",
    "eterna_bleach_bypass",
    "nostalgic_neg",
    "reala_ace",
}


def test_xtrans_iii_library_files_validate() -> None:
    """Imported Fuji X Weekly files pass the validator without invented fields."""

    paths = sorted(LIBRARY.glob("*.json"))
    assert len(paths) == 60
    documents = []
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        report = validate(document)
        assert report.errors == [], path.name
        assert document["film_simulation"] not in UNSUPPORTED_SIMULATIONS
        assert document["compatibility"]["unsupported_features"] == report.unsupported_features
        jpeg = document["jpeg"]
        for absent in ("grain_size", "clarity", "color_chrome_fx_blue", "color_space"):
            assert absent not in jpeg
        if "color_chrome" in jpeg:
            assert jpeg["color_chrome"] == "off"
            assert "color_chrome" in report.unsupported_features
        warnings = " ".join(document["compatibility"]["warnings"])
        if "color" not in jpeg:
            assert "does not state color" in warnings
        white_balance = document.get("white_balance")
        if white_balance is None:
            assert "does not state white balance" in warnings
        else:
            if "red_shift" not in white_balance:
                assert "does not state the red shift" in warnings
            if "blue_shift" not in white_balance:
                assert "does not state the blue shift" in warnings
            if white_balance["mode"] == "kelvin":
                assert isinstance(white_balance["kelvin"], int)
            else:
                assert white_balance["kelvin"] is None
                assert "Kelvin was not stated" in warnings
        documents.append(document)

    by_id = {document["id"]: document for document in documents}
    assert by_id["velvia"]["white_balance"]["red_shift"] == 1
    assert by_id["classic-chrome"]["white_balance"]["blue_shift"] == -1
    assert by_id["velvia"]["white_balance"] is not by_id["classic-chrome"]["white_balance"]
    assert by_id["eterna-facsimile"]["film_simulation"] == "pro_neg_std"
    assert by_id["eterna-x-trans-iii"]["film_simulation"] == "pro_neg_std"
    assert by_id["classic-negative-facsimile"]["film_simulation"] == "pro_neg_std"
    portra = by_id["kodak-portra-400"]["white_balance"]
    assert portra["mode"] == "custom"
    assert portra["red_shift"] == 2
    assert portra["blue_shift"] == -5
    assert portra["custom_reference"]["status"] == "not_stored"
    assert by_id["dramatic-classic-chrome"]["white_balance"]["red_shift"] == 1
    assert by_id["dramatic-classic-chrome"]["white_balance"]["blue_shift"] == -1
    assert by_id["fujicolor-pro-160ns-box-speed"]["jpeg"]["highlight_tone"] == 0
    assert by_id["fujicolor-pro-160ns-pushed-4"]["jpeg"]["highlight_tone"] == 3
    assert by_id["fujicolor-pro-160ns-box-speed"]["white_balance"]["red_shift"] == 0
    assert by_id["vintage-kodacolor"]["white_balance"]["kelvin"] == 9100
    assert "color_chrome" not in by_id["everyday-astia"]["jpeg"]
    assert by_id["vintage-kodacolor"]["jpeg"]["color_chrome"] == "off"
    assert by_id["astia"]["jpeg"]["color"] == 1
    assert "red_shift" not in by_id["astia"]["white_balance"]
    assert "blue_shift" not in by_id["astia"]["white_balance"]
    assert by_id["cinestill-800t"]["jpeg"]["highlight_tone"] == 3
    assert by_id["cinestill-800t"]["white_balance"]["kelvin"] == 3200
    assert "red_shift" not in by_id["cinestill-800t"]["white_balance"]
    assert "+2 when a bright light" in " ".join(by_id["cinestill-800t"]["compatibility"]["warnings"])
    assert "color" not in by_id["acros"]["jpeg"]
    assert "white_balance" not in by_id["acros"]
    assert by_id["acros"]["film_simulation"] == "acros"
    assert by_id["acros-r"]["film_simulation"] == "acros_r"
    assert by_id["acros-g"]["film_simulation"] == "acros_g"
    assert by_id["acros"]["jpeg"]["highlight_tone"] == by_id["acros-r"]["jpeg"]["highlight_tone"]
    assert "no other difference" in " ".join(by_id["acros-g"]["compatibility"]["warnings"])
    assert by_id["agfa-scala-ye"]["film_simulation"] == "acros_ye"
    assert by_id["ilford-xp2-super-400"]["white_balance"]["red_shift"] == 7
    assert by_id["ilford-xp2-super-400"]["white_balance"]["blue_shift"] == 7
    assert "color" not in by_id["ilford-xp2-super-400"]["jpeg"]
    assert by_id["analog-monochrome"]["white_balance"]["mode"] == "incandescent"
    assert by_id["analog-monochrome"]["white_balance"]["red_shift"] == -8
    assert by_id["kodak-tri-x-push-process"]["author"] == "Luis Costa"
    assert by_id["kodak-tri-x-push-process-ye"]["film_simulation"] == "acros_ye"


def test_unknown_white_balance_mode_is_not_remapped(tmp_path: Path) -> None:
    library = Library.create(tmp_path / "card")
    document = make_recipe(id="future", white_balance={"mode": "auto_white_priority"})
    library.add_document(document)
    stored = library.read_recipe("future")
    assert stored["white_balance"]["mode"] == "auto_white_priority"
    assert stored["white_balance"]["red_shift"] == 2
    assert stored["film_simulation"] == "classic_chrome"
