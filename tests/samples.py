"""Small synthetic media, and ways to measure a result."""

import array
import subprocess
from pathlib import Path

BEEP_AT = 2.0
VIDEO_SECONDS = 6.0
AUDIO_SECONDS = 5.0


def ffmpeg(*args: str | Path) -> bytes:
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", *map(str, args)]
    return subprocess.run(command, check=True, capture_output=True).stdout


def make_video(path: Path, *, audio: bool = True) -> Path:
    source = f"testsrc2=s=160x120:r=25:d={VIDEO_SECONDS}"
    args: list[str | Path] = ["-f", "lavfi", "-i", source]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=f=300:d={VIDEO_SECONDS}", "-c:a", "aac"]
    ffmpeg(*args, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", path)
    return path


def make_audio(path: Path, *codec: str) -> Path:
    """Silence with a beep that starts at BEEP_AT."""
    beep = f"sine=f=1000:d={AUDIO_SECONDS},volume='gte(t,{BEEP_AT})':eval=frame"
    # Small frames, so that the volume changes at the exact moment.
    ffmpeg("-f", "lavfi", "-i", f"{beep}:precision=float,asetnsamples=64", *codec, path)
    return path


def copied(path: Path, stream: str) -> bytes:
    """A digest of a stream as stored, without decoding it."""
    return ffmpeg("-i", path, "-map", f"0:{stream}", "-c", "copy", "-f", "md5", "-")


def pictures(path: Path) -> bytes:
    return ffmpeg("-i", path, "-map", "0:v:0", "-f", "md5", "-")


def beep_start(path: Path, stream: str = "a:0") -> float:
    """When the beep is heard, counting from the start of the file."""
    keep_gaps = "aresample=8000:async=1:first_pts=0"
    args = ["-i", path, "-map", f"0:{stream}", "-af", keep_gaps, "-ac", "1", "-f", "s16le", "-"]
    sound = array.array("h", ffmpeg(*args))
    loud = max(map(abs, sound)) / 4
    return next(i for i, value in enumerate(sound) if abs(value) > loud) / 8000
