"""Classify film-simulation names. This is not a renderer."""

from camera.x100f.capabilities import (
    FILM_SIMULATIONS,
    UNSUPPORTED_FILM_SIMULATIONS,
)


def classification(token: str) -> str:
    """Return supported, known_unsupported, or unknown.

    Unknown and known-unsupported names are not replaced with a native simulation.
    """

    if token in FILM_SIMULATIONS:
        return "supported"
    if token in UNSUPPORTED_FILM_SIMULATIONS:
        return "known_unsupported"
    return "unknown"
