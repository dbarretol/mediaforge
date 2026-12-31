"""Reading a picture as it is meant to be seen, and taking its background away."""

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from mediaforge.cutout.engine import Alpha
from mediaforge.errors import MediaError

Pixels = npt.NDArray[np.uint8]

_SMALL = 1024
"""Pixels. The colours of the background change slowly, so they are worked out at this size."""


@dataclass(frozen=True)
class Picture:
    image: Image.Image
    """In RGB, and turned as it is shown."""
    alpha: Alpha | None
    """What was transparent already, or None."""
    profile: bytes | None
    """What its colours mean. The result keeps it."""
    notes: list[str] = field(default_factory=list)


def read_picture(path: Path) -> Picture:
    if path.suffix.lower() in {".heic", ".heif"}:
        raise MediaError(
            f"{path.name} is a HEIC picture, which cannot be read. Save it as JPEG or PNG first."
        )
    try:
        with Image.open(path) as opened:
            return _read(opened)
    except Image.DecompressionBombError as error:
        raise MediaError(f"{path.name} is too big: {error}") from error
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise MediaError(f"{path.name} cannot be read as a picture: {error}") from error


def _read(opened: Image.Image) -> Picture:
    notes = []
    if opened.format in {"GIF", "WEBP", "PNG", "TIFF"} and getattr(opened, "n_frames", 1) > 1:
        notes.append("It has several pictures: only the first one is used.")
    if opened.mode.startswith("I") or opened.mode == "F" or _is_deep(opened):
        notes.append("It has more than 8 bits for each colour, and the result has 8.")
    profile: bytes | None = opened.info.get("icc_profile")
    image = ImageOps.exif_transpose(opened)
    if image.mode.startswith("I") or image.mode == "F":
        values = np.asarray(image, np.float32)
        # Pillow keeps the greys of 16 bits as they are, and would cut them at 255.
        image = Image.fromarray((values / max(float(values.max()), 255.0) * 255).astype(np.uint8))
    alpha: Alpha | None = None
    if image.has_transparency_data:
        image = image.convert("RGBA")
        if image.getchannel("A").getextrema()[0] != 255:
            alpha = np.asarray(image.getchannel("A"), np.float32) / 255
            notes.append("It had transparent parts already, and they stay.")
    if image.mode == "CMYK":
        notes.append("Its colours were for printing (CMYK), and were converted for the screen.")
        image, profile = _from_print(image, profile), None
    elif image.mode in {"L", "1", "LAB", "YCbCr", "HSV"}:
        profile = None  # it describes those colours, not RGB
    return Picture(image.convert("RGB"), alpha, profile, notes)


def _is_deep(opened: Image.Image) -> bool:
    tiles: list[Any] = getattr(opened, "tile", None) or []
    return any(";16" in str(tile[3]) for tile in tiles if len(tile) > 3)


def _from_print(image: Image.Image, profile: bytes | None) -> Image.Image:
    if profile:
        try:
            screen = ImageCms.createProfile("sRGB")
            changed = ImageCms.profileToProfile(
                image, ImageCms.ImageCmsProfile(BytesIO(profile)), screen, outputMode="RGB"
            )
            if changed is not None:
                return changed
        except (ImageCms.PyCMSError, OSError):
            pass
    return image.convert("RGB")


def for_the_model(picture: Picture) -> Image.Image:
    """What was transparent is put on white, as its hidden colours can be anything."""
    if picture.alpha is None:
        return picture.image
    seen = picture.alpha[..., None]
    pixels = np.asarray(picture.image, np.float32) * seen + 255 * (1 - seen)
    return Image.fromarray(np.rint(pixels).astype(np.uint8))


def cut(picture: Picture, mask: Alpha) -> Image.Image:
    """The picture with its background transparent, at its own size."""
    grown = Image.fromarray(mask).resize(picture.image.size, Image.Resampling.BILINEAR)
    alpha = np.asarray(grown, np.float32).clip(0, 1)
    pixels = np.asarray(picture.image)
    levels = np.rint(alpha * 255).astype(np.uint8)
    colours = without_background(pixels, levels)
    if picture.alpha is not None:
        levels = np.rint(alpha * picture.alpha * 255).astype(np.uint8)
    # What is not seen has no colour: otherwise the background would still be in the file.
    colours[levels == 0] = 0
    return Image.fromarray(np.dstack([colours, levels]))


def without_background(pixels: Pixels, levels: Pixels) -> Pixels:
    """The subject's own colours, where the edge mixes them with those of the background.

    The rest is not touched. Blur-fusion foreground estimation, by Germer et al., 2020."""
    result = pixels.copy()
    edge = (levels > 0) & (levels < 255)
    if not edge.any():
        return result
    height, width = levels.shape
    scale = min(1.0, _SMALL / max(width, height))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    image = np.asarray(Image.fromarray(pixels).resize(size, Image.Resampling.BOX), np.float32)
    alpha = np.asarray(Image.fromarray(levels).resize(size, Image.Resampling.BOX), np.float32)
    alpha = alpha[..., None] / 255
    front = back = image
    for reach in (max(size) // 28, max(size) // 180):
        front, back = _estimate(image, alpha, front, back, max(1, reach))
    rows, columns = np.nonzero(edge)
    at = (
        np.minimum((rows * scale).astype(int), size[1] - 1),
        np.minimum((columns * scale).astype(int), size[0] - 1),
    )
    seen = levels[edge].astype(np.float32)[:, None] / 255
    result[edge] = np.rint(_closer(pixels[edge].astype(np.float32), seen, front[at], back[at])[0])
    return result


def _estimate(
    image: Alpha, alpha: Alpha, front: Alpha, back: Alpha, reach: int
) -> tuple[Alpha, Alpha]:
    seen = _blur(alpha, reach)
    front = _blur(front * alpha, reach) / np.maximum(seen, 1e-4)
    back = _blur(back * (1 - alpha), reach) / np.maximum(1 - seen, 1e-4)
    return _closer(image, alpha, front, back)


def _closer(image: Alpha, alpha: Alpha, front: Alpha, back: Alpha) -> tuple[Alpha, Alpha]:
    """Move both colours as little as possible until, mixed, they give the picture."""
    away = (image - alpha * front - (1 - alpha) * back) / (alpha**2 + (1 - alpha) ** 2 + 1e-4)
    return np.clip(front + alpha * away, 0, 255), np.clip(back + (1 - alpha) * away, 0, 255)


def _blur(values: Alpha, reach: int) -> Alpha:
    """The mean of the square that reaches so many pixels to each side."""
    for axis in (0, 1):
        length = values.shape[axis]
        sums = np.cumsum(values, axis=axis, dtype=np.float64)
        sums = np.concatenate([np.zeros_like(np.take(sums, [0], axis)), sums], axis=axis)
        first = np.maximum(np.arange(length) - reach, 0)
        last = np.minimum(np.arange(length) + reach + 1, length)
        count = (last - first).reshape((-1, 1, 1) if axis == 0 else (1, -1, 1))
        values = ((np.take(sums, last, axis) - np.take(sums, first, axis)) / count).astype(
            np.float32
        )
    return values
