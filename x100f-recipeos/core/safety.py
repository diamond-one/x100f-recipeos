"""Guards that keep this package from writing firmware or calibration."""

from __future__ import annotations

from pathlib import Path

SCHEMA_VERSION = "1.0.0"
CARD_ROOT_DIR = "FUJI-RECIPEOS"
MAX_PAGE_SIZE = 50
DEFAULT_PAGE_SIZE = 20
EDITOR_DEFAULT_KELVIN = 5600

# Filename only. This package never creates one of these.
FORBIDDEN_FILENAMES = frozenset({"FPUPDATE.DAT"})

BOOT_README = """\
No firmware payload is stored in this directory.

X100F RecipeOS phases 1, 2, and 7 write recipe data only.
This tool does not download Fujifilm firmware, does not write FPUPDATE.DAT,
and does not modify internal flash, NVRAM, a bootloader, or calibration.

SD-card boot on the X100F is UNVERIFIED. Do not copy firmware here.
A successful offline test is not authorization to install anything on a camera.
"""

NOT_SAFE_TEXT = """\
HARDWARE IS NOT SAFE.

This SD package is recipe data for an offline tool. It is not a firmware update.
Do not run service mode. Do not flash the camera. Do not treat this folder as
an FPUPDATE.DAT delivery. Phases 4, 5, 6, and 8 are not started.
"""


class RecipeOSError(Exception):
    """Base error for the offline recipe engine."""


class FirmwareWriteBlocked(RecipeOSError):
    """Raised when a path would write a firmware or calibration payload."""


class ValidationFailed(RecipeOSError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors) if self.errors else "validation failed")


class ReplacementRequired(RecipeOSError):
    """All 10 favorite slots are full and the caller did not choose a replacement."""

    def __init__(self, slots: list[dict[str, object]]):
        self.slots = slots
        super().__init__(
            "All 10 favorite slots are full. Choose a slot to replace. Nothing was changed."
        )


class ConfirmationRequired(RecipeOSError):
    def __init__(self, message: str, *, slot: int | None = None):
        self.slot = slot
        super().__init__(message)


class UnsavedEdits(RecipeOSError):
    """Temporary edits exist. The user must save, save as new, or discard."""


class DuplicateRecipe(RecipeOSError):
    def __init__(self, message: str, *, existing_id: str | None = None):
        self.existing_id = existing_id
        super().__init__(message)


class ReadOnlyCard(RecipeOSError):
    pass


class CardFull(RecipeOSError):
    pass


class LibraryUnavailable(RecipeOSError):
    pass


class RecipeNotFound(RecipeOSError):
    pass


class CorruptRecipe(RecipeOSError):
    def __init__(self, recipe_id: str, reason: str):
        self.recipe_id = recipe_id
        self.reason = reason
        super().__init__(f"{recipe_id}: {reason}")


class FavoritesBlocked(RecipeOSError):
    """Malformed favorites.json is left on disk and will not be overwritten."""


class SettingsBlocked(RecipeOSError):
    """Malformed settings.json is left on disk and will not be overwritten."""


def reject_firmware_destination(path: Path) -> None:
    """Refuse firmware-shaped filenames. Does not claim a camera address."""

    name = path.name.upper()
    if name in FORBIDDEN_FILENAMES:
        raise FirmwareWriteBlocked(
            "Refusing to write FPUPDATE.DAT. Firmware deployment is not "
            "implemented and physical camera testing is not safe."
        )
    for part in path.parts:
        if part.upper() in FORBIDDEN_FILENAMES:
            raise FirmwareWriteBlocked(
                "Refusing to write FPUPDATE.DAT. Firmware deployment is not "
                "implemented and physical camera testing is not safe."
            )
