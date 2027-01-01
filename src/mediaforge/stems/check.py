"""Whether the parts last as the original, have sound, and make the song together.

It decodes the files again: it knows nothing of how they were made."""

import subprocess
from collections.abc import Generator, Sequence
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, NO_WINDOW, find_tool
from mediaforge.media.packets import Checked
from mediaforge.media.probe import Media, Stream
from mediaforge.stems.engine import RATE, Sound
from mediaforge.times import format_time

_BLOCK = 2 * RATE
"""One second of stereo."""
_NOTHING: Sound = np.empty(0, np.float32)
_LATE = 0.1
"""Seconds. An M4A can end a few hundredths later."""
_SILENT = 10 ** (-60 / 20)
_ALIKE = 0.1
"""Part of the energy of the song that may be missing or added. In the tests it was 0.01."""


def check_stems(
    media: Media,
    stream: Stream,
    files: Sequence[Path],
    cancel: Event | None = None,
    *,
    may_lack: bool = False,
) -> Checked:
    """``may_lack`` says that it is normal for a part to be silent, as an instrument that the song
    does not have."""
    checked = Checked()
    filters = f"aresample={RATE}:async=1:first_pts=0"
    sources = [_blocks(media.path, stream.index, filters), *(_blocks(file, 0) for file in files)]
    lengths = [0] * len(sources)
    energy = [0.0] * len(sources)
    # Of the song with itself, with the sum, and of the sum with itself: the results may all be
    # quieter than the song, so the best volume is found before comparing.
    song_sum = sum_sum = 0.0
    try:
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled
            blocks = [next(source, _NOTHING) for source in sources]
            if not any(len(block) for block in blocks):
                break
            for number, block in enumerate(blocks):
                lengths[number] += len(block)
                energy[number] += float(np.dot(block, block))
            size = min(len(block) for block in blocks)
            together = np.sum([block[:size] for block in blocks[1:]], axis=0)
            song_sum += float(np.dot(blocks[0][:size], together))
            sum_sum += float(np.dot(together, together))
    finally:
        for source in sources:
            source.close()

    seconds = [length / _BLOCK for length in lengths]
    wrong = [
        f"{file.name} lasts {format_time(length)}, and the original {format_time(seconds[0])}."
        for file, length in zip(files, seconds[1:], strict=True)
        if abs(length - seconds[0]) > _LATE
    ]
    checked.warnings.extend(wrong)
    if not wrong:
        checked.facts.append(
            f"{'both' if len(files) == 2 else 'all'} last "
            f"{format_time(seconds[0]).partition('.')[0]}, as the song"
        )
    silent = [
        file.name
        for file, total, length in zip(files, energy[1:], lengths[1:], strict=True)
        if (total / max(1, length)) ** 0.5 < _SILENT
    ]
    if may_lack and len(silent) < len(files):
        if silent:
            checked.facts.append(f"almost silent, if the song has them at all: {', '.join(silent)}")
    else:
        checked.warnings.extend(
            f"{name} is almost silent: that part was not found." for name in silent
        )
    if energy[0]:
        left = 1 - song_sum**2 / (energy[0] * sum_sum) if sum_sum else 1.0
        if left > _ALIKE or song_sum <= 0:
            checked.warnings.append("Together, they do not sound like the original. Listen to it.")
        else:
            checked.facts.append("together they make the song")
    return checked


def _blocks(path: Path, index: int, filters: str = "") -> Generator[Sound]:
    """A track in stereo, second by second, with both channels mixed in one row."""
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", *LOOK_FURTHER]
    command += ["-i", str(path), "-map", f"0:{index}", *(["-af", filters] if filters else [])]
    command += ["-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"]
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    ) as process:
        assert process.stdout is not None
        try:
            while data := process.stdout.read(_BLOCK * 4):
                yield np.frombuffer(data, np.float32)
        except BaseException:
            process.kill()
            raise
    if process.returncode:
        raise MediaError(f"{path.name} could not be read to the end.")
