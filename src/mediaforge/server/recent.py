"""The videos opened lately, kept in a file of the user's own folder."""

import json
import os
from pathlib import Path
from threading import Lock

_MOST = 12


def default_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "mediaforge" / "recent.json"


class Recent:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._lock = Lock()

    def paths(self) -> list[Path]:
        """Those that are still there, the latest first."""
        return [path for path in self._read() if path.is_file()]

    def add(self, path: Path) -> None:
        with self._lock:
            self._write([path, *(p for p in self._read() if p != path)][:_MOST])

    def clear(self) -> None:
        with self._lock:
            self._write([])

    def _read(self) -> list[Path]:
        try:
            return [Path(text) for text in json.loads(self._file.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def _write(self, paths: list[Path]) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps([str(p) for p in paths]), encoding="utf-8")
        except OSError:
            pass  # losing this list is no reason to stop working
