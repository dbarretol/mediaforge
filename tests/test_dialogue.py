"""A conversation with two pretend voices."""

import json
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from mediaforge import cli
from mediaforge.errors import MediaError
from mediaforge.history import history_file
from mediaforge.speak.dialogue import Kept, prepare_dialogue
from mediaforge.speak.engine import Sound
from mediaforge.speak.models import Voice
from mediaforge.speak.sound import levelled
from mediaforge.speak.text import words
from mediaforge.speak.tools import VoiceTools

SCRIPT = "1: Hola, ¿cómo va todo por allá?\n2: Muy bien, gracias.\n1: Sí.\n"
RATE = 8000


class Pretend:
    """A tone for each word, with silence around the whole."""

    name = "Pretend"

    def __init__(self, loud: float, rate: int = RATE) -> None:
        self.loud, self.rate = loud, rate
        self.said: list[str] = []

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        self.said.append(paragraph)
        quiet = np.zeros(self.rate, np.float32)
        time = np.arange(len(words(paragraph)) * self.rate // 3) / self.rate
        yield quiet, 0.0
        yield (self.loud * np.sin(time * 2764)).astype(np.float32), 0.5
        yield quiet, 1.0


@pytest.fixture
def voices(monkeypatch: pytest.MonkeyPatch) -> dict[Voice, Pretend]:
    both: dict[Voice, Pretend] = {"man": Pretend(0.05), "woman": Pretend(0.8)}
    monkeypatch.setattr(VoiceTools, "_open", lambda self, *_: both[self.voice])
    return both


def run(*given: object, answer: str = ""):
    return CliRunner().invoke(cli.app, ["dialogue", *map(str, given)], input=answer)


def script(folder: Path, text: str = SCRIPT) -> Path:
    file = folder / "chat.txt"
    file.write_text(text, encoding="utf-8")
    return file


def sound_of(file: Path) -> Sound:
    with wave.open(str(file)) as sound:
        assert sound.getframerate() == RATE
        raw = sound.readframes(sound.getnframes())
    return (np.frombuffer(raw, "<i2") / 32767).astype(np.float32)


def test_a_number_says_which_voice() -> None:
    talk = prepare_dialogue("2: Hola\n1:Son las 3\n\n2: Bien.", {})
    assert talk.voices == ["woman", "man", "woman"]
    assert talk.written == ["Hola.", "Son las 3.", "Bien."]
    assert talk.said[1] == "Son las tres."
    assert not talk.guessed


def test_with_names_the_second_one_is_the_woman_unless_told() -> None:
    text = "Luis Pérez: Hola.\nAna: Hola.\nLUIS PÉREZ: Adiós."
    assert prepare_dialogue(text, {}).voices == ["man", "woman", "man"]
    talk = prepare_dialogue(text, {}, woman="luis pérez")
    assert talk.speakers == {"Luis Pérez": "woman", "Ana": "man"}
    assert talk.guessed
    with pytest.raises(MediaError, match="Luis Pérez, Ana"):
        prepare_dialogue(text, {}, woman="Eva")


def test_a_line_without_a_name_goes_on_with_the_turn() -> None:
    text = "1: Salimos\na las\n8:30 de la mañana\n\nhttps://a.b es la página\n2:\nVale\n1:\n"
    talk = prepare_dialogue(text, {})
    assert talk.written == ["Salimos a las 8:30 de la mañana. https://a.b es la página.", "Vale."]


def test_with_headings_a_colon_is_only_something_that_is_said() -> None:
    text = (
        "===Luis====\nLuis: entonces enumero:\nlo siguiente: huevos, pan.\n\n"
        "=== María del Mar Ruiz ===\nVale.\n=== luis === Adiós."
    )
    talk = prepare_dialogue(text, {})
    assert talk.speakers == {"Luis": "man", "María del Mar Ruiz": "woman"}
    assert talk.written[0] == "Luis: entonces enumero: lo siguiente: huevos, pan."
    assert talk.voices == ["man", "woman", "man"]
    assert prepare_dialogue("=== 2 ===\nHola.", {}).voices == ["woman"]
    # In the short way, only the start of a line counts.
    assert prepare_dialogue("Luis: enumero lo siguiente: pan", {}).written == [
        "enumero lo siguiente: pan."
    ]


def test_the_last_turns_are_kept_until_there_is_no_room() -> None:
    kept, sound = Kept(most=250), np.ones(100, np.float32)
    for said in ("a", "b"):
        kept.put("piper", "man", said, RATE, sound)
    assert kept.get("piper", "man", "a") and not kept.get("piper", "woman", "a")
    kept.put("piper", "man", "c", RATE, sound)
    assert kept.get("piper", "man", "a") and not kept.get("piper", "man", "b")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("Hola.\n1: Hola.", "who starts"),
        ("Ana: Hola.\nLuis: Hola.\nNota: se ríen.", "Ana, Luis, Nota"),
        ("1:\n2: …\n", "empty"),
        ("", "empty"),
    ],
)
def test_a_script_that_is_not_right_says_why(text: str, why: str) -> None:
    with pytest.raises(MediaError, match=why):
        prepare_dialogue(text, {})


