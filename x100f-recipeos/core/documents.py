"""Recipe document helpers. Recipes stay independent dicts, not shared profiles."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

from camera.x100f.capabilities import (
    CUSTOM_WB_MODES,
    CUSTOM_WB_WARNING,
    JPEG_FIELDS,
    WHITE_BALANCE_MODES,
)
from core.safety import EDITOR_DEFAULT_KELVIN, SCHEMA_VERSION, ValidationFailed
from core.validation.validator import assert_photo_ranges

EXCLUDED_FINGERPRINT = frozenset(
    {"id", "created_at", "updated_at", "favorite_slot", "compatibility"}
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id() -> str:
    return "r" + uuid.uuid4().hex[:12]


def pretty_bytes(document: Mapping[str, Any]) -> bytes:
    text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def fingerprint(document: Mapping[str, Any]) -> str:
    """Stable content hash. Identity, timestamps, and favorite slot are excluded."""

    payload = {key: document[key] for key in sorted(document) if key not in EXCLUDED_FINGERPRINT}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def stock_working() -> dict[str, Any]:
    """Offline stand-in for factory JPEG defaults.

    These values approximate the published X100F defaults (Provia, DR 100,
    auto white balance, zero shifts). They are UNVERIFIED against a body.
    """

    return {
        "name": "Stock",
        "description": "",
        "author": "",
        "film_simulation": "provia_standard",
        "jpeg": {
            "dynamic_range": "100",
            "highlight_tone": 0,
            "shadow_tone": 0,
            "color": 0,
            "sharpness": 0,
            "noise_reduction": 0,
            "grain_effect": "off",
            "color_space": "srgb",
        },
        "white_balance": {
            "mode": "auto",
            "red_shift": 0,
            "blue_shift": 0,
            "kelvin": None,
            "custom_reference": {"status": "not_applicable"},
        },
        "feature_flags": {},
        "source_camera_generation": "x100f",
    }


def blank_recipe(name: str, working: Mapping[str, Any]) -> dict[str, Any]:
    """Build a full interchange recipe from the active working copy."""

    now = now_iso()
    jpeg = dict(working.get("jpeg") or {})
    wb = dict(working.get("white_balance") or {})
    document = {
        "schema_version": SCHEMA_VERSION,
        "id": new_id(),
        "name": name,
        "description": working.get("description") or "",
        "author": working.get("author") or "",
        "source_url": working.get("source_url"),
        "film_simulation": working.get("film_simulation") or "provia_standard",
        "jpeg": jpeg,
        "white_balance": wb,
        "feature_flags": dict(working.get("feature_flags") or {}),
        "source_camera_generation": working.get("source_camera_generation") or "x100f",
        "compatibility": {"warnings": [], "unsupported_features": []},
        "favorite_slot": None,
        "created_at": now,
        "updated_at": now,
    }
    return document


def photo_projection(document: Mapping[str, Any]) -> dict[str, Any]:
    jpeg = document.get("jpeg") or {}
    wb = document.get("white_balance") or {}
    if not isinstance(jpeg, Mapping):
        jpeg = {}
    if not isinstance(wb, Mapping):
        wb = {}
    return {
        "name": document.get("name"),
        "description": document.get("description"),
        "author": document.get("author"),
        "film_simulation": document.get("film_simulation"),
        "jpeg": {key: jpeg.get(key) for key in JPEG_FIELDS if key in jpeg},
        "white_balance": {
            "mode": wb.get("mode"),
            "red_shift": wb.get("red_shift"),
            "blue_shift": wb.get("blue_shift"),
            "kelvin": wb.get("kelvin"),
        },
    }


def same_photo_state(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return photo_projection(left) == photo_projection(right)


def apply_edit(document: dict[str, Any], changes: Mapping[str, Any]) -> list[str]:
    """Apply one edit to a working copy. Raises ValidationFailed without clamping.

    The caller passes a copy. On failure the caller's original is unchanged
    only if they discard `document`. Session always edits a proposed copy.
    """

    notes: list[str] = []
    jpeg = document.setdefault("jpeg", {})
    wb = document.setdefault("white_balance", {})
    if not isinstance(jpeg, dict) or not isinstance(wb, dict):
        raise ValidationFailed(["jpeg and white_balance must be objects"])
    for key, value in changes.items():
        if key in JPEG_FIELDS:
            jpeg[key] = value
        elif key == "wb_mode":
            wb["mode"] = value
        elif key in {"red_shift", "blue_shift", "kelvin"}:
            wb[key] = value
        elif key in {"name", "description", "author", "film_simulation", "source_url"}:
            document[key] = value
        else:
            raise ValidationFailed([f"unknown edit field {key}"])
    if wb.get("mode") == "kelvin" and wb.get("kelvin") is None:
        wb["kelvin"] = EDITOR_DEFAULT_KELVIN
        notes.append(
            f"Kelvin was empty. The editor set {EDITOR_DEFAULT_KELVIN}K. "
            "This is an offline editor default, UNVERIFIED as a camera default."
        )
    if wb.get("mode") in CUSTOM_WB_MODES:
        ref = wb.get("custom_reference")
        if not isinstance(ref, dict):
            ref = {}
            wb["custom_reference"] = ref
        if ref.get("status") == "restored":
            raise ValidationFailed(
                ["custom white balance status 'restored' is rejected"]
            )
        ref["status"] = "not_stored"
        ref["warning"] = CUSTOM_WB_WARNING
        notes.append(CUSTOM_WB_WARNING)
    elif wb.get("mode") in WHITE_BALANCE_MODES and not isinstance(wb.get("custom_reference"), dict):
        wb["custom_reference"] = {"status": "not_applicable"}
    errors = assert_photo_ranges(document)
    if errors:
        raise ValidationFailed(errors)
    return notes
