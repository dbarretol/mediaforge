"""The YAML file that says where to cut."""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from mediaforge.errors import MediaError
from mediaforge.media.output import check_output, finished_file
from mediaforge.times import format_exact, parse_time


def _seconds(value: object) -> object:
    return parse_time(value) if isinstance(value, str) else value


class CutList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: Path
    breakpoints: Annotated[list[Annotated[float, BeforeValidator(_seconds)]], Field(min_length=1)]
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


def write_cuts(cuts: CutList, out: Path, *, overwrite: bool = False) -> None:
    """The same file that read_cuts reads. A video beside it is named without its folder, so that
    both can be moved together."""
    beside = cuts.input.parent.resolve() == out.parent.resolve()
    data: dict[str, object] = {
        "input": cuts.input.name if beside else str(cuts.input),
        "breakpoints": [format_exact(point) for point in cuts.breakpoints],
    }
    if cuts.exact:
        data["exact"] = True
    if cuts.output_dir is not None:
        data["output_dir"] = str(cuts.output_dir)
    check_output(out, [cuts.input], overwrite=overwrite)
    with finished_file(out, overwrite=overwrite) as part:
        text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=10_000)
        part.write_text(text, encoding="utf-8")
