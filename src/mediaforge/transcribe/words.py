"""What the engines return, whatever they are."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from threading import Event
from typing import Protocol

import numpy as np
import numpy.typing as npt

RATE = 16_000
"""Samples per second of the sound that the engines receive."""

Sound = npt.NDArray[np.float32]
"""One channel, from -1 to 1, at RATE."""

Span = tuple[float, float]
"""When something starts and ends, in seconds."""

Fraction = Callable[[float], None]
"""Called with the part of the work done, from 0 to 1."""


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str
    """With its punctuation, and no spaces around."""
    confidence: float | None
    """From 0 to 1, or None if the engine does not say."""
    speaker: int | None = None


@dataclass(frozen=True)
class Turn:
    """A stretch in which one person speaks. Turns can overlap."""

    start: float
    end: float
    speaker: int


class Engine(Protocol):
    name: str
    caution: str
    """What to know before trusting the text. Empty if there is nothing special."""

    def words(self, sound: Sound) -> Iterable[Word]:
        """The words in order, as they are recognised."""
        ...


class SpeechFinder(Protocol):
    def speech(self, sound: Sound) -> Iterable[Span]:
        """Where someone speaks, in order."""
        ...


class SpeakerFinder(Protocol):
    def turns(
        self, sound: Sound, *, on_progress: Fraction | None = None, cancel: Event | None = None
    ) -> list[Turn]: ...
