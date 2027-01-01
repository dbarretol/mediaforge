"""Models that are downloaded: where they are kept, and how they are checked and removed."""

import hashlib
import os
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.output import finished_file

_BLOCK = 1 << 20


@dataclass(frozen=True)
class ModelFile:
    path: str
    """In the repository. Here it is kept without its folders."""
    size: int
    sha256: str

    @property
    def name(self) -> str:
        return self.path.rpartition("/")[2]


@dataclass(frozen=True)
class Model:
    folder: str
    source: str
    """A repository in Hugging Face, with the exact revision."""
    files: tuple[ModelFile, ...]
    title: str = ""

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)


@dataclass(frozen=True)
class Removed:
    size: int
    freed: int
    """Less than ``size`` if a file has another name (a hard link) that keeps it on the disk."""


def models_folder() -> Path:
    if chosen := os.environ.get("MEDIAFORGE_MODELS"):
        return Path(chosen)
    if local := os.environ.get("LOCALAPPDATA"):
        return Path(local) / "mediaforge" / "models"
    return Path.home() / ".cache" / "mediaforge" / "models"


def address(model: Model, file: ModelFile) -> str:
    return f"https://huggingface.co/{model.source}/{file.path}"


def missing(models: tuple[Model, ...], root: Path) -> list[tuple[Model, ModelFile]]:
    """The files that are not there yet, or have another size."""
    return [
        (model, file)
        for model in models
        for file in model.files
        if not (path := root / model.folder / file.name).is_file()
        or path.stat().st_size != file.size
    ]


def on_disk(models: tuple[Model, ...], root: Path) -> int:
    """Bytes of the files that are there, complete or not."""
    return sum(path.stat().st_size for path in _files(models, root))


def remove(models: tuple[Model, ...], root: Path) -> Removed:
    """Delete the files of these models, and nothing else that may be in the folder."""
    size = freed = 0
    for path in _files(models, root):
        facts = path.stat()
        try:
            path.unlink()
        except OSError as error:
            raise MediaError(
                f"The model file {path} could not be deleted: {error}\n"
                "Close what may be using it, such as another job, and try again."
            ) from error
        size += facts.st_size
        freed += facts.st_size if facts.st_nlink == 1 else 0
    for model in models:
        folder = root / model.folder
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    return Removed(size, freed)


def _files(models: tuple[Model, ...], root: Path) -> list[Path]:
    paths = (root / model.folder / file.name for model in models for file in model.files)
    return [path for path in paths if path.is_file()]


def download(
    files: list[tuple[Model, ModelFile]],
    root: Path,
    *,
    on_progress: Callable[[int], None] | None = None,
    cancel: Event | None = None,
) -> None:
    """Fetch each file and check it. ``on_progress`` gets the bytes received so far."""
    done = 0
    for model, file in files:
        out = root / model.folder / file.name
        out.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with finished_file(out, overwrite=True) as part:
            try:
                url = address(model, file)
                with urllib.request.urlopen(url, timeout=30) as answer, part.open("wb") as target:
                    while block := answer.read(_BLOCK):
                        if cancel is not None and cancel.is_set():
                            raise Cancelled
                        target.write(block)
                        digest.update(block)
                        done += len(block)
                        if on_progress is not None:
                            on_progress(done)
            except OSError as error:
                raise MediaError(
                    f"The model file {file.name} could not be downloaded: {error}\n"
                    "Check the connection and the free space, and try again."
                ) from error
            if digest.hexdigest() != file.sha256:
                raise MediaError(f"The model file {file.name} arrived damaged. Try again.")
