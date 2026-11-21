"""Validate interchange recipes against the versioned schema and X100F ranges.

`validate` does not mutate its input and does not clamp out-of-range values.
Unsupported simulations and unknown fields are warnings. They are not rewritten
into a native look.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import recipes
from camera.x100f.capabilities import (
    COLOR,
    COLOR_SPACE,
    CUSTOM_WB_MODES,
    CUSTOM_WB_WARNING,
    DYNAMIC_RANGE,
    FILM_SIMULATIONS,
    GRAIN_EFFECT,
    HIGHLIGHT_TONE,
    JPEG_FIELDS,
    KELVIN_RANGE,
    NOISE_REDUCTION,
    SHADOW_TONE,
    SHARPNESS,
    UNSUPPORTED_JPEG_FIELDS,
    WB_SHIFT,
    WHITE_BALANCE_MODES,
    is_int,
)
from core.safety import SCHEMA_VERSION

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

REQUIRED = (
    "schema_version",
    "id",
    "name",
    "description",
    "author",
    "film_simulation",
    "jpeg",
    "feature_flags",
    "source_camera_generation",
    "compatibility",
    "created_at",
    "updated_at",
)

KNOWN_TOP = frozenset(REQUIRED + ("source_url", "favorite_slot", "white_balance"))

JPEG_REQUIRED = (
    "dynamic_range",
    "highlight_tone",
    "shadow_tone",
    "sharpness",
    "noise_reduction",
    "grain_effect",
)


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unknown_fields: list[str] = field(default_factory=list)
    unsupported_features: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def schema_path() -> Path:
    path = Path(recipes.SCHEMA_PATH)
    if not path.is_file():
        raise FileNotFoundError(f"recipe schema is missing: {path}")
    return path


def load_schema() -> dict[str, Any]:
    return json.loads(schema_path().read_text(encoding="utf-8"))


def validate(document: Any) -> ValidationReport:
    report = ValidationReport()
    if not isinstance(document, Mapping):
        report.errors.append("recipe must be a JSON object")
        return report
    doc = document
    if doc.get("schema_version") != SCHEMA_VERSION:
        report.errors.append(f"schema_version must be {SCHEMA_VERSION}")
    for key in doc:
        if key not in KNOWN_TOP:
            dotted = str(key)
            report.unknown_fields.append(dotted)
            report.warnings.append(f"preserved unknown field {dotted}")
    for key in REQUIRED:
        if key not in doc:
            report.errors.append(f"missing {key}")
    _check_id(doc, report)
    _check_text(doc, report)
    _check_source_url(doc, report)
    _check_film(doc, report)
    _check_jpeg(doc, report)
    _check_white_balance(doc, report)
    _check_flags(doc, report)
    _check_generation(doc, report)
    _check_compatibility(doc, report)
    _check_times(doc, report)
    _check_favorite_slot(doc, report)
    return report


def prepare_for_storage(document: dict[str, Any]) -> ValidationReport:
    """Validate a copy-ready dict and record warnings on it.

    The film simulation string is never replaced. Custom white balance is
    marked not_stored. A status of "restored" is an error and is left unchanged
    so the caller can reject the document.
    """

    report = validate(document)
    if report.errors:
        return report
    wb = document.get("white_balance")
    if isinstance(wb, dict) and wb.get("mode") in CUSTOM_WB_MODES:
        ref = wb.get("custom_reference")
        if not isinstance(ref, dict):
            ref = {}
            wb["custom_reference"] = ref
        # Extra measurement keys stay in `ref`. They are not interpreted.
        ref["status"] = "not_stored"
        ref["warning"] = CUSTOM_WB_WARNING
        if CUSTOM_WB_WARNING not in report.warnings:
            report.warnings.append(CUSTOM_WB_WARNING)
    _write_compatibility(document, report)
    return report


def assert_photo_ranges(document: Mapping[str, Any]) -> list[str]:
    """Range-check the editable photographic fields of a working copy."""

    report = ValidationReport()
    if "film_simulation" in document:
        _check_film(document, report)
    if "jpeg" in document:
        _check_jpeg(document, report)
    if "white_balance" in document:
        _check_white_balance(document, report)
    if "name" in document:
        name = document.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 64:
            report.errors.append("name must be 1..64 characters")
    return report.errors


def _check_id(doc: Mapping[str, Any], report: ValidationReport) -> None:
    value = doc.get("id")
    if not isinstance(value, str) or ID_RE.fullmatch(value) is None:
        report.errors.append(
            "id must match ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
        )


def _check_text(doc: Mapping[str, Any], report: ValidationReport) -> None:
    name = doc.get("name")
    if "name" in doc and (not isinstance(name, str) or not name.strip() or len(name) > 64):
        report.errors.append("name must be 1..64 characters")
    description = doc.get("description")
    if "description" in doc and (not isinstance(description, str) or len(description) > 4000):
        report.errors.append("description must be a string of at most 4000 characters")
    author = doc.get("author")
    if "author" in doc and (not isinstance(author, str) or len(author) > 64):
        report.errors.append("author must be a string of at most 64 characters")


def _check_source_url(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "source_url" not in doc or doc["source_url"] is None:
        return
    value = doc["source_url"]
    if not isinstance(value, str) or not (
        value.startswith("https://") or value.startswith("http://")
    ):
        report.errors.append("source_url must be an http(s) URL or null")


def _check_film(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "film_simulation" not in doc:
        return
    token = doc["film_simulation"]
    if not isinstance(token, str) or not token:
        report.errors.append("film_simulation must be a non-empty string")
        return
    if token not in FILM_SIMULATIONS:
        if token not in report.unsupported_features:
            report.unsupported_features.append(token)
        report.warnings.append(
            f"film simulation {token!r} is unsupported on X100F and was not substituted"
        )


def _check_jpeg(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "jpeg" not in doc:
        return
    jpeg = doc["jpeg"]
    if not isinstance(jpeg, Mapping):
        report.errors.append("jpeg must be an object")
        return
    for key in JPEG_REQUIRED:
        if key not in jpeg:
            report.errors.append(f"missing jpeg.{key}")
    if "color" not in jpeg:
        report.warnings.append("jpeg.color is omitted")
    for key in jpeg:
        if key not in JPEG_FIELDS:
            dotted = f"jpeg.{key}"
            if key in UNSUPPORTED_JPEG_FIELDS:
                if key not in report.unsupported_features:
                    report.unsupported_features.append(key)
                report.warnings.append(
                    f"unsupported JPEG field {key} was preserved and was not applied or substituted"
                )
            else:
                report.unknown_fields.append(dotted)
                report.warnings.append(f"preserved unknown field {dotted}")
    if "dynamic_range" in jpeg and jpeg["dynamic_range"] not in DYNAMIC_RANGE:
        report.errors.append("jpeg.dynamic_range must be auto, 100, 200, or 400")
    _int_field(jpeg, "highlight_tone", HIGHLIGHT_TONE, "jpeg.highlight_tone", report)
    _int_field(jpeg, "shadow_tone", SHADOW_TONE, "jpeg.shadow_tone", report)
    _int_field(jpeg, "color", COLOR, "jpeg.color", report)
    _int_field(jpeg, "sharpness", SHARPNESS, "jpeg.sharpness", report)
    _int_field(jpeg, "noise_reduction", NOISE_REDUCTION, "jpeg.noise_reduction", report)
    if "grain_effect" in jpeg and jpeg["grain_effect"] not in GRAIN_EFFECT:
        report.errors.append("jpeg.grain_effect must be off, weak, or strong")
    if "color_space" in jpeg and jpeg["color_space"] not in COLOR_SPACE:
        report.errors.append("jpeg.color_space must be srgb or adobe_rgb")
    film = doc.get("film_simulation")
    if film in {"acros", "acros_ye", "acros_r", "acros_g", "monochrome", "monochrome_ye", "monochrome_r", "monochrome_g", "sepia"}:
        if "color" in jpeg and jpeg["color"] != 0:
            report.warnings.append(
                "color is stored but this offline model does not apply it for "
                "Acros, Monochrome, or Sepia. The value was not cleared. UNVERIFIED on device."
            )


def _check_white_balance(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "white_balance" not in doc:
        report.warnings.append("white_balance is omitted")
        return
    wb = doc["white_balance"]
    if not isinstance(wb, Mapping):
        report.errors.append("white_balance must be an object")
        return
    for key in ("mode", "kelvin"):
        if key not in wb:
            report.errors.append(f"missing white_balance.{key}")
    for key in ("red_shift", "blue_shift"):
        if key not in wb:
            report.warnings.append(f"white_balance.{key} is omitted")
    for key in wb:
        if key not in {"mode", "red_shift", "blue_shift", "kelvin", "custom_reference"}:
            dotted = f"white_balance.{key}"
            report.unknown_fields.append(dotted)
            report.warnings.append(f"preserved unknown field {dotted}")
    mode = wb.get("mode")
    if "mode" in wb:
        if not isinstance(mode, str) or not mode:
            report.errors.append("white_balance.mode must be a non-empty string")
        elif mode not in WHITE_BALANCE_MODES:
            feature = f"wb_mode:{mode}"
            if feature not in report.unsupported_features:
                report.unsupported_features.append(feature)
            report.warnings.append(
                f"white balance mode {mode!r} is not a known X100F token and was not remapped"
            )
    _int_field(wb, "red_shift", WB_SHIFT, "white_balance.red_shift", report)
    _int_field(wb, "blue_shift", WB_SHIFT, "white_balance.blue_shift", report)
    if "kelvin" in wb and wb["kelvin"] is not None:
        _int_field(wb, "kelvin", KELVIN_RANGE, "white_balance.kelvin", report)
    if mode == "kelvin" and wb.get("kelvin") is None:
        report.errors.append("white_balance.kelvin is required when mode is kelvin")
    ref = wb.get("custom_reference")
    if ref is not None and not isinstance(ref, Mapping):
        report.errors.append("white_balance.custom_reference must be an object")
    elif isinstance(ref, Mapping):
        status = ref.get("status")
        if status == "restored":
            report.errors.append(
                "custom white balance status 'restored' is rejected. "
                "Measured custom WB cannot be restored offline."
            )
        elif mode in CUSTOM_WB_MODES and status not in {None, "not_stored"}:
            report.errors.append(
                "custom white balance status must be not_stored. "
                "The measurement was not restored."
            )
        if mode in CUSTOM_WB_MODES and CUSTOM_WB_WARNING not in report.warnings:
            report.warnings.append(CUSTOM_WB_WARNING)


def _check_flags(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "feature_flags" not in doc:
        return
    flags = doc["feature_flags"]
    if not isinstance(flags, Mapping):
        report.errors.append("feature_flags must be an object")
        return
    for key, value in flags.items():
        if key in UNSUPPORTED_JPEG_FIELDS or key in {"classic_negative", "eterna", "eterna_bleach_bypass", "nostalgic_neg", "reala_ace"}:
            if value is True:
                feature = f"flag:{key}"
                if feature not in report.unsupported_features:
                    report.unsupported_features.append(feature)
                report.warnings.append(
                    f"feature flag {key} is unsupported on X100F and was not applied"
                )


def _check_generation(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "source_camera_generation" not in doc:
        return
    value = doc["source_camera_generation"]
    if not isinstance(value, str) or not value:
        report.errors.append("source_camera_generation must be a non-empty string")
        return
    if value != "x100f":
        report.warnings.append(
            f"source camera generation {value!r} is not X100F. "
            "Settings were not rewritten to X100F equivalents. UNVERIFIED on device."
        )


def _check_compatibility(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "compatibility" not in doc:
        return
    comp = doc["compatibility"]
    if not isinstance(comp, Mapping):
        report.errors.append("compatibility must be an object")
        return
    for key in comp:
        if key not in {"warnings", "unsupported_features"}:
            dotted = f"compatibility.{key}"
            report.unknown_fields.append(dotted)
            report.warnings.append(f"preserved unknown field {dotted}")
    warnings = comp.get("warnings")
    unsupported = comp.get("unsupported_features")
    if not isinstance(warnings, list) or not all(isinstance(item, str) for item in warnings):
        report.errors.append("compatibility.warnings must be a list of strings")
    if not isinstance(unsupported, list) or not all(isinstance(item, str) for item in unsupported):
        report.errors.append("compatibility.unsupported_features must be a list of strings")


def _check_times(doc: Mapping[str, Any], report: ValidationReport) -> None:
    for key in ("created_at", "updated_at"):
        if key not in doc:
            continue
        value = doc[key]
        if not isinstance(value, str) or _parse_time(value) is None:
            report.errors.append(f"{key} must be a timezone-aware ISO-8601 timestamp")


def _check_favorite_slot(doc: Mapping[str, Any], report: ValidationReport) -> None:
    if "favorite_slot" not in doc or doc["favorite_slot"] is None:
        return
    value = doc["favorite_slot"]
    if not is_int(value) or not 1 <= int(value) <= 10:
        report.errors.append("favorite_slot must be null or an integer from 1 to 10")


def _int_field(
    container: Mapping[str, Any],
    key: str,
    bounds: tuple[int, int],
    label: str,
    report: ValidationReport,
) -> None:
    if key not in container:
        return
    value = container[key]
    lo, hi = bounds
    if not is_int(value) or not lo <= int(value) <= hi:
        report.errors.append(f"{label} must be an integer from {lo} to {hi}")


def _parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _write_compatibility(document: dict[str, Any], report: ValidationReport) -> None:
    comp = document.get("compatibility")
    if not isinstance(comp, dict):
        comp = {}
        document["compatibility"] = comp
    existing = comp.get("warnings")
    user_warnings = []
    if isinstance(existing, list):
        user_warnings = [item for item in existing if isinstance(item, str) and not item.startswith("recipeos:")]
    generated = [f"recipeos: {warning}" for warning in report.warnings]
    comp["warnings"] = user_warnings + generated
    comp["unsupported_features"] = list(report.unsupported_features)
