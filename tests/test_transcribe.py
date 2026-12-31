"""Transcripts, with a pretend engine: the real models are too big for the tests."""

import hashlib
import io
import math
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest
import transcribe_cpp
from onnx_asr.adapters import TimestampedSegmentResult
from typer.testing import CliRunner

import samples
from mediaforge import cli, downloads
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.files import find_recordings
from mediaforge.media.probe import probe
from mediaforge.transcribe import cohere, models
from mediaforge.transcribe.cohere import Cohere, blocks, lost
from mediaforge.transcribe.parakeet import Parakeet, common_words, join_tokens, slipped
from mediaforge.transcribe.run import Options, Tools, read_sound, transcribe
from mediaforge.transcribe.speakers import assign
from mediaforge.transcribe.text import markdown, paragraphs, srt
from mediaforge.transcribe.tools import SpeechTools
from mediaforge.transcribe.words import RATE, Sound, Turn, Word


def said(
    text: str, *, start: float = 0, each: float = 0.5, confidence: float | None = 1
) -> list[Word]:
    return [
        Word(start + i * each, start + (i + 1) * each, word, confidence)
        for i, word in enumerate(text.split())
    ]


class Pretend:
    name = "Pretend"
    caution = ""

    def __init__(self, words: list[Word]) -> None:
        self.given = words

    def words(self, sound: Sound) -> Iterator[Word]:
        yield from self.given


class PretendSpeakers:
    def turns(self, sound: Sound, **_: object) -> list[Turn]:
        return [Turn(0, 1, 7), Turn(1, 2, 3)]


HELLO = Tools(Pretend(said("Hello there. Good morning.")))


def test_tokens_become_words() -> None:
    tokens = [" ho", "la", ",", " que", " tal"]
    starts, ends = [0.0, 0.2, 0.4, 0.5, 0.8], [0.2, 0.4, 0.5, 0.8, 1.0]
    logprobs = [math.log(0.9), math.log(0.5), math.log(0.1), 0.0, 0.0]
    words = list(join_tokens(10, tokens, starts, ends, logprobs))
    assert [w.text for w in words] == ["hola,", "que", "tal"]
    assert (words[0].start, words[0].end) == (10, 10.5)
    assert words[0].confidence == pytest.approx(0.5)  # the comma does not count
    assert words[1].start == 10.5


def test_speakers_are_numbered_as_they_appear() -> None:
    turns = [Turn(0, 1, 5), Turn(1, 3, 2)]
    words = assign(said("one two three four. five") + said("late", start=9), turns)
    assert [w.speaker for w in words] == [1, 1, 2, 2, 2, 2]


def test_a_loose_word_inside_a_sentence_is_not_a_turn() -> None:
    turns = [Turn(0, 0.5, 0), Turn(0.5, 1, 1), Turn(1, 1.5, 0)]
    assert {w.speaker for w in assign(said("we all agree"), turns)} == {1}
    assert [w.speaker for w in assign(said("Agreed? Yes. Good"), turns)] == [1, 2, 1]


def test_markdown_has_times_speakers_and_doubts() -> None:
    words = [
        *assign(said("Hello to"), [Turn(0, 1, 0)]),
        Word(1, 1.5, "Noor", 0.3, 1),
        Word(1.5, 2, "Khan.", 0.4, 1),
        Word(3661, 3662, "a_b", 1, 2),
    ]
    text = markdown("talk", [("File", "talk.mp4")], list(paragraphs(words)))
    assert "**[00:00:00] Speaker 1**\n\nHello to ==Noor Khan.==\n" in text
    assert "**[01:01:01] Speaker 2**\n\na\\_b\n" in text
    assert "==like this==" in text
    assert "doubtful" not in markdown("talk", [], [said("All clear.")])


def test_long_speech_is_split_at_a_sentence() -> None:
    text = markdown("t", [], list(paragraphs(said("one two three. " * 60))))
    blocks = [line for line in text.splitlines() if line.startswith("one")]
    assert len(blocks) == 6  # 90 seconds
    assert all(block.endswith("three.") for block in blocks)


def test_subtitles_are_short_and_do_not_overlap() -> None:
    cues = srt(said("some words that go on and on " * 12, each=0.3)).split("\n\n")
    ends = "00:00:00,000"
    for i, cue in enumerate(cues):
        number, times, *lines = cue.strip().splitlines()
        begins, _, until = times.partition(" --> ")
        assert number == str(i + 1)
        assert ends <= begins < until
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)
        ends = until
    assert sum(len(cue.split()) - 4 for cue in cues) == 7 * 12


