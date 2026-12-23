"""What a media file holds, according to ffprobe."""

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import NO_WINDOW, find_tool
from mediaforge.times import parse_time


@dataclass(frozen=True)
class Stream:
    index: int
    kind: str
    """``video``, ``audio``, ``subtitle``, ``attachment`` or ``data``."""
    codec: str
    duration: float
    channels: int = 0
    cover: bool = False
    """A still image, such as the cover of an album, stored as a video stream."""


@dataclass(frozen=True)
class Media:
    path: Path
    duration: float
    streams: tuple[Stream, ...]

    def of_kind(self, kind: str) -> list[Stream]:
        """The streams of one kind, without cover images."""
        return [s for s in self.streams if s.kind == kind and not s.cover]


def probe(path: Path) -> Media:
    path = path.resolve()
    if not path.is_file():
        raise MediaError(f"There is no file at {path}")
    command = [find_tool("ffprobe"), "-v", "error", "-of", "json"]
    command += ["-show_format", "-show_streams", str(path)]
    done = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=NO_WINDOW,
    )
    if done.returncode != 0:
        raise MediaError(f"{path.name} could not be read as audio or video:\n{done.stderr.strip()}")
    data = json.loads(done.stdout)
    whole = _seconds(data.get("format", {}).get("duration"))
    return Media(path, whole, tuple(_stream(s, whole) for s in data.get("streams", [])))


def _stream(data: dict[str, Any], whole: float) -> Stream:
    # Matroska has no duration field per stream, but usually a DURATION tag.
    tags = {key.upper(): value for key, value in data.get("tags", {}).items()}
    return Stream(
        index=data["index"],
        kind=data.get("codec_type", "data"),
        codec=data.get("codec_name", "unknown"),
        duration=_seconds(data.get("duration")) or _seconds(tags.get("DURATION")) or whole,
        channels=int(data.get("channels", 0)),
        cover=bool(data.get("disposition", {}).get("attached_pic")),
    )


def _seconds(value: str | None) -> float:
    try:
        return parse_time(value) if value else 0.0
    except ValueError:
        return 0.0
