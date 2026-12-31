"""Single pictures of a video, at its full size."""

import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Event

from PIL import Image

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import Progress
from mediaforge.media.frames import grab_each
from mediaforge.media.output import check_output, finished_file, finished_files
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, probe
from mediaforge.sheet.check import Labelled, a_few, check_pictures, said_in
from mediaforge.times import format_time

Choose = Callable[[float, float], list[float]]
"""The moments to show, given when the picture starts and ends."""

_LATE = 0.5
"""Seconds. Many pictures start a little after 0, and then the first one is shown at 0."""


@dataclass(frozen=True)
class Snapshots:
    files: list[Path]
    """The pictures, or the ZIP file."""
    checked: Checked


def make_snapshots(
    video: Path,
    folder: Path,
    choose: Choose,
    *,
    quality: int = 90,
    zipped: bool = False,
    whole: bool = True,
    overwrite: bool = False,
    on_total: Progress | None = None,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> Snapshots:
    """Write the pictures in ``folder`` or, if ``zipped``, in a ZIP file with its name.

    ``whole`` is whether they are meant to show all the video, and not only some moments."""
    media = probe(video)
    pictures = media.of_kind("video")
    if not pictures:
        raise MediaError(f"{video.name} has no video.")
    start = pictures[0].start if pictures[0].start >= _LATE else 0.0
    moments = choose(start, pictures[0].end)
    if on_total is not None:
        on_total(len(moments))
    digits = max(3, len(str(len(moments))))
    names = [
        f"{n:0{digits}d}_{format_time(moment).replace(':', '-')}.jpg"
        for n, moment in enumerate(moments, 1)
    ]

    def pictures_in_turn() -> Iterator[tuple[str, Image.Image]]:
        # One at a time: a thousand pictures at full size do not fit in memory.
        frames = grab_each(media, moments, on_progress=on_progress, cancel=cancel)
        for name, moment, frame in zip(names, moments, frames, strict=True):
            if frame is None:
                raise MediaError(f"There is no picture at {format_time(moment)}.")
            yield name, frame

    if zipped:
        out = folder.with_name(f"{folder.name}.zip")
        check_output(out, [], overwrite=overwrite)
        # JPEG files do not get smaller, so they are stored as they are.
        with finished_file(out, overwrite=overwrite) as part, zipfile.ZipFile(part, "x") as pack:
            for name, frame in pictures_in_turn():
                jpeg = BytesIO()
                frame.save(jpeg, "JPEG", quality=quality)
                # In a folder, so that several ZIP files extracted together do not mix.
                pack.writestr(f"{folder.name}/{name}", jpeg.getvalue())
        return Snapshots([out], _check(media, out, whole, cancel))

    outs = [folder / name for name in names]
    existed = folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        for out in outs:
            check_output(out, [], overwrite=overwrite)
        with finished_files(outs, overwrite=overwrite) as work:
            for name, frame in pictures_in_turn():
                frame.save(work / name, quality=quality)
    except BaseException:
        if not existed:
            folder.rmdir()
        raise
    return Snapshots(outs, _check(media, outs, whole, cancel))


def _check(media: Media, written: Path | list[Path], whole: bool, cancel: Event | None) -> Checked:
    """What the names of the files say, and what a few of them show."""

    def check() -> Checked:
        if isinstance(written, Path):
            with zipfile.ZipFile(written) as pack:
                names = pack.namelist()
                look = [_read(name, BytesIO(pack.read(name))) for name in a_few(names)]
        else:
            names = [out.name for out in written]
            look = [_read(out.name, out) for out in a_few(written)]
        moments = [said_in(name) for name in names]
        return check_pictures(media, moments, look, whole=whole, cancel=cancel)

    return try_to_check(check)


def _read(name: str, file: Path | BytesIO) -> Labelled:
    with Image.open(file) as picture:
        return said_in(name), picture.convert("RGB")
