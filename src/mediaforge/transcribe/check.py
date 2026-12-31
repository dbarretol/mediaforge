"""Whether a transcript has all that is said, compared with the recording and the files written."""

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator
from pathlib import Path
from threading import Event

from mediaforge.errors import Cancelled
from mediaforge.media.packets import Checked, read_tracks
from mediaforge.media.probe import Media, Stream
from mediaforge.times import format_time
from mediaforge.transcribe.transcript import Transcript, parse_markdown
from mediaforge.transcribe.words import Span, Word

_NEAR = 1.0
_LOST = 3.0
"""Seconds of speech without a word worth a warning. In real recordings with nothing missing there
are stretches of up to 2.3 seconds: a laugh, a cough, a sound of doubt."""
_PAUSE = 2.0
"""Seconds of silence that separate two stretches without words."""
_LONGEST_WORD = 3.0
"""A word said to last longer does not stand for all that time."""
_SHOWN = 5


def check_transcript(
    media: Media,
    stream: Stream,
    length: float,
    words: list[Word],
    speech: Iterable[Span] | None,
    files: list[Path],
    cancel: Event | None = None,
) -> Checked:
    """``length`` is how many seconds of sound the engine was given, ``words`` what it said, and
    ``speech`` where there is a voice, or None if nobody looked."""
    checked = Checked()
    end = read_tracks(media, [stream], cancel)[0].end
    if length < end - _NEAR:
        checked.warnings.append(
            f"The sound was read up to {_moment(length)}, and it goes on until {_moment(end)}: "
            "what is said after that is missing."
        )
    else:
        checked.facts.append("the sound was read to its end")

    if speech is not None:
        heard = list(_until(speech, cancel))
        if gaps := unwritten(heard, words):
            checked.warnings.append(_say(gaps))
        elif heard:
            checked.facts.append("no stretch of speech without text")

    said = _squeeze(word.text for word in words)
    if lacking := [file.name for file in files if _squeeze(_texts(file)) != said]:
        checked.warnings.append(
            f"The words are not all as the model wrote them in {', '.join(lacking)}."
        )
    else:
        checked.facts.append(f"all {len(words)} words are in the files")
    return checked


def unwritten(speech: list[Span], words: list[Word]) -> list[tuple[float, float]]:
    """Where there is speech without words: when it starts, and how many seconds are spoken."""
    said: list[Span] = []
    for start, end in sorted((w.start, min(w.end, w.start + _LONGEST_WORD)) for w in words):
        if said and start <= said[-1][1]:
            said[-1] = (said[-1][0], max(said[-1][1], end))
        else:
            said.append((start, end))
    starts, ends = [start for start, _ in said], [end for _, end in said]

    gaps: list[tuple[float, float]] = []
    before: float | None = None
    for start, end in _without(speech, said, ends):
        together = (
            before is not None
            and start - before < _PAUSE
            and bisect_left(starts, before) == bisect_left(starts, start)  # no word in between
        )
        if together:
            gaps[-1] = (gaps[-1][0], gaps[-1][1] + end - start)
        else:
            gaps.append((start, end - start))
        before = end
    return [(start, seconds) for start, seconds in gaps if seconds >= _LOST]


def _without(speech: list[Span], said: list[Span], ends: list[float]) -> Iterator[Span]:
    for start, end in speech:
        for begins, finishes in said[bisect_right(ends, start) :]:
            if begins >= end:
                break
            if begins > start:
                yield start, begins
            start = finishes
        if start < end:
            yield start, end


def _say(gaps: list[tuple[float, float]]) -> str:
    places = [f"{_moment(start)} ({seconds:.0f} s)" for start, seconds in gaps[:_SHOWN]]
    if len(gaps) > _SHOWN:
        places.append(f"{len(gaps) - _SHOWN} more")
    return (
        f"There seems to be speech without text at {', '.join(places)}. "
        "Listen there: it can also be music or noise."
    )


def _until(speech: Iterable[Span], cancel: Event | None) -> Iterator[Span]:
    for span in speech:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        yield span


def _texts(file: Path) -> list[str]:
    """The words of a file, read from the disk."""
    text = file.read_text(encoding="utf-8")
    if file.suffix == ".srt":
        return [line for cue in text.split("\n\n") for line in cue.strip().splitlines()[2:]]
    is_data = file.suffix == ".json"
    transcript = Transcript.model_validate_json(text) if is_data else parse_markdown(text)
    return [word.text for block in transcript.paragraphs for word in block]


def _squeeze(texts: Iterable[str]) -> str:
    """Without spaces: subtitles can break a word at its hyphen."""
    return "".join("".join(text.split()) for text in texts)


def _moment(seconds: float) -> str:
    return format_time(seconds).partition(".")[0]
