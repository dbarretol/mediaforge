"""A conversation between the two voices. Each turn is made apart, and all of them are joined."""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge.errors import MediaError
from mediaforge.speak.engine import Engine, Sound
from mediaforge.speak.models import Choice, Voice
from mediaforge.speak.run import Format, Prepared, Spoken, stages, write_speech
from mediaforge.speak.sound import levelled, trimmed
from mediaforge.speak.text import paragraphs, to_say
from mediaforge.speak.tools import Stage

PAUSE = 0.5
"""Seconds between two turns. With 0.8, who listened noticed a slight delay."""
MOST_PAUSE = 2.0

# A number, or a name of up to three words. Neither 8:30 nor https:// starts a turn.
_LABEL = re.compile(r"\s*(\d+|[^\W\d_][\w.'-]*(?: [\w.'-]+){0,2})\s*:(?![\d/])(.*)")
_NUMBERS = {"1", "2"}


@dataclass(frozen=True, kw_only=True)
class Dialogue(Prepared):
    """Each paragraph is a turn."""

    voices: list[Voice]
    """Who says each turn."""
    speakers: dict[str, Voice]
    """In the order in which they speak."""

    @property
    def guessed(self) -> bool:
        """A number says which voice it is, and a name does not."""
        return not self.speakers.keys() <= _NUMBERS


def prepare_dialogue(
    text: str,
    pronunciations: Mapping[str, str],
    *,
    woman: str | None = None,
    pause: float = PAUSE,
) -> Dialogue:
    """``woman`` is who has her voice. Without it, 2 or the second one to speak."""
    turns = _turns(text)
    names = list(dict.fromkeys(name for name, _ in turns))
    if len(names) > 2:
        raise MediaError(
            f"There are two voices, and {len(names)} speakers in the script: {', '.join(names)}. "
            "If one of them is not a speaker, put its line at the end of the one before."
        )
    hers = _find(woman, names) if woman is not None else _second(names)
    speakers: dict[str, Voice] = {name: "woman" if name == hers else "man" for name in names}
    written = [said for _, said in turns]
    return Dialogue(
        written,
        [to_say(one, pronunciations) for one in written],
        pause,
        voices=[speakers[name] for name, _ in turns],
        speakers=speakers,
    )


def _second(names: list[str]) -> str | None:
    if set(names) <= _NUMBERS:
        return "2"
    return names[1] if len(names) > 1 else None


def _find(woman: str, names: list[str]) -> str:
    for name in names:
        if name.casefold() == woman.strip().casefold():
            return name
    raise MediaError(f"“{woman}” does not speak in the script. Who speaks: {', '.join(names)}.")


def _turns(text: str) -> list[tuple[str, str]]:
    """Who says what. A line without a name goes on with the turn before."""
    turns: list[tuple[str, list[str]]] = []
    names: dict[str, str] = {}
    for line in text.splitlines():
        if label := _LABEL.fullmatch(line):
            # “ANA” and “Ana” are the same person.
            name = names.setdefault(label[1].casefold(), label[1])
            turns.append((name, [label[2]]))
        elif turns:
            turns[-1][1].append(line)
        elif line.strip():
            raise MediaError(
                "The script does not say who starts. Begin each turn with 1: or 2:, or with a "
                "name, such as “Ana: Hola.”"
            )
    whole = ((name, " ".join(paragraphs("\n".join(lines)))) for name, lines in turns)
    found = [(name, said) for name, said in whole if said]
    if not found:
        raise MediaError("There is nothing to read aloud: the script is empty.")
    return found


def dialogue_name(name: str, model: Choice, kind: Format = "wav") -> str:
    return f"{name}_dialogue_{model}.{kind}"


def speak_dialogue(
    source: Path,
    folder: Path,
    dialogue: Dialogue,
    load: Callable[[], Mapping[Voice, Engine]],
    *,
    model: Choice,
    kind: Format = "wav",
    listen: Callable[[Path], str] | None = None,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Spoken:
    """Write in ``folder`` the conversation of a script, which ``dialogue`` already has read."""
    stage = stages(on_stage, cancel)

    def start() -> tuple[int, Iterator[Sound]]:
        engines = load()
        rates = {engine.rate for engine in engines.values()}
        if len(rates) != 1:
            raise ValueError(f"The voices cannot be joined: {rates} samples per second")
        return rates.pop(), _sounds(engines, dialogue, stage)

    done = write_speech(
        folder / dialogue_name(source.stem, model, kind),
        [source],
        dialogue,
        start,
        kind=kind,
        listen=listen,
        overwrite=overwrite,
        stage=stage,
        cancel=cancel,
    )
    if dialogue.guessed:
        who = ", ".join(f"{name} is the {voice}" for name, voice in dialogue.speakers.items())
        done.notes.insert(0, f"{who}. To change it, say who is the woman, with --woman NAME.")
    return done


def _sounds(engines: Mapping[Voice, Engine], dialogue: Dialogue, stage: Stage) -> Iterator[Sound]:
    sizes = [len(one) for one in dialogue.said]
    stage("Speaking", 0)
    for number, (voice, said) in enumerate(zip(dialogue.voices, dialogue.said, strict=True)):
        engine, pieces = engines[voice], []
        for sound, part in engine.say(said):
            pieces.append(sound)
            stage("Speaking", 0.9 * (sum(sizes[:number]) + part * sizes[number]) / sum(sizes))
        if number:
            yield np.zeros(int(dialogue.pause * engine.rate), np.float32)
        if pieces:
            # The whole turn at once, so that its sentences stay as loud among them.
            yield levelled(trimmed(np.concatenate(pieces), engine.rate), engine.rate)
