"""The parts of a song together again, each as loud as the person wants."""

import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.files import MIX_ENDING
from mediaforge.media.output import check_output, finished_file
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.stems.check import check_mix
from mediaforge.stems.engine import CHANNELS, RATE, Stage
from mediaforge.stems.run import CODECS, NAMES, Format, Found, find_results

LOUDEST = 2.0
"""The most that a part can be raised: twice, which is 6 dB."""
_VOICE, _MUSIC = NAMES["voice"]
_BLOCK = 60 * RATE * CHANNELS


@dataclass(frozen=True)
class Mixed:
    file: Path
    notes: list[str]
    checked: Checked


def last_result(path: Path, folder: Path) -> Found:
    found = find_results(path, folder)
    if not found:
        raise MediaError(f"{path.name} has no parts in {folder}. Separate it first.")
    return found[0]


def mix(
    path: Path,
    found: Found,
    volumes: Mapping[str, float],
    *,
    kind: Format = "wav",
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Mixed:
    """Write the mix of a song beside its parts. Without ``overwrite``, later ones get a number.

    ``volumes`` has the parts by their name: 1 is as in the song, and 0 leaves it out. Those that
    are not there stay as in the song."""

    def stage(text: str, done: float) -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if on_stage is not None:
            on_stage(text, done)

    parts = choose(found, volumes)
    folder = found.files[0].parent
    out, number = folder / f"{path.stem}{MIX_ENDING}.{kind}", 1
    while out.exists() and not overwrite:
        number += 1
        out = folder / f"{path.stem}{MIX_ENDING}_{number}.{kind}"
    check_output(out, [path, *found.files], overwrite=overwrite)
    notes: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mediaforge-", ignore_cleanup_errors=True) as place:
        raw = Path(place) / "mix.f32"
        stage("Mixing", 0)
        inputs = [text for file, _ in parts for text in ("-i", str(file))]
        levels = [
            f"[{n}:a:0]volume={volume:.6f}:precision=float[v{n}]"
            for n, (_, volume) in enumerate(parts)
        ]
        joined = "".join(f"[v{n}]" for n in range(len(parts)))
        graph = ";".join([*levels, f"{joined}amix=inputs={len(parts)}:normalize=0[mix]"])
        sound = ["-f", "f32le", "-ar", str(RATE), "-ac", str(CHANNELS)]
        # In decimals, which cannot be distorted, to see how loud it is before writing it.
        run_ffmpeg(
            [*inputs, "-filter_complex", graph, "-map", "[mix]", *sound, str(raw)], cancel=cancel
        )
        peak = _peak(raw)
        gain = min(1.0, 1 / peak) if peak else 1.0
        if gain < 1:
            notes.append(
                f"The mix is {-20 * np.log10(gain):.1f} dB quieter than you asked, as it would be "
                "distorted otherwise."
            )
        stage("Writing", 0.5)
        with finished_file(out, overwrite=overwrite) as part:
            lower = ["-af", f"volume={gain:.8f}:precision=float"] if gain < 1 else []
            run_ffmpeg([*sound, "-i", str(raw), *lower, *CODECS[kind], str(part)], cancel=cancel)
    if on_stage is not None:
        on_stage("Checking", 0.8)
    return Mixed(out, notes, try_to_check(lambda: check_mix(parts, out, cancel)))


def choose(found: Found, volumes: Mapping[str, float]) -> list[tuple[Path, float]]:
    """The files that are heard, with their volume. The music and its instruments never go both."""
    files = dict(zip(found.names, found.files, strict=True))
    if unknown := [name for name in volumes if name not in files]:
        raise MediaError(f"There is no {', '.join(unknown)} here. There is {', '.join(files)}.")
    if not all(0 <= volume <= LOUDEST for volume in volumes.values()):
        raise MediaError(f"A volume goes from 0 to {LOUDEST:.0%}.")
    instruments = [name for name in files if name not in NAMES["voice"]]
    asked = [name for name in instruments if name in volumes]
    if asked and _MUSIC in volumes:
        raise MediaError(
            f"{_MUSIC} is the sum of the instruments: give its volume, or that of each one."
        )
    chosen = {name: volumes.get(name, 1.0) for name in files if name != _MUSIC}
    same = {chosen[name] for name in instruments}
    if _MUSIC in files and len(same) < 2:
        # All the instruments alike: their sum has them already, with less rounding.
        music = same.pop() if asked else volumes.get(_MUSIC, 1.0)
        chosen = {_VOICE: chosen[_VOICE], _MUSIC: music}
    heard = [(files[name], volume) for name, volume in chosen.items() if volume > 0]
    if not heard:
        raise MediaError("Nothing would be heard: raise the volume of some part.")
    return heard


def _peak(raw: Path) -> float:
    with raw.open("rb") as file:
        peak = 0.0
        while len(block := np.fromfile(file, np.float32, _BLOCK)):
            peak = max(peak, float(np.abs(block).max()))
    return peak
