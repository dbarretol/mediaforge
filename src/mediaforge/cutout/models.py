"""The models that tell a subject from its background."""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from mediaforge import downloads
from mediaforge.downloads import Model, ModelFile

Choice = Literal["birefnet", "rmbg"]
"""Which model cuts out the picture. RMBG is lighter, and BiRefNet a little more precise."""

BIREFNET = Model(
    "birefnet-lite",
    "onnx-community/BiRefNet_lite-ONNX/resolve/de15b22ba131738a16dff04aab8bdf8dc32e3ac1/onnx",
    (
        ModelFile(
            "model.onnx",
            224_005_088,
            "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333",
        ),
    ),
)
RMBG = Model(
    "rmbg-1.4",
    "briaai/RMBG-1.4/resolve/da1d078376e6691105a5530a374a010627fc60b5/onnx",
    (
        ModelFile(
            "model.onnx",
            176_153_355,
            "8cafcf770b06757c4eaced21b1a88e57fd2b66de01b8045f35f01535ba742e0f",
        ),
    ),
)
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
