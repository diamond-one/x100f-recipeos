"""Metadata index. Entries are scalars, not recipe documents."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from core.safety import SCHEMA_VERSION


@dataclass(slots=True)
class IndexEntry:
    filename: str
    checksum: str
    byte_size: int
    corrupt: bool
    error: str | None = None
    recipe_id: str = ""
    name: str = ""
    author: str = ""
    film_simulation: str = ""
    description: str = ""
    updated_at: str = ""
    fingerprint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> IndexEntry:
        return cls(
            filename=str(payload.get("filename") or ""),
            checksum=str(payload.get("checksum") or ""),
            byte_size=int(payload.get("byte_size") or 0),
            corrupt=bool(payload.get("corrupt")),
            error=payload.get("error") if isinstance(payload.get("error"), str) else None,
            recipe_id=str(payload.get("recipe_id") or ""),
            name=str(payload.get("name") or ""),
            author=str(payload.get("author") or ""),
            film_simulation=str(payload.get("film_simulation") or ""),
            description=str(payload.get("description") or ""),
            updated_at=str(payload.get("updated_at") or ""),
            fingerprint=str(payload.get("fingerprint") or ""),
        )


@dataclass(slots=True)
class ParseTracker:
    """Counts recipe documents currently alive. Index rows are not counted."""

    live: int = 0
    peak: int = 0

    def reset(self) -> None:
        self.live = 0
        self.peak = 0

    def born(self) -> None:
        self.live += 1
        if self.live > self.peak:
            self.peak = self.live

    def died(self) -> None:
        if self.live > 0:
            self.live -= 1


class LiveDocument(dict[str, Any]):
    """A parsed recipe body. Released when the caller drops it."""

    def __init__(self, data: dict[str, Any], tracker: ParseTracker) -> None:
        super().__init__(data)
        self._tracker = tracker
        tracker.born()

    def __del__(self) -> None:
        tracker = getattr(self, "_tracker", None)
        if tracker is not None:
            tracker.died()
            self._tracker = None


def index_payload(entries: list[IndexEntry]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "library-index",
        "checksum_algorithm": "sha256",
        "note": (
            "Metadata only. Recipe documents are not embedded. "
            "Page loads are capped so the library body is not held in RAM."
        ),
        "entries": [entry.to_dict() for entry in entries],
    }


def parse_index_payload(payload: Any) -> list[IndexEntry] | None:
    if not isinstance(payload, dict):
        return None
    if payload.get("schema_version") != SCHEMA_VERSION or payload.get("kind") != "library-index":
        return None
    raw_entries = payload.get("entries")
    if not isinstance(raw_entries, list):
        return None
    entries: list[IndexEntry] = []
    for item in raw_entries:
        if not isinstance(item, dict) or not item.get("filename"):
            return None
        entries.append(IndexEntry.from_dict(item))
    return entries
