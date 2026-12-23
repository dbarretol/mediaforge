"""The ``mediaforge`` command line."""

import io
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn, TimeRemainingColumn

from mediaforge import __version__
from mediaforge.errors import MediaError
from mediaforge.mux.plan import Mode, MuxOptions, default_output
from mediaforge.mux.run import prepare, write
from mediaforge.times import parse_time

app = typer.Typer(add_completion=False, no_args_is_help=True)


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
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Replace the result if it exists.")
    ] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Show what would be done, without writing.")
    ] = False,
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
    try:
        plan = prepare(video, audio, out, options, overwrite=overwrite)
        for note in plan.notes:
            typer.echo(f"- {note}")
        if dry_run:
            typer.echo(subprocess.list2cmdline(["ffmpeg", *plan.args, str(out)]))
            return
        with _progress() as progress:
            task = progress.add_task("Muxing", total=plan.duration)
            write(
                plan,
                out,
                overwrite=overwrite,
                on_progress=lambda done: progress.update(task, completed=done),
            )
            progress.update(task, completed=plan.duration)
    except MediaError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    except KeyboardInterrupt:
        typer.echo("Cancelled. Nothing was written.", err=True)
        raise typer.Exit(130) from None
    typer.echo(f"Written: {out}")


def _progress() -> Progress:
    return Progress(
        TextColumn("{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeRemainingColumn(),
        console=Console(stderr=True),
        transient=True,
    )