def test_times_match_those_of_the_file(media: Path, tmp_path: Path) -> None:
    late = tmp_path / "late.mkv"
    source = ["-i", media / "talk.mp4", "-itsoffset", "1.5", "-i", media / "voice.wav"]
    samples.ffmpeg(*source, "-map", "0:v", "-map", "1:a", "-c:v", "copy", late)
    found = probe(late)
    sound = read_sound(found, found.of_kind("audio")[0], lambda stage, done: None)
    loud = next(i for i, value in enumerate(sound) if abs(value) > abs(sound).max() / 4)
    assert loud / RATE == pytest.approx(samples.BEEP_AT + 1.5, abs=0.05)


def test_writes_transcript_and_subtitles(media: Path, tmp_path: Path) -> None:
    tools = Tools(HELLO.engine, PretendSpeakers())
    outs = transcribe(media / "talk.mp4", tmp_path, Options(subtitles=True), lambda: tools).files
    assert [out.name for out in outs] == ["talk_transcript.md", "talk.srt", "talk_transcript.json"]
    text = outs[0].read_text(encoding="utf-8")
    assert "- **Speakers:** 2" in text and "- **Made with:** Pretend" in text
    assert "Hello there." in text and "Speaker 2" in text
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "talk.srt",
        "talk_transcript.json",
        "talk_transcript.md",
    ]


def test_problems_are_found_before_loading_the_models(media: Path, tmp_path: Path) -> None:
    def load() -> Tools:
        raise AssertionError("loaded")

    with pytest.raises(MediaError, match="no audio"):
        transcribe(media / "silent.mp4", tmp_path, Options(), load)
    with pytest.raises(MediaError, match="1 audio track"):
        transcribe(media / "talk.mp4", tmp_path, Options(track=2), load)
    (tmp_path / "talk.srt").write_text("mine")
    with pytest.raises(MediaError, match="already exists"):
        transcribe(media / "talk.mp4", tmp_path, Options(subtitles=True), load)
    assert (tmp_path / "talk.srt").read_text() == "mine"


def test_nothing_is_left_without_speech_or_when_cancelled(media: Path, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="No speech"):
        transcribe(media / "talk.mp4", tmp_path, Options(), lambda: Tools(Pretend([])))
    cancel = Event()

    def stop(stage: str, done: float) -> None:
        if stage == "Transcribing" and done > 0:
            cancel.set()

    with pytest.raises(Cancelled):
        transcribe(
            media / "talk.mp4", tmp_path, Options(), lambda: HELLO, on_stage=stop, cancel=cancel
        )
    assert not list(tmp_path.iterdir())


