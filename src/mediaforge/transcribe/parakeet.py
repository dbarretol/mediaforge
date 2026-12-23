"""Speech to text with Parakeet, on the processor."""

import math
from collections.abc import Iterator, Sequence
from pathlib import Path

import onnx_asr

from mediaforge.transcribe.models import PARAKEET, SILERO
from mediaforge.transcribe.words import RATE, Sound, Word


class Parakeet:
    name = "Parakeet TDT 0.6B v3"

    def __init__(self, root: Path) -> None:
        voice = onnx_asr.load_vad("silero", root / SILERO.folder)
        model = onnx_asr.load_model(
            "nemo-parakeet-tdt-0.6b-v3", root / PARAKEET.folder, quantization="int8"
        )
        self._model = model.with_vad(voice).with_timestamps()

    def words(self, sound: Sound) -> Iterator[Word]:
        for piece in self._model.recognize(sound, sample_rate=RATE):
            yield from join_tokens(
                piece.start,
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

    A word is as trustworthy as its worst piece. Punctuation does not count."""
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
            worst = min(worst, logprob)
    if text.strip():
        yield Word(offset + start, offset + end, text.strip(), math.exp(worst))
