"""Writing the cutout of a picture."""

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

from PIL import Image

from mediaforge.cutout.check import check_cutout
from mediaforge.cutout.engine import Alpha, Engine, Stage
from mediaforge.cutout.models import Choice
from mediaforge.cutout.outline import Outline, mask_inside
from mediaforge.cutout.picture import cut, for_the_model, read_picture
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.files import CUTOUT_ENDING
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check

Format = Literal["png", "webp"]
"""How the result is written. PNG keeps everything, and WebP takes several times less."""

_QUALITY = 90
_WEBP_SIDE = 16383
"""Pixels. WebP cannot hold more."""


@dataclass(frozen=True)
class Cutout:
    file: Path
    notes: list[str]
    checked: Checked


def output_name(picture: Path, model: Choice, kind: Format = "png", number: int = 1) -> str:
    ending = f"_{number}" if number > 1 else ""
    return f"{picture.stem}{CUTOUT_ENDING}_{model}{ending}.{kind}"


def _free(picture: Path, folder: Path, model: Choice, kind: Format) -> Path:
    """The first name that is not taken, so that earlier cutouts stay."""
    paths = (folder / output_name(picture, model, kind, n) for n in itertools.count(1))
    return next(path for path in paths if not path.exists())


def cut_out(
    path: Path,
    folder: Path,
    load: Callable[[], Engine],
    *,
    model: Choice,
    kind: Format = "png",
    outlines: Sequence[Outline] = (),
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Cutout:
    """Write the picture in ``folder`` without its background, at its own size.

    ``model`` is the one that ``load`` gives, for the name. If there is a cutout already, the new
    one gets a number, unless ``overwrite`` asks to replace the first.
    With ``outlines``, only what is inside them is looked at, and the rest goes."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    first = folder / output_name(path, model, kind)
    out = first if overwrite else _free(path, folder, model, kind)
    check_output(out, [path], overwrite=overwrite)
    stage("Reading the picture", 0)
    picture = read_picture(path)
    if kind == "webp" and max(picture.image.size) > _WEBP_SIDE:
        raise MediaError(f"{path.name} is too big for WebP. Choose PNG.")
    engine = load()

    def find(image: Image.Image, number: int = 0) -> Alpha:
        share = 0.6 / max(1, len(outlines))
        return engine.mask(
            image, lambda text, done: stage(text, 0.1 + share * (number + min(done, 1)))
        )

    seen = for_the_model(picture)
    mask = mask_inside(seen, outlines, find) if outlines else find(seen)
    stage("Cleaning the edge", 0.7)
    result = cut(picture, mask)
    stage("Writing", 0.8)
    with finished_file(out, overwrite=overwrite) as part:
        if kind == "webp":
            result.save(part, "WEBP", quality=_QUALITY, icc_profile=picture.profile)
        else:
            result.save(part, "PNG", icc_profile=picture.profile)
        stage("Writing", 0.9)
    stage("Checking", 0.9)
    checked = try_to_check(lambda: check_cutout(path, out))
    notes = [*picture.notes, *engine.notes]
    if kind == "webp":
        notes.append("WebP loses a little of the colours, to take less. The transparency is exact.")
    engine.notes.clear()  # it is shared by many pictures, and says each thing once
    return Cutout(out, notes, checked)