def test_command_loads_once_and_goes_on_after_a_failure(
    media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads: list[int | None] = []

    def pretend(self: SpeechTools, *_: object) -> Tools:
        loads.append(self.people)
        return HELLO

    monkeypatch.setattr(SpeechTools, "_open", pretend)
    names = [str(media / name) for name in ("voice.wav", "silent.mp4", "talk.mp4")]
    run = CliRunner().invoke
    result = run(cli.app, ["transcribe", *names, "-o", str(tmp_path), "--speakers", "2"])
    assert result.exit_code == 1 and loads == [2]
    assert "1 of 3 files failed" in result.output
    assert (tmp_path / "voice_transcript.md").exists() and (
        tmp_path / "talk_transcript.md"
    ).exists()
    assert run(cli.app, ["transcribe", names[0], "--speakers", "many"]).exit_code == 2


def test_finds_audio_and_video(media: Path) -> None:
    names = {path.name for path in find_recordings([media])}
    assert {"talk.mp4", "voice.wav", "voice.m4a"} <= names


def test_models_are_checked_when_downloaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = downloads.ModelFile("a.onnx", 5, hashlib.sha256(b"right").hexdigest())
    model = downloads.Model("m", "someone/m/resolve/1", (good,))
    answers = [b"wrong", b"right"]
    monkeypatch.setattr(
        downloads.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(answers.pop(0))
    )
    with pytest.raises(MediaError, match="damaged"):
        downloads.download(downloads.missing((model,), tmp_path), tmp_path)
    assert not list((tmp_path / "m").iterdir())
    downloads.download(downloads.missing((model,), tmp_path), tmp_path)
    assert downloads.missing((model,), tmp_path) == []


def test_words_in_other_alphabets_are_doubtful() -> None:
    words = list(join_tokens(0, [" así", " Дасифо", "."], [0, 1, 2], [1, 2, 3], [0, 0, 0]))
    assert [(word.text, word.confidence) for word in words] == [("así", 1), ("Дасифо.", 0)]


@pytest.mark.parametrize(
    ("before", "text", "expected"),
    [
        ("", "Es un modelo, there are much for diagrams of the architecture que en", True),
        ("la idea es que se use en el equipo", "we are going to use the tool", True),
        ("this is the plan that we have", "we are going to use the tool", False),
        ("", "we are going to use the tool", False),
        ("la idea es que se use", "un framework de agentes con human in", False),
    ],
)
def test_slips_into_english(before: str, text: str, expected: bool) -> None:
    assert slipped(common_words(text), [common_words(before)]) == expected


def test_only_long_mixed_pieces_are_done_again() -> None:
    def piece(start: float, end: float, text: str) -> TimestampedSegmentResult:
        return TimestampedSegmentResult(start, end, text, [0.5], [f" {text}"], [0.0], [1.0])

    class Model:
        def recognize(
            self, sound: Sound, *, sample_rate: int, max_speech_duration_s: float = 20
        ) -> Iterator[TimestampedSegmentResult]:
            if max_speech_duration_s < 20:
                assert len(sound) == 10 * RATE
                yield piece(2, 5, "again")
            else:
                yield piece(0, 5, "que the la of")
                yield piece(5, 15, "que the la of")
                yield piece(15, 25, "que la")

    parakeet = Parakeet.__new__(Parakeet)
    parakeet._model = Model()  # pyright: ignore
    words = list(parakeet.words(np.zeros(25 * RATE, dtype=np.float32)))
    assert [(word.start, word.text) for word in words] == [
        (0.5, "que the la of"),
        (7.5, "again"),
        (15.5, "que la"),
    ]


@pytest.fixture
def pretend_models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Small models, one for each use, that can be downloaded without a network."""
    file = downloads.ModelFile("a.onnx", 5, hashlib.sha256(b"right").hexdigest())
    text, other, ears, voices = (
        downloads.Model(name, f"someone/{name}", (file,))
        for name in ("text", "other", "ears", "voices")
    )
    monkeypatch.setattr(models, "FOR_TEXT", {"parakeet": text, "cohere": other})
    monkeypatch.setattr(models, "FOR_ANY", (ears,))
    monkeypatch.setattr(models, "FOR_SPEAKERS", (voices,))
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path / "models"))
    monkeypatch.setattr(
        downloads.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b"right")
    )
    return tmp_path / "models"


def test_models_are_downloaded_and_removed_when_asked(pretend_models: Path) -> None:
    run = CliRunner().invoke
    assert "no models" in run(cli.app, ["models", "remove"]).output
    assert run(cli.app, ["models", "download"]).exit_code == 0
    shown = run(cli.app, ["models"]).output.splitlines()
    assert ["on this computer" in line for line in shown[:4]] == [True, False, True, False]
    assert run(cli.app, ["models", "download", "--speakers"]).exit_code == 0
    mine = pretend_models / "text" / "mine.txt"
    mine.write_text("keep")

    assert "Nothing was deleted" in run(cli.app, ["models", "remove"], input="n\n").output
    assert (pretend_models / "text" / "a.onnx").exists()
    assert run(cli.app, ["models", "remove"], input="y\n").exit_code == 0
    assert [path for path in pretend_models.rglob("*") if path.is_file()] == [mine]
    assert not (pretend_models / "voices").exists()


def test_removing_says_when_another_copy_keeps_the_space(pretend_models: Path) -> None:
    run = CliRunner().invoke
    run(cli.app, ["models", "download"])
    (pretend_models / "copy.onnx").hardlink_to(pretend_models / "text" / "a.onnx")
    assert downloads.remove((models.FOR_TEXT["parakeet"],), pretend_models) == downloads.Removed(
        5, freed=0
    )


def test_one_model_is_removed_and_the_rest_stay(pretend_models: Path) -> None:
    run = CliRunner().invoke
    run(cli.app, ["models", "download"])
    assert run(cli.app, ["models", "download", "--model", "cohere"]).exit_code == 0
    assert run(cli.app, ["models", "remove", "--model", "cohere", "--yes"]).exit_code == 0
    assert sorted(path.name for path in pretend_models.iterdir()) == ["ears", "text"]


def test_the_model_can_be_chosen(
    media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def pretend(self: SpeechTools, *_: object) -> Tools:
        asked.append(self.choice)
        return HELLO

    monkeypatch.setattr(SpeechTools, "_open", pretend)
    base = ["transcribe", str(media / "voice.wav"), "-o", str(tmp_path), "--overwrite"]
    run = CliRunner().invoke
    assert run(cli.app, base).exit_code == run(cli.app, [*base, "--model", "cohere"]).exit_code == 0
    assert asked == ["parakeet", "cohere"]
    assert run(cli.app, [*base, "--model", "other"]).exit_code == 2


def test_the_caution_of_a_model_is_written(media: Path, tmp_path: Path) -> None:
    class Unsure(Pretend):
        caution = "Check it."

    tools = Tools(Unsure(said("Hello there.", confidence=None)))
    out = transcribe(media / "talk.mp4", tmp_path, Options(), lambda: tools).files[0]
    text = out.read_text(encoding="utf-8")
    assert "\n> Check it.\n" in text and "Hello there." in text and "==" not in text


def test_blocks_end_at_a_silence() -> None:
    speech = [(0.0, 20.0), (20.0, 40.0), (41.0, 62.0), (62.1, 80.0), (81.0, 90.0)]
    assert list(blocks(speech)) == [speech[:4], speech[4:]]
    assert list(blocks([])) == []


def test_speech_without_words_is_found() -> None:
    speech = [(0.0, 10.0), (12.0, 20.0)]
    assert lost(speech, []) == [(0.0, 20.0)]
    assert lost(speech, said("one two", start=0, each=5) + said("three", start=12, each=8)) == []
    assert lost(speech, said("one", start=0, each=4)) == [(4.0, 20.0)]
    assert lost(speech, said("late", start=16, each=4)) == [(0.0, 16.0)]
    assert lost(speech, said("one", each=9) + said("two", start=13, each=7)) == []  # too short


class PretendCohere:
    """Hears one word in each second, but only the first language of what it is given."""

    def __init__(self) -> None:
        self.heard: list[int] = []

    def process(self, sound: Sound, **_: object) -> "PretendCohere":
        return self

    def segment(self) -> list[tuple[float, float]]:
        return [(1.0, 5.0), (5.5, 11.0)]

    def run(self, part: Sound, *, timestamps: str) -> transcribe_cpp.Result:
        self.heard.append(len(part) // RATE)
        said = [
            transcribe_cpp.Word(f" {second:.0f}", i * 1000, i * 1000 + 1000, 0, 0, 0)
            for i, second in enumerate(part[::RATE])
            if (second < 5) == (part[0] < 5)
        ]
        return cast(transcribe_cpp.Result, SimpleNamespace(words=said))


def test_cohere_listens_again_to_what_it_left_out() -> None:
    engine, pretend = Cohere.__new__(Cohere), PretendCohere()
    engine._voice = engine._session = pretend  # pyright: ignore
    sound = np.repeat(np.arange(12, dtype=np.float32), RATE)
    words = list(engine.words(sound))
    assert [word.text for word in words] == ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
    assert pretend.heard == [10, 5]
    assert all(word.confidence is None for word in words)
    assert [word.start for word in words] == sorted(word.start for word in words)


def test_a_failure_of_cohere_says_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cohere.onnx_asr, "load_vad", lambda *_: None)
    with pytest.raises(MediaError, match="Parakeet"):
        Cohere(tmp_path)  # there is no model there


def test_cohere_lets_go_of_the_model_when_it_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[bool] = []

    class Model:
        def __init__(self, path: Path) -> None:
            self.me = self  # like the real one, it does not go away by itself

        def session(self, **_: object) -> None: ...

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(cohere.onnx_asr, "load_vad", lambda *_: None)
    monkeypatch.setattr(cohere.transcribe_cpp, "Model", Model)
    engine = Cohere(tmp_path)
    assert not closed
    del engine
    assert closed == [True]
