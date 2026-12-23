"""Muxing: plan, write and check the result."""

from pathlib import Path
from threading import Event

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import Progress, run_ffmpeg
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.probe import probe
from mediaforge.mux.plan import MuxOptions, MuxPlan, plan_mux


def prepare(
    video: Path, audio: Path, out: Path, options: MuxOptions, *, overwrite: bool = False
) -> MuxPlan:
    """Read both files and decide what to do, without writing anything."""
    plan = plan_mux(probe(video), probe(audio), out, options)
    check_output(out, [video, audio], overwrite=overwrite)
    return plan


def write(
    plan: MuxPlan,
    out: Path,
    *,
    overwrite: bool = False,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> None:
    out = out.resolve()
    with finished_file(out, overwrite=overwrite) as part:
        run_ffmpeg([*plan.args, str(part)], on_progress=on_progress, cancel=cancel)
        _check(plan, part)


def _check(plan: MuxPlan, part: Path) -> None:
    """FFmpeg can end well and still leave out a stream or most of the file."""
    result = probe(part)
    streams = len(result.of_kind("video")), len(result.of_kind("audio"))
    if streams != (plan.video_streams, plan.audio_streams):
        raise MediaError("The result does not have the expected tracks, so it was discarded.")
    if result.duration < plan.duration - max(1.0, plan.duration * 0.01):
        raise MediaError("The result is shorter than expected, so it was discarded.")
