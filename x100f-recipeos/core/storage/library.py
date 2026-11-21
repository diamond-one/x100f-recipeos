"""Recipe library on an SD card tree.

The index keeps metadata only. Recipe documents are parsed one at a time and,
for callers of `page`, at most `MAX_PAGE_SIZE` bodies are live. A corrupt
file is recorded and skipped. It does not stop the rest of the library from
opening. Partial files left by an interrupted write are not recipes.

Nothing here writes firmware, `FPUPDATE.DAT`, or `DCIM`.
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from core.documents import fingerprint, now_iso, pretty_bytes, sha256_bytes
from core.safety import (
    BOOT_README,
    CARD_ROOT_DIR,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    NOT_SAFE_TEXT,
    SCHEMA_VERSION,
    CardFull,
    ConfirmationRequired,
    CorruptRecipe,
    DuplicateRecipe,
    LibraryUnavailable,
    ReadOnlyCard,
    RecipeNotFound,
    RecipeOSError,
    ValidationFailed,
    reject_firmware_destination,
)
from core.storage.atomic import CardPolicy, atomic_write_bytes
from core.storage.index import (
    IndexEntry,
    LiveDocument,
    ParseTracker,
    index_payload,
    parse_index_payload,
)
from core.validation.validator import prepare_for_storage, validate


@dataclass
class AddPlan:
    source: str
    action: str
    recipe_id: str | None
    reason: str
    warnings: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


@dataclass
class Page:
    page: int
    page_size: int
    total: int
    documents: list[Any]

    @property
    def pages(self) -> int:
        if self.total <= 0:
            return 1
        return (self.total + self.page_size - 1) // self.page_size


class Library:
    def __init__(self, sd_root: Path, *, policy: CardPolicy | None = None) -> None:
        self.sd_root = Path(sd_root)
        self.root = self.sd_root / CARD_ROOT_DIR
        self.policy = policy or CardPolicy()
        self.before_replace = None
        self.tracker = ParseTracker()
        self.body_parses = 0
        self.warnings: list[str] = []
        self._index: list[IndexEntry] = []
        self.favorites = None
        self.settings = None

    @property
    def recipes_dir(self) -> Path:
        return self.root / "recipes"

    @property
    def index_path(self) -> Path:
        return self.root / "indexes" / "library.idx"

    @classmethod
    def create(cls, sd_root: Path, *, policy: CardPolicy | None = None) -> Library:
        library = cls(sd_root, policy=policy)
        library._create_layout()
        library._attach_stores()
        if not library.settings.path.exists():
            library.settings.save()
        if not library.favorites.path.exists():
            library.favorites.save()
        library._load_or_scan(persist_index=True)
        return library

    @classmethod
    def open(
        cls,
        sd_root: Path,
        *,
        policy: CardPolicy | None = None,
        persist_index: bool = True,
    ) -> Library:
        root = Path(sd_root) / CARD_ROOT_DIR
        if not root.is_dir() or not (root / "recipes").is_dir():
            raise LibraryUnavailable(
                "Recipe library cannot be loaded. Stock shooting settings remain usable."
            )
        library = cls(sd_root, policy=policy)
        library._attach_stores()
        library._load_or_scan(persist_index=persist_index)
        return library

    def _attach_stores(self) -> None:
        from core.favorites.manager import FavoritesManager
        from core.settings.store import SettingsStore

        self.favorites = FavoritesManager(self)
        self.settings = SettingsStore(self)

    def _create_layout(self) -> None:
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
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        for folder in ("boot/current", "boot/previous"):
            readme = self.root / folder / "README.txt"
            if not readme.exists():
                self._write(readme, BOOT_README.encode("utf-8"))
        notice = self.root / "NOT_SAFE.txt"
        if not notice.exists():
            self._write(notice, NOT_SAFE_TEXT.encode("utf-8"))

    def log(self, level: str, message: str) -> None:
        try:
            path = self.root / "logs" / "diagnostic.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > 262_144:
                return
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"{now_iso()} {level} {message}\n")
        except OSError:
            return

    def iter_metadata(
        self,
        *,
        sort: str | None = None,
        query: str | None = None,
        author: str | None = None,
        simulation: str | None = None,
    ) -> list[IndexEntry]:
        """Return index rows only. Does not parse recipe bodies."""

        sort_key = sort or (self.settings.sort if self.settings is not None else "name")
        if sort_key not in {"name", "simulation", "author"}:
            sort_key = "name"
        rows = [entry for entry in self._index if not entry.corrupt and entry.recipe_id]
        if query:
            needle = query.casefold()
            rows = [entry for entry in rows if _matches(entry, needle)]
        if author:
            wanted = author.casefold()
            rows = [entry for entry in rows if entry.author.casefold() == wanted]
        if simulation:
            rows = [entry for entry in rows if entry.film_simulation == simulation]

        def sort_value(entry: IndexEntry) -> tuple[str, str]:
            if sort_key == "author":
                primary = entry.author.casefold()
            elif sort_key == "simulation":
                primary = entry.film_simulation.casefold()
            else:
                primary = entry.name.casefold()
            return (primary, entry.recipe_id)

        rows.sort(key=sort_value)
        return rows

    def search(self, query: str, **kwargs: Any) -> list[IndexEntry]:
        return self.iter_metadata(query=query, **kwargs)

    def quarantine(self) -> list[IndexEntry]:
        return [entry for entry in self._index if entry.corrupt]

    def page(
        self,
        page: int = 1,
        page_size: int | None = None,
        **filters: Any,
    ) -> Page:
        if page < 1:
            raise ValueError("page starts at 1")
        size = clamp_page_size(
            self.settings.page_size if page_size is None and self.settings else page_size
        )
        rows = self.iter_metadata(**filters)
        start = (page - 1) * size
        documents = []
        for entry in rows[start : start + size]:
            try:
                documents.append(self._load_live(entry))
            except CorruptRecipe:
                continue
        return Page(page=page, page_size=size, total=len(rows), documents=documents)

    def read_recipe(self, recipe_id: str) -> dict[str, Any]:
        entry = self._valid_entry(recipe_id)
        if entry is None:
            corrupt = self._corrupt_entry(recipe_id)
            if corrupt is not None:
                raise CorruptRecipe(recipe_id, corrupt.error or "corrupt")
            raise RecipeNotFound(recipe_id)
        live = self._load_live(entry)
        try:
            return copy.deepcopy(dict(live))
        finally:
            del live

    def recipe_path(self, recipe_id: str) -> Path:
        entry = self._valid_entry(recipe_id)
        if entry is None:
            raise RecipeNotFound(recipe_id)
        return self.recipes_dir / entry.filename

    def plan_document(
        self,
        raw: Any,
        *,
        source: str = "",
        allow_duplicate_content: bool = False,
        seen_ids: set[str] | None = None,
        fingerprint_owners: dict[str, str] | None = None,
    ) -> AddPlan:
        ids = seen_ids if seen_ids is not None else self._known_ids()
        owners = (
            fingerprint_owners
            if fingerprint_owners is not None
            else self._known_fingerprints()
        )
        if not isinstance(raw, dict):
            return AddPlan(source, "reject", None, "recipe must be a JSON object")
        report = validate(raw)
        recipe_id = raw.get("id") if isinstance(raw.get("id"), str) else None
        if report.errors:
            return AddPlan(
                source,
                "reject",
                recipe_id,
                "; ".join(report.errors),
                list(report.warnings),
                list(report.unsupported_features),
            )
        if recipe_id in ids:
            return AddPlan(
                source,
                "skip",
                recipe_id,
                "duplicate_id",
                list(report.warnings),
                list(report.unsupported_features),
            )
        content_hash = fingerprint(raw)
        if content_hash in owners and not allow_duplicate_content:
            return AddPlan(
                source,
                "skip",
                recipe_id,
                f"duplicate_content:{owners[content_hash]}",
                list(report.warnings),
                list(report.unsupported_features),
            )
        return AddPlan(
            source,
            "add",
            recipe_id,
            "",
            list(report.warnings),
            list(report.unsupported_features),
        )

    def import_documents(
        self,
        items: Iterable[tuple[str, Any]],
        *,
        allow_duplicate_content: bool = False,
        dry_run: bool = False,
    ) -> list[AddPlan]:
        """Plan every item, then write the accepted ones.

        Dry-run returns the plan and does not create or modify files.
        An interrupted write leaves any previous recipe file in place.
        """

        seen_ids = self._known_ids()
        owners = self._known_fingerprints()
        plans: list[AddPlan] = []
        accepted: list[dict[str, Any]] = []
        for source, raw in items:
            plan = self.plan_document(
                raw,
                source=source,
                allow_duplicate_content=allow_duplicate_content,
                seen_ids=seen_ids,
                fingerprint_owners=owners,
            )
            plans.append(plan)
            if plan.action == "add" and isinstance(raw, dict) and plan.recipe_id:
                seen_ids.add(plan.recipe_id)
                owners[fingerprint(raw)] = plan.recipe_id
                accepted.append(raw)
        if dry_run or not accepted:
            return plans
        written = 0
        error: Exception | None = None
        try:
            for raw in accepted:
                self._write_new_file(raw)
                written += 1
        except Exception as exc:  # power loss and validation stay visible
            error = exc
        if written:
            try:
                self.rebuild_index()
            except Exception:
                if error is None:
                    raise
        if error is not None:
            raise error
        return plans

    def add_document(
        self,
        raw: Mapping[str, Any],
        *,
        allow_duplicate_content: bool = False,
        dry_run: bool = False,
        source: str = "",
    ) -> AddPlan:
        plans = self.import_documents(
            [(source or raw.get("id", ""), raw)],
            allow_duplicate_content=allow_duplicate_content,
            dry_run=dry_run,
        )
        plan = plans[0]
        if plan.action == "reject":
            raise ValidationFailed([plan.reason])
        if plan.action == "skip":
            raise DuplicateRecipe(plan.reason, existing_id=plan.recipe_id)
        return plan

    def replace_document(self, raw: Mapping[str, Any], *, touch_updated: bool = True) -> dict[str, Any]:
        stored = copy.deepcopy(dict(raw))
        if touch_updated:
            stored["updated_at"] = now_iso()
        report = prepare_for_storage(stored)
        if report.errors:
            raise ValidationFailed(report.errors)
        recipe_id = stored["id"]
        entry = self._valid_entry(recipe_id)
        if entry is None:
            raise RecipeNotFound(recipe_id)
        path = self.recipes_dir / entry.filename
        self._assert_safe_output(path)
        blob = pretty_bytes(stored)
        self._write(path, blob)
        self._replace_index_entry(self._entry_from_blob(entry.filename, blob))
        return stored

    def set_favorite_slot(self, recipe_id: str, slot: int | None) -> None:
        entry = self._valid_entry(recipe_id)
        if entry is None:
            return
        current = self.read_recipe(recipe_id)
        if current.get("favorite_slot") == slot:
            return
        current["favorite_slot"] = slot
        self.replace_document(current, touch_updated=False)

    def delete(self, recipe_id: str, *, confirm: bool = False) -> int | None:
        entry = self._entry_for_id(recipe_id)
        if entry is None:
            raise RecipeNotFound(recipe_id)
        slot = self.favorites.slot_of(recipe_id) if self.favorites is not None else None
        if not confirm:
            if slot is not None:
                raise ConfirmationRequired(
                    (
                        f"Recipe is pinned at C{slot}. Confirm delete. "
                        "The favorite reference will be kept until you unpin it."
                    ),
                    slot=slot,
                )
            raise ConfirmationRequired("Confirm delete.", slot=None)
        path = self.recipes_dir / entry.filename
        self._assert_safe_output(path)
        self.policy.check_can_write()
        try:
            path.unlink()
        except OSError as exc:
            from core.storage.atomic import _map_oserror

            _map_oserror(exc)
            raise
        self._index = [item for item in self._index if item.filename != entry.filename]
        self._write_index()
        return slot

    def export_recipe(self, recipe_id: str, dest_dir: Path | None = None) -> Path:
        raw = self.read_recipe(recipe_id)
        folder = Path(dest_dir) if dest_dir is not None else self.root / "export"
        path = folder / f"{recipe_id}.json"
        self._assert_safe_output(path)
        self._write(path, pretty_bytes(raw))
        return path

    def import_file(
        self,
        path: Path,
        *,
        dry_run: bool = False,
        allow_duplicate_content: bool = False,
    ) -> AddPlan:
        source = str(path)
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return AddPlan(source, "reject", None, f"unreadable: {exc}")
        return self.import_documents(
            [(source, raw)],
            dry_run=dry_run,
            allow_duplicate_content=allow_duplicate_content,
        )[0]

    def backup(self, *, dry_run: bool = False) -> Path:
        dest = self.root / "backups" / "recipes-backup.json"
        if dry_run:
            return dest
        self._assert_safe_output(dest)
        self.policy.check_can_write()
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_name(dest.name + ".partial")
        reject_firmware_destination(partial)
        rows = self.iter_metadata(sort="name")
        try:
            with partial.open("w", encoding="utf-8") as handle:
                handle.write(
                    "{"
                    f'"schema_version":{json.dumps(SCHEMA_VERSION)},'
                    '"kind":"recipes-backup","recipes":['
                )
                first = True
                for entry in rows:
                    document = self.read_recipe(entry.recipe_id)
                    if not first:
                        handle.write(",")
                    handle.write(json.dumps(document, sort_keys=True, ensure_ascii=False))
                    first = False
                    del document
                handle.write("]}")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            from core.storage.atomic import _map_oserror

            _map_oserror(exc)
            raise
        if self.before_replace is not None:
            self.before_replace()
        os.replace(partial, dest)
        _fsync_quiet(dest.parent)
        return dest

    def rebuild_index(self) -> None:
        self._index = self._scan_entries()
        self._dedupe_index()
        self._write_index()

    def _load_or_scan(self, *, persist_index: bool) -> None:
        loaded = self._try_read_index()
        if loaded is not None and self._index_matches_files(loaded):
            self._index = loaded
            self._dedupe_index()
            return
        self.warnings.append("Recipe index was missing or stale. Scanning one recipe file at a time.")
        self._index = self._scan_entries()
        self._dedupe_index()
        if not persist_index:
            self.warnings.append("Index rebuild was not written.")
            return
        try:
            self._write_index()
        except (ReadOnlyCard, CardFull) as exc:
            self.warnings.append(f"Index was not written ({exc}).")

    def _try_read_index(self) -> list[IndexEntry] | None:
        path = self.index_path
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            self.log("WARN", f"index-unusable reason={exc}")
            return None
        parsed = parse_index_payload(payload)
        if parsed is None:
            self.log("WARN", "index-unusable reason=schema")
        return parsed

    def _index_matches_files(self, entries: list[IndexEntry]) -> bool:
        disk = {path.name for path in self._recipe_paths()}
        indexed = {entry.filename for entry in entries}
        if disk != indexed:
            return False
        for entry in entries:
            path = self.recipes_dir / entry.filename
            try:
                blob = path.read_bytes()
            except OSError:
                return False
            if sha256_bytes(blob) != entry.checksum or len(blob) != entry.byte_size:
                return False
        return True

    def _recipe_paths(self) -> list[Path]:
        try:
            children = list(self.recipes_dir.iterdir())
        except OSError as exc:
            raise LibraryUnavailable(
                "Recipe library cannot be loaded. Stock shooting settings remain usable."
            ) from exc
        files = [path for path in children if path.is_file() and path.suffix == ".json"]
        files.sort(key=lambda path: path.name)
        return files

    def _scan_entries(self) -> list[IndexEntry]:
        entries: list[IndexEntry] = []
        for path in self._recipe_paths():
            try:
                blob = path.read_bytes()
                entries.append(self._entry_from_blob(path.name, blob))
            except Exception as exc:
                # One bad file must not stop the scan. KeyboardInterrupt is
                # a BaseException and is not caught here.
                self.log("WARN", f"corrupt-recipe file=recipes/{path.name} reason={exc}")
                entries.append(
                    IndexEntry(
                        filename=path.name,
                        checksum="",
                        byte_size=0,
                        corrupt=True,
                        error=f"unreadable: {exc}",
                    )
                )
        return entries

    def _entry_from_blob(self, filename: str, blob: bytes) -> IndexEntry:
        checksum = sha256_bytes(blob)
        try:
            data = json.loads(blob.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            self.log("WARN", f"corrupt-recipe file=recipes/{filename} reason=invalid_json")
            return IndexEntry(
                filename=filename,
                checksum=checksum,
                byte_size=len(blob),
                corrupt=True,
                error=f"invalid_json: {exc}",
            )
        if not isinstance(data, dict):
            self.log("WARN", f"corrupt-recipe file=recipes/{filename} reason=not_an_object")
            return IndexEntry(
                filename=filename,
                checksum=checksum,
                byte_size=len(blob),
                corrupt=True,
                error="not_an_object",
            )
        self.body_parses += 1
        live = LiveDocument(data, self.tracker)
        try:
            report = validate(live)
            recipe_id = live.get("id")
            recipe_id = recipe_id if isinstance(recipe_id, str) else ""
            if report.errors or not recipe_id or filename != f"{recipe_id}.json":
                reason = (
                    "validation: " + "; ".join(report.errors)
                    if report.errors
                    else "id_filename_mismatch"
                )
                self.log("WARN", f"corrupt-recipe file=recipes/{filename} reason={reason}")
                return IndexEntry(
                    filename=filename,
                    checksum=checksum,
                    byte_size=len(blob),
                    corrupt=True,
                    error=reason,
                    recipe_id=recipe_id,
                )
            return IndexEntry(
                filename=filename,
                checksum=checksum,
                byte_size=len(blob),
                corrupt=False,
                recipe_id=recipe_id,
                name=str(live.get("name") or ""),
                author=str(live.get("author") or ""),
                film_simulation=str(live.get("film_simulation") or ""),
                description=str(live.get("description") or ""),
                updated_at=str(live.get("updated_at") or ""),
                fingerprint=fingerprint(live),
            )
        finally:
            del live

    def _dedupe_index(self) -> None:
        seen: set[str] = set()
        for entry in self._index:
            if entry.corrupt or not entry.recipe_id:
                continue
            if entry.recipe_id in seen:
                entry.corrupt = True
                entry.error = "duplicate_id"
                self.log(
                    "WARN",
                    f"corrupt-recipe file=recipes/{entry.filename} reason=duplicate_id",
                )
            else:
                seen.add(entry.recipe_id)

    def _write_index(self) -> None:
        self._write(self.index_path, pretty_bytes(index_payload(self._index)))

    def _replace_index_entry(self, entry: IndexEntry) -> None:
        self._index = [
            item
            for item in self._index
            if item.filename != entry.filename and item.recipe_id != entry.recipe_id
        ]
        self._index.append(entry)
        self._dedupe_index()
        self._write_index()

    def _write_new_file(self, raw: Mapping[str, Any]) -> None:
        stored = copy.deepcopy(dict(raw))
        report = prepare_for_storage(stored)
        if report.errors:
            raise ValidationFailed(report.errors)
        recipe_id = stored["id"]
        path = self.recipes_dir / f"{recipe_id}.json"
        self._assert_safe_output(path)
        if path.exists():
            raise DuplicateRecipe(f"duplicate id {recipe_id}", existing_id=recipe_id)
        self._write(path, pretty_bytes(stored))

    def _load_live(self, entry: IndexEntry) -> LiveDocument:
        if Path(entry.filename).name != entry.filename or entry.filename.startswith("."):
            raise CorruptRecipe(entry.recipe_id or entry.filename, "unsafe filename")
        path = self.recipes_dir / entry.filename
        try:
            blob = path.read_bytes()
        except OSError as exc:
            entry.corrupt = True
            entry.error = f"unreadable: {exc}"
            raise CorruptRecipe(entry.recipe_id or entry.filename, entry.error) from exc
        digest = sha256_bytes(blob)
        if entry.checksum and digest != entry.checksum:
            self.log("WARN", f"checksum-mismatch file=recipes/{entry.filename}")
        try:
            data = json.loads(blob.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            entry.corrupt = True
            entry.error = f"invalid_json: {exc}"
            self.log("WARN", f"corrupt-recipe file=recipes/{entry.filename} reason=invalid_json")
            raise CorruptRecipe(entry.recipe_id or entry.filename, entry.error) from exc
        if not isinstance(data, dict):
            entry.corrupt = True
            entry.error = "not_an_object"
            raise CorruptRecipe(entry.recipe_id or entry.filename, "not_an_object")
        self.body_parses += 1
        live = LiveDocument(data, self.tracker)
        report = validate(live)
        if report.errors:
            entry.corrupt = True
            entry.error = "validation: " + "; ".join(report.errors)
            self.log("WARN", f"corrupt-recipe file=recipes/{entry.filename} reason=validation")
            del live
            raise CorruptRecipe(entry.recipe_id or entry.filename, entry.error)
        if digest != entry.checksum or len(blob) != entry.byte_size:
            entry.checksum = digest
            entry.byte_size = len(blob)
            entry.fingerprint = fingerprint(live)
            try:
                self._write_index()
            except (ReadOnlyCard, CardFull) as exc:
                self.warnings.append(str(exc))
        return live

    def _valid_entry(self, recipe_id: str) -> IndexEntry | None:
        for entry in self._index:
            if entry.recipe_id == recipe_id and not entry.corrupt:
                return entry
        return None

    def _corrupt_entry(self, recipe_id: str) -> IndexEntry | None:
        for entry in self._index:
            if entry.recipe_id == recipe_id and entry.corrupt:
                return entry
        return None

    def _entry_for_id(self, recipe_id: str) -> IndexEntry | None:
        for entry in self._index:
            if entry.recipe_id == recipe_id:
                return entry
        return None

    def _known_ids(self) -> set[str]:
        return {entry.recipe_id for entry in self._index if entry.recipe_id and not entry.corrupt}

    def _known_fingerprints(self) -> dict[str, str]:
        return {
            entry.fingerprint: entry.recipe_id
            for entry in self._index
            if entry.fingerprint and entry.recipe_id and not entry.corrupt
        }

    def _write(self, path: Path, data: bytes) -> None:
        self._assert_safe_output(path)
        atomic_write_bytes(
            path,
            data,
            policy=self.policy,
            before_replace=self.before_replace,
        )

    def _assert_safe_output(self, path: Path) -> None:
        reject_firmware_destination(path)
        try:
            relative_to_card = path.resolve().relative_to(self.sd_root.resolve())
        except ValueError:
            return
        if "DCIM" in relative_to_card.parts:
            raise RecipeOSError("Refusing to write inside DCIM")


def clamp_page_size(page_size: int | None) -> int:
    if page_size is None:
        return DEFAULT_PAGE_SIZE
    if not isinstance(page_size, int) or isinstance(page_size, bool) or page_size < 1:
        return DEFAULT_PAGE_SIZE
    return min(page_size, MAX_PAGE_SIZE)


def _matches(entry: IndexEntry, needle: str) -> bool:
    haystack = " ".join(
        (
            entry.recipe_id,
            entry.name,
            entry.author,
            entry.film_simulation,
            entry.description,
        )
    )
    return needle in haystack.casefold()


def _fsync_quiet(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
