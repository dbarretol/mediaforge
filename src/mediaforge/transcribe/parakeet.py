"""Speech to text with Parakeet, on the processor."""

import math
import re
import unicodedata
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

import onnx_asr
from onnx_asr.adapters import TimestampedSegmentResult

from mediaforge.transcribe.models import PARAKEET, SILERO
from mediaforge.transcribe.words import RATE, Sound, Word

_SHORT_PIECE = 6.0
"""Seconds. Long pieces are better in general, but in some the model slips into the other language
and translates. Cut as short as this, it rarely does."""

_CONTEXT = 10
"""How many of the last pieces tell which language is being spoken."""

_SPANISH = {"que", "de", "la", "el", "en", "y", "los", "las", "una", "por", "para", "con", "se"}
_SPANISH |= {"es", "lo", "como", "pero", "más"}
_ENGLISH = {"the", "of", "and", "to", "in", "is", "that", "it", "you", "we", "this", "for"}
_ENGLISH |= {"with", "are", "have", "was", "what"}


class Parakeet:
    name = "Parakeet TDT 0.6B v3"
    caution = ""  # the doubtful words are marked, and that is explained there

    def __init__(self, root: Path) -> None:
        voice = onnx_asr.load_vad("silero", root / SILERO.folder)
        model = onnx_asr.load_model(
            "nemo-parakeet-tdt-0.6b-v3", root / PARAKEET.folder, quantization="int8"
        )
        self._model = model.with_vad(voice).with_timestamps()

    def words(self, sound: Sound) -> Iterator[Word]:
        recent: deque[tuple[int, int]] = deque(maxlen=_CONTEXT)
        for piece in self._model.recognize(sound, sample_rate=RATE):
            found = common_words(piece.text)
            if piece.end - piece.start > _SHORT_PIECE and slipped(found, recent):
                part = sound[round(piece.start * RATE) : round(piece.end * RATE)]
                again = self._model.recognize(
                    part, sample_rate=RATE, max_speech_duration_s=_SHORT_PIECE
                )
                for short in again:
                    yield from _words(short, piece.start)
            else:
                yield from _words(piece)
                recent.append(found)


def common_words(text: str) -> tuple[int, int]:
    """How many very common words of Spanish and of English it has."""
    words = re.findall(r"\w+", text.lower())
    return sum(word in _SPANISH for word in words), sum(word in _ENGLISH for word in words)


def slipped(found: tuple[int, int], recent: Iterable[tuple[int, int]]) -> bool:
    """Whether a piece may be a translation: English mixed with Spanish, or in a Spanish talk."""
    spanish, english = found
    before = list(recent)
    in_spanish = sum(es for es, _ in before) > 2 * sum(en for _, en in before)
    return english >= 2 and (spanish >= 2 or in_spanish)


def _words(piece: TimestampedSegmentResult, offset: float = 0.0) -> Iterator[Word]:
    return join_tokens(
        offset + piece.start,
        piece.tokens or [],
        piece.timestamps or [],
        piece.end_timestamps or [],
        piece.logprobs or [],
    )


def join_tokens(
    offset: float,
    tokens: Sequence[str],
    starts: Sequence[float],
    ends: Sequence[float],
    logprobs: Sequence[float],
) -> Iterator[Word]:
    """Words from pieces of words: a piece that begins with a space begins a word.

    A word is as trustworthy as its worst piece. Punctuation does not count. The model knows other
    alphabets, but nothing said in English or Spanish is written in them: those words are wrong."""
    text, start, end, worst = "", 0.0, 0.0, 0.0
    for token, begins, finishes, logprob in zip(tokens, starts, ends, logprobs, strict=True):
        if token.startswith(" ") and text.strip():
            yield Word(offset + start, offset + end, text.strip(), math.exp(worst))
            text = ""
        if not text.strip():
            start, worst = begins, 0.0
        text += token
        end = finishes
        if any(letter.isalnum() for letter in token):
            worst = min(worst, logprob if _is_latin(token) else -math.inf)
    if text.strip():
        yield Word(offset + start, offset + end, text.strip(), math.exp(worst))


def _is_latin(text: str) -> bool:
    return all("LATIN" in unicodedata.name(letter, "") for letter in text if letter.isalpha())
