"""Finding the files to work on."""

import os
import re
from collections.abc import Iterator
from pathlib import Path

from mediaforge.errors import MediaError

VIDEO_SUFFIXES = frozenset(
    {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts", ".mpg", ".mpeg"}
)

AUDIO_SUFFIXES = frozenset(
    {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".mka", ".aiff", ".amr"}
)

# HEIC cannot be read, but it is better to say it than to skip the pictures of a phone.
PICTURE_SUFFIXES = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif"}
)

TEXT_SUFFIXES = frozenset({".txt", ".md", ".markdown"})

CUTOUT_ENDING = "_cutout"
"""In the names of the pictures without background, before the model and the number."""
_CUTOUT = re.compile(rf"{CUTOUT_ENDING}(_(rmbg|birefnet)(_\d+)?)?$")


STEM_ENDINGS = ("_vocals", "_instrumental")
INSTRUMENT_ENDINGS = (*STEM_ENDINGS, "_drums", "_bass", "_guitar", "_piano", "_other")
REST_ENDING = "_rest"
"""If nobody sings: what would be in the voice and in “_other”, which cannot be believed apart."""
"""In the names of the parts of a song, before the number that later ones have."""
MIX_ENDING = "_mix"
"""In the name of a mix of those parts."""
_ENDINGS = "|".join((*INSTRUMENT_ENDINGS, REST_ENDING, MIX_ENDING))
_STEM = re.compile(rf"(?P<song>.+)(?P<part>{_ENDINGS})(?P<number>_\d+)?")

# A folder with both holds the archive of a video, and its summary is not one more video.
ARCHIVE_MARKS = frozenset({"archive.json", "fingerprint.npz"})


def find_videos(sources: list[Path], *, deep: bool = False) -> list[Path]:
    """``deep`` looks in the folders inside the folders too."""
    return _find(sources, VIDEO_SUFFIXES, "videos", deep)


def find_recordings(sources: list[Path], *, deep: bool = False) -> list[Path]:
    """Like find_videos, with audio files too."""
    return _find(sources, VIDEO_SUFFIXES | AUDIO_SUFFIXES, "videos or audio files", deep)


def find_pictures(sources: list[Path], *, deep: bool = False) -> list[Path]:
    """Like find_videos, with pictures. The cutouts inside a folder are results, and are skipped."""
    given = {source.resolve() for source in sources}
    found = _find(sources, PICTURE_SUFFIXES, "pictures", deep)
    wanted = [path for path in found if path in given or not _CUTOUT.search(path.stem)]
    if not wanted:
        raise MediaError("There are no pictures there, except for cutouts.")
    return wanted


def find_songs(sources: list[Path], *, deep: bool = False) -> list[Path]:
    """Like find_recordings. The parts that are beside their song are results: skipped."""
    given = {source.resolve() for source in sources}
    found = find_recordings(sources, deep=deep)
    songs = {path.with_suffix("") for path in found}
    names = [(path, _STEM.fullmatch(path.stem)) for path in found]
    separated = {
        path.with_name(name["song"])
        for path, name in names
        if name and name["part"] in (STEM_ENDINGS[0], REST_ENDING)
    }

    def is_part(path: Path) -> bool:
        name = _STEM.fullmatch(path.stem)
        if name is None or path.with_name(name["song"]) not in songs:
            return False
        if name["part"] == MIX_ENDING:  # its number is not that of its parts
            return path.with_name(name["song"]) in separated
        # “_other” or “_rest” can be the name of a song too, if it is not with these.
        by = ("_drums",) if name["part"] == REST_ENDING else (STEM_ENDINGS[0], REST_ENDING)
        beside = {path.with_name(f"{name['song']}{one}{name['number'] or ''}") for one in by}
        return name["part"] in STEM_ENDINGS or not beside.isdisjoint(songs)

    return [path for path in found if path in given or not is_part(path)]


def find_texts(sources: list[Path], *, deep: bool = False) -> list[Path]:
    """Like find_videos, with texts."""
    return _find(sources, TEXT_SUFFIXES, "texts (.txt or .md)", deep)


def _find(sources: list[Path], suffixes: frozenset[str], what: str, deep: bool) -> list[Path]:
    """The given files, and those of the right kind inside the folders, without repeats."""
    found: dict[Path, None] = {}
    for source in sources:
        if source.is_dir():
            files = _walk(source) if deep else source.iterdir()
            inside = [p for p in files if p.suffix.lower() in suffixes]
            for path in sorted(p for p in inside if p.is_file()):
                found[path.resolve()] = None
        else:
            found[source.resolve()] = None
    if not found:
        raise MediaError(f"There are no {what} there.")
    return list(found)


def _walk(top: Path) -> Iterator[Path]:
    """Every file under ``top``, except in archives, hidden folders and the Recycle Bin."""
    for folder, folders, files in os.walk(top):
        if ARCHIVE_MARKS.issubset(files):
            folders.clear()
            continue
        folders[:] = [name for name in folders if not name.startswith((".", "$"))]
        yield from (Path(folder, name) for name in files)
