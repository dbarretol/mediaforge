"""Single pictures of a video, at its full size."""

from collections.abc import Callable
from pathlib import Path
from threading import Event

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import Progress
from mediaforge.media.frames import grab_each
from mediaforge.media.output import check_output, finished_files
from mediaforge.media.probe import probe
from mediaforge.times import format_time

Choose = Callable[[float], list[float]]
"""The moments to show, given the length of the video."""


def make_snapshots(
    video: Path,
    folder: Path,
    choose: Choose,
    *,
    quality: int = 90,
    overwrite: bool = False,
    on_total: Progress | None = None,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> list[Path]:
    media = probe(video)
    pictures = media.of_kind("video")
    if not pictures:
        raise MediaError(f"{video.name} has no video.")
    moments = choose(pictures[0].duration)
    if on_total is not None:
        on_total(len(moments))
    digits = max(3, len(str(len(moments))))
    names = [
        f"{n:0{digits}d}_{format_time(moment).replace(':', '-')}.jpg"
        for n, moment in enumerate(moments, 1)
    ]
    outs = [folder / name for name in names]
    existed = folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        for out in outs:
            check_output(out, [], overwrite=overwrite)
        with finished_files(outs, overwrite=overwrite) as work:
            frames = grab_each(media, moments, on_progress=on_progress, cancel=cancel)
            # One at a time: a thousand pictures at full size do not fit in memory.
            for name, moment, frame in zip(names, moments, frames, strict=True):
                if frame is None:
                    raise MediaError(f"There is no picture at {format_time(moment)}.")
                frame.save(work / name, quality=quality)
    except BaseException:
        if not existed:
            folder.rmdir()
        raise
    return outs
