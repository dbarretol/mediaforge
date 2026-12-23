"""The YAML file that says where to cut."""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from mediaforge.errors import MediaError
from mediaforge.times import parse_time


class CutList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: Path
    breakpoints: Annotated[list[Annotated[float, BeforeValidator(parse_time)]], Field(min_length=1)]
    exact: bool = False
    output_dir: Path | None = None


def read_cuts(path: Path) -> CutList:
    """Relative paths in the file count from the folder where it is."""
    try:
        # BaseLoader leaves every value as text: YAML would read 10:20:30 as one number.
        data = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=yaml.BaseLoader)
        cuts = CutList.model_validate(data)
    except (OSError, UnicodeDecodeError) as error:
        raise MediaError(f"{path} could not be read: {error}") from error
    except yaml.YAMLError as error:
        raise MediaError(
            f"{path.name} is not valid YAML: {error}\n"
            "Write Windows paths without quotes, or in single quotes."
        ) from error
    except ValidationError as error:
        problems = [
            f"- {'.'.join(map(str, e['loc'])) or 'file'}: {e['msg'].removeprefix('Value error, ')}"
            for e in error.errors()
        ]
        raise MediaError(f"{path.name} has mistakes:\n" + "\n".join(problems)) from error
    folder = path.resolve().parent
    cuts.input = folder / cuts.input
    if cuts.output_dir is not None:
        cuts.output_dir = folder / cuts.output_dir
    return cuts
