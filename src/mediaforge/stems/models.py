"""The models that separate the parts of a song."""

from typing import Literal

from mediaforge.downloads import Model
from mediaforge.inventory import model

Choice = Literal["demucs"]

DEMUCS = model("htdemucs-6s")
FOR_STEMS: dict[Choice, Model] = {"demucs": DEMUCS}

LICENCE_NOTES: dict[Choice, str] = {
    "demucs": (
        "The code of HTDemucs is MIT, but its authors declare no license for the model itself. "
        "Bear it in mind before using it for more than yourself."
    ),
}
"""What a person must know before downloading a model."""


def every() -> tuple[Model, ...]:
    return tuple(FOR_STEMS.values())
