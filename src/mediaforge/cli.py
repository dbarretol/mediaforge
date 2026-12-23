"""The ``mediaforge`` command line."""

import io
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn, TimeRemainingColumn

from mediaforge import __version__
from mediaforge.errors import MediaError
from mediaforge.media.files import find_recordings, find_videos
from mediaforge.mux import run as muxing
from mediaforge.mux.plan import Mode, MuxOptions, default_output
from mediaforge.sheet.moments import chosen, every, spread
from mediaforge.sheet.sheet import SheetOptions, make_sheet
from mediaforge.sheet.snapshots import make_snapshots
from mediaforge.split import run as splitting
from mediaforge.split.cuts import read_cuts
from mediaforge.split.plan import SplitPlan, output_folder
from mediaforge.times import format_time, parse_time
from mediaforge.transcribe import models
from mediaforge.transcribe.run import Options, Tools, transcribe

app = typer.Typer(add_completion=False, no_args_is_help=True)

Overwrite = Annotated[bool, typer.Option("--overwrite", help="Replace the result if it exists.")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Show the plan, without writing.")]
Quality = Annotated[int, typer.Option(min=1, max=95, help="JPEG quality.")]
Videos = Annotated[
    list[Path], typer.Argument(exists=True, help="Videos, or folders with videos directly inside.")
]
OutputDir = Annotated[
    Path | None,
    typer.Option("--output-dir", "-o", help="Folder for the results. By default, each video's."),
]


def _version(value: bool) -> None:
    if value:
        typer.echo(f"mediaforge {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Local tools for audio and video. The originals are never changed."""
    # A file name the console cannot show must not stop the work.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def _time(text: str | float) -> float:
    if not isinstance(text, str):  # Typer also passes the default value through here
        return text
    try:
        return parse_time(text)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


@app.command("mux")
def mux_command(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="The video.")],
    audio: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="The audio, or a video with it.")
    ],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o", help="The result. By default, <video>_mux beside the video."
        ),
    ] = None,
    add: Annotated[
        bool, typer.Option("--add", help="Keep the video's own audio and add a second track.")
    ] = False,
    offset: Annotated[
        float,
        typer.Option(
            parser=_time,
            metavar="TIME",
            help="Delay the new audio, such as 600ms or 0.6. Negative to make it start earlier.",
        ),
    ] = 0.0,
    encode_audio: Annotated[
        bool,
        typer.Option("--encode-audio", help="Convert the new audio when it cannot be copied."),
    ] = False,
    shortest: Annotated[
        bool, typer.Option("--shortest", help="End when the video or the new audio ends.")
    ] = False,
    test: Annotated[
        float | None,
        typer.Option(
            parser=_time,
            metavar="TIME",
            help="Write only the start, such as 2:00, to check the offset.",
        ),
    ] = None,
    overwrite: Overwrite = False,
    dry_run: DryRun = False,
) -> None:
    """Put an audio track into a video. The picture is copied, never re-encoded."""
    options = MuxOptions(
        mode=Mode.ADD if add else Mode.REPLACE,
        offset=offset,
        encode_audio=encode_audio,
        shortest=shortest,
        test=test,
    )
    out = output or default_output(video, options)
    with _errors():
        plan = muxing.prepare(video, audio, out, options, overwrite=overwrite)
        _show(plan.notes)
        if dry_run:
            typer.echo(subprocess.list2cmdline(["ffmpeg", *plan.args, str(out)]))
            return
        with _progress() as progress:
            task = progress.add_task("Muxing", total=plan.duration)
            muxing.write(
                plan,
                out,
                overwrite=overwrite,
                on_progress=lambda done: progress.update(task, completed=done),
            )
    typer.echo(f"Written: {out}")


