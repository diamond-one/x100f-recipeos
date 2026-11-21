# Phase report: 1, 2, and 7

Hardware is not safe. Do not install this on a camera.

## Implemented

- Offline package `x100f-recipeos` for phases 1, 2, and 7. Phases 3, 4, 5, 6, and 8 are not started.
- Recipe schema `1.0.0` and a validator. Unknown fields are kept and reported. Out-of-range values are rejected, not clamped. Unsupported simulations stay as written and are not substituted.
- SD library under `FUJI-RECIPEOS/`: atomic partial-file replace, sha256 index, corrupt-file isolation, index rebuild, pagination capped at 50 recipe bodies. The index stores metadata, not full documents.
- Exactly 10 favorites. Pin uses the first free slot. A full bank requires an explicit replacement. Malformed `favorites.json` is not overwritten. Missing references stay until unpin.
- Each recipe has its own white-balance mode, red shift, blue shift, and Kelvin. Custom white balance is stored as `not_stored`. A status of `restored` is rejected.
- Load applies a copy. Later edits are temporary until Save Changes, Save As New, or Discard. Auto-update is off unless a valid settings file turns it on.
- Button-only menu (up, down, left, right, ok, back, menu): quick access, library, pin, unpin, replace, save as new, edit, import, and export.
- CLI `x100f-recipes`: `validate`, `list`, `add`, `pin`, `unpin`, `backup`, `build-sd-package`, and `--dry-run`. Adding a recipe does not write `boot/` or `FPUPDATE.DAT`. A destination named `FPUPDATE.DAT` is refused before any file is created. Recipe input is parsed as JSON and stored as `<id>.json`; a binary input is rejected and not copied.
- Hand-dial shooting guide at `docs/shooting-guide.md`. Copy only `FUJI-RECIPEOS/`. White balance stays on the recipe. The camera's 7 native banks are optional and separate from the 10 favorites.

## Verified

- `python3 -m pytest` in `x100f-recipeos`: 29 passed.
- Installed console script `x100f-recipes validate` on the example recipes, and `build-sd-package --dry-run`.
- Checks ran on this host filesystem. That does not verify FAT32, a camera, or firmware.

## Tests

Covered acceptance cases: schema and ranges, unknown fields, unsupported simulation left unchanged, independent white balance (including two daylight recipes and two custom-1 recipes), 1,000 recipes with a paged read and a corrupt neighbor, bad index, power-loss before replace, read-only and full card, DCIM and boot left untouched, 10 favorites and replacement required, favorites across a new session and a copied card, malformed favorites, delete of a pinned recipe, auto-update default off, temporary edits, stock settings when the library cannot open, the button menu, the CLI including dry-run, and a firmware-named input or destination that must not produce `FPUPDATE.DAT` or a `.bin`/`.dat` image.

## Risks

- JPEG and white-balance limits follow the published X100F owner's manual. They are unverified against a firmware image or a body. No memory addresses are claimed.
- Custom white-balance measurements are not restored. The on-camera format is unknown.
- Kelvin step size is unverified. The editor nudges by 100.
- Rename-over is atomic on the POSIX filesystem used here. FAT32 behavior is unverified. A torn `*.json` file is quarantined; a `*.partial` file is not a recipe.
- The menu buttons are a simulator. Which physical X100F key should open it is unverified.
- SD-card boot is unverified and is not implemented. `boot/` contains a README only.
- The index holds one metadata row per recipe so the library can be sorted without opening every body. Recipe documents are loaded one page at a time.

## Hardware

Not safe. No firmware was downloaded or committed. This package does not write `FPUPDATE.DAT`, internal flash, NVRAM, a bootloader, or calibration. A passing test is not permission to install anything.

## What Phase 3 needs

- A read-only inventory of the user's X100F firmware on their PC. Do not copy binaries into this repo.
- Evidence, reviewed independently, of whether the X100F can load anything from an SD card without writing internal flash.
- A recovery plan that does not depend on service mode or calibration writes.
- Confirmation that recipe files can stay data-only and that a future integration will not treat a recipe add as a firmware update.
- Explicit human approval of a dedicated test body before any Phase 4 work.
