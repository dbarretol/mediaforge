"""Turning words into Markdown and subtitles."""

import re
import textwrap
from collections.abc import Iterator

from mediaforge.times import format_time
from mediaforge.transcribe.speakers import ends_sentence
from mediaforge.transcribe.words import Word

DOUBTFUL = 0.6
"""Words with less confidence are marked."""

_PAUSE = 2.0
_PARAGRAPH = 40.0
_CUE_SECONDS = 6.0
_CUE_LINE = 42
_CUE_PAUSE = 0.7
_SHORTEST_CUE = 1.0


def markdown(title: str, facts: list[tuple[str, str]], words: list[Word], caution: str = "") -> str:
    lines = [f"# {_escape(title)}", ""]
    lines += [f"- **{name}:** {_escape(value)}" for name, value in facts]
    if caution:
        lines += ["", f"> {caution}"]
    if any(_doubtful(word) for word in words):
        lines += [
            "",
            "> Words marked ==like this== are doubtful: check them against the recording.",
            "> Other words can be wrong too.",
        ]
    for block in paragraphs(words):
        moment = format_time(block[0].start).partition(".")[0]
        speaker = f" Speaker {block[0].speaker}" if block[0].speaker else ""
        lines += ["", f"**[{moment}]{speaker}**", "", _marked(block)]
    return "\n".join(lines) + "\n"


def srt(words: list[Word]) -> str:
    cues = list(_cues(words))
    blocks: list[str] = []
    for i, cue in enumerate(cues):
        end = max(cue[-1].end, cue[0].start + _SHORTEST_CUE)
        if i + 1 < len(cues):
            end = min(end, max(cues[i + 1][0].start, cue[0].start + 0.001))
        text = "\n".join(textwrap.wrap(_plain(cue), _CUE_LINE))
        blocks.append(f"{i + 1}\n{_srt_time(cue[0].start)} --> {_srt_time(end)}\n{text}\n")
    return "\n".join(blocks)


def paragraphs(words: list[Word]) -> Iterator[list[Word]]:
    """A new one when the speaker changes, after a pause, or at a sentence when it is long."""
    block: list[Word] = []
    for word in words:
        if block:
            last = block[-1]
            long = word.start - block[0].start > _PARAGRAPH and ends_sentence(last)
            if word.speaker != last.speaker or word.start - last.end > _PAUSE or long:
                yield block
                block = []
        block.append(word)
    if block:
        yield block


def _cues(words: list[Word]) -> Iterator[list[Word]]:
    cue: list[Word] = []
    for word in words:
        if cue:
            last = cue[-1]
            full = len(textwrap.wrap(_plain([*cue, word]), _CUE_LINE)) > 2
            late = word.end - cue[0].start > _CUE_SECONDS
            sentence = ends_sentence(last) and last.end - cue[0].start > _SHORTEST_CUE
            pause = word.start - last.end > _CUE_PAUSE
            if full or late or sentence or pause or word.speaker != last.speaker:
                yield cue
                cue = []
        cue.append(word)
    if cue:
        yield cue


def _plain(words: list[Word]) -> str:
    return " ".join(word.text for word in words)


def _marked(words: list[Word]) -> str:
    """Neighbouring doubtful words share one mark."""
    parts: list[str] = []
    doubtful = False
    for word in words:
        text = _escape(word.text)
        if not _doubtful(word):
            parts.append(text)
        elif doubtful:
            parts[-1] = f"{parts[-1].removesuffix('==')} {text}=="
        else:
            parts.append(f"=={text}==")
        doubtful = _doubtful(word)
    return " ".join(parts)


def _doubtful(word: Word) -> bool:
    return word.confidence is not None and word.confidence < DOUBTFUL


def _escape(text: str) -> str:
    return re.sub(r"([\\`*_<>\[\]=#])", r"\\\1", text)


def _srt_time(seconds: float) -> str:
    whole, thousandths = divmod(round(seconds * 1000), 1000)
    minutes, second = divmod(whole, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02d}:{minute:02d}:{second:02d},{thousandths:03d}"
