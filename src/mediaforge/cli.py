"""The ``mediaforge`` command line."""

import io
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn, TimeRemainingColumn

from mediaforge import __version__, availability, downloads, inventory
from mediaforge.archive.catalog import ARCHIVE_VARIABLE, archive_folder, read_catalog
from mediaforge.archive.run import Done, Stage, archive, let_go, look_up
from mediaforge.awake import awake
from mediaforge.cutout import models as cutout_models
from mediaforge.cutout.run import Format, cut_out
from mediaforge.cutout.tools import CutoutTools
from mediaforge.errors import MediaError
from mediaforge.history import recorded
from mediaforge.media.files import (
    find_pictures,
    find_recordings,
    find_songs,
    find_texts,
    find_videos,
)
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.mux import run as muxing
from mediaforge.mux.check import check_mux
from mediaforge.mux.plan import Mode, MuxOptions, default_output
from mediaforge.sheet.moments import chosen, every, spread
from mediaforge.sheet.sheet import SheetOptions, file_size, make_sheet
from mediaforge.sheet.snapshots import make_snapshots
from mediaforge.speak import models as voice_models
from mediaforge.speak.dialogue import MOST_PAUSE, PAUSE, Dialogue, prepare_dialogue, speak_dialogue
from mediaforge.speak.run import Format as SoundFormat
from mediaforge.speak.run import Prepared, Spoken, clock, prepare, speak
from mediaforge.speak.text import (
    pronunciation,
    pronunciations_file,
    read_pronunciations,
    read_text,
)
from mediaforge.speak.tools import VoiceTools, check_installed
from mediaforge.split import run as splitting
from mediaforge.split.check import check_parts
from mediaforge.split.cuts import read_cuts
from mediaforge.split.plan import SplitPlan, output_folder
from mediaforge.stems import models as stem_models
from mediaforge.stems.mix import LOUDEST, last_result, mix
from mediaforge.stems.run import Format as StemFormat
from mediaforge.stems.run import Parts, separate
from mediaforge.stems.tools import StemTools
from mediaforge.times import format_time, parse_time
from mediaforge.transcribe import models
from mediaforge.transcribe.run import Options, hear, transcribe
from mediaforge.transcribe.tools import SpeechTools

app = typer.Typer(add_completion=False, no_args_is_help=True)
models_app = typer.Typer()
app.add_typer(models_app, name="models")

