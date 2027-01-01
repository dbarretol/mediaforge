"""Looking only at what a person drew around.

A background full of things competes with the subject, and the model can take them for it. Inside
the outline there is nothing else. The zone is cut from the picture: if the rest were painted over
instead, the model would take the shape of the outline for the subject."""

from collections.abc import Callable, Sequence

import numpy as np
from PIL import Image, ImageDraw

from mediaforge.cutout.engine import Alpha
from mediaforge.errors import MediaError

Outline = Sequence[tuple[float, float]]
"""Its points, from 0 to 1 of the width and of the height of the picture as it is shown."""

_SMALLEST = 16
"""Pixels. With less, there is nothing to see."""


def mask_inside(
    image: Image.Image, outlines: Sequence[Outline], find: Callable[[Image.Image, int], Alpha]
) -> Alpha:
    """The subjects inside the outlines, at the size of the picture. The rest is background.

    ``find`` gets each zone and its number, and gives its mask at any size."""
    width, height = image.size
    whole = np.zeros((height, width), np.float32)
    for number, outline in enumerate(outlines):
        points = [(x * width, y * height) for x, y in outline]
        drawn = Image.new("1", image.size)
        if len(points) > 2:
            ImageDraw.Draw(drawn).polygon(points, fill=1)
        box = drawn.getbbox()
        if box is None or min(box[2] - box[0], box[3] - box[1]) < _SMALLEST:
            raise MediaError("What you drew is too small. Draw around what you want to keep.")
        zone = image.crop(box)
        mask = Image.fromarray(find(zone, number).astype(np.float32))
        found = np.asarray(mask.resize(zone.size, Image.Resampling.BILINEAR)).clip(0, 1)
        part = whole[box[1] : box[3], box[0] : box[2]]
        np.maximum(part, found * np.asarray(drawn.crop(box)), out=part)
    return whole
