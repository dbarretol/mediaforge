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


def make_long(path: Path) -> Path:
    """20 s with B-frames, a keyframe every 2.5 s and the beep at BEEP_AT + 10."""
    beep = f"sine=f=1000:d=20,volume='gte(t,{BEEP_AT + 10})':eval=frame:precision=float"
    ffmpeg(
        *("-f", "lavfi", "-i", "testsrc2=s=160x120:r=20:d=20"),
        *("-f", "lavfi", "-i", f"{beep},asetnsamples=64"),
        *("-c:v", "libx264", "-preset", "veryfast", "-bf", "3", "-pix_fmt", "yuv420p"),
        *("-g", "50", "-keyint_min", "50", "-sc_threshold", "0", "-c:a", "aac", path),
    )
    return path


def make_late(video: Path, late: Path, delay: float, stream: str = "v") -> Path:
    """The same video, with its picture (or its sound, "a") starting ``delay`` seconds later."""
    other = "a" if stream == "v" else "v"
    ffmpeg(
        *("-itsoffset", str(delay), "-i", video, "-i", video),
        *("-map", f"0:{stream}", "-map", f"1:{other}", "-c", "copy", late),
    )
    return late


def pictures_in(path: Path) -> list[str]:
    """One digest for each decoded picture."""
    args = ["-i", path, "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "framemd5", "-"]
    lines = ffmpeg(*args).decode().splitlines()
    return [line.rpartition(",")[2].strip() for line in lines if not line.startswith("#")]


def packets_in(path: Path) -> list[str]:
    """One digest for each packet of sound, as stored: FFmpeg itself would skip a few."""
    entries = ["-show_data_hash", "md5", "-show_entries", "packet=data_hash"]
    return ffprobe(path, "a:0", *entries).split()


def picture_start(path: Path) -> float:
    return float(ffprobe(path, "v:0", "-show_entries", "stream=start_time"))


def ffprobe(path: Path, stream: str, *args: str) -> str:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-analyzeduration",
        "60M",
        "-select_streams",
        stream,
        *args,
    ]
    command += ["-of", "default=nw=1:nk=1", str(path)]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout
