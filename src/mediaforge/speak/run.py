"""From a text to its speech."""

import tempfile
import wave
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.speak.check import check_speech, not_heard
from mediaforge.speak.engine import Engine, Sound
from mediaforge.speak.models import Choice
from mediaforge.speak.text import paragraphs, read_text, to_say, words
from mediaforge.speak.tools import Stage
from mediaforge.times import format_time

Format = Literal["wav", "m4a"]
"""How the result is written. WAV keeps everything, and M4A takes several times less."""

LONGEST = 120.0
"""Seconds. What was tried until now: longer ones may work, but nobody has listened to them."""
_SPEED = 3.1
"""Words for each second, as both voices said them in the tests."""
_PAUSE = 0.6
"""Seconds between paragraphs."""


@dataclass(frozen=True)
class Spoken:
    file: Path
    notes: list[str]
    checked: Checked


def output_name(source: Path | str, model: Choice, kind: Format = "wav") -> str:
    """A text that is not in a file has no name of its own."""
    start = f"{source.stem}_" if isinstance(source, Path) else ""
    return f"{start}speech_{model}.{kind}"


def expected_length(said: list[str]) -> float:
    """Seconds that the paragraphs will take, more or less."""
    return sum(len(words(one)) for one in said) / _SPEED + _PAUSE * (len(said) - 1)


def speak(
    source: Path | str,
    folder: Path,
    load: Callable[[], Engine],
    *,
    model: Choice,
    kind: Format = "wav",
    pronunciations: Mapping[str, str] | None = None,
    listen: Callable[[Path], str] | None = None,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Spoken:
    """Write in ``folder`` the speech of a file with text, or of the text itself.

    ``model`` is the one that ``load`` gives, for the name. ``listen`` writes down what it hears
    in the result, to find what is missing."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    out = folder / output_name(source, model, kind)
    check_output(out, [source] if isinstance(source, Path) else [], overwrite=overwrite)
    text = read_text(source) if isinstance(source, Path) else source
    written = paragraphs(text)
    if not written:
        raise MediaError("There is nothing to read aloud: the text is empty.")
    said = [to_say(one, pronunciations or {}) for one in written]
    length = expected_length(said)
    if length > LONGEST:
        raise MediaError(
            f"This text would take about {_clock(length)}, and the most for now is "
            f"{_clock(LONGEST)}, some {round(LONGEST * _SPEED, -1):.0f} words. "
            "Make it shorter, or divide it into several."
        )
    stage("Loading the voice", 0)
    engine = load()

    with tempfile.TemporaryDirectory(prefix="mediaforge-") as temporary:
        work = Path(temporary)
        with finished_file(out, overwrite=overwrite) as part:
            whole = part if kind == "wav" else work / "speech.wav"
            seconds = _write(whole, engine.rate, _sounds(engine, said, stage))
            if kind == "m4a":
                stage("Writing", 0.9)
                args = ["-i", str(whole), "-c:a", "aac", "-b:a", "128k", str(part)]
                run_ffmpeg(args, cancel=cancel)
        stage("Checking", 0.95)
        checked = try_to_check(lambda: check_speech(out, "\n\n".join(written), work))

    notes: list[str] = []
    if seconds > LONGEST:
        notes.append(f"It takes {_clock(seconds)}, a little more than expected. Nothing was cut.")
    if "$" in text.replace("US$", ""):
        notes.append("“$” is read as “dólares”. For another currency, write its name.")
    if listen is not None:
        lost = not_heard("\n\n".join(written), listen(out))
        if lost:
            # The warning is kept in the history, which must not have any of the text.
            checked.warnings.append(
                f"{len(lost)} part(s) of the text were not heard in the result. Listen to it."
            )
            notes += [f"Not heard: “{one}”" for one in lost]
        else:
            checked.facts.append("all of the text was heard")
    return Spoken(out, notes, checked)


def _sounds(engine: Engine, said: list[str], stage: Stage) -> Iterator[Sound]:
    sizes = [len(one) for one in said]
    stage("Speaking", 0)
    for number, paragraph in enumerate(said):
        before = sum(sizes[:number])
        for sound, part in engine.say(paragraph):
            yield sound
            stage("Speaking", 0.9 * (before + part * sizes[number]) / sum(sizes))
        if number < len(said) - 1:
            yield np.zeros(int(_PAUSE * engine.rate), np.float32)


def _write(file: Path, rate: int, sounds: Iterator[Sound]) -> float:
    """Write each piece as it comes, so that a long speech does not fill the memory."""
    samples = 0
    with wave.open(str(file), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(rate)
        for sound in sounds:
            target.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
            samples += len(sound)
    return samples / rate


def _clock(seconds: float) -> str:
    return format_time(seconds).partition(".")[0].removeprefix("00:")
