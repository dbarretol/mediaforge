"""What the engines receive and return, whatever they are."""

from collections.abc import Callable
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt
from PIL import Image

SIDE = 1024
"""Pixels. The models look at every picture as a square of this size."""

Alpha = npt.NDArray[np.floating[Any]]
"""How much of each pixel is seen, from 0 (background) to 1 (subject)."""

Stage = Callable[[str, float], None]
"""Called with what is being done, and the part of it that is finished, from 0 to 1."""


class Engine(Protocol):
    name: str
    notes: list[str]
    """What to know about how it worked, such as why the graphics card is not used."""

    def mask(self, picture: Image.Image, report: Stage) -> Alpha:
        """The subject of an RGB picture, in a square of SIDE pixels.

        ``report`` is told what takes long. It can stop the work, by raising Cancelled."""
        ...


def as_input(picture: Image.Image, mean: list[float], deviation: list[float]) -> Alpha:
    small = picture.resize((SIDE, SIDE), Image.Resampling.BILINEAR)
    pixels = np.asarray(small, dtype=np.float32) / 255
    pixels = (pixels - np.array(mean, np.float32)) / np.array(deviation, np.float32)
    return pixels.transpose(2, 0, 1)[None]
