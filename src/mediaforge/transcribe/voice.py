"""Where someone speaks, found again apart from the engine, to check what it wrote."""

from collections.abc import Iterator
from pathlib import Path

import onnx_asr

from mediaforge.transcribe.models import SILERO
from mediaforge.transcribe.words import RATE, Sound, Span

_BLOCK = 600 * RATE
"""Heard at once: a few seconds of work, so that it can be stopped in between."""


class Voice:
    def __init__(self, root: Path) -> None:
        self._voice = onnx_asr.load_vad("silero", root / SILERO.folder)

    def speech(self, sound: Sound) -> Iterator[Span]:
        for first in range(0, len(sound), _BLOCK):
            offset = first / RATE
            block = sound[first : first + _BLOCK]
            for start, end in self._voice.process(block, sample_rate=RATE).segment():
                yield offset + float(start), offset + float(end)
