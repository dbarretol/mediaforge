"""From a song, or a video with music, to its voice and its music, or to each instrument."""

import itertools
import re
import shutil
import tempfile
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, run_ffmpeg
from mediaforge.media.files import INSTRUMENT_ENDINGS, REST_ENDING, STEM_ENDINGS
from mediaforge.media.output import check_output, finished_files
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, Stream, audio_track, probe
from mediaforge.stems.check import check_stems
from mediaforge.stems.engine import CHANNELS, RATE, Engine, Stage
from mediaforge.stems.pieces import Song, count, separated

Format = Literal["wav", "flac", "m4a"]
"""WAV and FLAC lose nothing of the result, and FLAC takes less. M4A takes several times less."""

Parts = Literal["voice", "instruments", "no-voice"]
"""The voice and all the rest, or also each instrument apart. Or only the instruments, if nobody
sings: the model can take a melody for a voice, even for a while."""

NAMES: dict[Parts, tuple[str, ...]] = {
    "voice": tuple(ending.removeprefix("_") for ending in STEM_ENDINGS),
    "instruments": tuple(ending.removeprefix("_") for ending in INSTRUMENT_ENDINGS),
    "no-voice": ("rest", "drums", "bass", "guitar", "piano"),
}
"""In the order of the results. The first one tells which way it was. The music is the sum of the
instruments: whoever adds the files must leave it, or them, out."""
CODECS: dict[Format, tuple[str, ...]] = {
    "wav": ("-c:a", "pcm_s16le"),
    "flac": ("-c:a", "flac", "-sample_fmt", "s16"),
    "m4a": ("-c:a", "aac", "-b:a", "256k"),
}
_KINDS: dict[str, Format] = {".wav": "wav", ".flac": "flac", ".m4a": "m4a"}
_FRAME = 4 * CHANNELS
"""Bytes of a moment of sound while working."""


@dataclass(frozen=True)
class Separated:
    files: list[Path]
    """As in ``NAMES``."""
    notes: list[str]
    checked: Checked


@dataclass(frozen=True)
class Found:
    """The parts of a song, made before."""

    files: list[Path]
    names: list[str]
    """What each file has, as in ``NAMES``."""
    parts: Parts
    kind: Format
    number: int
    modified: float


def outputs(
    path: Path, folder: Path, kind: Format = "wav", number: int = 1, parts: Parts = "voice"
) -> list[Path]:
    ending = f"_{number}" if number > 1 else ""
    return [folder / f"{path.stem}_{name}{ending}.{kind}" for name in NAMES[parts]]


def free_number(path: Path, folder: Path, kind: Format, parts: Parts = "voice") -> int:
    """The first one with all the names free, so that earlier results stay. 1 is without number."""
    return next(
        n
        for n in itertools.count(1)
        if not any(out.exists() for out in outputs(path, folder, kind, n, parts))
    )


def find_results(path: Path, folder: Path) -> list[Found]:
    """What ``separate`` left in ``folder`` for a song, the last one first."""
    first = re.compile(
        rf"{re.escape(path.stem)}({STEM_ENDINGS[0]}|{REST_ENDING})(?:_([2-9]|[1-9]\d+))?"
    )
    found: list[Found] = []
    for file in folder.iterdir() if folder.is_dir() else ():
        name = first.fullmatch(file.stem)
        kind = _KINDS.get(file.suffix)
        if name is None or kind is None:
            continue
        number = int(name[2] or 1)
        way = "no-voice" if name[1] == REST_ENDING else "instruments"
        every = outputs(path, folder, kind, number, way)
        files = [one for one in every if one.is_file()]
        # The first versions made the instruments without the music.
        if set(every if way == "no-voice" else every[2:]) <= set(files):
            parts = way
        elif way == "instruments" and every[1] in files:
            parts, files = "voice", every[:2]
        else:
            continue
        # Any of them can be newer, as the ways share some files.
        modified = max(one.stat().st_mtime for one in files)
        names = [name for name, one in zip(NAMES[way], every, strict=True) if one in files]
        found.append(Found(files, names, parts, kind, number, modified))
    return sorted(found, key=lambda one: (one.modified, one.number), reverse=True)


