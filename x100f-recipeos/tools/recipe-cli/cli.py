"""x100f-recipes: validate, list, add, pin, unpin, backup, build-sd-package.

Recipe commands change data files only. They never start a firmware update.
`--dry-run` prints the plan and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

from core.safety import CARD_ROOT_DIR, RecipeOSError, ReplacementRequired, reject_firmware_destination
from core.storage.library import Library, clamp_page_size
from core.validation.validator import validate


def main(argv: list[str] | None = None) -> int:
    _ensure_import_path()
    parser = argparse.ArgumentParser(prog="x100f-recipes")
    sub = parser.add_subparsers(dest="command", required=True)

    validate_parser = sub.add_parser("validate", help="validate one or more recipe files")
    validate_parser.add_argument("recipe", nargs="+")

    list_parser = sub.add_parser("list", help="list recipe metadata from a card")
    _sd(list_parser)
    list_parser.add_argument("--sort", choices=("name", "simulation", "author"), default="name")
    list_parser.add_argument("--query", default=None)
    list_parser.add_argument("--page", type=int, default=1)
    list_parser.add_argument("--page-size", type=int, default=20)
    _dry(list_parser)

    add_parser = sub.add_parser("add", help="import one or more recipes onto a card")
    add_parser.add_argument("recipe", nargs="+")
    _sd(add_parser)
    add_parser.add_argument("--allow-duplicate-content", action="store_true")
    _dry(add_parser)

    pin_parser = sub.add_parser("pin", help="pin a recipe in a favorite slot")
    pin_parser.add_argument("recipe_id")
    pin_parser.add_argument("--slot", type=int)
    _sd(pin_parser)
    _dry(pin_parser)

    unpin_parser = sub.add_parser("unpin", help="clear one favorite slot")
    unpin_parser.add_argument("--slot", type=int, required=True)
    _sd(unpin_parser)
    _dry(unpin_parser)

    backup_parser = sub.add_parser("backup", help="write backups/recipes-backup.json")
    _sd(backup_parser)
    _dry(backup_parser)

    build_parser = sub.add_parser("build-sd-package", help="create an empty recipe SD tree")
    build_parser.add_argument("--output", required=True)
    build_parser.add_argument("--with-recipes", nargs="*")
    _dry(build_parser)

    args = parser.parse_args(argv)
    handlers: dict[str, Callable[[argparse.Namespace], int]] = {
        "add": _cmd_add,
        "backup": _cmd_backup,
        "build-sd-package": _cmd_build,
        "list": _cmd_list,
        "pin": _cmd_pin,
        "unpin": _cmd_unpin,
        "validate": _cmd_validate,
    }
    try:
        return handlers[args.command](args)
    except ReplacementRequired as exc:
        print("replacement required", file=sys.stderr)
        print(exc, file=sys.stderr)
        return 2
    except RecipeOSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _cmd_validate(args: argparse.Namespace) -> int:
    exit_code = 0
    for recipe in args.recipe:
        path = Path(recipe)
        print(f"file: {path}")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            print(f"error: {exc}")
            exit_code = 1
            continue
        report = validate(document)
        if report.errors:
            exit_code = 1
            for error in report.errors:
                print(f"error: {error}")
        else:
            print("ok: yes")
        for warning in report.warnings:
            print(f"warning: {warning}")
        for feature in report.unsupported_features:
            print(f"unsupported: {feature}")
        for unknown in report.unknown_fields:
            print(f"unknown: {unknown}")
    return exit_code


def _cmd_list(args: argparse.Namespace) -> int:
    _refuse_firmware_output(Path(args.sd))
    library = Library.open(args.sd, persist_index=False)
    size = clamp_page_size(args.page_size)
    if args.page_size != size:
        print(f"page size clamped to {size}")
    rows = library.iter_metadata(sort=args.sort, query=args.query)
    pages = max(1, (len(rows) + size - 1) // size) if rows else 1
    start = (args.page - 1) * size if args.page >= 1 else 0
    print(f"dry-run: {'yes' if args.dry_run else 'no'}")
    print(f"page {args.page}/{pages} sort {args.sort} count {len(rows)}")
    print("id name author simulation")
    for entry in rows[start : start + size]:
        print(f"{entry.recipe_id}\t{entry.name}\t{entry.author}\t{entry.film_simulation}")
    print("firmware update: no")
    return 0


def _cmd_add(args: argparse.Namespace) -> int:
    card = Path(args.sd)
    _refuse_firmware_output(card)
    root = card / CARD_ROOT_DIR
    items: list[tuple[str, Any]] = []
    rejected: list[tuple[str, str]] = []
    for recipe in args.recipe:
        path = Path(recipe)
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            rejected.append((str(path), str(exc)))
            continue
        items.append((str(path), document))
    print(f"dry-run: {'yes' if args.dry_run else 'no'}")
    for source, reason in rejected:
        print(f"REJECT - {reason} source={source}")
    if args.dry_run and not (root / "recipes").is_dir():
        plans = _plan_without_card(items, allow_duplicate_content=args.allow_duplicate_content)
    else:
        library = Library.open(args.sd) if (root / "recipes").is_dir() else Library.create(args.sd)
        plans = library.import_documents(
            items,
            dry_run=args.dry_run,
            allow_duplicate_content=args.allow_duplicate_content,
        )
    for plan in plans:
        ident = plan.recipe_id or "-"
        print(f"{plan.action.upper():6} {ident} {plan.reason} source={plan.source}".rstrip())
        for warning in plan.warnings:
            print(f"WARN  {warning}")
        for feature in plan.unsupported:
            print(f"UNSUPPORTED {feature}")
    wrote = 0 if args.dry_run else sum(1 for plan in plans if plan.action == "add")
    print(f"wrote: {wrote}")
    print("firmware update: no")
    if rejected or any(plan.action in {"reject", "skip"} for plan in plans):
        return 1
    return 0


def _cmd_pin(args: argparse.Namespace) -> int:
    _refuse_firmware_output(Path(args.sd))
    library = Library.open(args.sd)
    favorites = library.favorites
    if args.dry_run:
        print("dry-run: yes")
        print("wrote: 0")
        if favorites.blocked:
            print("error: favorites file is malformed and was not changed")
            return 1
        if library._valid_entry(args.recipe_id) is None:
            print("error: recipe not found")
            return 1
        existing = favorites.slot_of(args.recipe_id)
        if args.slot is None and existing is None and favorites.first_free() is None:
            print("replacement required")
            return 2
        slot = args.slot or existing or favorites.first_free()
        print(f"PIN {args.recipe_id} C{slot}")
        print("firmware update: no")
        return 0
    slot = favorites.pin(args.recipe_id, slot=args.slot)
    print(f"dry-run: no")
    print(f"pinned {args.recipe_id} to C{slot}")
    print("firmware update: no")
    return 0


def _cmd_unpin(args: argparse.Namespace) -> int:
    _refuse_firmware_output(Path(args.sd))
    library = Library.open(args.sd)
    if args.dry_run:
        print("dry-run: yes")
        print(f"UNPIN C{args.slot}")
        print("wrote: 0")
        print("firmware update: no")
        return 0
    previous = library.favorites.unpin(args.slot)
    print(f"dry-run: no")
    print(f"unpinned C{args.slot} {previous or ''}".rstrip())
    print("firmware update: no")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    _refuse_firmware_output(Path(args.sd))
    library = Library.open(args.sd)
    if args.dry_run:
        print("dry-run: yes")
        print(f"backup recipes {len(library.iter_metadata())}")
        print("wrote: 0")
        print("firmware update: no")
        return 0
    path = library.backup()
    print(f"dry-run: no")
    print(f"backup {path}")
    print("firmware update: no")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    _refuse_firmware_output(Path(args.output))
    build_sd_package = _load_builder()
    result = build_sd_package(
        Path(args.output),
        list(args.with_recipes or []),
        dry_run=args.dry_run,
    )
    for line in result.lines:
        print(line)
    print("firmware update: no")
    return 0


def _plan_without_card(items: list[tuple[str, Any]], *, allow_duplicate_content: bool) -> list[Any]:
    from core.documents import fingerprint
    from core.storage.library import AddPlan

    seen_ids: set[str] = set()
    owners: dict[str, str] = {}
    plans = []
    for source, raw in items:
        if not isinstance(raw, dict):
            plans.append(AddPlan(source, "reject", None, "recipe must be a JSON object"))
            continue
        report = validate(raw)
        recipe_id = raw.get("id") if isinstance(raw.get("id"), str) else None
        if report.errors:
            plans.append(
                AddPlan(source, "reject", recipe_id, "; ".join(report.errors), list(report.warnings))
            )
            continue
        if recipe_id in seen_ids:
            plans.append(AddPlan(source, "skip", recipe_id, "duplicate_id", list(report.warnings)))
            continue
        content = fingerprint(raw)
        if content in owners and not allow_duplicate_content:
            plans.append(
                AddPlan(
                    source,
                    "skip",
                    recipe_id,
                    f"duplicate_content:{owners[content]}",
                    list(report.warnings),
                )
            )
            continue
        if recipe_id:
            seen_ids.add(recipe_id)
            owners[content] = recipe_id
        plans.append(AddPlan(source, "add", recipe_id, "", list(report.warnings), list(report.unsupported_features)))
    return plans


def _ensure_import_path() -> None:
    try:
        import core  # noqa: F401
    except ImportError:
        root = Path(__file__).resolve().parents[2]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))


def _load_builder() -> Callable[..., Any]:
    try:
        from x100f_sd_package.builder import build_sd_package
    except ImportError:
        builder_dir = Path(__file__).resolve().parents[1] / "sd-package-builder"
        if str(builder_dir) not in sys.path:
            sys.path.insert(0, str(builder_dir))
        from builder import build_sd_package
    return build_sd_package


def _refuse_firmware_output(path: Path) -> None:
    """Stop before a card or package path can be created under a firmware name."""

    reject_firmware_destination(path)
    reject_firmware_destination(path / CARD_ROOT_DIR)


def _sd(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sd", required=True, help="card root, parent of FUJI-RECIPEOS")


def _dry(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="report the plan and write nothing")


if __name__ == "__main__":
    raise SystemExit(main())
