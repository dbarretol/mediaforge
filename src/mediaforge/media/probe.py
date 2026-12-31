"""What a media file holds, according to ffprobe."""

import json
import subprocess
from dataclasses import dataclass
from functools import lru_cache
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
    width: int = 0
    height: int = 0
    frame_rate: float = 0.0
    cover: bool = False
    """A still image, such as the cover of an album, stored as a video stream."""
    start: float = 0.0
    """When it starts, counting from the start of the file."""
    from_zero: bool = False
    """Whether ``duration`` counts from the start of the file, not from the start of the stream."""

    @property
    def end(self) -> float:
        """When it ends, counting from the start of the file."""
        return self.duration if self.from_zero else self.start + self.duration

    @property
    def length(self) -> float:
        """From its start to its end."""
        return self.end - self.start


@dataclass(frozen=True)
class Media:
    path: Path
    duration: float
    streams: tuple[Stream, ...]
    size: int = 0
    """In bytes."""
    start: float = 0.0
    """The time of the first packet: FFmpeg counts from here."""

    def of_kind(self, kind: str) -> list[Stream]:
        """The streams of one kind, without cover images."""
        return [s for s in self.streams if s.kind == kind and not s.cover]


def probe(path: Path) -> Media:
    path = path.resolve()
    data = _ask(path, "-show_format", "-show_streams")
    whole = _seconds(data.get("format", {}).get("duration"))
    start = _seconds(data.get("format", {}).get("start_time"))
    if "matroska" in data.get("format", {}).get("format_name", ""):
        _find_late_pictures(path, data.get("streams", []), start)
    return Media(
        path,
        whole,
        tuple(_stream(s, whole, start) for s in data.get("streams", [])),
        size=path.stat().st_size,
        start=start,
    )


def _find_late_pictures(path: Path, streams: list[dict[str, Any]], start: float) -> None:
    """ffprobe looks only at the first seconds of a Matroska file. When the picture comes later, it
    says that it starts at the start of the file."""
    if len(streams) < 2:
        return
    for stream in streams:
        cover = stream.get("disposition", {}).get("attached_pic")
        if stream.get("codec_type") != "video" or cover:
            continue
        if _seconds(stream.get("start_time")) > start:
            continue
        first = _ask(
            path,
            *("-select_streams", str(stream["index"]), "-read_intervals", "%+#1"),
            *("-show_entries", "packet=pts_time"),
        )
        for packet in first.get("packets", []):
            stream["start_time"] = packet.get("pts_time", stream.get("start_time", "0"))


def raw_facts(path: Path) -> dict[str, Any]:
    """All that ffprobe says, to keep it. Only the name of the file, not where it was."""
    data = _ask(path, "-show_format", "-show_streams", "-show_chapters")
    data["format"]["filename"] = path.name
    return data


def _ask(path: Path, *what: str) -> dict[str, Any]:
    if not path.is_file():
        raise MediaError(f"There is no file at {path}")
    command = [find_tool("ffprobe"), "-v", "error", "-of", "json"]
    command += [*what, str(path)]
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
    return json.loads(done.stdout)


def keyframe_times(media: Media, stream: Stream) -> list[float]:
    """When each keyframe is shown, counting from the start. Reads the whole file, but only once
    while the file does not change."""
    shown = _keyframes(media.path, stream.index, media.size, media.path.stat().st_mtime_ns)
    return [moment - media.start for moment in shown]


@lru_cache(maxsize=8)
def _keyframes(path: Path, index: int, size: int, changed: int) -> tuple[float, ...]:
    command = [find_tool("ffprobe"), "-v", "error", "-select_streams", str(index)]
    command += ["-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(path)]
    done = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, text=True, creationflags=NO_WINDOW
    )
    times: list[float] = []
    for line in done.stdout.splitlines():
        moment, _, flags = line.partition(",")
        if flags.startswith("K") and moment != "N/A":
            times.append(float(moment))
    return tuple(sorted(times))


def _stream(data: dict[str, Any], whole: float, start: float) -> Stream:
    # Matroska has no duration field per stream, but usually a DURATION tag.
    tags = {key.upper(): value for key, value in data.get("tags", {}).items()}
    own = _seconds(data.get("duration"))
    return Stream(
        index=data["index"],
        kind=data.get("codec_type", "data"),
        codec=data.get("codec_name", "unknown"),
        duration=own or _seconds(tags.get("DURATION")) or whole,
        channels=int(data.get("channels", 0)),
        width=int(data.get("width", 0)),
        height=int(data.get("height", 0)),
        frame_rate=_ratio(data.get("avg_frame_rate", "0/0")),
        cover=bool(data.get("disposition", {}).get("attached_pic")),
        start=_seconds(data["start_time"]) - start if "start_time" in data else 0.0,
        # That tag is the end of the stream if FFmpeg wrote it, and its length if mkvmerge did.
        from_zero=not own and not ("DURATION" in tags and "_STATISTICS_TAGS" in tags),
    )


def _ratio(value: str) -> float:
    top, _, bottom = value.partition("/")
    return float(top) / float(bottom) if float(bottom or 1) else 0.0


def _seconds(value: str | None) -> float:
    try:
        return parse_time(value) if value else 0.0
    except ValueError:
        return 0.0
