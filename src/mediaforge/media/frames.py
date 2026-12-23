"""Taking still pictures out of a video."""

import io
import subprocess
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event

from PIL import Image

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import NO_WINDOW, Progress, find_tool
from mediaforge.media.probe import Media

# FFmpeg already uses several threads in each run, so more than this does not help.
_AT_ONCE = 4


def grab(media: Media, moment: float, width: int | None = None) -> Image.Image | None:
    """The picture shown at ``moment``, upright and with square pixels. None if there is none."""
    stream = media.of_kind("video")[0]
    shape = "scale=trunc(iw*sar/2)*2:ih,setsar=1"
    if width is not None:
        shape += f",scale={width}:-2:flags=area"
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", "-threads", "2"]
    command += ["-ss", f"{moment:.3f}", "-i", str(media.path), "-map", f"0:{stream.index}"]
    command += ["-frames:v", "1", "-vf", shape, "-c:v", "bmp", "-f", "image2pipe", "-"]
    done = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW
    )
    if not done.stdout:
        return None
    return Image.open(io.BytesIO(done.stdout)).convert("RGB")


def grab_each(
    media: Media,
    moments: list[float],
    *,
    width: int | None = None,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> Iterator[Image.Image | None]:
    """The pictures in order, taking a few at once but never holding many in memory."""
    waiting: deque[Future[Image.Image | None]] = deque()
    rest = iter(moments)
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        for done in range(1, len(moments) + 1):
            while len(waiting) < _AT_ONCE and (moment := next(rest, None)) is not None:
                waiting.append(pool.submit(grab, media, moment, width))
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
    if all(frame is None for frame in frames):
        raise MediaError(f"No picture could be read from {media.path.name}.")
    return frames
