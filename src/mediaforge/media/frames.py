"""Taking still pictures out of a video."""

import io
import re
import subprocess
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event

from PIL import Image

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, NO_WINDOW, Progress, find_tool
from mediaforge.media.probe import Media

Shot = tuple[Image.Image, float]
"""A picture, and the moment of the video it was taken from."""

# FFmpeg already uses several threads in each run, so more than this does not help.
_AT_ONCE = 4


def grab(media: Media, moment: float, width: int | None = None) -> Image.Image | None:
    """The picture shown at ``moment``, upright and with square pixels. None if there is none."""
    return _read(media, moment, width, [])[0]


def grab_near(media: Media, moment: float, width: int, reach: float) -> Shot | None:
    """The keyframe just before ``moment``, which is several times faster to read.

    If it is further than ``reach``, the picture at ``moment`` itself. In a file that was cut short,
    the last keyframe is found for every later moment: without ``reach``, it would be repeated."""
    picture, told = _read(media, moment, width, ["-skip_frame", "nokey", "-noaccurate_seek"])
    # FFmpeg counts from the moment asked for.
    away = re.search(rb"pts_time:\s*(-?[\d.]+)", told)
    if picture is not None and away is not None and abs(float(away[1])) <= reach:
        return picture, max(0.0, moment + float(away[1]))
    picture = grab(media, moment, width)
    return None if picture is None else (picture, moment)


def _read(
    media: Media, moment: float, width: int | None, how: list[str]
) -> tuple[Image.Image | None, bytes]:
    """The picture, and what FFmpeg says about it."""
    stream = media.of_kind("video")[0]
    shape = "scale=trunc(iw*sar/2)*2:ih,setsar=1"
    if width is not None:
        shape += f",scale={width}:-2:flags=area"
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-nostats", "-threads", "2", *how]
    command += [*LOOK_FURTHER, "-ss", f"{moment:.3f}", "-i", str(media.path)]
    command += ["-map", f"0:{stream.index}"]
    # Without passthrough, FFmpeg can drop a picture from before the moment and give the next one.
    command += ["-fps_mode", "passthrough", "-frames:v", "1"]
    command += ["-vf", f"{shape},showinfo", "-c:v", "bmp"]
    done = subprocess.run(
        [*command, "-f", "image2pipe", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        creationflags=NO_WINDOW,
    )
    if not done.stdout:
        return None, done.stderr
    return Image.open(io.BytesIO(done.stdout)).convert("RGB"), done.stderr


def grab_each(
    media: Media,
    moments: list[float],
    *,
    width: int | None = None,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> Iterator[Image.Image | None]:
    return _each(lambda moment: grab(media, moment, width), moments, on_progress, cancel)


def _each[T](
    take: Callable[[float], T],
    moments: list[float],
    on_progress: Progress | None,
    cancel: Event | None,
) -> Iterator[T]:
    """The pictures in order, taking a few at once but never holding many in memory."""
    waiting: deque[Future[T]] = deque()
    rest = iter(moments)
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        for done in range(1, len(moments) + 1):
            while len(waiting) < _AT_ONCE and (moment := next(rest, None)) is not None:
                waiting.append(pool.submit(take, moment))
            if cancel is not None and cancel.is_set():
                raise Cancelled
            yield waiting.popleft().result()
            if on_progress is not None:
                on_progress(done)


def grab_all(
    media: Media,
    moments: list[float],
    *,
    width: int,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> list[Image.Image | None]:
    frames = list(grab_each(media, moments, width=width, on_progress=on_progress, cancel=cancel))
    _need_one(media, frames)
    return frames


def grab_all_near(
    media: Media,
    moments: list[float],
    *,
    width: int,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> list[Shot | None]:
    """Like grab_all, for evenly spaced moments, each picture close to its moment."""
    # Half the space between them, so that no picture can appear twice.
    first = media.of_kind("video")[0].start
    space = moments[0] - first if len(moments) == 1 else moments[1] - moments[0]
    reach = space / 2
    shots = list(
        _each(lambda moment: grab_near(media, moment, width, reach), moments, on_progress, cancel)
    )
    _need_one(media, shots)
    return shots


def _need_one(media: Media, pictures: Sequence[object]) -> None:
    if all(picture is None for picture in pictures):
        raise MediaError(f"No picture could be read from {media.path.name}.")
