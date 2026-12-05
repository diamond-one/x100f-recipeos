# X100F firmware patch plan

Orr asked for a firmware change so the X100F loads a recipe from the SD card, including that recipe's own white balance. This file is the plan. It is not a patch.

**The patch is not ready to install.** No installable image was created. No `FPUPDATE.DAT` was written. The firmware folders were not modified. Nothing was run on a camera.

Labels: **Fact** is a manual statement, a file on this PC, or a result already recorded. **Hypothesis** is an inference. **Unverified** means the evidence does not decide it.

## Camera-ready gate (updated)

**Fact.** “Ready to put on the camera” would require both:

1. A **recovery path that is not** Fujifilm’s stock installer, and
2. A **reversible delivery** that does **not** write internal flash, NVRAM, or calibration.

**Fact.** Neither can be named today. Therefore **no installable artifact** may be produced, and nothing may be placed on a card for install.

**Exact remaining blocker:** recovery ≠ stock installer is still missing, and no reversible non-flash delivery of live IQ settings from the card is established for X100F.

## Card boot

**Fact.** The task states that a read-only card boot already succeeded. This repository has no log, photograph, or firmware-version note of that test.

**Fact.** The written card steps on this PC are in `C:\Users\thisi\dev\x100f-recipeos\sd-card\READ-ME.txt`: copy `FUJI-RECIPEOS` onto the card, insert it, power on, take one JPEG, power off. If the camera does not start, remove the card and start on the internal memory or another card. Do not run a firmware update. Those steps put JSON on the card. They do not put a firmware image on the card.

**Hypothesis.** The reported success is that the camera started from its internal firmware while that data folder was present, and a JPEG could be taken. That is the only reading that matches the written steps.

**Fact.** That result is not a boot-ROM load of code from the card. The package README still says X100F SD-card boot is unverified. As of the earlier offline pass, public FujiHack / FujiMod product pages and EXR-family notes did not record a Project-verified X100F code-from-card boot. FujiMod still lists the X100F as not started (rechecked 2026-12-05). A later third-party open **Claim** of X100F `2.12` Agate SD RAM boot is documented in the research-repo reviews linked below — still not Project hardware proof.

**Unverified.** Whether the X100F boot ROM can execute an image from the SD card on a Project test body. A data-folder power-on does not answer it. "No card boot" is also not a verified hardware fact.

**Fact.** Code-from-card boot is not an available RecipeOS mechanism for this patch until independently verified. `boot/` stays without a payload.

## Offline firmware research (cross-link)

Private notes live in `diamond-one/x100f-firmware-research` (binaries gitignored), especially
`docs/FINDINGS.md` and `docs/NEXT-STEPS.md`. Earlier passes recorded:

| Topic | Result |
| --- | --- |
| Type-4 header / EOF `(offset,size)` tables | **Fact:** mapped (`0x204` version/checksum; EOF pairs at `0x33103e8`) |
| Checksum field `0x0F6F9B3D` | **Fail:** simple byte-sum / CRC / related probes did not match |
| `CUSTOMWB` / `CUSTOMSAVEOK` / STM strings | **Fact:** fixed-stride UI name table; **Fact:** no Ghidra xrefs; save/recall/apply code unmapped |
| Film-sim / WB ID stream | **Fact:** compressed ID region located; IDs dumped; no direct pointer tables |
| Other load addresses (~8–10 / 14–15 MB) | **Fact:** still undetermined; no second Ghidra program |

### 2026-12 SD-boot claim reviews (docs only)

| Doc in `x100f-firmware-research` | What it covers |
| --- | --- |
| `docs/x100f-sd-boot-claim-review.md` | FujiMod [#998](https://github.com/justjake/fujimod/issues/998) + [x100f-xpan-mod](https://github.com/LUJUNRU123456/x100f-xpan-mod): **Fact** for open Agate packaging / `x100f-212` catalog alignment; **Claim** for on-camera success |
| `docs/discord-x100f-thread-review.md` | FujiMod Discord **XPP** channel: sibling-body SD-boot **Claims**; autostart→flash hard-stop language; no captured X100F chord+LED+stock-recovery confirmation |

**Fact.** FujiMod’s site still listed X100F as **Not started** (rechecked 2026-12-05).

**Fact.** Those reviews do **not** clear the recovery gate above. FX-6 hardware bring-up remains
**blocked**. Partial research unblock only — Claim ≠ Project verification. No `FPUPDATE.DAT`,
no `ffsys`/`ffboot` builds, and no NOR/autostart install instructions are part of this plan.

## Smallest change that could apply a recipe

**Fact.** Stock firmware has no documented reader for `/FUJI-RECIPEOS/`. A recipe file on the card does not change shooting settings.

**Fact.** The X100F Version 2.10 owner's manual says a quick-menu change is not saved to the current custom-settings bank. Live image settings and the seven saved banks are already separate. The banks are a fixed set of seven.

**Fact.** A recipe file on this PC already stores white balance on the recipe, not in a shared table. `classic-chrome.json` has `white_balance.mode` `auto`, `red_shift` 1, `blue_shift` -1, and `kelvin` null, plus the JPEG fields color, dynamic range, grain, highlight, shadow, sharpness, and noise reduction.

**Fact.** The same manual states color, sharpness, and noise reduction as +4 through −4, and highlight and shadow as +4 through −2. It does not state the Kelvin list or the white-balance shift limits. Those two stay unchecked. Another camera's ±9 or 2,500–10,000 K range is not an X100F limit.

**Hypothesis.** The smallest change that would apply a recipe is one read of one JSON file into the live image settings the quick menu already changes: film simulation, grain, dynamic range, white-balance mode, that recipe's red shift, that recipe's blue shift, Kelvin only when the mode is color temperature and the value is present, highlight, shadow, color, sharpness, and noise reduction. The seven banks, internal flash, NVRAM, and calibration would stay unread and unwritten. A missing file, a null Kelvin, or an unsupported simulation would leave the current live settings in place and warn.

**Hypothesis.** That read needs a code hook inside firmware that this plan does not have. UI names such as `CUSTOMSAVEOK` / `CUSTOMWB` were located as state-table strings only; their handlers were not found. This plan does not disassemble a patch and does not copy the update file.

**Fact.** Turning that hypothesis into a firmware file would be an installable image. That file is not part of this delivery.

## Recovery step before any file is installed

**Fact.** The only recovery step written down for the card work that already exists is: if the camera does not start, remove the card and start on the internal memory or another card. Do not run a firmware update. That step is for a data folder the stock firmware can ignore. It undoes nothing that was written into the camera.

**Fact.** There is no recovery step on record for a patched firmware install that is different from Fujifilm's stock installer. The stock installer writes internal firmware, and Fujifilm warns that a failed update may leave the camera unable to operate. Removing the card does not restore a body whose internal firmware was replaced. A code-from-card boot of a known-good image is not verified on the X100F, so it cannot be named as the recovery step.

**Fact.** Because that recovery step cannot be named, the patch is not ready to install. Work stops before an installable image.

## What was not done

- No camera session.
- No write into `C:\Users\thisi\Downloads\x100f firmware` or `C:\Users\thisi\Downloads\x100vi firmware`.
- No `FPUPDATE.DAT` on a card folder or anywhere else.
- No modified firmware image, no `.bin` payload, no bootloader file.
- The sightkick checkout was not modified for this plan.
