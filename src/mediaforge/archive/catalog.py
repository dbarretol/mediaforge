"""The archived videos: one folder for each, and nothing else to keep in step with them."""

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from threading import Event
from typing import Literal

import numpy as np
from PIL import Image
from pydantic import BaseModel, ValidationError

from mediaforge.archive.fingerprint import PICTURE_STEP, SOUND_STEP, Match, Votes, best_match
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import run_ffmpeg

ARCHIVE_VARIABLE = "MEDIAFORGE_ARCHIVE"

RECORD = "archive.json"
FINGERPRINT = "fingerprint.npz"
SUMMARY = "summary.mp4"
THUMBNAIL = "thumbnail.jpg"
SHEET = "sheet.jpg"
METADATA = "ffprobe.json"
TRANSCRIPT = "transcript.md"
NEEDED = (FINGERPRINT, SUMMARY, THUMBNAIL, SHEET, METADATA)

SAME_SOUND = 0.3
"""Copies of a recording agreed 0.59 or more; different ones, 0.04 or less."""
SAME_PICTURE = 0.6
"""Copies agreed 0.65 or more; different talks with the same slides design, up to 0.57."""
SAME_PICTURE_ALONE = 0.8
"""When the sound does not confirm it: different recordings of a screen agreed up to 0.73."""
LEAST = 10.0
"""Seconds to compare: with fewer, different videos can agree by chance."""


class Record(BaseModel):
    """What ``archive.json`` holds."""

    format: Literal[1] = 1
    name: str
    size: int
    modified: datetime
    sha256: str
    duration: float
    archived: datetime
    made_with: str
    files: dict[str, str]
    """The SHA-256 of every other file in the folder."""


@dataclass(frozen=True)
class Archived:
    folder: Path
    record: Record

    def votes(self) -> tuple[Votes, Votes | None]:
        try:
            with np.load(self.folder / FINGERPRINT) as data:
                return data["picture"], data.get("sound")
        except (OSError, ValueError, KeyError) as error:
            raise MediaError(f"The fingerprint in {self.folder} cannot be read.") from error


class Likeness(Enum):
    SAME_FILE = "the same file"
    SAME_VIDEO = "the same video, in another file"
    MAYBE = "possibly the same video"


@dataclass(frozen=True)
class Found:
    archived: Archived
    likeness: Likeness
    detail: str = ""

    @property
    def text(self) -> str:
        record = self.archived.record
        detail = f" ({self.detail})" if self.detail else ""
        return (
            f"{self.likeness.value}{detail}: {record.name}, "
            f"archived on {record.archived.astimezone():%Y-%m-%d} in {self.archived.folder}"
        )


def archive_folder() -> Path:
    """Where the archives are kept, unless another folder is asked for."""
    chosen = os.environ.get(ARCHIVE_VARIABLE)
    return Path(chosen) if chosen else Path.home() / "Videos" / "mediaforge-archive"


def read_catalog(root: Path) -> tuple[list[Archived], list[Path]]:
    """The archived videos, and the folders whose record cannot be read."""
    good: list[Archived] = []
    bad: list[Path] = []
    for path in sorted(root.glob(f"*/{RECORD}")):
        if path.parent.suffix == ".part":
            continue
        try:
            record = Record.model_validate_json(path.read_bytes())
            good.append(Archived(path.parent, record))
        except (OSError, ValidationError):
            bad.append(path.parent)
    return good, bad


def compare(one: tuple[Votes, Votes | None], other: tuple[Votes, Votes | None]) -> str | None:
    """``""`` if both picture and sound agree, a caution if only one does, None if neither."""
    picture = _match(one[0], other[0], PICTURE_STEP)
    sound = None
    if one[1] is not None and other[1] is not None:
        sound = _match(one[1], other[1], SOUND_STEP)
    sounds = sound is not None and sound.agreement >= SAME_SOUND
    enough = SAME_PICTURE if sounds else SAME_PICTURE_ALONE
    looks = picture is not None and picture.agreement >= enough
    if looks and sounds:
        return ""
    if sounds:
        return "it sounds the same, but looks different"
    if looks and sound is None:
        return "it looks the same, and there is no sound to compare"
    if looks:
        return "it looks the same, but sounds different"
    return None


def _match(one: Votes, other: Votes, step: float) -> Match | None:
    shorter = min(float((votes != 0).any(axis=1).sum()) * step for votes in (one, other))
    return best_match(one, other, step, least=max(LEAST, shorter / 2))


def find_alike(votes: tuple[Votes, Votes | None], catalog: list[Archived]) -> list[Found]:
    found: list[Found] = []
    for archived in catalog:
        caution = compare(votes, archived.votes())
        if caution is not None:
            likeness = Likeness.MAYBE if caution else Likeness.SAME_VIDEO
            found.append(Found(archived, likeness, caution))
    return sorted(found, key=lambda one: one.likeness is Likeness.MAYBE)


def check_archive(archived: Archived) -> None:
    """Raise MediaError unless every file is there, unchanged, and can be opened."""
    folder, files = archived.folder, archived.record.files
    try:
        if missing := set(NEEDED) - set(files):
            raise MediaError(f"The archive in {folder} lacks {', '.join(sorted(missing))}.")
        for name, digest in files.items():
            if hash_file(folder / name) != digest:
                raise MediaError(f"{name}, in {folder}, has changed since it was archived.")
        for name in (THUMBNAIL, SHEET):
            with Image.open(folder / name) as picture:
                picture.load()
    except OSError as error:
        raise MediaError(f"The archive in {folder} cannot be read: {error}") from error
    archived.votes()
    run_ffmpeg(["-xerror", "-i", str(folder / SUMMARY), "-f", "null", "-"])


def hash_file(
    path: Path,
    *,
    on_progress: Callable[[float], None] | None = None,
    cancel: Event | None = None,
) -> str:
    """The SHA-256. ``on_progress`` receives the part done, from 0 to 1."""
    digest, done, size = hashlib.sha256(), 0, path.stat().st_size or 1
    with path.open("rb") as file:
        while piece := file.read(8 << 20):
            if cancel is not None and cancel.is_set():
                raise Cancelled
            digest.update(piece)
            done += len(piece)
            if on_progress is not None:
                on_progress(min(1.0, done / size))
    return digest.hexdigest()
