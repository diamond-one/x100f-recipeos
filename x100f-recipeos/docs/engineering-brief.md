# Engineering Brief: X100F RecipeOS

Source of truth for this project. Follow it. Hardware execution is forbidden until a later, explicit approval.

## Hard stops (every worker)

- Do not run modified firmware on a camera.
- Do not write `FPUPDATE.DAT` as a deployment mechanism.
- Do not install or change a bootloader.
- Do not write internal flash, NVRAM, or calibration storage.
- Do not run service-mode commands that can modify device state.
- Do not commit proprietary Fujifilm firmware binaries, extracted proprietary algorithms, or device calibration data.
- Do not treat another camera's FujiMod/FujiHack code as verified X100F behavior.
- Do not assume X100F SD-card boot exists.
- Separate verified findings from hypotheses.
- A successful build or emulator run is not authorization to install anything.

## Firmware locations (user PC only, read-only)

- `C:\Users\thisi\Downloads\x100f firmware`
- `C:\Users\thisi\Downloads\x100vi firmware`

Public references:

- FujiMod: https://www.fujimod.com/
- FujiMod tools: https://github.com/justjake/fujimod
- FujiHack: https://github.com/fujihack/fujihack
- X100F firmware page: https://www.fujifilm-x.com/global/support/download/firmware/cameras/x100f/
- X100VI firmware page: https://www.fujifilm-x.com/global/support/download/firmware/cameras/x100vi/
- Additional reference repo named by the user: https://github.com/morluto/rea

X100F is the target. X100VI is a behavior reference only. Do not transplant X100VI binaries onto X100F. Different processor and sensor generations.

## Mission

Safe, reversible firmware extension for the Fujifilm X100F that brings film-recipe functionality as close as practical to the X100VI, while improving recipe storage, organization, and recall.

Preserve original firmware, factory calibration, and normal operation.

Preferred architecture:

- Original Fujifilm firmware remains in internal storage.
- Modified firmware or extensions load from the SD card only if X100F-specific boot support is verified.
- Recipes and custom settings live on the SD card.
- Removing the modification restores stock operation.
- Failed software updates revert to the last working version.
- Factory calibration is never modified.

Primary objective: 10 assignable quick-access favorites, an effectively unlimited recipe library (design for at least 1,000, scale beyond that), independent white balance shifts, modern recipe management, and additional film simulations where feasible.

Secondary: desktop utility to import recipes, build SD-card packages, and update custom software without flashing internal firmware.

Lowest: smartphone connectivity. Do not implement it in this pass.

## Layers

1. Recipe library on the SD card. Selecting a recipe must not overwrite the saved recipe.
2. Favorites manager: exactly 10 shortcuts referencing library recipes.
3. Active shooting configuration. Editing it must not change other recipes.

Native seven X100F custom banks stay recoverable through stock firmware. Do not blindly grow a 7-element native array to 10.

## Recipe format

Versioned JSON interchange format, not the camera's internal representation. Validate against actual supported ranges. Unknown fields are preserved or explicitly reported, never silently misinterpreted.

Required: unique id, name, description, author, optional source URL, film simulation, JPEG-processing parameters, white balance mode and fine-tuning (red shift, blue shift, Kelvin where applicable), feature flags, source camera generation, compatibility warnings, optional favorite assignment, created/updated metadata.

Each recipe stores its own white balance mode, red/blue shift, Kelvin, and any custom WB reference. Do not let recipes that share a WB mode share one shift. If measured custom WB data cannot be safely stored, warn instead of pretending it was restored.

Default editing semantics: load applies saved settings; later changes are temporary; user chooses Save Changes, Save As New, or Discard. Auto-update exists only as an option and is off by default.

Operations: create, edit, rename, duplicate, delete, import, export, pin, unpin, reorder favorites, reset to saved, save modified, save as new, search/browse, sort by name, simulation, or author. Confirm before deleting a pinned recipe. Never silently drop a favorite. Pinning uses the first free slot. If all 10 are full, require a replacement choice. Favorites survive reboot and card swaps. Malformed references must not crash the menu. A corrupt recipe must not block startup or shooting.

## Menu (no touchscreen)

```
RECIPES
> Quick Access (10)
  Browse Library
  Save Current as New
  Edit Current Recipe
  Import / Export
  Library Settings
```

Quick access shows C1–C10 with names. Q-menu integration is preferred only if it does not destabilize the native seven-slot menu. Otherwise use a separate menu on an existing button.

## SD layout (target design, not confirmed on X100F)

```
/FUJI-RECIPEOS/
    boot/current/
    boot/previous/
    recipes/*.json
    indexes/library.idx
    config/favorites.json
    config/settings.json
    backups/recipes-backup.json
    logs/diagnostic.log
```

Do not interfere with DCIM. Atomic writes. Checksums. Bounded memory: do not load the whole library into RAM. Paginate. Rebuild indexes. Read-only and full cards fail gracefully. If the library cannot load, stock shooting settings remain usable.

## Desktop CLI

Working name `x100f-recipes`:

```
x100f-recipes validate recipe.json
x100f-recipes list --sd /path/to/card
x100f-recipes add recipe.json --sd /path/to/card
x100f-recipes pin <id> --slot 3
x100f-recipes unpin --slot 3
x100f-recipes backup --sd /path/to/card
x100f-recipes build-sd-package
```

Validate, import one or many, detect duplicates, stable ids, favorites, capability checks, backup, safe writes, dry-run, report before apply. Recipe updates change data files only. Never trigger a firmware-code update because a recipe was added.

## Film simulations (separate, not this first implementation)

Research only until the recipe engine is stable: Classic Negative, Eterna, Eterna Bleach Bypass, Nostalgic Neg, Reala Ace, Color Chrome, Color Chrome FX Blue, Clarity, grain size, monochromatic color, extended curves, D-Range Priority or a documented alternative.

Do not claim a custom implementation matches Fujifilm. Unsupported simulations are marked unsupported. Never silently substitute.

## Phases and gates

- Phase 0: inventory, licenses, boot/recovery research, FujiMod/FujiHack fit, risk register. Gate: no modified firmware on a camera until recovery is independently reviewed.
- Phase 1: offline recipe engine and tests. Gate: functional and integrity tests pass.
- Phase 2: simulated button-driven UI. Gate: workflows work without touchscreen or a phone.
- Phase 3: offline X100F integration research. Gate: no unexplained writes to protected storage.
- Phase 4: hardware bring-up. STOP. Requires explicit human approval of a dedicated test body.
- Phase 5: on-camera recipe features. STOP. Same gate.
- Phase 6: simulation prototypes offline only, individually gated.
- Phase 7: desktop CLI.
- Phase 8: connectivity. Do not start.

## Repo layout

```
x100f-recipeos/
├── docs/
├── firmware/manifests/    # hashes and notes only, no binaries
├── firmware/analysis/
├── recipes/schema/
├── recipes/library/
├── recipes/examples/
├── core/storage/
├── core/favorites/
├── core/settings/
├── core/validation/
├── camera/x100f/
├── camera/ui/
├── camera/integration/
├── imaging/simulations/
├── imaging/effects/
├── imaging/calibration/
├── tools/recipe-cli/
├── tools/sd-package-builder/
├── emulator/
├── tests/
└── releases/
```

## Phase-end report

What was implemented. What was verified. Tests passed or failed. Risks and unverified assumptions. Whether physical camera testing is safe (default: no). What the next phase needs.