@app.command("split")
def split_command(
    source: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, help="A YAML file, or a video."),
    ],
    at: Annotated[
        list[str] | None,
        typer.Option("--at", metavar="TIME", help="Where to cut. Repeat it for each point."),
    ] = None,
    exact: Annotated[
        bool,
        typer.Option("--exact", help="Cut exactly at the points, re-encoding the picture (slow)."),
    ] = False,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Folder for the parts. By default, the video's."),
    ] = None,
    overwrite: Overwrite = False,
    dry_run: DryRun = False,
) -> None:
    """Cut a video into parts: <video>_parte01, _parte02 and so on.

    Without --exact nothing is re-encoded, and each cut moves to the nearest keyframe."""
    points = [_time(text) for text in at or []]
    with _errors():
        video = source
        if source.suffix.lower() in {".yaml", ".yml"}:
            if points:
                raise MediaError("--at is for a video: the YAML file already has its points.")
            cuts = read_cuts(source)
            video, points = cuts.input, cuts.breakpoints
            exact, output_dir = exact or cuts.exact, output_dir or cuts.output_dir
        folder = output_folder(video, output_dir)
        plan = splitting.prepare(video, points, exact=exact)
        _show([*plan.notes, *_parts(plan)])
        if dry_run:
            return
        with _progress() as progress:
            task = progress.add_task("Splitting", total=plan.duration)
            splitting.write(
                plan,
                folder,
                overwrite=overwrite,
                on_progress=lambda done: progress.update(task, completed=done),
            )
    typer.echo(f"Written: {len(plan.parts)} parts in {folder}")


def _parts(plan: SplitPlan) -> Iterator[str]:
    for part in plan.parts:
        moved = part.start - part.asked
        note = f"  (asked {format_time(part.asked)}, {moved:+.1f} s)" if abs(moved) >= 0.05 else ""
        yield f"{part.name}: {format_time(part.start)} to {format_time(part.end)}{note}"


