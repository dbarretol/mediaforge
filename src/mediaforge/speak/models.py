"""The models that read a text aloud. Each one has one voice, of a man, in Spanish."""

from typing import Literal

from mediaforge.downloads import Model
from mediaforge.inventory import model

Choice = Literal["piper", "kokoro"]
"""Which model speaks. Piper is much lighter, and Kokoro sounds more natural."""

PIPER = model("piper-es-davefx")
KOKORO = model("kokoro-82m")

FOR_SPEECH: dict[Choice, Model] = {"piper": PIPER, "kokoro": KOKORO}

WORK: dict[Choice, float] = {"piper": 0.05, "kokoro": 0.5}
"""Seconds of work for each second of speech, measured on an Intel i5-1135G7."""


def every() -> tuple[Model, ...]:
    return tuple(FOR_SPEECH.values())
