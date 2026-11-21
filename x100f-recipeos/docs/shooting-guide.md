# Shooting with a recipe

The camera stays on its own firmware. This tool does not load a recipe for you. You read one favorite, dial that look on the X100F, and optionally keep it in a native bank.

Do not download firmware. Do not flash the camera. Do not write `FPUPDATE.DAT`.

## White balance is part of the recipe

White balance is stored on each recipe, not as a global setting. Every recipe keeps its own:

- white-balance mode
- Kelvin
- red shift and blue shift

Two recipes can share a mode and still carry different shifts. Kodachrome can be Auto with +2 red while another favorite is Daylight with −3 blue. Opening the second favorite does not reuse the first shift. Dial the numbers that belong to the recipe you are shooting.

A measured custom white balance is not stored. The library keeps the custom slot name and that recipe's own shifts, and marks the measurement `not_stored`. The on-camera measurement format is unverified.

## What goes on the card

Copy only `FUJI-RECIPEOS/` to the SD card. Never write `FPUPDATE.DAT`.

That folder is recipe data: JSON recipes, ten favorites, and settings. `x100f-recipes` and `build-sd-package` write those data files only. They do not emit a firmware image. Leave `DCIM` as it is. Do not add an update file beside the folder.

## Dial one look

On the X100F, set the film simulation, the JPEG controls, and that recipe's white balance as one look. JPEG controls are dynamic range, highlight tone, shadow tone, color, sharpness, noise reduction, and grain. Set the same white-balance mode, the same Kelvin when the mode uses it, and the same red and blue shifts.

The ten favorites in this tool are not the camera's banks. When you want the look on the body, save that whole combination into one of the 7 native banks. Menu names follow the X100F owner's manual. This package has not been run on a camera, so the button path on the body is unverified.

## If the camera drops a shift

If you change white balance and do not save the bank again, the camera can drop the shift. Copy the numbers back from the favorite. The library still has the original mode, Kelvin, and red/blue shift.

## Deleting the recipe folder

Deleting the recipe folder does not affect the camera. `FUJI-RECIPEOS/` is data for this tool. Removing it does not change a look already saved in a native bank, and it does not write settings, flash, NVRAM, or calibration.
