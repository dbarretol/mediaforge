"""Finding the files to work on."""

from pathlib import Path

from mediaforge.errors import MediaError

VIDEO_SUFFIXES = frozenset(
    {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".mpg", ".mpeg"}
)

AUDIO_SUFFIXES = frozenset(
    {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".mka", ".aiff", ".amr"}
)


def find_videos(sources: list[Path]) -> list[Path]:
    return _find(sources, VIDEO_SUFFIXES, "videos")


def find_recordings(sources: list[Path]) -> list[Path]:
    """Like find_videos, with audio files too."""
    return _find(sources, VIDEO_SUFFIXES | AUDIO_SUFFIXES, "videos or audio files")


def _find(sources: list[Path], suffixes: frozenset[str], what: str) -> list[Path]:
    """The given files, and those of the right kind directly inside the folders, without repeats."""
    found: dict[Path, None] = {}
    for source in sources:
        if source.is_dir():
            inside = [p for p in source.iterdir() if p.suffix.lower() in suffixes]
            for path in sorted(p for p in inside if p.is_file()):
                found[path.resolve()] = None
        else:
            found[source.resolve()] = None
    if not found:
        raise MediaError(f"There are no {what} there.")
    return list(found)
