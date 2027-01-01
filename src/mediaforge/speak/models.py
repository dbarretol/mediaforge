"""The models that read a text aloud in Spanish, each one with the voice of a man and of a woman."""

from typing import Literal

from mediaforge.downloads import Model
from mediaforge.inventory import model

Choice = Literal["piper", "kokoro"]
"""Which model speaks. Piper is much lighter, and Kokoro sounds more natural."""
Voice = Literal["man", "woman"]

PIPER: dict[Voice, Model] = {
    "man": model("piper-es-davefx"),
    "woman": model("piper-es-sharvard"),
}
KOKORO = model("kokoro-82m")

FOR_SPEECH: dict[Choice, dict[Voice, Model]] = {
    "piper": PIPER,
    "kokoro": {"man": KOKORO, "woman": KOKORO},  # a voice is a small file of the same model
}

WORK: dict[Choice, float] = {"piper": 0.05, "kokoro": 0.5}
"""Seconds of work for each second of speech, measured on an Intel i5-1135G7."""


def of(choice: Choice) -> tuple[Model, ...]:
    """Without repeats."""
    return tuple(dict.fromkeys(FOR_SPEECH[choice].values()))


def every() -> tuple[Model, ...]:
    return tuple(one for choice in FOR_SPEECH for one in of(choice))
