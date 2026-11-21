"""Create the FUJI-RECIPEOS folder layout.

The package contains recipe data and a written refusal to ship firmware.
It does not download Fujifilm firmware and it does not write FPUPDATE.DAT.
Recipe files are parsed as JSON and saved as `<id>.json`. Source bytes are not copied.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.safety import CARD_ROOT_DIR, reject_firmware_destination
from core.storage.library import Library


@dataclass
class BuildResult:
    lines: list[str]
    root: Path | None
    dry_run: bool


def build_sd_package(
    output: Path,
    recipe_files: list[str] | None = None,
    *,
    dry_run: bool = False,
) -> BuildResult:
    output = Path(output)
    root = output / CARD_ROOT_DIR
    # Refuse a firmware-shaped destination before any directory or file is created.
    reject_firmware_destination(output)
    reject_firmware_destination(root)
    lines = [
        f"dry-run: {'yes' if dry_run else 'no'}",
        f"card: {output}",
    ]
    for relative in (
        "boot/current",
        "boot/previous",
        "recipes",
        "indexes",
        "config",
        "backups",
        "logs",
        "import",
        "export",
    ):
        lines.append(f"mkdir {CARD_ROOT_DIR}/{relative}")
    lines.append("firmware files written: 0")
    lines.append("FPUPDATE.DAT: not written")
    lines.append("hardware safe: no")
    lines.append("sd boot verified: no")
    if dry_run:
        return BuildResult(lines=lines, root=None, dry_run=True)
    library = Library.create(output)
    for recipe in recipe_files or []:
        plan = library.import_file(Path(recipe))
        lines.append(f"{plan.action.upper()} {plan.recipe_id or '-'} {plan.reason}".rstrip())
    for path in root.rglob("*"):
        if path.is_file():
            reject_firmware_destination(path)
    lines.append("recipe updates do not write boot payloads")
    return BuildResult(lines=lines, root=root, dry_run=False)
