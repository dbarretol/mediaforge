"""Finding the videos to work on."""

from pathlib import Path

from mediaforge.errors import MediaError

VIDEO_SUFFIXES = frozenset(
    {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".mpg", ".mpeg"}
)


def find_videos(sources: list[Path]) -> list[Path]:
    """The given files, and the videos directly inside the given folders, without repeats."""
    found: dict[Path, None] = {}
    for source in sources:
        if source.is_dir():
            inside = [p for p in source.iterdir() if p.suffix.lower() in VIDEO_SUFFIXES]
            for path in sorted(p for p in inside if p.is_file()):
                found[path.resolve()] = None
        else:
            found[source.resolve()] = None
    if not found:
        raise MediaError("There are no videos there.")
    return list(found)
