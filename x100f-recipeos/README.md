# X100F RecipeOS (offline)

Phases **1**, **2**, and **7** of the engineering brief: a versioned recipe library, a button-driven menu simulator, and the `x100f-recipes` desktop CLI.

This tree does not contain Fujifilm firmware. It does not write `FPUPDATE.DAT`, internal flash, NVRAM, a bootloader, or calibration data. SD-card boot on the X100F is **unverified**. Physical camera testing is **not safe**.

Phases 3, 4, 5, 6, and 8 are not started. A passing test is not permission to install anything on a camera.

## Layout

Recipe JSON is interchange data, not a camera memory image. On a card the tool uses:

```
/FUJI-RECIPEOS/
    boot/current/          # README only. No firmware payload.
    boot/previous/
    recipes/*.json
    indexes/library.idx    # metadata. Recipe bodies are not embedded.
    config/favorites.json  # exactly 10 slots
    config/settings.json   # auto-update defaults to false
    backups/recipes-backup.json
    logs/diagnostic.log
    import/
    export/
```

`DCIM` is never written. Recipe documents are loaded one page at a time (at most 50). A corrupt recipe is isolated. If the library cannot be opened, stock shooting settings stay usable.

## Commands

```
x100f-recipes validate recipe.json
x100f-recipes list --sd /path/to/card
x100f-recipes add recipe.json --sd /path/to/card
x100f-recipes pin <id> --slot 3 --sd /path/to/card
x100f-recipes unpin --slot 3 --sd /path/to/card
x100f-recipes backup --sd /path/to/card
x100f-recipes build-sd-package --output /path/to/card
```

Add `--dry-run` to print the plan and write nothing. Adding a recipe does not touch `boot/`.

From this directory:

```
python3 -m pytest
python3 tools/recipe-cli/__main__.py validate recipes/examples/provia-daylight.json
```

## White balance

Each recipe stores its own mode, red shift, blue shift, and Kelvin. Sharing a mode does not share a shift. Measured custom white balance is marked `not_stored`. A status of `restored` is rejected.

How to dial a favorite on the camera, and what to copy to the card, is in `docs/shooting-guide.md`. Copy only `FUJI-RECIPEOS/`. Never write `FPUPDATE.DAT`.

## Unverified

Published X100F owner's-manual ranges are encoded as validation limits. They are not confirmed against a firmware image or a body. No memory addresses are claimed. FAT32 rename atomicity is not verified; interrupted writes are kept out of the library by using a partial file plus checksums.
