"""How loud a track is along its time, to draw it."""

import subprocess
from pathlib import Path

import numpy as np

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, NO_WINDOW, find_tool

_RATE = 44_100
_STEP = 882
"""Values of both channels that are joined in one: a hundredth of a second."""
_BLOCK = 100 * _STEP * 2
"""Bytes of a second."""


def waves(path: Path, stream: int, seconds: float, columns: int) -> list[float]:
    """The loudest sample, from 0 to 1, in each of ``columns`` equal parts of ``seconds``.

    The same ``seconds`` for several files puts the same moment of all in the same column."""
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-v", "error", *LOOK_FURTHER]
    command += ["-i", str(path), "-map", f"0:{stream}"]
    command += ["-af", f"aresample={_RATE}:async=1:first_pts=0", "-ac", "2", "-f", "s16le", "-"]
    found: list[np.ndarray] = []
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    ) as process:
        assert process.stdout is not None
        while data := process.stdout.read(_BLOCK):
            samples = np.abs(np.frombuffer(data, np.int16).astype(np.float32)) / 32_768
            whole = np.pad(samples, (0, -len(samples) % _STEP))
            found.append(whole.reshape(-1, _STEP).max(axis=1))
    if not found:
        raise MediaError(f"The sound of {path.name} could not be read.")
    loudest = np.concatenate(found)
    edges = np.linspace(0, seconds * 100, columns + 1)
    firsts, lasts = np.floor(edges[:-1]).astype(int), np.ceil(edges[1:]).astype(int)
    return [
        round(float(loudest[first : max(last, first + 1)].max(initial=0)), 3)
        for first, last in zip(firsts, lasts, strict=True)
    ]