Overwrite = Annotated[bool, typer.Option("--overwrite", help="Replace the result if it exists.")]
DryRun = Annotated[bool, typer.Option("--dry-run", help="Show the plan, without writing.")]
Quality = Annotated[int, typer.Option(min=1, max=95, help="JPEG quality.")]
Videos = Annotated[
    list[Path], typer.Argument(exists=True, help="Videos, or folders with videos inside.")
]
Recursive = Annotated[
    bool, typer.Option("--recursive", "-r", help="Look in the folders inside the folders too.")
]
OutputDir = Annotated[
    Path | None,
    typer.Option("--output-dir", "-o", help="Folder for the results. By default, each video's."),
]
ArchiveDir = Annotated[
    Path,
    typer.Option(
        "--archive-dir", envvar=ARCHIVE_VARIABLE, help="Folder that holds all the archives."
    ),
]
ARCHIVE_DIR = archive_folder()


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
    """Local tools for audio, video and pictures. The originals are never changed."""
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
        with recorded("mux", video, audio, out=out.name, **asdict(options)) as diary:
            with _progress() as progress:
                task = progress.add_task("Muxing", total=plan.duration)
                muxing.write(
                    plan,
                    out,
                    overwrite=overwrite,
                    on_progress=lambda done: progress.update(task, completed=done),
                )
            typer.echo(f"Written: {out}")
            diary.append(_checking(lambda: check_mux(video, audio, out, options)))
    _show_check(diary[0])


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
    """Cut a video into parts: <video>_part01, _part02 and so on.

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
        with recorded("split", video, points=points, exact=exact) as diary:
            with _progress() as progress:
                task = progress.add_task("Splitting", total=plan.duration)
                made = splitting.write(
                    plan,
                    folder,
                    overwrite=overwrite,
                    on_progress=lambda done: progress.update(task, completed=done),
                )
            typer.echo(f"Written: {len(plan.parts)} parts in {folder}")
            diary.append(_checking(lambda: check_parts(video, made, exact=exact)))
    _show_check(diary[0])


def _checking(check: Callable[[], Checked]) -> Checked:
    with _progress() as progress:
        progress.add_task("Checking", total=None)
        return try_to_check(check)


def _show_check(checked: Checked) -> None:
    if checked.text:
        typer.echo(checked.text)
    for warning in checked.warnings:
        typer.echo(f"Warning: {warning}")
    if checked.warnings:
        raise typer.Exit(1)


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
    recursive: Recursive = False,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Make a contact sheet of each video: <video>_sheet.jpg."""
    options = SheetOptions(columns, rows, width, quality)

    def make(video: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        out = folder / f"{video.stem}_sheet.jpg"
        task = progress.add_task(video.name, total=columns * rows)
        with recorded("sheet", video, **asdict(options)) as diary:
            checked = make_sheet(
                video,
                out,
                options,
                overwrite=overwrite,
                on_progress=lambda done: progress.update(task, completed=done),
            )
            diary.append(checked)
        return out, checked

    _for_each(videos, output_dir, make, deep=recursive)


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
    zipped: Annotated[
        bool, typer.Option("--zip", help="Put them in one file, <video>_snapshots.zip.")
    ] = False,
    quality: Quality = 90,
    recursive: Recursive = False,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Save single pictures of each video, at full size, in <video>_snapshots."""
    if sum(option is not None for option in (count, interval, at)) > 1:
        raise typer.BadParameter("Use only one of --count, --every and --at.")
    step = None if interval is None else _time(interval)
    moments = [_time(text) for text in at or []]

    def choose(start: float, end: float) -> list[float]:
        if step is not None:
            return every(end, step, start)
        return chosen(end, moments, start) if moments else spread(end, count or 10, start)

    def make(video: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        out = folder / f"{video.stem}_snapshots"
        task = progress.add_task(video.name, total=None)
        with recorded(
            "snapshots", video, count=count, every=interval, at=at, zipped=zipped
        ) as diary:
            made = make_snapshots(
                video,
                out,
                choose,
                quality=quality,
                zipped=zipped,
                whole=not moments,
                overwrite=overwrite,
                on_total=lambda total: progress.update(task, total=total),
                on_progress=lambda done: progress.update(task, completed=done),
            )
            diary.append(made.checked)
        return made.files[0] if zipped else out, made.checked

    _for_each(videos, output_dir, make, deep=recursive)


AnyModel = Literal["parakeet", "cohere", "birefnet", "rmbg", "piper", "kokoro", "demucs"]

_MODEL_HELP = (
    "parakeet: the usual one. It copes better with mixed languages, and marks doubtful words. "
    "cohere: fewer mistakes when all is in one language, above all in English."
)


_CUTOUT_HELP = (
    "rmbg: the usual one, light and quick, for non-commercial use only. "
    "birefnet: a little better at hair and fine edges, but it needs up to 7 GB of memory."
)


_VOICE_HELP = (
    "piper: the usual one, very light: about 3 seconds of work for each minute of sound. "
    "kokoro: more natural and neutral, but about 10 times slower, with up to 1 GB of memory."
)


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
    model: Annotated[models.Choice, typer.Option(help=_MODEL_HELP)] = "parakeet",
    subtitles: Annotated[bool, typer.Option("--srt", help="Write subtitles as well.")] = False,
    track: Annotated[int, typer.Option(min=1, help="Which audio track, if there are many.")] = 1,
    recursive: Recursive = False,
    output_dir: OutputDir = None,
    overwrite: Overwrite = False,
) -> None:
    """Write what is said, in English or Spanish, in <name>_transcript.md and .json.

    All the work is done on this computer. The first time, the models are downloaded."""
    people = _people(speakers)
    options = Options(track=track, subtitles=subtitles)

    tools = SpeechTools(model, tell_apart=speakers is not None, people=people)

    def make(path: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        show = _stages(path, progress)
        with recorded(
            "transcribe", path, model=model, speakers=speakers, **asdict(options)
        ) as diary:
            written = transcribe(
                path,
                folder,
                options,
                lambda: tools.load(show),
                overwrite=overwrite,
                on_stage=show,
            )
            diary.append(written.checked)
        return written.files[0], written.checked

    _for_each(recordings, output_dir, make, deep=recursive, find=find_recordings)


@app.command("cutout")
def cutout_command(
    pictures: Annotated[
        list[Path], typer.Argument(exists=True, help="Pictures, or folders with them inside.")
    ],
    model: Annotated[cutout_models.Choice, typer.Option(help=_CUTOUT_HELP)] = "rmbg",
    processor: Annotated[
        bool, typer.Option("--processor", help="Do not use the graphics card. Slower.")
    ] = False,
    kind: Annotated[
        Format,
        typer.Option("--format", help="webp takes several times less, and loses a little colour."),
    ] = "png",
    recursive: Recursive = False,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Folder for the results. By default, each one's."),
    ] = None,
    overwrite: Overwrite = False,
) -> None:
    """Remove the background of pictures: <name>_cutout_<model>.png, transparent.

    It has the size of the picture. If there is one already, the new one gets a number. All the
    work is done on this computer. The first time, the model is downloaded. Glass and
    other transparent things often come out wrong."""
    tools = CutoutTools(model, graphics=not processor)
    _say_licence(cutout_models.LICENCE_NOTES[model], tools)

    def make(path: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        show = _stages(path, progress)
        with recorded("cutout", path, model=model, processor=processor, format=kind) as diary:
            done = cut_out(
                path,
                folder,
                lambda: tools.load(show),
                model=model,
                kind=kind,
                overwrite=overwrite,
                on_stage=show,
            )
            diary.append(done.checked)
        for note in done.notes:
            progress.console.print(f"- {path.name}: {note}", markup=False, highlight=False)
        return done.file, done.checked

    _for_each(pictures, output_dir, make, deep=recursive, find=find_pictures)


@app.command("stems")
def stems_command(
    songs: Annotated[
        list[Path],
        typer.Argument(exists=True, help="Songs or videos, or folders with them inside."),
    ],
    parts: Annotated[
        Parts,
        typer.Option(
            help="The voice and the music, or also each instrument. With no-voice, only the "
            "instruments: for music where nobody sings."
        ),
    ] = "voice",
    kind: Annotated[
        StemFormat,
        typer.Option("--format", help="flac takes less, and m4a much less, losing a little."),
    ] = "wav",
    track: Annotated[int, typer.Option(min=1, help="Which audio track, if there are many.")] = 1,
    recursive: Recursive = False,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Folder for the results. By default, each one's."),
    ] = None,
    overwrite: Overwrite = False,
    keep_both: Annotated[
        bool,
        typer.Option("--keep-both", help="If there are results already, number the new ones."),
    ] = False,
) -> None:
    """Separate the voice of a song from its music: <name>_vocals.wav and <name>_instrumental.wav.

    With --parts instruments, also drums, bass, guitar, piano and other, which has the rest. The
    piano is the least reliable. If nobody sings, use --parts no-voice: the model can take a melody
    for a voice, and that way it goes to rest, with what is not drums, bass, guitar or piano.

    All the work is done on this computer. The first time, the model is downloaded. A little of
    one part can be heard in the other."""
    if overwrite and keep_both:
        raise typer.BadParameter("Choose --overwrite or --keep-both, not both.")
    tools = StemTools()
    _say_licence(stem_models.LICENCE_NOTES[tools.choice], tools)

    def make(path: Path, folder: Path, progress: Progress) -> tuple[str, Checked]:
        show = _stages(path, progress)
        with recorded(
            "stems", path, model=tools.choice, parts=parts, format=kind, track=track
        ) as diary:
            done = separate(
                path,
                folder,
                lambda: tools.load(show),
                parts=parts,
                kind=kind,
                track=track,
                overwrite=overwrite,
                keep=keep_both,
                on_stage=show,
            )
            diary.append(done.checked)
        for note in done.notes:
            progress.console.print(f"- {path.name}: {note}", markup=False, highlight=False)
        voice, *middle, last = done.files
        names = ", ".join([str(voice), *(file.name for file in middle)])
        return f"{names} and {last.name}", done.checked

    _for_each(songs, output_dir, make, deep=recursive, find=find_songs)


@app.command("remix")
def remix_command(
    songs: Annotated[
        list[Path],
        typer.Argument(exists=True, help="Songs that stems separated, or folders with them."),
    ],
    without: Annotated[
        list[str] | None,
        typer.Option(metavar="PART", help="A part to leave out, such as vocals or guitar."),
    ] = None,
    volume: Annotated[
        list[str] | None,
        typer.Option(metavar="PART=PERCENT", help="How loud a part is, such as vocals=30."),
    ] = None,
    kind: Annotated[
        StemFormat,
        typer.Option("--format", help="flac takes less, and m4a much less, losing a little."),
    ] = "wav",
    recursive: Recursive = False,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            "-o",
            help="Folder with the parts, if they are not beside the song. The mix goes there too.",
        ),
    ] = None,
    overwrite: Overwrite = False,
) -> None:
    """Join the parts of a song again, each as loud as you want: <name>_mix.wav.

    The parts are vocals and instrumental or, after stems --parts instruments, also drums, bass,
    guitar, piano and other, or rest after no-voice. Those that you do not name stay as in the
    song: 100 is as it was, and 200 the most. The last parts made are used.
    Later mixes get a number."""
    volumes = _volumes(without or [], volume or [])

    def make(path: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        with recorded("remix", path, volumes=volumes, format=kind) as diary:
            done = mix(
                path,
                last_result(path, folder),
                volumes,
                kind=kind,
                overwrite=overwrite,
                on_stage=_stages(path, progress),
            )
            diary.append(done.checked)
        for note in done.notes:
            progress.console.print(f"- {path.name}: {note}", markup=False, highlight=False)
        return done.file, done.checked

    _for_each(songs, output_dir, make, deep=recursive, find=find_songs)


def _volumes(without: list[str], volume: list[str]) -> dict[str, float]:
    found = dict.fromkeys((name.strip().lower() for name in without), 0.0)
    for text in volume:
        name, _, percent = text.partition("=")
        name = name.strip().lower()
        try:
            loud = float(percent.strip().removesuffix("%")) / 100
        except ValueError:
            loud = -1.0
        if not 0 <= loud <= LOUDEST:
            raise typer.BadParameter(
                f"{text}: write the part and a number from 0 to {100 * LOUDEST:.0f}, as vocals=30."
            )
        if name in found:
            raise typer.BadParameter(f"{name} is there twice.")
        found[name] = loud
    if not found:
        raise typer.BadParameter("Say what to change, with --without or --volume.")
    return found


VoiceOption = Annotated[
    voice_models.Voice, typer.Option(help="The voice of a man or of a woman, with both models.")
]

SayOption = Annotated[
    list[str] | None,
    typer.Option(metavar="WORD=SOUND", help="How to say a word, such as “PDF=pe de efe”."),
]
SoundOption = Annotated[
    SoundFormat, typer.Option("--format", help="m4a takes several times less space.")
]
ListenOption = Annotated[
    bool,
    typer.Option(
        "--listen",
        help="Transcribe the result to find missing words. Slower, and the model "
        "of transcribe is downloaded.",
    ),
]
YesOption = Annotated[bool, typer.Option("--yes", "-y", help="Do not ask about long texts.")]


@app.command("speak")
def speak_command(
    texts: Annotated[
        list[Path] | None,
        typer.Argument(exists=True, help="Texts (.txt or .md), or folders with them inside."),
    ] = None,
    text: Annotated[
        str | None, typer.Option("--text", help="Read this, instead of a file.")
    ] = None,
    model: Annotated[voice_models.Choice, typer.Option(help=_VOICE_HELP)] = "piper",
    voice: VoiceOption = "man",
    say: SayOption = None,
    kind: SoundOption = "wav",
    listen: ListenOption = False,
    recursive: Recursive = False,
    output_dir: Annotated[
        Path | None,
        typer.Option(
            "--output-dir",
            "-o",
            help="Folder for the results. By default, each text's, or this one with --text.",
        ),
    ] = None,
    overwrite: Overwrite = False,
    yes: YesOption = False,
) -> None:
    """Read texts in Spanish aloud: <name>_speech_<model>.wav.

    For more than 2 minutes, some 370 words, it asks first, as it may take a while. All the work
    is done on this computer. The first time, the model is downloaded."""
    if bool(texts) == (text is not None):
        raise typer.BadParameter("Give some texts, or one with --text.")
    ways = _ways(say)
    with _errors():
        sources = find_texts(texts or [], deep=recursive) if text is None else [text]

    def ready(source: Path | str) -> Prepared:
        return prepare(read_text(source) if isinstance(source, Path) else source, ways)

    if not yes and not _agreed(sources, ready, model):
        typer.echo("Nothing was written.")
        return
    tools, ears = VoiceTools(model, voice), SpeechTools()

    def read(source: Path | str, folder: Path, progress: Progress) -> Spoken:
        files = [source] if isinstance(source, Path) else []
        show = _stages(Path(files[0].name if files else "Text"), progress)

        with recorded(
            "speak", *files, model=model, voice=voice, format=kind, listen=listen
        ) as diary:
            done = speak(
                source,
                folder,
                lambda: tools.load(show),
                model=model,
                voice=voice,
                kind=kind,
                pronunciations=ways,
                listen=(lambda path: hear(path, lambda: ears.load(show), show)) if listen else None,
                overwrite=overwrite,
                on_stage=show,
            )
            diary.append(done.checked)
        for note in done.notes:
            progress.console.print(f"- {note}", markup=False, highlight=False)
        return done

    def make(path: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        done = read(path, folder, progress)
        return done.file, done.checked

    if text is None:
        _for_each(texts or [], output_dir, make, deep=recursive, find=find_texts)
    else:
        with _errors():
            folder = (output_dir or Path()).resolve()
            folder.mkdir(parents=True, exist_ok=True)
            with _progress() as progress:
                done = read(text, folder, progress)
        typer.echo(f"Written: {done.file}")
        if done.checked.text:
            typer.echo(done.checked.text)
        for warning in done.checked.warnings:
            typer.echo(f"Warning: {warning}")
        if done.checked.warnings:
            raise typer.Exit(1)
    if model == "piper":
        typer.echo("If the voice does not convince you, try --model kokoro: slower, more natural.")


@app.command("dialogue")
def dialogue_command(
    scripts: Annotated[
        list[Path],
        typer.Argument(exists=True, help="Scripts (.txt or .md), or folders with them inside."),
    ],
    model: Annotated[voice_models.Choice, typer.Option(help=_VOICE_HELP)] = "piper",
    woman: Annotated[
        str | None,
        typer.Option(
            metavar="NAME", help="Who has the voice of the woman. By default, 2 or the second one."
        ),
    ] = None,
    pause: Annotated[
        float,
        typer.Option(min=0, max=MOST_PAUSE, help="Seconds between one turn and the next."),
    ] = PAUSE,
    say: SayOption = None,
    kind: SoundOption = "wav",
    listen: ListenOption = False,
    recursive: Recursive = False,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Folder for the results. By default, each one's."),
    ] = None,
    overwrite: Overwrite = False,
    yes: YesOption = False,
) -> None:
    """Read a conversation in Spanish with two voices: <name>_dialogue_<model>.wav.

    Above each turn goes who speaks: === 1 === for the man, === 2 === for the woman, or a name,
    such as === Ana ===. “Ana: Hola.” also works.
    For more than 2 minutes it asks first. All the work is done on this computer."""
    ways = _ways(say)

    def ready(source: Path) -> Dialogue:
        return prepare_dialogue(read_text(source), ways, woman=woman, pause=pause)

    with _errors():
        sources = find_texts(scripts, deep=recursive)
    if not yes and not _agreed(sources, ready, model):
        typer.echo("Nothing was written.")
        return
    tools, ears = VoiceTools(model), SpeechTools()

    def make(path: Path, folder: Path, progress: Progress) -> tuple[Path, Checked]:
        show = _stages(path, progress)
        # Apart from the history, as what is wrong in a script can name part of it.
        dialogue = ready(path)
        with recorded(
            "dialogue", path, model=model, pause=pause, format=kind, listen=listen
        ) as diary:
            done = speak_dialogue(
                path,
                folder,
                dialogue,
                lambda: tools.load_both(show),
                model=model,
                kind=kind,
                listen=(lambda file: hear(file, lambda: ears.load(show), show)) if listen else None,
                overwrite=overwrite,
                on_stage=show,
            )
            diary.append(done.checked)
        for note in done.notes:
            progress.console.print(f"- {note}", markup=False, highlight=False)
        return done.file, done.checked

    _for_each(scripts, output_dir, make, deep=recursive, find=find_texts)


def _ways(say: list[str] | None) -> dict[str, str]:
    """How to say some words: the person's own list, and what this run adds."""
    try:
        ways = dict(map(pronunciation, say or []))
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    with _errors():
        check_installed()
        return {**read_pronunciations(pronunciations_file()), **ways}


def _agreed[Source: Path | str](
    sources: Sequence[Source], ready: Callable[[Source], Prepared], model: voice_models.Choice
) -> bool:
    """Ask once about all the long texts. What cannot be read is said later, by each one."""
    seconds = work = 0.0
    for source in sources:
        try:
            text = ready(source)
        except (MediaError, OSError):
            continue
        if text.long:
            name = source.name if isinstance(source, Path) else "This text"
            typer.echo(f"{name} is long: about {clock(text.seconds)} of speech.")
            seconds, work = seconds + text.seconds, work + text.work(model)
    if not seconds:
        return True
    return typer.confirm(f"With {model} it may take about {clock(work)} or more. Go on?")


def _say_licence(note: str, tools: CutoutTools | StemTools) -> None:
    """Before the download, for the person to stop it if the model is not for them."""
    if note and tools.to_download():
        typer.echo(f"- {note}")


def _people(text: str | None) -> int | None:
    if text is None or text == "auto":
        return None
    if text.isdecimal() and 1 <= int(text) <= 20:
        return int(text)
    raise typer.BadParameter("--speakers takes a number from 1 to 20, or auto.")


@models_app.callback(invoke_without_command=True)
def models_command(context: typer.Context) -> None:
    """Show the models and the space they take. They can be downloaded and removed."""
    if context.invoked_subcommand is not None:
        return
    root = downloads.models_folder()
    uses = [(choice, (model,)) for choice, model in models.FOR_TEXT.items()]
    cutouts = [(choice, (model,)) for choice, model in cutout_models.FOR_CUTOUT.items()]
    voices = [(choice, voice_models.of(choice)) for choice in voice_models.FOR_SPEECH]
    speech = (*uses, ("any", models.FOR_ANY), ("speakers", models.FOR_SPEAKERS))
    stems = [(choice, (model,)) for choice, model in stem_models.FOR_STEMS.items()]
    for use, group in (*speech, *cutouts, *voices, *stems):
        for model in group:
            here = not downloads.missing((model,), root)
            state = "on this computer" if here else "not downloaded"
            typer.echo(f"{use:9} {model.folder:29} {file_size(model.size):>9}  {state}")
    size = downloads.on_disk(models.every(), root)
    size += cutout_models.on_disk(cutout_models.every(), root)
    size += downloads.on_disk((*voice_models.every(), *stem_models.every()), root)
    typer.echo(f"They take {file_size(size)} in {root}")
    last = availability.last_check()
    if last is None:
        typer.echo("To see whether they can still be downloaded: mediaforge models check")
        return
    typer.echo(f"Last check that they can still be downloaded: {last.day}.")
    for folder in last.lost:
        typer.echo(f"Warning: {folder} could not be downloaded then. Do not delete it.")
    if (date.today() - last.day).days >= availability.OFTEN:
        typer.echo("That was a while ago. To repeat it: mediaforge models check")


@models_app.command("check")
def models_check_command() -> None:
    """Ask whether each model can still be downloaded, and is the same. It downloads none."""
    every_one = inventory.every()
    typer.echo("Asking Hugging Face. Nothing is downloaded.")
    answers = availability.check(every_one)
    availability.remember(every_one, answers)
    root = downloads.models_folder()
    says = {
        "there": "can be downloaded",
        "gone": "CANNOT BE DOWNLOADED",
        "changed": "HAS CHANGED",
        "unknown": "not known",
    }
    for model, answer in zip(every_one, answers, strict=True):
        typer.echo(f"{model.folder:29} {says[answer.state]}")
        if answer.why:
            typer.echo(f"  {answer.why}")
        if answer.state in ("gone", "changed"):
            folder = root / model.folder
            here = not downloads.missing((model,), root)
            typer.echo(
                f"  You have it: do not delete it, and keep a copy of {folder}"
                if here
                else "  It is not on this computer either. Look for a new version of mediaforge."
            )
    states = [answer.state for answer in answers]
    if "unknown" in states:
        typer.echo("Some gave no answer. Check the connection, and try again later.")
    if any(state != "there" for state in states):
        raise typer.Exit(1)
    typer.echo(f"All {len(every_one)} can still be downloaded, and are the same.")


@models_app.command("download")
def models_download_command(
    model: Annotated[
        AnyModel,
        typer.Option(
            help=f"To transcribe: {_MODEL_HELP} For cutout: {_CUTOUT_HELP} To speak: {_VOICE_HELP} "
            "To separate songs: demucs."
        ),
    ] = "parakeet",
    speakers: Annotated[
        bool, typer.Option("--speakers", help="Also the ones that tell speakers apart.")
    ] = False,
    voice: VoiceOption = "man",
) -> None:
    """Download the models now, instead of the first time that they are needed.

    Without --model, the ones to transcribe."""
    with _errors():
        if model == "birefnet" or model == "rmbg":
            tools = CutoutTools(model)
            _say_licence(cutout_models.LICENCE_NOTES[model], tools)
            with _progress() as progress:
                tools.download(_stages(Path("Models"), progress))
            typer.echo("The cutout model is ready.")
            return
        if model == "demucs":
            separator = StemTools(model)
            _say_licence(stem_models.LICENCE_NOTES[model], separator)
            with _progress() as progress:
                separator.download(_stages(Path("Models"), progress))
            typer.echo("The model that separates songs is ready.")
            return
        if model == "piper" or model == "kokoro":
            with _progress() as progress:
                VoiceTools(model, voice).download(_stages(Path("Models"), progress))
            typer.echo("The voice is ready.")
            return
        with _progress() as progress:
            SpeechTools(model, tell_apart=speakers).download(_stages(Path("Models"), progress))
        typer.echo("The speech models are ready.")


@models_app.command("remove")
def models_remove_command(
    model: Annotated[
        AnyModel | None, typer.Option(help="Only this one. Without it, all of them.")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask.")] = False,
) -> None:
    """Delete the models to free their space. They are downloaded again when needed."""
    root = downloads.models_folder()
    one = {**models.FOR_TEXT, **cutout_models.FOR_CUTOUT, **stem_models.FOR_STEMS}
    named = {name: (each,) for name, each in one.items()}
    named |= {choice: voice_models.of(choice) for choice in voice_models.FOR_SPEECH}
    every_one = (
        *models.every(),
        *cutout_models.every(),
        *voice_models.every(),
        *stem_models.every(),
    )
    chosen = named[model] if model else every_one
    size = cutout_models.on_disk(chosen, root)
    if not size:
        typer.echo("There are no models to delete on this computer.")
        return
    last = availability.last_check()
    for one in chosen:
        if last and one.folder in last.lost and downloads.on_disk((one,), root):
            typer.echo(f"Warning: on {last.day}, {one.folder} could not be downloaded any more.")
    what = f"the model {model}" if model else "all the models"
    if not yes and not typer.confirm(f"Delete {what} in {root} ({file_size(size)})?"):
        typer.echo("Nothing was deleted.")
        return
    with _errors():
        removed = cutout_models.remove(chosen, root)
    typer.echo(f"Deleted. Space freed: {file_size(removed.freed)}")
    if removed.freed < removed.size:
        rest = file_size(removed.size - removed.freed)
        typer.echo(f"Warning: {rest} are still in use by another copy (hard link) of the files.")


@app.command("archive")
def archive_command(
    videos: Videos,
    transcript: Annotated[
        bool, typer.Option("--transcript", help="Keep what is said as well (slow).")
    ] = False,
    delete: Annotated[
        bool,
        typer.Option(
            "--delete", help="At the end, ask whether to send the originals to the Recycle Bin."
        ),
    ] = False,
    recursive: Recursive = False,
    archive_dir: ArchiveDir = ARCHIVE_DIR,
    overwrite: Annotated[
        bool, typer.Option("--overwrite", help="Archive again what is already archived.")
    ] = False,
) -> None:
    """Keep the essence of heavy videos: a summary, pictures, facts and a fingerprint.

    The fingerprint lets "lookup" recognise the video later, even in another size or quality."""
    tools = SpeechTools()

    def write_transcript(video: Path, folder: Path, report: Stage) -> tuple[Path, Checked]:
        options = Options(data=False)
        done = transcribe(video, folder, options, lambda: tools.load(report), on_stage=report)
        return done.files[0], done.checked

    done: list[Done] = []

    def work(video: Path, progress: Progress) -> list[str]:
        with recorded("archive", video, transcript=transcript) as diary:
            one = archive(
                video,
                archive_dir,
                transcript=write_transcript if transcript else None,
                overwrite=overwrite,
                on_stage=_stages(video, progress),
            )
            diary.append(one.checked)
        done.append(one)
        head = "Archived" if one.new else "Already archived"
        lines = [f"{head}: {one.archived.folder}", *(f"- {found.text}" for found in one.alike)]
        lines += [f"- {remark}" for remark in one.remarks]
        lines += [one.checked.text] if one.checked.text else []
        return [*lines, *(f"Warning: {note}" for note in one.notes)]

    with _errors():
        _warn_unreadable(read_catalog(archive_dir)[1])
        failed = _each(find_videos(videos, deep=recursive), work)
        if delete and done:
            failed += _delete(done)
    if failed or any(one.notes for one in done):
        raise typer.Exit(1)


def _delete(done: list[Done]) -> int:
    for one in done:
        typer.echo(f"- {one.source} ({file_size(one.stamp[0])})")
    total = file_size(sum(one.stamp[0] for one in done))
    if not typer.confirm(f"Send {len(done)} original(s), {total}, to the Recycle Bin?"):
        typer.echo("The originals were kept.")
        return 0
    failed = 0
    for one in done:
        try:
            let_go(one)
            typer.echo(f"In the Recycle Bin: {one.source.name}")
        except MediaError as error:
            failed += 1
            typer.echo(f"Kept {one.source.name}: {error}", err=True)
    return failed


@app.command("lookup")
def lookup_command(
    videos: Videos, recursive: Recursive = False, archive_dir: ArchiveDir = ARCHIVE_DIR
) -> None:
    """Say whether videos are already in the archive, even in another size or quality."""
    with _errors():
        known, unreadable = read_catalog(archive_dir)
        _warn_unreadable(unreadable)
        if not known:
            raise MediaError(f"There are no archived videos in {archive_dir}")

        def work(video: Path, progress: Progress) -> list[str]:
            found = look_up(video, known, on_stage=_stages(video, progress))
            head = f"{video.name}: {'found' if found else 'not in the archive'}"
            return [head, *(f"- {one.text}" for one in found)]

        failed = _each(find_videos(videos, deep=recursive), work)
    if failed:
        raise typer.Exit(1)


def _warn_unreadable(folders: list[Path]) -> None:
    for folder in folders:
        typer.echo(f"Warning: the archive in {folder} cannot be read, so it is skipped.", err=True)


def _stages(video: Path, progress: Progress) -> Stage:
    task = progress.add_task(video.name, total=1.0)

    def show(stage: str, done: float) -> None:
        progress.update(task, description=f"{video.name}: {stage}", completed=done)

    return show


@app.command("ui")
def ui_command(
    video: Annotated[
        Path | None,
        typer.Argument(
            exists=True, dir_okay=False, help="A video, a recording, a picture or a text to open."
        ),
    ] = None,
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port of the local server.")] = 8060,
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
    make: Callable[[Path, Path, Progress], tuple[Path | str, Checked]],
    *,
    deep: bool,
    find: Callable[..., list[Path]] = find_videos,
) -> None:
    """Write one result for each file. ``make`` returns it, and what was checked."""
    made: set[Path] = set()
    incomplete = 0
    tops = [source.resolve() for source in sources if source.is_dir()]

    def work(video: Path, progress: Progress) -> list[str]:
        nonlocal incomplete
        target = video.parent
        if folder is not None:
            # The folders inside are repeated there, so that equal names do not meet.
            top = next((top for top in tops if video.is_relative_to(top)), video.parent)
            target = folder.resolve() / video.parent.relative_to(top)
        target.mkdir(parents=True, exist_ok=True)
        # Two files can share a name and differ in extension: a.mp4 and a.mkv.
        if target / video.stem in made:
            raise MediaError("Another file here has the same name: do it separately.")
        out, checked = make(video, target, progress)
        made.add(target / video.stem)
        incomplete += bool(checked.warnings)
        lines = [f"Written: {out}", *([checked.text] if checked.text else [])]
        return [*lines, *(f"Warning: {warning}" for warning in checked.warnings)]

    with _errors():
        failed = _each(find(sources, deep=deep), work)
    if failed or incomplete:
        raise typer.Exit(1)


def _each(files: list[Path], work: Callable[[Path, Progress], list[str]]) -> int:
    """Work on each file and show what it says. One that fails does not stop the rest."""
    failed = 0
    for file in files:
        try:
            with _progress() as progress:
                lines = work(file, progress)
            for line in lines:
                typer.echo(line)
        except MediaError as error:
            failed += 1
            typer.echo(f"Error in {file.name}: {error}", err=True)
    if failed and len(files) > 1:
        typer.echo(f"{failed} of {len(files)} files failed.", err=True)
    return failed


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


@contextmanager
def _progress() -> Iterator[Progress]:
    with (
        awake(),
        Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            TimeRemainingColumn(),
            console=Console(stderr=True),
            transient=True,
        ) as progress,
    ):
        yield progress
