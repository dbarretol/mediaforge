"""The list of all the models, which is in ``models.toml``."""

import tomllib
from functools import cache
from pathlib import Path

from mediaforge.downloads import Model, ModelFile

FILE = Path(__file__).with_name("models.toml")


@cache
def every() -> tuple[Model, ...]:
    with FILE.open("rb") as file:
        entries = tomllib.load(file)["model"]
    return tuple(
        Model(
            entry["folder"],
            f"{entry['source']}/resolve/{entry['revision']}",
            tuple(ModelFile(one["path"], one["size"], one["sha256"]) for one in entry["file"]),
            entry["title"],
        )
        for entry in entries
    )


def model(folder: str) -> Model:
    return next(one for one in every() if one.folder == folder)
