"""Writing the cutout of a picture."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from mediaforge.cutout.check import check_cutout
from mediaforge.cutout.engine import Engine, Stage
from mediaforge.cutout.picture import cut, for_the_model, read_picture
from mediaforge.errors import Cancelled
from mediaforge.media.files import CUTOUT_ENDING
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check


@dataclass(frozen=True)
class Cutout:
    file: Path
    notes: list[str]
    checked: Checked


def output_name(picture: Path) -> str:
    return f"{picture.stem}{CUTOUT_ENDING}.png"


def cut_out(
    path: Path,
    folder: Path,
    load: Callable[[], Engine],
    *,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Cutout:
    """Write the picture in ``folder`` without its background, as PNG and at its own size."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    out = folder / output_name(path)
    check_output(out, [path], overwrite=overwrite)
    stage("Reading the picture", 0)
    picture = read_picture(path)
    engine = load()
    mask = engine.mask(for_the_model(picture), lambda text, done: stage(text, 0.1 + 0.6 * done))
    stage("Cleaning the edge", 0.7)
    result = cut(picture, mask)
    stage("Writing", 0.8)
    with finished_file(out, overwrite=overwrite) as part:
        result.save(part, "PNG", icc_profile=picture.profile)
        stage("Writing", 0.9)
    stage("Checking", 0.9)
    checked = try_to_check(lambda: check_cutout(path, out))
    notes = [*picture.notes, *engine.notes]
    engine.notes.clear()  # it is shared by many pictures, and says each thing once
    return Cutout(out, notes, checked)
