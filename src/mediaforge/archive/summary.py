"""A short video with clips from the whole of a longer one, and its thumbnail."""

from pathlib import Path
from threading import Event

from PIL import Image, ImageStat

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, Progress, run_ffmpeg
from mediaforge.media.frames import grab_all
from mediaforge.media.probe import Media, probe

CLIPS = 24
CLIP_SECONDS = 2.5
SIDE = 640
"""Longest side of the picture, in pixels."""

_CANDIDATES = 9


def clip_starts(duration: float) -> list[float]:
    """Evenly spread. A video that is not longer than its summary is kept whole."""
    if duration <= CLIPS * CLIP_SECONDS:
        return [0.0]
    return [(duration - CLIP_SECONDS) * (n + 0.5) / CLIPS for n in range(CLIPS)]


def make_summary(
    media: Media, out: Path, *, on_progress: Progress | None = None, cancel: Event | None = None
) -> list[tuple[float, float]]:
    """Returns the start and end of each clip.

    ``on_progress`` receives the part done, from 0 to 1."""
    picture, sounds = media.of_kind("video")[0], media.of_kind("audio")
    # Only where there is picture: it can start after the sound.
    starts = [picture.start + start for start in clip_starts(picture.length)]
    length = CLIP_SECONDS if len(starts) > 1 else picture.length
    rate = min(30.0, picture.frame_rate or 30.0)
    args: list[str] = []
    graph: list[str] = []
    for n, start in enumerate(starts):
        # Few threads for each clip: with many, all of them together need gigabytes.
        args += ["-threads", "2", "-ss", f"{start:.3f}", "-t", f"{length:.3f}"]
        args += [*LOOK_FURTHER, "-i", str(media.path)]
        graph.append(
            f"[{n}:{picture.index}]scale=trunc(iw*sar/2)*2:ih,setsar=1,"
            f"scale='min({SIDE},iw)':'min({SIDE},ih)':force_original_aspect_ratio=decrease"
            f":force_divisible_by=2,fps={rate:.5g},format=yuv420p,setpts=PTS-STARTPTS[v{n}]"
        )
        if sounds:  # exactly as long as the clip, even where the sound has a gap or has ended
            graph.append(
                f"[{n}:{sounds[0].index}]aresample=48000:async=1:first_pts=0,"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo[s{n}];"
                f"anullsrc=r=48000:cl=stereo:d={length:.3f}[z{n}];"
                f"[s{n}][z{n}]concat=n=2:v=0:a=1,atrim=duration={length:.3f}[a{n}]"
            )
    pads = "".join(f"[v{n}]" + (f"[a{n}]" if sounds else "") for n in range(len(starts)))
    outs = "[v][a]" if sounds else "[v]"
    graph.append(f"{pads}concat=n={len(starts)}:v=1:a={int(bool(sounds))}{outs}")
    args += ["-filter_complex", ";".join(graph), "-map", "[v]"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", "27"]
    if sounds:
        args += ["-map", "[a]", "-c:a", "aac", "-b:a", "96k"]
    args += ["-map_metadata", "-1", "-movflags", "+faststart", str(out)]
    total = length * len(starts)
    run_ffmpeg(
        args,
        on_progress=None if on_progress is None else lambda done: on_progress(min(1, done / total)),
        cancel=cancel,
    )
    made = probe(out).of_kind("video")
    if not made or made[0].duration < total * 0.9 - 0.5:
        raise MediaError(f"Parts of {media.path.name} could not be read for the summary.")
    return [(start, start + length) for start in starts]


def make_thumbnail(media: Media, out: Path, *, cancel: Event | None = None) -> None:
    """Of a few moments, the one with most contrast, to avoid black and plain pictures."""
    picture = media.of_kind("video")[0]
    step = picture.length / _CANDIDATES
    moments = [picture.start + step * (n + 0.5) for n in range(_CANDIDATES)]
    frames = grab_all(media, moments, width=SIDE, cancel=cancel)

    def contrast(frame: Image.Image) -> float:
        return ImageStat.Stat(frame.convert("L")).stddev[0]

    max((frame for frame in frames if frame is not None), key=contrast).save(out, quality=88)
