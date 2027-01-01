"""From a song, or a video with music, to its voice and its music."""

import itertools
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, run_ffmpeg
from mediaforge.media.files import STEM_ENDINGS
from mediaforge.media.output import check_output, finished_files
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, Stream, audio_track, probe
from mediaforge.stems.check import check_stems
from mediaforge.stems.engine import CHANNELS, RATE, Engine, Stage
from mediaforge.stems.pieces import Song, count, separated

Format = Literal["wav", "flac", "m4a"]
"""WAV and FLAC lose nothing of the result, and FLAC takes less. M4A takes several times less."""

NAMES = tuple(ending.removeprefix("_") for ending in STEM_ENDINGS)
_CODECS: dict[Format, tuple[str, ...]] = {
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
    """The voice is the first."""
    notes: list[str]
    checked: Checked


@dataclass(frozen=True)
class Found:
    """The voice and the music of a song, made before."""

    files: list[Path]
    kind: Format
    number: int
    modified: float


def outputs(path: Path, folder: Path, kind: Format = "wav", number: int = 1) -> list[Path]:
    ending = f"_{number}" if number > 1 else ""
    return [folder / f"{path.stem}_{name}{ending}.{kind}" for name in NAMES]


def free_number(path: Path, folder: Path, kind: Format) -> int:
    """The first one with both names free, so that earlier results stay. 1 is without number."""
    return next(
        n
        for n in itertools.count(1)
        if not any(out.exists() for out in outputs(path, folder, kind, n))
    )


def find_results(path: Path, folder: Path) -> list[Found]:
    """What ``separate`` left in ``folder`` for a song, the last one first."""
    voice = re.compile(rf"{re.escape(path.stem)}_{NAMES[0]}(?:_([2-9]|[1-9]\d+))?")
    found: list[Found] = []
    for file in folder.iterdir() if folder.is_dir() else ():
        name = voice.fullmatch(file.stem)
        kind = _KINDS.get(file.suffix)
        if name is None or kind is None:
            continue
        number = int(name[1] or 1)
        files = outputs(path, folder, kind, number)
        if all(one.is_file() for one in files):
            found.append(Found(files, kind, number, files[0].stat().st_mtime))
    return sorted(found, key=lambda one: (one.modified, one.number), reverse=True)


def separate(
    path: Path,
    folder: Path,
    load: Callable[[], Engine],
    *,
    kind: Format = "wav",
    track: int = 1,
    overwrite: bool = False,
    keep: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Separated:
    """Write in ``folder`` the voice and the music of a song, as long as the original.

    ``load`` is called once all is checked. With ``keep``, if there are results already the new
    ones get a number."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    outs = outputs(path, folder, kind, free_number(path, folder, kind) if keep else 1)
    for out in outs:
        check_output(out, [path], overwrite=overwrite)
    media = probe(path)
    stream = audio_track(media, track)
    notes = _changes(stream, kind)
    with tempfile.TemporaryDirectory(prefix="mediaforge-", ignore_cleanup_errors=True) as place:
        work = Path(place)
        _check_space(media, work)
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
        parts = [work / f"{name}.f32" for name in NAMES]
        peak = _separate(raw, parts, engine, stage)
        raw.unlink(missing_ok=True)
        gain = min(1.0, 1 / peak) if peak else 1.0
        if gain < 1:
            notes.append(
                f"Both are {-20 * np.log10(gain):.1f} dB quieter than in the original, "
                "as they would be distorted otherwise."
            )
        with finished_files(outs, overwrite=overwrite) as done:
            for number, (part, out) in enumerate(zip(parts, outs, strict=True)):
                stage("Writing", number / len(outs))
                sound = ["-f", "f32le", "-ar", str(RATE), "-ac", str(CHANNELS), "-i", str(part)]
                volume = ["-af", f"volume={gain:.8f}:precision=float"] if gain < 1 else []
                run_ffmpeg([*sound, *volume, *_CODECS[kind], str(done / out.name)], cancel=cancel)
                part.unlink(missing_ok=True)
            stage("Writing", 1)
    if on_stage is not None:
        on_stage("Checking", 0)
    return Separated(outs, notes, try_to_check(lambda: check_stems(media, stream, outs, cancel)))


def _separate(raw: Path, parts: list[Path], engine: Engine, stage: Stage) -> float:
    """Write the voice and the rest, and return the loudest sample."""
    song = Song(raw)
    pieces, peak = count(len(song), engine.length), 0.0
    voice = engine.parts.index("vocals")
    stage("Separating", 0)
    with parts[0].open("wb") as vocals, parts[1].open("wb") as music:
        for number, found in enumerate(separated(song, engine), start=1):
            rest = np.delete(found, voice, axis=0).sum(axis=0)
            for sound, file in ((found[voice], vocals), (rest, music)):
                peak = max(peak, float(np.abs(sound).max()))
                file.write(sound.T.astype(np.float32).tobytes())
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


def _check_space(media: Media, work: Path) -> None:
    """The song, its two parts and some more, while working."""
    needed = int(media.duration * RATE * _FRAME * 3.5)
    if shutil.disk_usage(work).free < needed:
        raise MediaError(
            f"There is not enough free space to work: {needed / 1e9:.1f} GB are needed in {work}."
        )
