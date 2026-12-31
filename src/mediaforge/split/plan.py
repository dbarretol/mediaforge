"""Deciding where each part starts and ends, before writing anything."""

from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER
from mediaforge.media.packets import oddities
from mediaforge.media.probe import Media, Stream
from mediaforge.times import format_time

# Containers whose usual players read H.264, which is what --exact writes.
EXACT_CONTAINERS = frozenset({".mp4", ".m4v", ".mov", ".mkv"})

# The cut is asked for a moment before its frame, so that rounding never moves it to the next.
_BEFORE = 0.002


@dataclass(frozen=True)
class Part:
    name: str
    start: float
    end: float
    asked: float
    """Where the start was asked for: in fast mode, not always where it is."""


@dataclass(frozen=True)
class SplitPlan:
    args: list[str]
    """FFmpeg arguments, without the output pattern."""
    parts: list[Part]
    duration: float
    notes: list[str]


def check_breakpoints(breakpoints: list[float], picture: Stream) -> None:
    if not breakpoints:
        raise MediaError("Give at least one point to cut at.")
    if breakpoints[0] <= 0:
        raise MediaError("The first point must be after the start of the video.")
    if breakpoints[0] <= picture.start:
        raise MediaError(
            f"The picture does not start until {format_time(picture.start)}: "
            "the first point must be later."
        )
    for before, after in pairwise(breakpoints):
        if after <= before:
            raise MediaError(
                f"The points must go in order: {format_time(after)} comes after "
                f"{format_time(before)}."
            )
    if breakpoints[-1] >= picture.end:
        raise MediaError(
            f"{format_time(breakpoints[-1])} is past the end of the video "
            f"({format_time(picture.end)})."
        )


def nearest_keyframes(breakpoints: list[float], keyframes: list[float]) -> list[float]:
    """The keyframe closest to each point: a copied video can only be cut at one."""
    cuts: list[float] = []
    for point in breakpoints:
        after = bisect_left(keyframes, point)
        near = keyframes[max(0, after - 1) : after + 1]
        cut = min(near, key=lambda k: abs(k - point), default=0.0)
        if cut <= (cuts[-1] if cuts else keyframes[0] if keyframes else 0.0):
            raise MediaError(
                f"There is no separate place to cut near {format_time(point)} without "
                "re-encoding. Move the point or use --exact."
            )
        cuts.append(cut)
    return cuts


def plan_split(video: Media, breakpoints: list[float], keyframes: list[float] | None) -> SplitPlan:
    """``keyframes`` is None to cut exactly at the points, re-encoding the picture."""
    pictures = video.of_kind("video")
    if not pictures:
        raise MediaError(f"{video.path.name} has no video.")
    duration = pictures[0].end
    check_breakpoints(breakpoints, pictures[0])
    suffix = video.path.suffix.lower()
    exact = keyframes is None
    if exact and suffix not in EXACT_CONTAINERS:
        raise MediaError(f"--exact does not work with {suffix} files, only without re-encoding.")
    cuts = breakpoints if keyframes is None else nearest_keyframes(breakpoints, keyframes)

    digits = max(2, len(str(len(cuts) + 1)))
    ends = [0.0, *cuts, duration]
    asked = [0.0, *breakpoints]
    parts = [
        Part(f"{video.path.stem}_part{n:0{digits}d}{video.path.suffix}", start, end, wanted)
        for n, ((start, end), wanted) in enumerate(zip(pairwise(ends), asked, strict=True), 1)
    ]

    notes = oddities(video)
    args = [*LOOK_FURTHER, "-i", str(video.path)]
    kinds = {"video", "audio", "subtitle"} | ({"attachment"} if suffix == ".mkv" else set())
    for stream in video.streams:
        if stream.kind in kinds and not stream.cover:
            args += ["-map", f"0:{stream.index}"]
    if any(stream.cover for stream in video.streams):
        notes.append("The cover image is left out.")
    args += ["-c", "copy", "-map_chapters", "-1"]
    if exact:
        notes.append("The picture is re-encoded to H.264; the audio is copied.")
        args += ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-fps_mode", "passthrough"]
        args += ["-force_key_frames", _times(cuts)]
    # FFmpeg counts these from the first picture, which can come later than the sound.
    first = keyframes[0] if keyframes else pictures[0].start
    from_first = _times([cut - first for cut in cuts])
    args += ["-f", "segment", "-segment_times", from_first, "-reset_timestamps", "1"]
    args += ["-segment_start_number", "1"]
    return SplitPlan(args, parts, duration, notes)


def _times(cuts: list[float]) -> str:
    return ",".join(f"{max(0.0, cut - _BEFORE):.6f}" for cut in cuts)


def output_folder(video: Path, chosen: Path | None) -> Path:
    return (chosen or video.parent).resolve()
