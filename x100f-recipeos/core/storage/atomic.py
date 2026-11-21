"""Atomic file replacement.

A write lands in `name.partial`, is fsynced, then renamed over the destination.
If the process stops before the rename, the previous file stays in place and
the partial file is not a recipe (only `*.json` is scanned).

Rename atomicity is reliable on the POSIX filesystem used by the tests.
Whether a FAT32 SD card renames the same way is UNVERIFIED. Checksums and
corrupt-file isolation exist so a torn JSON file cannot block the library.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
from collections.abc import Callable

from core.safety import CardFull, ReadOnlyCard, reject_firmware_destination


class CardPolicy:
    """Test and runtime switch for a card that cannot accept writes.

    `read_only` and `full` are explicit. Real `EROFS`, `EACCES`, and `ENOSPC`
    from the operating system are mapped to the same errors.
    """

    def __init__(self, *, read_only: bool = False, full: bool = False) -> None:
        self.read_only = read_only
        self.full = full

    def check_can_write(self) -> None:
        if self.read_only:
            raise ReadOnlyCard("SD card is read-only. No files were changed.")
        if self.full:
            raise CardFull("SD card is full. No files were changed.")


def atomic_write_bytes(
    path: Path,
    data: bytes,
    *,
    policy: CardPolicy | None = None,
    before_replace: Callable[[], None] | None = None,
) -> None:
    path = Path(path)
    reject_firmware_destination(path)
    active = policy or CardPolicy()
    active.check_can_write()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _map_oserror(exc)
        raise
    partial = path.with_name(path.name + ".partial")
    reject_firmware_destination(partial)
    try:
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    except OSError as exc:
        _map_oserror(exc)
        raise
    try:
        try:
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                view = view[written:]
            os.fsync(fd)
        except OSError as exc:
            _map_oserror(exc)
            raise
    finally:
        os.close(fd)
    if before_replace is not None:
        before_replace()
    try:
        os.replace(partial, path)
    except OSError as exc:
        _map_oserror(exc)
        raise
    _fsync_dir(path.parent)


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        # The rename already happened. Losing the directory fsync must not
        # look like a failed write of the file itself.
        return
    finally:
        os.close(fd)


def _map_oserror(exc: OSError) -> None:
    if exc.errno in {errno.EROFS, errno.EACCES, errno.EPERM}:
        raise ReadOnlyCard("SD card is read-only. No files were changed.") from exc
    if exc.errno == errno.ENOSPC:
        raise CardFull("SD card is full. No files were changed.") from exc
