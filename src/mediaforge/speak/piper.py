"""Piper, on the processor: about 3 seconds of work for each minute of sound."""

from collections.abc import Iterator
from pathlib import Path

from piper_tts import PiperVoice

from mediaforge.speak.engine import ACCENT, Sound
from mediaforge.speak.models import PIPER


class Piper:
    name = "Piper"

    def __init__(self, root: Path) -> None:
        self._voice = PiperVoice.load(root / PIPER.folder / PIPER.files[0].name)
        self._voice.config.espeak_voice = ACCENT  # the voice is from Spain
        self.rate = self._voice.config.sample_rate

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        # A sentence takes a fraction of a second, so nobody misses how much is left.
        for piece in self._voice.synthesize(paragraph):
            yield piece.audio_float_array, 0.0
