"""A conversation between the two voices. Each turn is made apart, and all of them are joined."""

import re
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge.errors import MediaError
from mediaforge.speak.engine import Engine, Sound
from mediaforge.speak.models import Choice, Voice
from mediaforge.speak.run import Format, Prepared, Spoken, free, stages, write_speech
from mediaforge.speak.sound import levelled, trimmed
from mediaforge.speak.text import paragraphs, to_say
from mediaforge.speak.tools import Stage

PAUSE = 0.5
"""Seconds between two turns. With 0.8, who listened noticed a slight delay."""
MOST_PAUSE = 2.0

# === Ana ===, which nobody says by mistake.
_HEADING = re.compile(r"\s*={3,}\s*([^=\s](?:[^=]*[^=\s])?)\s*={3,}(.*)")
# The short way. A number, or a name of up to three words. Neither 8:30 nor https:// starts a turn.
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
            "If one of them is not a speaker, write the names as === Ana ===, above each turn."
        )
    hers = _find(woman, names) if woman is not None else _second(names)
    speakers: dict[str, Voice] = {name: "woman" if name == hers else "man" for name in names}
    said: list[tuple[Voice, str]] = [(speakers[name], text) for name, text in turns]
    return replace(from_turns(said, pronunciations, pause), speakers=speakers)


def from_turns(
    turns: Iterable[tuple[Voice, str]], pronunciations: Mapping[str, str], pause: float = PAUSE
) -> Dialogue:
    """Without names. A turn that says nothing is left out."""
    whole: list[tuple[Voice, str]] = [(voice, " ".join(paragraphs(text))) for voice, text in turns]
    whole = [turn for turn in whole if turn[1]]
    written = [text for _, text in whole]
    return Dialogue(
        written,
        [to_say(one, pronunciations) for one in written],
        pause,
        voices=[voice for voice, _ in whole],
        speakers={},
    )


class Kept:
    """The turns made last, in memory, so that changing one does not make all of them again."""

    def __init__(self, most: int = 25_000_000) -> None:
        self._most = most  # samples: 100 MB, or some 17 minutes
        self._turns: OrderedDict[tuple[Choice, Voice, str], tuple[int, Sound]] = OrderedDict()

    def get(self, model: Choice, voice: Voice, said: str) -> tuple[int, Sound] | None:
        found = self._turns.get((model, voice, said))
        if found:
            self._turns.move_to_end((model, voice, said))
        return found

    def put(self, model: Choice, voice: Voice, said: str, rate: int, sound: Sound) -> None:
        self._turns[model, voice, said] = rate, sound
        while sum(len(one) for _, one in self._turns.values()) > self._most:
            self._turns.popitem(last=False)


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
    """Who says what. A line without a name goes on with the turn before.

    With one heading, only headings count: “Lo siguiente: pan” is then something that is said."""
    lines = text.splitlines()
    way = _HEADING if any(map(_HEADING.fullmatch, lines)) else _LABEL
    turns: list[tuple[str, list[str]]] = []
    names: dict[str, str] = {}
    for line in lines:
        if label := way.fullmatch(line):
            # “ANA” and “Ana” are the same person.
            name = names.setdefault(label[1].casefold(), label[1])
            turns.append((name, [label[2]]))
        elif turns:
            turns[-1][1].append(line)
        elif line.strip():
            raise MediaError(
                "The script does not say who starts. Write who speaks above each turn, such as "
                "=== Ana ===, or === 1 === for the man and === 2 === for the woman."
            )
    whole = ((name, " ".join(paragraphs("\n".join(parts)))) for name, parts in turns)
    found = [(name, said) for name, said in whole if said]
    if not found:
        raise MediaError("There is nothing to read aloud: the script is empty.")
    return found


def dialogue_name(name: str, model: Choice, kind: Format = "wav", number: int = 1) -> str:
    """A conversation that is not in a file has no name of its own."""
    start, ending = f"{name}_" if name else "", f"_{number}" if number > 1 else ""
    return f"{start}dialogue_{model}{ending}.{kind}"


def speak_dialogue(
    source: Path | None,
    folder: Path,
    dialogue: Dialogue,
    load: Callable[[], Mapping[Voice, Engine]],
    *,
    model: Choice,
    kind: Format = "wav",
    listen: Callable[[Path], str] | None = None,
    kept: Kept | None = None,
    numbered: bool = False,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Spoken:
    """Write ``dialogue`` in ``folder``. ``source`` is the script, if it comes from a file.

    The turns that are in ``kept`` are not made again. With ``numbered``, a result that is already
    there stays, and the new one gets a number."""
    stage = stages(on_stage, cancel)
    name = source.stem if source else ""

    def named(number: int) -> str:
        return dialogue_name(name, model, kind, number)

    def start() -> tuple[int, Iterator[Sound]]:
        engines = load()
        rates = {engine.rate for engine in engines.values()}
        if len(rates) != 1:
            raise ValueError(f"The voices cannot be joined: {rates} samples per second")
        return rates.pop(), _sounds(engines, dialogue, stage, model, kept)

    done = write_speech(
        free(folder, named) if numbered and not overwrite else folder / named(1),
        [source] if source else [],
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


def say_turn(engine: Engine, said: str, report: Callable[[float], None] = lambda _: None) -> Sound:
    """One turn, without silence around it and as loud as the others.

    All of it at once, so that its sentences stay as loud among them."""
    pieces: list[Sound] = []
    for sound, part in engine.say(said):
        pieces.append(sound)
        report(part)
    whole = np.concatenate(pieces) if pieces else np.zeros(0, np.float32)
    return levelled(trimmed(whole, engine.rate), engine.rate)


def _sounds(
    engines: Mapping[Voice, Engine],
    dialogue: Dialogue,
    stage: Stage,
    model: Choice,
    kept: Kept | None,
) -> Iterator[Sound]:
    sizes = [len(one) for one in dialogue.said]
    stage("Speaking", 0)
    for number, (voice, said) in enumerate(zip(dialogue.voices, dialogue.said, strict=True)):
        engine, before, size = engines[voice], sum(sizes[:number]), sizes[number]

        def report(part: float, before: int = before, size: int = size) -> None:
            stage("Speaking", 0.9 * (before + part * size) / sum(sizes))

        found = kept.get(model, voice, said) if kept else None
        sound = found[1] if found else say_turn(engine, said, report)
        report(1)
        if kept and not found:
            kept.put(model, voice, said, engine.rate, sound)
        if number:
            yield np.zeros(int(dialogue.pause * engine.rate), np.float32)
        yield sound
