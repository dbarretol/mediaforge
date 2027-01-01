"""What the engines receive and return, whatever they are."""

from collections.abc import Iterator
from typing import Protocol

import numpy as np
import numpy.typing as npt

ACCENT = "es-419"
"""Spanish of Latin America, as espeak-ng calls it. It changes the sounds, not the voice."""

Sound = npt.NDArray[np.float32]
"""One channel, from -1 to 1."""


class Engine(Protocol):
    name: str
    rate: int
    """Samples per second of the sound that it makes."""

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        """The sound of a paragraph, in order and in pieces, so that it can be stopped in between.

        With each one goes the part of the paragraph already said, from 0 to 1."""
        ...
