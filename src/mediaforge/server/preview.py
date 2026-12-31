"""What the browser cannot play or show by itself, turned into something it can."""

import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Event

from PIL import Image

from mediaforge.cutout.picture import read_picture
from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import NO_WINDOW, find_tool, run_ffmpeg
from mediaforge.media.probe import Media
from mediaforge.server.jobs import Report

# Chrome plays these inside a video. With any other, the picture moves without sound.
HEARD = frozenset({"aac", "mp3", "opus", "vorbis", "flac"})

RATE = 48_000
CHANNELS = 2
_BYTES = RATE * CHANNELS * 2

# Decoding starts a little earlier: the first instants after a jump are not clean.
_LEAD = 0.5

_SHOWN = 2400
"""Pixels of the longest side of a picture on the page."""


@dataclass(frozen=True)
class Still:
    """A picture that was opened, with its size once turned as it is shown."""

    path: Path
    size: int
    width: int
    height: int


def open_still(path: Path) -> Still:
    if not path.is_file():
        raise MediaError(f"There is no file {path}.")
    path = path.resolve()
    width, height = read_picture(path).image.size
    return Still(path, path.stat().st_size, width, height)


def show_still(path: Path) -> tuple[bytes, str]:
    """The picture as the browser can show it, and its media type."""
    if not path.is_file():
        raise MediaError(f"{path.name} is no longer there.")
    picture = read_picture(path)
    image = picture.image
    if picture.alpha is not None:
        image.putalpha(Image.fromarray((picture.alpha * 255).round().astype("uint8")))
    image.thumbnail((_SHOWN, _SHOWN))
    kind = "JPEG" if picture.alpha is None else "PNG"
    data = BytesIO()
    image.save(data, kind, quality=90, icc_profile=picture.profile)
    return data.getvalue(), f"image/{kind.lower()}"


def sound(path: Path, stream: int, start: float, length: float) -> bytes:
    """A piece of a track as 16-bit samples. Shorter, or empty, past the end."""
    lead = min(start, _LEAD)
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error"]
    command += ["-ss", f"{start - lead:.6f}", "-t", f"{length + lead:.6f}", "-i", str(path)]
    command += ["-map", f"0:{stream}", "-af", f"aresample={RATE}:async=1:first_pts=0"]
    command += ["-ac", str(CHANNELS), "-f", "s16le", "-"]
    done = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW
    )
    if done.returncode and not done.stdout:
        raise MediaError(f"The sound of {path.name} could not be read.")
    skipped = round(lead * RATE) * CHANNELS * 2
    return done.stdout[skipped : skipped + round(length * _BYTES)]


def make_preview(media: Media, out: Path, report: Report, cancel: Event) -> list[Path]:
    """A small copy of the picture, without sound: that is always played apart."""
    picture = media.of_kind("video")[0]
    shape = "scale=trunc(iw*sar/2)*2:ih,setsar=1,scale=-2:'min(480,trunc(ih/2)*2)'"
    args = ["-y", "-i", str(media.path), "-map", f"0:{picture.index}", "-an", "-vf", shape]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p"]
    # Many keyframes, so that jumping to any moment is quick.
    args += ["-g", "30", "-fps_mode", "passthrough", "-movflags", "+faststart", str(out)]
    total = picture.end or 1.0
    run_ffmpeg(args, on_progress=lambda done: report(done / total), cancel=cancel)
    return [out]