def test_the_turns_are_joined_and_equally_loud(
    tmp_path: Path, voices: dict[Voice, Pretend]
) -> None:
    result = run(script(tmp_path), "--pause", 1)
    assert result.exit_code == 0, result.output
    assert len(voices["man"].said) == 2 and len(voices["woman"].said) == 1
    sound = sound_of(tmp_path / "chat_dialogue_piper.wav")
    # Ten words, two pauses, and the silence around each turn is gone but for a margin.
    assert len(sound) / RATE == pytest.approx(10 / 3 + 2, abs=0.2)
    man, woman = sound[: RATE * 2], sound[int(RATE * 3.15) : int(RATE * 4.05)]
    assert np.abs(man).max() == pytest.approx(np.abs(woman).max(), rel=0.02)
    assert "Ana" not in result.output and "--woman" not in result.output


def test_who_has_each_voice_is_said_but_not_kept(
    tmp_path: Path, voices: dict[Voice, Pretend]
) -> None:
    source = script(tmp_path, "Ana: Un secreto.\nLuis: Cuéntame.")
    result = run(source)
    assert "Ana is the man, Luis is the woman" in result.output
    assert "Luis is the man" in run(source, "--woman", "ana", "--overwrite").output.replace(
        "\n", " "
    )
    failed = run(script(tmp_path, "Ana: Un secreto.\nLuis: Sí.\nEva: No."), "--overwrite")
    assert failed.exit_code == 1 and "3 speakers" in failed.output
    kept = history_file().read_text(encoding="utf-8")
    assert json.loads(kept.splitlines()[-1])["tool"] == "dialogue"
    assert not any(word in kept for word in ("Ana", "Luis", "secreto"))


def test_a_long_one_is_asked_about(tmp_path: Path, voices: dict[Voice, Pretend]) -> None:
    result = run(script(tmp_path, SCRIPT + "2: " + "palabra " * 500), answer="n\n")
    assert "chat.txt is long" in result.output and "Nothing was written" in result.output
    assert not list(tmp_path.glob("*.wav"))


def test_the_pauses_count_in_how_long_it_takes() -> None:
    short, long = (prepare_dialogue(SCRIPT, {}, pause=pause).seconds for pause in (0, 2))
    assert long - short == pytest.approx(4)


def test_many_pauses_are_not_taken_for_a_slow_voice(
    tmp_path: Path, voices: dict[Voice, Pretend]
) -> None:
    result = run(script(tmp_path, "1: Sí, claro.\n2: No, gracias.\n" * 10), "--pause", 2)
    assert result.exit_code == 0 and "Warning" not in result.output, result.output


def test_two_voices_that_cannot_be_joined_leave_nothing(
    tmp_path: Path, voices: dict[Voice, Pretend]
) -> None:
    voices["woman"].rate = 16_000
    assert run(script(tmp_path)).exit_code != 0
    assert [file.name for file in tmp_path.iterdir()] == ["chat.txt"]


def test_making_it_louder_never_breaks_the_sound() -> None:
    click = np.zeros(RATE, np.float32)
    click[::400] = 0.5
    assert np.abs(levelled(click, RATE)).max() <= 0.98
    silence = np.zeros(RATE, np.float32)
    assert levelled(silence, RATE) is silence
