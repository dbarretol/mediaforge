"""A transcript that can be read beside its recording, and corrected.

``<name>_transcript.json`` is the source: it has the time of each word. The Markdown and the
subtitles are made from it. What the model wrote is kept there too, once something is corrected."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, NamedTuple, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    FiniteFloat,
    ValidationError,
    model_validator,
)

from mediaforge.errors import MediaError
from mediaforge.media.output import finished_files
from mediaforge.transcribe.text import DOUBT_NOTICE, markdown, paragraphs, speaker_name, srt
from mediaforge.transcribe.words import Word

_ENDING = "_transcript"
_BLOCK = re.compile(r"\*\*\[(\d+):(\d\d):(\d\d)\](?: (.+))?\*\*")
_FACT = re.compile(r"- \*\*(.+?):\*\* (.*)")
_NUMBERED = re.compile(r"Speaker (\d+)")
_LAST_PARAGRAPH = 5.0
"""Seconds given to the last paragraph of a Markdown file, which does not say when it ends."""


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _some_text(text: str) -> str:
    if not (text := _one_line(text)):
        raise ValueError("A word cannot be empty.")
    return text


class SavedWord(NamedTuple):
    """As a list, not as an object: there are thousands."""

    start: Annotated[FiniteFloat, Field(ge=0)]
    end: Annotated[FiniteFloat, Field(ge=0)]
    text: Annotated[str, AfterValidator(_some_text)]
    confidence: Annotated[float, Field(ge=0, le=1)] | None = None
    speaker: Annotated[int, Field(ge=1)] | None = None


Paragraph = Annotated[list[SavedWord], Field(min_length=1)]
Paragraphs = Annotated[list[Paragraph], Field(min_length=1)]
Names = dict[
    Annotated[int, Field(ge=1)], Annotated[str, Field(max_length=100), AfterValidator(_one_line)]
]


class Transcript(BaseModel):
    """What the JSON file holds."""

    format: Literal[1] = 1
    title: str
    facts: list[tuple[str, str]]
    caution: str = ""
    exact: bool = True
    """Whether the time of each word is known, or only that of each paragraph."""
    subtitles: bool = False
    names: Names = {}
    """Of the speakers that have one."""
    paragraphs: Paragraphs
    original: Paragraphs | None = None
    """As the model wrote it, if it was corrected."""

    @model_validator(mode="after")
    def _without_empty_names(self) -> Self:
        self.names = {number: name for number, name in self.names.items() if name}
        return self

    @property
    def corrected(self) -> bool:
        return self.original is not None or bool(self.names)

    def markdown(self) -> str:
        blocks = [_words(block) for block in self.paragraphs]
        return markdown(self.title, self.facts, blocks, self.caution, self.names)

    def srt(self) -> str:
        return srt([word for block in self.paragraphs for word in _words(block)])


def from_words(
    title: str, facts: list[tuple[str, str]], words: list[Word], caution: str, *, subtitles: bool
) -> Transcript:
    blocks = [
        [
            SavedWord(
                round(max(0.0, word.start), 3),
                round(max(0.0, word.end), 3),
                _one_line(word.text),
                None if word.confidence is None else round(word.confidence, 3),
                word.speaker,
            )
            for word in block
            if word.text.strip()
        ]
        for block in paragraphs(words)
    ]
    return Transcript(
        title=title,
        facts=facts,
        caution=caution,
        subtitles=subtitles,
        paragraphs=[block for block in blocks if block],
    )


@dataclass(frozen=True)
class Files:
    """Where a transcript is: the data may not be there, if an earlier version made it."""

    markdown: Path
    subtitles: Path
    data: Path


def files_of(recording: Path, folder: Path) -> Files:
    return _files(folder, recording.stem)


def chosen_files(path: Path) -> Files:
    """Those that go with a Markdown or JSON file that the person chose."""
    if path.suffix.lower() not in {".md", ".json"} or not path.stem.endswith(_ENDING):
        raise MediaError(f"Choose a file whose name ends in {_ENDING}.md or {_ENDING}.json.")
    return _files(path.parent, path.stem.removesuffix(_ENDING))


def _files(folder: Path, stem: str) -> Files:
    return Files(
        folder / f"{stem}{_ENDING}.md", folder / f"{stem}.srt", folder / f"{stem}{_ENDING}.json"
    )


@dataclass(frozen=True)
class Opened:
    transcript: Transcript
    version: str
    """Changes with the file, to notice that something else wrote it."""
    changed: list[str]
    """The names of the files that were edited outside: saving would undo that."""


def open_transcript(files: Files) -> Opened | None:
    """None if there is no transcript there."""
    source = files.data if files.data.exists() else files.markdown
    if not source.exists():
        return None
    try:
        content = source.read_bytes()
        if source == files.data:
            transcript = Transcript.model_validate_json(content)
        else:
            transcript = parse_markdown(content.decode("utf-8-sig"))
        changed = [
            path.name
            for path, text in _texts(files, transcript)
            if path.exists() and path.read_text(encoding="utf-8", errors="replace") != text
        ]
    except (OSError, UnicodeDecodeError, ValidationError) as error:
        raise MediaError(f"{source.name} cannot be read as a transcript.") from error
    return Opened(transcript, hashlib.sha256(content).hexdigest(), changed)


def check_not_corrected(files: Files) -> None:
    """Transcribing again must not lose the work of a person."""
    if not files.data.exists():
        return
    try:
        corrected = Transcript.model_validate_json(files.data.read_bytes()).corrected
    except (OSError, ValidationError) as error:
        raise MediaError(
            f"{files.data.name} cannot be read, and it may have corrections. Move or delete it."
        ) from error
    if corrected:
        raise MediaError(
            f"{files.markdown.name} was corrected by hand, and transcribing again would lose that. "
            f"To do it anyway, move or delete {files.data.name} first."
        )


def write_transcript(files: Files, transcript: Transcript, *, overwrite: bool) -> list[Path]:
    texts = _texts(files, transcript)
    texts.append((files.data, _dump(transcript)))
    outs = [path for path, _ in texts]
    with finished_files(outs, overwrite=overwrite) as work:
        for path, text in texts:
            (work / path.name).write_text(text, encoding="utf-8", newline="\n")
    return outs


def correct(
    files: Files,
    version: str,
    blocks: list[list[SavedWord]],
    names: dict[int, str],
    *,
    overwrite: bool = False,
) -> Opened:
    """Save what a person changed. ``overwrite`` also replaces what was edited outside."""
    before = open_transcript(files)
    if before is None:
        raise MediaError(f"{files.markdown.name} is no longer there.")
    if before.version != version:
        raise MediaError("This transcript was changed somewhere else. Open it again.")
    if before.changed and not overwrite:
        raise MediaError(f"{' and '.join(before.changed)} was edited outside mediaforge.")
    old = before.transcript
    original = old.original or old.paragraphs
    try:
        new = Transcript(
            title=old.title,
            facts=old.facts,
            caution=old.caution,
            exact=old.exact,
            subtitles=old.subtitles,
            names=names,
            paragraphs=blocks,
            original=None if blocks == original else original,
        )
    except ValidationError as error:
        raise MediaError("Leave at least one word in the transcript.") from error
    if _people(new) != _people(old):
        new.facts = _with_people(new)
    write_transcript(files, new, overwrite=True)
    version = hashlib.sha256(files.data.read_bytes()).hexdigest()
    return Opened(new, version, [])


def _dump(transcript: Transcript) -> str:
    """Easy to read: a line for each word, instead of one for each number or one for all."""
    data = transcript.model_dump(mode="json")
    fields: list[str] = []
    for name, value in data.items():
        if name in {"paragraphs", "original"} and value:
            blocks = (",\n".join(f"      {_json(word)}" for word in block) for block in value)
            text = "[\n" + ",\n".join(f"    [\n{block}\n    ]" for block in blocks) + "\n  ]"
        else:
            text = json.dumps(value, ensure_ascii=False, indent=2).replace("\n", "\n  ")
        fields.append(f"  {_json(name)}: {text}")
    return "{\n" + ",\n".join(fields) + "\n}\n"


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _texts(files: Files, transcript: Transcript) -> list[tuple[Path, str]]:
    texts = [(files.markdown, transcript.markdown())]
    if transcript.subtitles:
        texts.append((files.subtitles, transcript.srt()))
    return texts


def _words(block: list[SavedWord]) -> list[Word]:
    return [Word(*word) for word in block]


def _people(transcript: Transcript) -> list[str]:
    numbers = {word.speaker for block in transcript.paragraphs for word in block if word.speaker}
    return [speaker_name(number, transcript.names) for number in sorted(numbers)]


def _with_people(transcript: Transcript) -> list[tuple[str, str]]:
    facts = [fact for fact in transcript.facts if fact[0] != "Speakers"]
    if people := _people(transcript):
        at = next((i for i, (name, _) in enumerate(facts) if name == "Made with"), len(facts))
        facts.insert(at, ("Speakers", ", ".join(people)))
    return facts


def parse_markdown(text: str) -> Transcript:
    """The transcripts made before the JSON file existed: only their paragraphs have a time."""
    title, facts, caution = "", [], ""
    names: dict[int, str] = {}
    heads: list[tuple[float, int | None]] = []
    bodies: list[list[str]] = []
    for line in text.splitlines():
        if match := _BLOCK.fullmatch(line):
            hours, minutes, seconds, label = match.groups()
            moment = float(int(hours) * 3600 + int(minutes) * 60 + int(seconds))
            heads.append((moment, _number(_unescape(label), names) if label else None))
            bodies.append([])
        elif bodies:
            bodies[-1].append(line)
        elif line.startswith("# "):
            title = _unescape(line[2:])
        elif match := _FACT.fullmatch(line):
            facts.append((match[1], _unescape(match[2])))
        elif line.startswith("> ") and line not in DOUBT_NOTICE:
            caution = _one_line(f"{caution} {line[2:]}")
    blocks: list[list[SavedWord]] = []
    for i, ((start, speaker), body) in enumerate(zip(heads, bodies, strict=True)):
        end = heads[i + 1][0] if i + 1 < len(heads) else start + _LAST_PARAGRAPH
        if block := _parse_words(" ".join(body), start, max(start, end), speaker):
            blocks.append(block)
    if not blocks:
        raise MediaError("This file does not have the paragraphs of a transcript of mediaforge.")
    return Transcript(
        title=title, facts=facts, caution=caution, exact=False, names=names, paragraphs=blocks
    )


def _number(label: str, names: dict[int, str]) -> int:
    if match := _NUMBERED.fullmatch(label):
        return max(1, int(match[1]))
    for number, name in names.items():
        if name == label:
            return number
    number = max(names, default=100) + 1  # far from those that have no name
    names[number] = label
    return number


def _parse_words(text: str, start: float, end: float, speaker: int | None) -> list[SavedWord]:
    # An "=" that was said is escaped, so these marks are always those of the doubtful words.
    said = [
        (_unescape(word), bool(i % 2))
        for i, piece in enumerate(re.split(r"(?<!\\)==", text))
        for word in piece.split()
    ]
    each = (end - start) / max(1, len(said))
    return [
        SavedWord(
            round(start + i * each, 3),
            round(start + (i + 1) * each, 3),
            word,
            0.0 if doubtful else None,
            speaker,
        )
        for i, (word, doubtful) in enumerate(said)
    ]


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)
