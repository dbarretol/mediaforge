"""Splitting: plan, write and check the parts."""

from pathlib import Path
from threading import Event

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import Progress, run_ffmpeg
from mediaforge.media.output import check_output, finished_files
from mediaforge.media.probe import keyframe_times, probe
from mediaforge.split.plan import SplitPlan, check_breakpoints, plan_split


def prepare(video: Path, breakpoints: list[float], *, exact: bool = False) -> SplitPlan:
    """Read the video and decide the parts, without writing anything."""
    media = probe(video)
    pictures = media.of_kind("video")
    if exact or not pictures:
        return plan_split(media, breakpoints, None)
    # Before looking for keyframes, which reads the whole file.
    check_breakpoints(breakpoints, pictures[0])
    return plan_split(media, breakpoints, keyframe_times(media, pictures[0]))


def write(
    plan: SplitPlan,
    folder: Path,
    *,
    overwrite: bool = False,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    outs = [folder / part.name for part in plan.parts]
    for out in outs:
        check_output(out, [], overwrite=overwrite)
    suffix = outs[0].suffix
    with finished_files(outs, overwrite=overwrite) as work:
        # Running inside the work folder keeps "%" in folder names out of the pattern.
        run_ffmpeg([*plan.args, f"%d{suffix}"], on_progress=on_progress, cancel=cancel, cwd=work)
        made = [work / f"{n}{suffix}" for n in range(1, len(outs) + 1)]
        _check(plan, work, made)
        for path, out in zip(made, outs, strict=True):
            path.rename(work / out.name)
    return outs


def _check(plan: SplitPlan, work: Path, made: list[Path]) -> None:
    if set(work.iterdir()) != set(made):
        raise MediaError("FFmpeg did not make the expected parts, so they were discarded.")
    for path, part in zip(made, plan.parts, strict=True):
        pictures = probe(path).of_kind("video")
        # Where the picture ends, not how long it is: it can start after the sound.
        if not pictures or abs(pictures[0].end - (part.end - part.start)) > 1:
            raise MediaError(f"{part.name} is not as long as expected: all were discarded.")
