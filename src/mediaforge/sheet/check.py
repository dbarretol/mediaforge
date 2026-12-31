"""Whether the pictures written show the moments that they say, and the whole video."""

import subprocess
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from threading import Event

import numpy as np
from PIL import Image

from mediaforge.errors import Cancelled
from mediaforge.media.ffmpeg import LOOK_FURTHER, NO_WINDOW, find_tool
from mediaforge.media.packets import Checked, find_ends
from mediaforge.media.probe import Media
from mediaforge.times import format_time

Labelled = tuple[float, Image.Image]
"""A picture as it was written, and the moment that it says."""

_NEAR = 1.0
_LATE = 0.5
_ROUNDED = 0.05
"""Names of files say tenths of a second."""
_BEFORE = 10.0
"""Seconds. It is read from this much earlier, not to look for the moment in the same way."""
_SIDE = 64
_UNLIKE = 10.0
"""Of 255. The same picture, even in a poor JPEG, stays well below."""
_MOST_FRAMES = 30


def check_pictures(
    media: Media,
    moments: list[float],
    look: Sequence[Labelled],
    *,
    whole: bool,
    top: float = 1.0,
    cancel: Event | None = None,
) -> Checked:
    """``moments`` are those that the pictures say, and ``look`` a few of them, read from the disk.

    ``whole`` is whether they are meant to show all the video, and ``top`` the upper part of each
    picture that has nothing written over it."""
    checked = Checked()
    picture = media.of_kind("video")[0]
    start, end = find_ends(media, picture, cancel)
    span = f"{format_time(start)} to {format_time(end)}"
    shown = f"{format_time(moments[0])} to {format_time(moments[-1])}"
    if moments[0] < start - _LATE or moments[-1] > end + _LATE:
        checked.warnings.append(
            f"The pictures say that they go from {shown}, but the video has them from {span}."
        )
    elif whole and (
        abs(picture.start - start) > _NEAR or abs(picture.end - end) > _NEAR + end * 0.01
    ):
        checked.warnings.append(
            f"The video has pictures from {span}, but it was taken to have them from "
            f"{format_time(picture.start)} to {format_time(picture.end)}: a part can be missing."
        )
    else:
        checked.facts.append(f"{len(moments)} pictures, {shown}, of a video that goes from {span}")

    with ThreadPoolExecutor(3) as pool:
        there = pool.map(lambda one: _is_there(media, one[0], one[1], top, cancel), look)
        wrong = [moment for (moment, _), right in zip(look, there, strict=True) if not right]
    if wrong:
        places = ", ".join(format_time(moment) for moment in wrong)
        checked.warnings.append(f"The video does not show the same picture at {places}.")
    else:
        checked.facts.append(f"{len(look)} compared with the video, and they match")
    return checked


def a_few[T](items: Sequence[T]) -> list[T]:
    """The first, the one in the middle and the last."""
    return [items[n] for n in sorted({0, len(items) // 2, len(items) - 1})]


def said_in(name: str) -> float:
    """The moment in the name of a snapshot, such as ``002_00-00-07.5.jpg``."""
    hours, minutes, seconds = Path(name).stem.partition("_")[2].split("-")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _is_there(
    media: Media, moment: float, image: Image.Image, top: float, cancel: Event | None
) -> bool:
    if cancel is not None and cancel.is_set():
        raise Cancelled
    rows = round(_SIDE * top)
    small = image.convert("RGB").resize((_SIDE, rows), Image.Resampling.BOX)
    frames = _around(media, moment)[:, :rows]
    away = np.abs(frames - np.asarray(small, dtype=np.int16)).mean(axis=(1, 2, 3))
    return bool((away < _UNLIKE).any())


def _around(media: Media, moment: float) -> np.ndarray:
    """The pictures shown about that moment, small, as they are decoded in order."""
    stream = media.of_kind("video")[0]
    rate = stream.frame_rate or 25
    reach = _ROUNDED + 1.5 / rate
    count = min(_MOST_FRAMES, ceil(2 * reach * rate) + 1)
    first = moment + media.start - reach
    command = [find_tool("ffmpeg"), "-v", "error", "-nostdin", *LOOK_FURTHER, "-copyts"]
    command += ["-ss", f"{max(0.0, moment - _BEFORE):.3f}", "-i", str(media.path)]
    command += ["-map", f"0:{stream.index}", "-fps_mode", "passthrough"]
    command += [
        "-vf",
        f"select='gte(t,{first:.4f})',scale={_SIDE}:{_SIDE}:flags=area+accurate_rnd+full_chroma_int",
    ]
    command += ["-frames:v", str(count), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    done = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW
    )
    size = _SIDE * _SIDE * 3
    data = done.stdout[: len(done.stdout) // size * size]
    return np.frombuffer(data, dtype=np.uint8).reshape(-1, _SIDE, _SIDE, 3).astype(np.int16)
