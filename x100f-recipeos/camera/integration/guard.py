"""Hard stop for firmware deployment.

Phases 3, 4, 5, 6, and 8 are not started. No memory address in this repository
is a claim about the X100F. SD-card boot is unverified. Do not install anything
produced here onto a camera.
"""

from __future__ import annotations

from core.safety import FirmwareWriteBlocked, reject_firmware_destination

HARDWARE_TESTING_SAFE = False
PHASE3_STARTED = False

__all__ = [
    "FIRMWARE_WRITE_BLOCKED",
    "HARDWARE_TESTING_SAFE",
    "PHASE3_STARTED",
    "FirmwareWriteBlocked",
    "phase_status",
    "reject_firmware_destination",
]

FIRMWARE_WRITE_BLOCKED = True


def phase_status() -> dict[str, object]:
    return {
        "hardware_testing_safe": False,
        "memory_addresses_claimed": False,
        "phase_3_started": False,
        "phase_4_started": False,
        "phase_5_started": False,
        "phase_6_started": False,
        "phase_8_started": False,
        "sd_boot_verified": False,
        "note": (
            "Offline recipe data only. Do not install this on a camera. "
            "A passing test is not authorization to flash anything."
        ),
    }
