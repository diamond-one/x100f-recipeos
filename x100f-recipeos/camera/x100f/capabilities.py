"""Published X100F JPEG and white-balance ranges for the offline validator.

The tokens and numeric limits follow the X100F owner's manual. They are not
verified against a firmware image, a memory map, or a camera body. This module
claims no addresses and no code offsets. Later film simulations are listed so
they can be stored and flagged. They are never substituted for a native look.
"""

from __future__ import annotations

SCHEMA_VERSION = "1.0.0"

# Manual order. Tokens are the interchange form. Labels are menu text.
FILM_SIMULATIONS: dict[str, str] = {
    "provia_standard": "PROVIA/STANDARD",
    "velvia_vivid": "Velvia/VIVID",
    "astia_soft": "ASTIA/SOFT",
    "classic_chrome": "CLASSIC CHROME",
    "pro_neg_hi": "PRO Neg. Hi",
    "pro_neg_std": "PRO Neg. Std",
    "acros": "ACROS",
    "acros_ye": "ACROS+Ye FILTER",
    "acros_r": "ACROS+R FILTER",
    "acros_g": "ACROS+G FILTER",
    "monochrome": "MONOCHROME",
    "monochrome_ye": "MONOCHROME+Ye FILTER",
    "monochrome_r": "MONOCHROME+R FILTER",
    "monochrome_g": "MONOCHROME+G FILTER",
    "sepia": "SEPIA",
}

# Named by the project brief. Not implemented here and not remapped.
UNSUPPORTED_FILM_SIMULATIONS: dict[str, str] = {
    "classic_negative": "Not a native X100F film simulation.",
    "eterna": "Not a native X100F film simulation.",
    "eterna_bleach_bypass": "Not a native X100F film simulation.",
    "nostalgic_neg": "Not a native X100F film simulation.",
    "reala_ace": "Not a native X100F film simulation.",
}

MONOCHROME_FAMILY = frozenset(
    {
        "acros",
        "acros_ye",
        "acros_r",
        "acros_g",
        "monochrome",
        "monochrome_ye",
        "monochrome_r",
        "monochrome_g",
        "sepia",
    }
)

# JPEG tone and color ranges from the published X100F shooting menu.
HIGHLIGHT_TONE = (-2, 4)
SHADOW_TONE = (-2, 4)
COLOR = (-4, 4)
SHARPNESS = (-4, 4)
NOISE_REDUCTION = (-4, 4)
WB_SHIFT = (-9, 9)
KELVIN_RANGE = (2500, 10000)

DYNAMIC_RANGE = ("auto", "100", "200", "400")
GRAIN_EFFECT = ("off", "weak", "strong")
COLOR_SPACE = ("srgb", "adobe_rgb")

WHITE_BALANCE_MODES: dict[str, str] = {
    "auto": "Auto",
    "kelvin": "Kelvin",
    "daylight": "Daylight",
    "shade": "Shade",
    "fluorescent_1": "Fluorescent 1",
    "fluorescent_2": "Fluorescent 2",
    "fluorescent_3": "Fluorescent 3",
    "incandescent": "Incandescent",
    "underwater": "Underwater",
    "custom_1": "Custom 1",
    "custom_2": "Custom 2",
    "custom_3": "Custom 3",
}

CUSTOM_WB_MODES = frozenset({"custom_1", "custom_2", "custom_3"})

# Present on later bodies. Stored when imported, never treated as applied.
UNSUPPORTED_JPEG_FIELDS = frozenset(
    {
        "color_chrome",
        "color_chrome_fx_blue",
        "clarity",
        "grain_size",
        "monochromatic_color",
        "d_range_priority",
    }
)

JPEG_FIELDS = (
    "dynamic_range",
    "highlight_tone",
    "shadow_tone",
    "color",
    "sharpness",
    "noise_reduction",
    "grain_effect",
    "color_space",
)

CUSTOM_WB_WARNING = (
    "Measured custom white balance cannot be stored safely offline. "
    "The custom slot name and this recipe's own red/blue shifts are kept. "
    "The camera measurement was not restored. UNVERIFIED on X100F."
)

SOURCE_GENERATIONS = ("x100f", "x100v", "x100vi", "other", "unknown")


def is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def film_label(token: str) -> str:
    return FILM_SIMULATIONS.get(token, token)


def wb_label(token: str) -> str:
    return WHITE_BALANCE_MODES.get(token, token)
