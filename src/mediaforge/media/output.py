"""Writing a result so that an unfinished file never has the final name."""

import os
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mediaforge.errors import MediaError


def check_output(out: Path, inputs: list[Path], *, overwrite: bool) -> None:
    if not out.parent.is_dir():
        raise MediaError(f"The folder {out.parent} does not exist.")
    if not out.exists():
        return
    if any(out.samefile(path) for path in inputs):
        raise MediaError("The result cannot replace one of the originals. Choose another name.")
    if not out.is_file():
        raise MediaError(f"{out} is not a file.")
    if not overwrite:
        raise MediaError(f"{out} already exists. Use --overwrite to replace it.")


@contextmanager
def finished_file(out: Path, *, overwrite: bool) -> Iterator[Path]:
    """A temporary path beside ``out`` that takes its name only if the block succeeds."""
    part = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:8]}.part{out.suffix}")
    try:
        yield part
        if out.exists() and not overwrite:  # it appeared while working
            raise MediaError(f"{out} already exists. Use --overwrite to replace it.")
        try:
            os.replace(part, out)
        except PermissionError as error:
            raise MediaError(f"{out} is in use by another program.") from error
    finally:
        part.unlink(missing_ok=True)


@contextmanager
def finished_files(outs: list[Path], *, overwrite: bool) -> Iterator[Path]:
    """A work folder for several results in one folder: all take their place, or none does.

    The block must leave there one file with the name of each result."""
    work = outs[0].with_name(f"{uuid.uuid4().hex[:8]}.part")
    work.mkdir()
    old = work / "old"
    done: list[Path] = []
    try:
        yield work
        for out in outs:
            if out.exists() and not overwrite:
                raise MediaError(f"{out} already exists. Use --overwrite to replace it.")
            try:
                if out.exists():
                    old.mkdir(exist_ok=True)
                    os.replace(out, old / out.name)
                done.append(out)
                os.replace(work / out.name, out)
            except PermissionError as error:
                raise MediaError(f"{out} is in use by another program.") from error
    except BaseException:
        for out in done:
            if (old / out.name).exists():
                os.replace(old / out.name, out)
            else:
                out.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


@contextmanager
def finished_folder(out: Path, *, overwrite: bool) -> Iterator[Path]:
    """A work folder beside ``out`` that takes its name only if the block succeeds."""
    work, old = (out.with_name(f"{uuid.uuid4().hex[:8]}.part") for _ in range(2))
    work.mkdir()
    try:
        yield work
        if out.exists():
            if not overwrite:
                raise MediaError(f"{out} already exists. Use --overwrite to replace it.")
            _rename(out, old)
        try:
            _rename(work, out)
        except MediaError:
            if old.exists():
                old.rename(out)
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if out.exists():
            shutil.rmtree(old, ignore_errors=True)


def _rename(folder: Path, name: Path) -> None:
    try:
        folder.rename(name)
    except PermissionError as error:
        raise MediaError(f"{folder} is in use by another program.") from error
