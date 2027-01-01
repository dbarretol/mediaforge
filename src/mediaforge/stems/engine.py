"""What a model that separates songs must do."""

from collections.abc import Callable
from typing import Protocol

import numpy as np
import numpy.typing as npt

RATE = 44_100
CHANNELS = 2

Sound = npt.NDArray[np.float32]
"""Samples from -1 to 1. The last axis is the time, and the one before the channel."""

Stage = Callable[[str, float], None]
"""Called with what is being done, and the part of it done, from 0 to 1."""


class Engine(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def parts(self) -> tuple[str, ...]:
        """What it tells apart, in the order of its results. One is ``vocals``."""
        ...

    @property
    def length(self) -> int:
        """Samples that it takes each time."""
        ...

    def separate(self, piece: Sound) -> Sound:
        """From ``[channel, time]``, of that length, to ``[part, channel, time]``."""
        ...
