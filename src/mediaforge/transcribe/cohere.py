"""Speech to text with Cohere Transcribe 2, on the graphics card if it can."""

import os
import weakref
from collections.abc import Iterable, Iterator
from pathlib import Path

import onnx_asr
import transcribe_cpp

from mediaforge.errors import MediaError
from mediaforge.transcribe.models import COHERE, SILERO
from mediaforge.transcribe.words import RATE, Sound, Word

Span = tuple[float, float]

_BLOCK = 60.0
"""Seconds of speech given at once, more or less. The model says nothing until it ends a block, so
this is also how often there is progress, and how long it can take to stop."""

_CUT = 0.3
"""Seconds of silence where a block can end."""

_LOST = 3.0
"""Seconds of speech without a word that are listened to again."""


class Cohere:
    name = "Cohere Transcribe 2"
    caution = (
        "This model does not say which words are doubtful, and where languages are mixed it can "
        "leave sentences out: check what matters against the recording."
    )

    def __init__(self, root: Path) -> None:
        transcribe_cpp.set_log_callback(None)
        self._voice = onnx_asr.load_vad("silero", root / SILERO.folder)
        try:
            model = transcribe_cpp.Model(root / COHERE.folder / COHERE.files[0].name)
            # At once, not when Python tidies up: until then, its memory is taken and Windows does
            # not let anyone delete the file.
            weakref.finalize(self, model.close)
            self._session = model.session(n_threads=max(1, (os.cpu_count() or 2) // 2))
        except transcribe_cpp.TranscribeError as error:
            raise _failed(error) from error

    def words(self, sound: Sound) -> Iterator[Word]:
        for block in blocks(self._voice.process(sound, sample_rate=RATE).segment()):
            start, end = block[0][0], block[-1][1]
            found = self._hear(sound, start, end)
            # Where languages are mixed, the model keeps one and leaves the other out, without a
            # sign. Alone, what it left out usually comes out well.
            for a, b in lost(block, found):
                found += self._hear(sound, a, b)
            yield from sorted(found, key=lambda word: word.start)

    def _hear(self, sound: Sound, start: float, end: float) -> list[Word]:
        part = sound[round(start * RATE) : round(end * RATE)]
        try:
            result = self._session.run(part, timestamps="word")  # pyright: ignore[reportArgumentType]
        except transcribe_cpp.TranscribeError as error:
            raise _failed(error) from error
        return [
            Word(start + word.t0_ms / 1000, start + word.t1_ms / 1000, text, None)
            for word in result.words
            if (text := word.text.strip())
        ]


def blocks(speech: Iterable[Span]) -> Iterator[list[Span]]:
    """Stretches of speech put together until there is enough, and a silence to cut at."""
    block: list[Span] = []
    for start, end in speech:
        if block and start - block[-1][1] >= _CUT and block[-1][1] - block[0][0] >= _BLOCK:
            yield block
            block = []
        block.append((start, end))
    if block:
        yield block


def lost(speech: list[Span], words: list[Word]) -> list[Span]:
    """Where there is speech, but no words."""
    gaps: list[Span] = []
    before = speech[0][0]
    for start, end in [*((word.start, word.end) for word in words), (speech[-1][1], 0.0)]:
        inside = [(max(a, before), min(b, start)) for a, b in speech if a < start and b > before]
        if sum(b - a for a, b in inside) >= _LOST:
            gaps.append((inside[0][0], inside[-1][1]))
        before = max(before, end)
    return gaps


def _failed(error: Exception) -> MediaError:
    return MediaError(
        f"Cohere Transcribe 2 failed: {error}\nTry again, or use the other model, Parakeet."
    )