@app.command("sheet")
def sheet_command(
    videos: Videos,
    columns: Annotated[int, typer.Option(min=1, help="Pictures across.")] = 5,
    rows: Annotated[int, typer.Option(min=1, help="Pictures down.")] = 4,
    width: Annotated[int, typer.Option(min=64, help="Width of each picture, in pixels.")] = 320,
    quality: Quality = 90,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Make a contact sheet of each video: <video>_sheet.jpg."""
    options = SheetOptions(columns, rows, width, quality)

    def make(video: Path, folder: Path, progress: Progress) -> Path:
        out = folder / f"{video.stem}_sheet.jpg"
        task = progress.add_task(video.name, total=columns * rows)
        make_sheet(
            video,
            out,
            options,
            overwrite=overwrite,
            on_progress=lambda done: progress.update(task, completed=done),
        )
        return out

    _for_each(videos, output_dir, make)


@app.command("snapshots")
def snapshots_command(
    videos: Videos,
    count: Annotated[
        int | None, typer.Option(min=1, help="How many, evenly spaced. By default, 10.")
    ] = None,
    interval: Annotated[
        str | None, typer.Option("--every", metavar="TIME", help="One each so often, such as 1:00.")
    ] = None,
    at: Annotated[
        list[str] | None,
        typer.Option("--at", metavar="TIME", help="At this moment. Repeat it for more."),
    ] = None,
    quality: Quality = 90,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Save single pictures of each video, at full size, in <video>_snapshots."""
    if sum(option is not None for option in (count, interval, at)) > 1:
        raise typer.BadParameter("Use only one of --count, --every and --at.")
    step = None if interval is None else _time(interval)
    moments = [_time(text) for text in at or []]

    def choose(duration: float) -> list[float]:
        if step is not None:
            return every(duration, step)
        return chosen(duration, moments) if moments else spread(duration, count or 10)

    def make(video: Path, folder: Path, progress: Progress) -> Path:
        out = folder / f"{video.stem}_snapshots"
        task = progress.add_task(video.name, total=None)
        make_snapshots(
            video,
            out,
            choose,
            quality=quality,
            overwrite=overwrite,
            on_total=lambda total: progress.update(task, total=total),
            on_progress=lambda done: progress.update(task, completed=done),
        )
        return out

    _for_each(videos, output_dir, make)


@app.command("transcribe")
def transcribe_command(
    recordings: Annotated[
        list[Path],
        typer.Argument(exists=True, help="Videos or audio files, or folders with them inside."),
    ],
    speakers: Annotated[
        str | None,
        typer.Option(metavar="N|auto", help="Tell speakers apart. Give how many, if you know."),
    ] = None,
    subtitles: Annotated[bool, typer.Option("--srt", help="Write subtitles as well.")] = False,
    track: Annotated[int, typer.Option(min=1, help="Which audio track, if there are many.")] = 1,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Write what is said, in English or Spanish, in <name>_transcript.md.

    All the work is done on this computer. The first time, the models are downloaded."""
    people = _people(speakers)
    options = Options(track=track, subtitles=subtitles)

    @cache
    def load() -> Tools:
        return _speech_tools(tell_apart=speakers is not None, people=people)

    def make(path: Path, folder: Path, progress: Progress) -> Path:
        task = progress.add_task(path.name, total=1.0)

        def show(stage: str, done: float) -> None:
            progress.update(task, description=f"{path.name}: {stage}", completed=done)

        return transcribe(path, folder, options, load, overwrite=overwrite, on_stage=show)[0]

    _for_each(recordings, output_dir, make, find=find_recordings)


def _people(text: str | None) -> int | None:
    if text is None or text == "auto":
        return None
    if text.isdecimal() and 1 <= int(text) <= 20:
        return int(text)
    raise typer.BadParameter("--speakers takes a number from 1 to 20, or auto.")


def _speech_tools(*, tell_apart: bool, people: int | None) -> Tools:
    needed = (models.PARAKEET, models.SILERO)
    if tell_apart:
        needed += (models.SEGMENTATION, models.TITANET)
    root = models.models_folder()
    if files := models.missing(needed, root):
        size = sum(file.size for _, file in files)
        typer.echo(f"Downloading the speech models ({size / 1e6:.0f} MB) to {root}", err=True)
        with _progress() as progress:
            task = progress.add_task("Downloading", total=size)
            models.download(
                files, root, on_progress=lambda done: progress.update(task, completed=done)
            )
    # These libraries take a while to load, and the other commands do not need them.
    from mediaforge.transcribe.parakeet import Parakeet
    from mediaforge.transcribe.speaker_models import Speakers

    return Tools(Parakeet(root), Speakers(root, people) if tell_apart else None)


@app.command("ui")
def ui_command(
    video: Annotated[
        Path | None, typer.Argument(exists=True, dir_okay=False, help="A video to open.")
    ] = None,
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port of the local server.")] = 8040,
    browser: Annotated[
        bool, typer.Option("--browser/--no-browser", help="Open the browser as well.")
    ] = True,
) -> None:
    """Open the interface in the browser. Only this computer can reach it."""
    from mediaforge.server.run import serve  # the other commands do not need its libraries

    with _errors():
        serve(video, port=port, browser=browser)


def _for_each(
    sources: list[Path],
    folder: Path | None,
    make: Callable[[Path, Path, Progress], Path],
    find: Callable[[list[Path]], list[Path]] = find_videos,
) -> None:
    """Work on each file. One that fails does not stop the rest."""
    made: set[Path] = set()
    failed = 0
    with _errors():
        videos = find(sources)
        for video in videos:
            try:
                target = (folder or video.parent).resolve()
                target.mkdir(parents=True, exist_ok=True)
                with _progress() as progress:
                    # Two files can share a name and differ in extension: a.mp4 and a.mkv.
                    if target / video.stem in made:
                        raise MediaError("Another file here has the same name: do it separately.")
                    out = make(video, target, progress)
                made.add(target / video.stem)
                typer.echo(f"Written: {out}")
            except MediaError as error:
                failed += 1
                typer.echo(f"Error in {video.name}: {error}", err=True)
    if failed:
        if len(videos) > 1:
            typer.echo(f"{failed} of {len(videos)} files failed.", err=True)
        raise typer.Exit(1)


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except MediaError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    except KeyboardInterrupt:
        typer.echo("Cancelled.", err=True)
        raise typer.Exit(130) from None


def _show(notes: list[str]) -> None:
    for note in notes:
        typer.echo(f"- {note}")


def _progress() -> Progress:
    return Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeRemainingColumn(),
        console=Console(stderr=True),
        transient=True,
    )
