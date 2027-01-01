"""Where a file dropped on the page is.

A browser gives a page the content of a dropped file, but never its path. Videos are too big to
copy, so the file is looked for by its name, size and time of change: first in the likely
folders, and then in the whole user folder, for a few seconds at most. Copies share all three, so
every match is returned and the person chooses."""

import os
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

_SLACK = 2.0
"""Seconds: the time of change a browser gives may be rounded."""

_SKIPPED = frozenset({"appdata", "node_modules", "venv", "__pycache__", "$recycle.bin"})


def find(
    name: str,
    size: int,
    modified: float,
    near: Iterable[Path],
    home: Path | None = None,
    *,
    seconds: float = 5.0,
) -> list[Path]:
    if Path(name).name != name:
        return []
    home = home or Path.home()

    def matches(path: Path) -> bool:
        try:
            info = path.stat()
        except OSError:
            return False
        return path.is_file() and info.st_size == size and abs(info.st_mtime - modified) <= _SLACK

    likely = (folder / name for folder in _likely(near, home))
    if found := _unique(filter(matches, likely)):
        return found
    return _unique(filter(matches, _walk(home, name, time.monotonic() + seconds)))


def _likely(near: Iterable[Path], home: Path) -> Iterator[Path]:
    yield from near
    for root in (home, home / "OneDrive"):
        for name in ("Desktop", "Downloads", "Documents", "Videos", "Music", "Pictures"):
            folder = root / name
            if folder.is_dir():
                yield folder
                yield from (entry for entry in _inside(folder))


def _inside(folder: Path) -> list[Path]:
    try:
        return [Path(e.path) for e in os.scandir(folder) if e.is_dir() and not _skipped(e.name)]
    except OSError:
        return []


def _walk(home: Path, name: str, deadline: float) -> Iterator[Path]:
    wanted = name.casefold()
    pending = [home]
    while pending and time.monotonic() < deadline:
        try:
            entries = list(os.scandir(pending.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if not (_skipped(entry.name) or entry.is_junction()):
                        pending.append(Path(entry.path))
                elif entry.name.casefold() == wanted:
                    yield Path(entry.path)
            except OSError:
                continue


def _skipped(folder: str) -> bool:
    return folder.startswith(".") or folder.casefold() in _SKIPPED


def _unique(paths: Iterable[Path]) -> list[Path]:
    return list({os.path.normcase(path): path for path in paths}.values())
