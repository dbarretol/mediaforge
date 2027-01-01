"""The models that tell a subject from its background."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from mediaforge import downloads
from mediaforge.downloads import Model
from mediaforge.inventory import model

Choice = Literal["birefnet", "rmbg"]
"""Which model cuts out the picture. RMBG is lighter, and BiRefNet a little more precise."""

BIREFNET = model("birefnet-lite")
RMBG = model("rmbg-1.4")
FOR_CUTOUT: dict[Choice, Model] = {"birefnet": BIREFNET, "rmbg": RMBG}

LICENCE_NOTES: dict[Choice, str] = {
    "birefnet": "",
    "rmbg": (
        "RMBG 1.4, by BRIA AI, is for non-commercial use only: "
        "https://bria.ai/bria-huggingface-model-license-agreement/"
    ),
}
"""What a person must know before downloading a model. Empty if there is nothing special."""


def every() -> tuple[Model, ...]:
    return tuple(FOR_CUTOUT.values())


def prepared_folder(root: Path) -> Path:
    """Where BiRefNet is kept as the graphics card needs it, to load it sooner the next time."""
    return root / BIREFNET.folder / "prepared"


def forget_prepared(root: Path) -> None:
    """Delete it. OpenVINO writes it as read-only, which Windows does not delete as it is."""

    def insist(delete: Callable[..., Any], path: str, _: BaseException) -> None:
        try:
            Path(path).chmod(0o700)
            delete(path)
        except OSError:
            pass  # in use: it still counts in on_disk, so what is said to be freed is true

    shutil.rmtree(prepared_folder(root), onexc=insist)


def on_disk(models: tuple[Model, ...], root: Path) -> int:
    size = downloads.on_disk(models, root)
    if BIREFNET in models:
        size += sum(p.stat().st_size for p in prepared_folder(root).rglob("*") if p.is_file())
    return size


def remove(models: tuple[Model, ...], root: Path) -> downloads.Removed:
    """Like downloads.remove, with what was prepared for the graphics card."""
    before = on_disk(models, root)
    if BIREFNET in models:
        forget_prepared(root)
    extra = before - on_disk(models, root)
    removed = downloads.remove(models, root)
    return downloads.Removed(removed.size + extra, removed.freed + extra)
