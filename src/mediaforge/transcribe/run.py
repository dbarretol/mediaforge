"""From a file to its transcript."""

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, Stream, probe
from mediaforge.times import format_time
from mediaforge.transcribe.check import check_transcript
from mediaforge.transcribe.speakers import assign
from mediaforge.transcribe.transcript import (
    check_not_corrected,
    files_of,
    from_words,
    write_transcript,
)
from mediaforge.transcribe.words import RATE, Engine, Sound, SpeakerFinder, SpeechFinder, Word

Stage = Callable[[str, float], None]
"""Called with what is being done, and the part of it done, from 0 to 1."""


@dataclass(frozen=True)
class Tools:
    engine: Engine
    speakers: SpeakerFinder | None = None
    voice: SpeechFinder | None = None
    """Looks for speech again, to notice what the engine left out."""


@dataclass(frozen=True)
class Options:
    track: int = 1
    subtitles: bool = False
    data: bool = True
    """Whether to write the times of the words too, to correct the transcript later."""


@dataclass(frozen=True)
class Transcribed:
    files: list[Path]
    """The Markdown is the first."""
    checked: Checked


def outputs(path: Path, folder: Path, options: Options) -> list[Path]:
    files = files_of(path, folder)
    outs = [files.markdown]
    if options.subtitles:  # players find it by themselves when it is named like the video
        outs.append(files.subtitles)
    if options.data:
        outs.append(files.data)
    return outs


def transcribe(
    path: Path,
    folder: Path,
    options: Options,
    load: Callable[[], Tools],
    *,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Transcribed:
    """Write the transcript and what else ``options`` asks for, and check it.

    ``load`` is called once all is checked."""
    report = on_stage or (lambda stage, done: None)
    outs = outputs(path, folder, options)
    for out in outs:
        check_output(out, [path], overwrite=overwrite)
    files = files_of(path, folder)
    check_not_corrected(files)
    media = probe(path)
    stream = _track(media, options.track)
    tools = load()

    sound = read_sound(media, stream, report, cancel)
    length = len(sound) / RATE
    words: list[Word] = []
    report("Transcribing", 0)
    for word in tools.engine.words(sound):
        if cancel is not None and cancel.is_set():
            raise Cancelled
        words.append(word)
        report("Transcribing", min(1.0, word.end / length))
    if not words:
        if tools.voice is not None and any(True for _ in tools.voice.speech(sound)):
            raise MediaError(
                f"There seems to be speech in {path.name}, but the model wrote nothing. "
                "Listen to it, and try the other model."
            )
        raise MediaError(f"No speech was found in {path.name}.")
    if tools.speakers is not None:
        report("Finding speakers", 0)
        turns = tools.speakers.turns(
            sound, on_progress=lambda done: report("Finding speakers", done), cancel=cancel
        )
        words = assign(words, turns)

    facts = [("File", path.name), ("Length", format_time(media.duration).partition(".")[0])]
    if len(media.of_kind("audio")) > 1:
        facts.append(("Audio track", str(options.track)))
    if people := {word.speaker for word in words if word.speaker}:
        facts.append(("Speakers", f"{len(people)}, told apart by voice: there can be mistakes"))
    facts.append(("Made with", tools.engine.name))
    made = from_words(path.stem, facts, words, tools.engine.caution, subtitles=options.subtitles)
    if not options.data:
        with finished_file(outs[0], overwrite=overwrite) as work:
            work.write_text(made.markdown(), encoding="utf-8", newline="\n")
    else:
        check_not_corrected(files)  # it can take an hour, and someone may have corrected it
        outs = write_transcript(files, made, overwrite=overwrite)
    report("Checking", 0)
    speech = None if tools.voice is None else tools.voice.speech(sound)
    return Transcribed(
        outs,
        try_to_check(lambda: check_transcript(media, stream, length, words, speech, outs, cancel)),
    )


def read_sound(media: Media, stream: Stream, report: Stage, cancel: Event | None = None) -> Sound:
    """The whole track, with its gaps, so that the times match those of the file."""
    with tempfile.TemporaryDirectory(prefix="mediaforge-") as folder:
        raw = Path(folder) / "sound.f32"
        args = ["-i", str(media.path), "-map", f"0:{stream.index}"]
        args += ["-af", f"aresample={RATE}:async=1:first_pts=0", "-ac", "1"]
        report("Reading", 0)
        run_ffmpeg(
            [*args, "-f", "f32le", str(raw)],
            on_progress=lambda done: report("Reading", min(1.0, done / (media.duration or 1))),
            cancel=cancel,
        )
        sound = np.fromfile(raw, dtype=np.float32)
    if not len(sound):
        raise MediaError(f"The audio of {media.path.name} is empty.")
    return sound


def hear(path: Path, load: Callable[[], Tools], report: Stage, cancel: Event | None = None) -> str:
    """Only the words, for a tool that wants to check a speech that it wrote."""
    engine, media = load().engine, probe(path)
    sound = read_sound(media, _track(media, 1), report, cancel)
    report("Listening to the result", 0)
    return " ".join(word.text for word in engine.words(sound))


def _track(media: Media, number: int) -> Stream:
    tracks = media.of_kind("audio")
    if not tracks:
        raise MediaError(f"{media.path.name} has no audio.")
    if number > len(tracks):
        raise MediaError(f"{media.path.name} has {len(tracks)} audio track(s), not {number}.")
    return tracks[number - 1]