def separate(
    path: Path,
    folder: Path,
    load: Callable[[], Engine],
    *,
    parts: Parts = "voice",
    kind: Format = "wav",
    track: int = 1,
    overwrite: bool = False,
    keep: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Separated:
    """Write in ``folder`` the parts of a song, as long as the original.

    ``load`` is called once all is checked. With ``keep``, if there are results already the new
    ones get a number."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    number = free_number(path, folder, kind, parts) if keep else 1
    outs = outputs(path, folder, kind, number, parts)
    for out in outs:
        check_output(out, [path], overwrite=overwrite)
    media = probe(path)
    stream = audio_track(media, track)
    notes = _changes(stream, kind)
    with tempfile.TemporaryDirectory(prefix="mediaforge-", ignore_cleanup_errors=True) as place:
        work = Path(place)
        _check_space(media, work, len(outs))
        engine = load()
        stage("Reading", 0)
        raw = work / "song.f32"
        run_ffmpeg(
            [
                *(*LOOK_FURTHER, "-i", str(media.path), "-map", f"0:{stream.index}"),
                # With its gaps, so that the results match the picture of a video.
                *("-af", f"aresample={RATE}:async=1:first_pts=0", "-ac", str(CHANNELS)),
                *("-f", "f32le", str(raw)),
            ],
            on_progress=lambda done: stage("Reading", min(1.0, done / (media.duration or 1))),
            cancel=cancel,
        )
        if raw.stat().st_size < _FRAME:
            raise MediaError(f"The audio of {path.name} is empty.")
        sounds = {name: work / f"{name}.f32" for name in NAMES[parts]}
        peak = _separate(raw, sounds, engine, stage)
        raw.unlink(missing_ok=True)
        gain = min(1.0, 1 / peak) if peak else 1.0
        if gain < 1:
            notes.append(
                f"{'Both' if len(outs) == 2 else 'All'} are {-20 * np.log10(gain):.1f} dB "
                "quieter than in the original, as they would be distorted otherwise."
            )
        with finished_files(outs, overwrite=overwrite) as done:
            for number, (part, out) in enumerate(zip(sounds.values(), outs, strict=True)):
                stage("Writing", number / len(outs))
                sound = ["-f", "f32le", "-ar", str(RATE), "-ac", str(CHANNELS), "-i", str(part)]
                volume = ["-af", f"volume={gain:.8f}:precision=float"] if gain < 1 else []
                run_ffmpeg([*sound, *volume, *CODECS[kind], str(done / out.name)], cancel=cancel)
                part.unlink(missing_ok=True)
            stage("Writing", 1)
    if on_stage is not None:
        on_stage("Checking", 0)
    halves = 0 if parts == "no-voice" else 2
    checked = try_to_check(
        lambda: check_stems(media, stream, outs[:halves], cancel, instruments=outs[halves:])
    )
    return Separated(outs, notes, checked)


def _separate(raw: Path, sounds: dict[str, Path], engine: Engine, stage: Stage) -> float:
    """Write each part in its file, and return the loudest sample."""
    song = Song(raw)
    pieces, peak = count(len(song), engine.length), 0.0
    sums = {
        "instrumental": [part for part in engine.parts if part != "vocals"],
        "rest": ["vocals", "other"],
    }
    made_of = {
        name: [engine.parts.index(part) for part in sums.get(name, [name])] for name in sounds
    }
    stage("Separating", 0)
    with ExitStack() as files:
        writers = {name: files.enter_context(file.open("wb")) for name, file in sounds.items()}
        for number, found in enumerate(separated(song, engine), start=1):
            for name, writer in writers.items():
                sound = found[made_of[name]].sum(axis=0)
                peak = max(peak, float(np.abs(sound).max()))
                writer.write(sound.T.astype(np.float32).tobytes())
            stage("Separating", number / pieces)
    return peak


def _changes(stream: Stream, kind: Format) -> list[str]:
    notes: list[str] = []
    if stream.rate > RATE:
        notes.append(f"The results are at {RATE} Hz, and the original at {stream.rate} Hz.")
    if stream.bits > 16 and kind != "m4a":
        notes.append(f"The results have 16 bits, and the original {stream.bits}.")
    if stream.channels > CHANNELS:
        notes.append(f"The {stream.channels} channels of the original were joined in stereo.")
    if kind == "m4a":
        notes.append("M4A loses a little quality, to take less. WAV and FLAC do not.")
    return notes


def _check_space(media: Media, work: Path, parts: int) -> None:
    """The song, its parts and some more, while working."""
    needed = int(media.duration * RATE * _FRAME * (parts + 1.5))
    if shutil.disk_usage(work).free < needed:
        raise MediaError(
            f"There is not enough free space to work: {needed / 1e9:.1f} GB are needed in {work}."
        )
