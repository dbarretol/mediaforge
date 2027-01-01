"""Whether the cutout written has the picture's size and colours, and looks like a cutout."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from mediaforge.media.packets import Checked

_NOTHING = 0.001
_EVERYTHING = 0.995
_GLASSY = 0.18
"""Part of what is seen that is half transparent. In the tests, glass, smoke and fire were above."""
_ORIENTATION = 0x0112
_CLOSE = 6
"""Levels of 255, on average, that a format with loss can move the colours."""


def check_cutout(original: Path, written: Path) -> Checked:
    checked = Checked()
    with Image.open(written) as opened:
        result = np.asarray(opened.convert("RGBA"))
        exact = opened.format != "WEBP"
    with Image.open(original) as opened:
        turned = opened.getexif().get(_ORIENTATION, 1) >= 5
        size = opened.size[::-1] if turned else opened.size
        # Only these are kept as they were. The others are converted, and a note says it.
        plain = opened.mode == "RGB"
        before = np.asarray(ImageOps.exif_transpose(opened)) if plain else None
    if result.shape[1::-1] != size:
        width, height = result.shape[1::-1]
        checked.warnings.append(
            f"The cutout is of {width}x{height} pixels, and the picture of {size[0]}x{size[1]}."
        )
        return checked
    checked.facts.append(f"{size[0]}x{size[1]} pixels, as the original")

    alpha = result[..., 3]
    whole = alpha == 255
    if before is not None and whole.any():
        now, then = result[..., :3][whole], before[whole]
        if np.array_equal(now, then):
            checked.facts.append("the subject has its colours")
        elif not exact and np.abs(now.astype(np.int16) - then).mean() < _CLOSE:
            checked.facts.append("the subject has almost its colours")
        else:
            checked.warnings.append("The colours of the subject are not those of the picture.")

    seen = alpha > 25
    share = float(seen.mean())
    if share < _NOTHING:
        checked.warnings.append("No subject was found: the cutout is empty.")
    elif share > _EVERYTHING:
        checked.warnings.append("No background was found: the whole picture stays.")
    else:
        checked.facts.append(f"{share:.0%} of the picture stays")
        if float((seen & (alpha < 230)).sum() / seen.sum()) > _GLASSY:
            checked.warnings.append(
                "Much of the subject is half transparent. Glass, smoke and fire often come out "
                "wrong: look at the result."
            )
    return checked
