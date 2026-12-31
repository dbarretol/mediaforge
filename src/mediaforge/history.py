"""A diary of what was done, so that a problem noticed later can be looked into.

One line of JSON for each result, in the user's own folder. It has names, but no folders."""

import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from time import monotonic
from typing import Any

from mediaforge import __version__
from mediaforge.errors import Cancelled
from mediaforge.media.packets import Checked

_MOST_BYTES = 1_000_000
# Up to the last separator, so that only the name is left.
_FOLDERS = re.compile(r"(?:[A-Za-z]:|\\)\\[^\n\"<>|:]*\\|(?<![\w.])/(?:[^/\n\":]+/)+")


def history_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "mediaforge" / "history.jsonl"


@contextmanager
def recorded(tool: str, *sources: Path, **options: Any) -> Iterator[list[Checked]]:
    """Write how the block ended. What it checked goes in the list."""
    checks: list[Checked] = []
    state, error, start = "done", "", monotonic()
    try:
        yield checks
    except (Cancelled, KeyboardInterrupt):
        state = "cancelled"
        raise
    except Exception as problem:
        state, error = "failed", f"{type(problem).__name__}: {problem}"
        raise
    finally:
        _add(
            {
                "when": datetime.now().astimezone().isoformat(timespec="seconds"),
                "version": __version__,
                "tool": tool,
                "files": [source.name for source in sources],
                "options": options,
                "state": state,
                "seconds": round(monotonic() - start, 1),
                "checked": [without_folders(fact) for one in checks for fact in one.facts],
                "warnings": [without_folders(text) for one in checks for text in one.warnings],
                "error": without_folders(error),
            }
        )


def without_folders(text: str) -> str:
    return _FOLDERS.sub("", text)


def _add(entry: dict[str, Any]) -> None:
    file = history_file()
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        if file.exists() and file.stat().st_size > _MOST_BYTES:
            lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
            file.write_text("".join(lines[len(lines) // 2 :]), encoding="utf-8", newline="\n")
        with file.open("a", encoding="utf-8", newline="\n") as diary:
            diary.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except (OSError, ValueError):
        pass  # losing a line is no reason to lose the work
