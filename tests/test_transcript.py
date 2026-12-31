"""Transcripts that a person corrects: nothing of theirs may be lost."""

import json
import os
from pathlib import Path

import pytest

from mediaforge.errors import MediaError
from mediaforge.media.output import finished_files
from mediaforge.transcribe.run import Options, Tools, transcribe
from mediaforge.transcribe.transcript import (
    Files,
    SavedWord,
    chosen_files,
    correct,
    files_of,
    from_words,
    open_transcript,
    parse_markdown,
    write_transcript,
)
from mediaforge.transcribe.words import Sound, Word

WORDS = [
    Word(0.0, 0.5, "Hello", 0.95, 1),
    Word(0.5, 1.0, "Nour.", 0.3, 1),
    Word(4.0, 4.5, "Good", 0.9, 2),
    Word(4.5, 5.0, "a_b", 0.9, 2),
]
FACTS = [("File", "talk.mp4"), ("Speakers", "2, told apart by voice"), ("Made with", "Pretend")]


@pytest.fixture
def files(tmp_path: Path) -> Files:
    files = files_of(tmp_path / "talk.mp4", tmp_path)
    made = from_words("talk", FACTS, WORDS, "Check it.", subtitles=True)
    write_transcript(files, made, overwrite=False)
    return files


def test_corrections_reach_every_file_and_the_original_stays(files: Files) -> None:
    found = open_transcript(files)
    assert found and found.changed == [] and not found.transcript.corrected
    first, second = found.transcript.paragraphs
    fixed = [first[0], first[1]._replace(text="Noor.", confidence=1)]
    saved = correct(files, found.version, [fixed, second], {2: "Ana  López"})

    text = files.markdown.read_text(encoding="utf-8")
    assert "Hello Noor." in text and "**[00:00:04] Ana López**" in text and "==" not in text
    assert "- **Speakers:** Speaker 1, Ana López\n- **Made with:** Pretend" in text
    assert "Hello Noor." in files.subtitles.read_text(encoding="utf-8")
    again = open_transcript(files)
    assert again and again.version == saved.version and again.changed == []
    assert again.transcript.original == [first, second]

    back = correct(files, again.version, [first, second], {})
    assert not back.transcript.corrected


def test_the_data_has_a_line_for_each_word(files: Files) -> None:
    text = files.data.read_text(encoding="utf-8")
    assert '\n      [0.5, 1.0, "Nour.", 0.3, 1]\n    ],\n    [\n' in text
    assert json.loads(text)["title"] == "talk"


def test_nothing_saved_elsewhere_is_replaced(files: Files) -> None:
    found = open_transcript(files)
    assert found
    blocks = found.transcript.paragraphs
    correct(files, found.version, blocks[:1], {})
    with pytest.raises(MediaError, match="somewhere else"):
        correct(files, found.version, blocks, {})

    files.markdown.write_text("mine", encoding="utf-8")
    found = open_transcript(files)
    assert found and found.changed == ["talk_transcript.md"]
    with pytest.raises(MediaError, match="edited outside"):
        correct(files, found.version, blocks, {})
    assert files.markdown.read_text(encoding="utf-8") == "mine"
    correct(files, found.version, blocks, {}, overwrite=True)
    assert "Hello" in files.markdown.read_text(encoding="utf-8")


def test_earlier_transcripts_are_read_from_their_markdown(files: Files) -> None:
    before = files.markdown.read_text(encoding="utf-8")
    files.data.unlink()
    files.subtitles.write_text("old", encoding="utf-8")
    found = open_transcript(files)
    assert found and found.changed == [] and not found.transcript.exact
    first, second = found.transcript.paragraphs
    assert [word.text for word in second] == ["Good", "a_b"]
    assert (first[0].start, first[-1].end, second[0].start) == (0, 4, 4)
    assert [word.confidence for word in first] == [None, 0]
    assert parse_markdown(before).markdown() == before

    correct(files, found.version, [first], {})
    assert files.subtitles.read_text(encoding="utf-8") == "old"  # without times, it is not touched
    again = open_transcript(files)
    assert again and again.transcript.original == [first, second] and not again.transcript.exact


def test_names_survive_in_the_markdown_alone(files: Files) -> None:
    found = open_transcript(files)
    assert found
    correct(files, found.version, found.transcript.paragraphs, {1: "Ana", 2: "B*b"})
    text = files.markdown.read_text(encoding="utf-8")
    parsed = parse_markdown(text)
    assert set(parsed.names.values()) == {"Ana", "B*b"} and parsed.markdown() == text


def test_an_equals_sign_that_was_said_is_not_a_mark() -> None:
    made = from_words("t", [], [Word(0, 1, "a==b", 1), Word(1, 2, "c", 0)], "", subtitles=False)
    (block,) = parse_markdown(made.markdown()).paragraphs
    assert [(word.text, word.confidence) for word in block] == [("a==b", None), ("c", 0)]


@pytest.mark.parametrize("name", ["transcript.md", "notes.md", "talk_transcript.txt"])
def test_other_files_are_not_transcripts(tmp_path: Path, name: str) -> None:
    with pytest.raises(MediaError, match=r"_transcript\.md"):
        chosen_files(tmp_path / name)


def test_what_cannot_be_read_is_said(files: Files) -> None:
    files.data.write_text(json.dumps({"format": 2}))
    with pytest.raises(MediaError, match="cannot be read"):
        open_transcript(files)
    files.data.unlink()
    files.markdown.write_text("# Shopping list")
    with pytest.raises(MediaError, match="paragraphs"):
        open_transcript(files)


def test_transcribing_again_does_not_lose_corrections(media: Path, tmp_path: Path) -> None:
    class Pretend:
        name = "Pretend"
        caution = ""

        def words(self, sound: Sound) -> list[Word]:
            return WORDS

    def again() -> None:
        tools = Tools(Pretend())
        transcribe(media / "talk.mp4", tmp_path, Options(), lambda: tools, overwrite=True)

    again()
    again()
    files = files_of(media / "talk.mp4", tmp_path)
    found = open_transcript(files)
    assert found
    correct(files, found.version, [[SavedWord(0, 1, "Mine")]], {})
    with pytest.raises(MediaError, match="corrected by hand"):
        again()
    assert "Mine" in files.markdown.read_text(encoding="utf-8")


def test_all_the_files_are_replaced_or_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outs = [tmp_path / name for name in ("a", "b", "c")]
    for out in outs[1:]:
        out.write_text("old")
    real = os.replace

    def refuse(source: Path, target: Path) -> None:
        if target == outs[2] and source.parent.name != "old":
            raise PermissionError
        real(source, target)

    monkeypatch.setattr(os, "replace", refuse)
    with (
        pytest.raises(MediaError, match="in use"),
        finished_files(outs, overwrite=True) as work,
    ):
        for out in outs:
            (work / out.name).write_text("new")
    assert {path.name: path.read_text() for path in tmp_path.iterdir()} == {"b": "old", "c": "old"}
