"""The speech models, and which ones each use needs."""

from typing import Literal

from mediaforge.downloads import Model
from mediaforge.inventory import model

Choice = Literal["parakeet", "cohere"]
"""Which model turns the speech into text. Parakeet is the usual one."""

PARAKEET = model("parakeet-tdt-0.6b-v3-int8")
COHERE = model("cohere-transcribe-2.0-q4_k_m")
SILERO = model("silero-vad")
SEGMENTATION = model("pyannote-segmentation-3.0")
TITANET = model("titanet-small")

FOR_TEXT: dict[Choice, Model] = {"parakeet": PARAKEET, "cohere": COHERE}
FOR_ANY = (SILERO,)
"""Needed whichever is chosen."""
FOR_SPEAKERS = (SEGMENTATION, TITANET)


def every() -> tuple[Model, ...]:
    return (*FOR_TEXT.values(), *FOR_ANY, *FOR_SPEAKERS)


def needed(choice: Choice, *, tell_apart: bool) -> tuple[Model, ...]:
    return (FOR_TEXT[choice], *FOR_ANY, *(FOR_SPEAKERS if tell_apart else ()))
