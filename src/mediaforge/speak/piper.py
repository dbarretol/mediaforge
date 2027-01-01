"""Piper, on the processor: about 3 seconds of work for each minute of sound."""

from collections.abc import Iterator
from pathlib import Path

from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig

from mediaforge.speak.engine import ACCENT, Sound
from mediaforge.speak.models import PIPER, Voice

_SPEAKER: dict[Voice, int | None] = {"man": None, "woman": 1}
"""The model of the woman has a man too, who is 0."""


class Piper:
    name = "Piper"

    def __init__(self, root: Path, voice: Voice = "man") -> None:
        model = PIPER[voice]
        self._voice = PiperVoice.load(root / model.folder / model.files[0].name)
        self._how = SynthesisConfig(speaker_id=_SPEAKER[voice])
        self._voice.config.espeak_voice = ACCENT  # the voices are from Spain
        self.rate = self._voice.config.sample_rate

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        # A sentence takes a fraction of a second, so nobody misses how much is left.
        for piece in self._voice.synthesize(paragraph, self._how):
            yield piece.audio_float_array, 0.0
