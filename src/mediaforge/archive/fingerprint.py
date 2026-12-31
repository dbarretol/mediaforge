"""What a video looks and sounds like, in little space, to recognise it later.

Both fingerprints are rows of votes, one row for each moment: +1, -1, or 0 where there is nothing
to compare, such as silence or a plain picture. Two videos are compared at every possible shift, so
a missing start does not matter."""

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import numpy as np
import numpy.typing as npt

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, Progress, run_ffmpeg
from mediaforge.media.probe import Media

Votes = npt.NDArray[np.int8]
"""One row for each moment, one column for each vote."""

PICTURE_STEP = 2.0
"""Seconds between pictures."""
SOUND_STEP = 0.128
"""Seconds between rows of sound."""

_SIDE = 128
_SMALL = 32
_WAVES = 16
_PLAIN = 4.0
_RATE = 8000
_WINDOW = 4096
_HOP = round(SOUND_STEP * _RATE)
_BANDS = 33
_QUIET = 1e-4


@dataclass(frozen=True)
class Match:
    agreement: float
    """From 0, by chance, to 1, identical."""
    shift: float
    """Seconds that the second video starts later in the first."""
    overlap: float
    """Seconds compared, without the plain or silent ones."""


def read_votes(
    media: Media, *, on_progress: Progress | None = None, cancel: Event | None = None
) -> tuple[Votes, Votes | None]:
    """The votes of the picture and, if it has sound, those of its first audio track."""
    pictures, sounds = media.of_kind("video"), media.of_kind("audio")
    if not pictures:
        raise MediaError(f"{media.path.name} has no video.")
    with tempfile.TemporaryDirectory(prefix="mediaforge-") as folder:
        seen, heard = Path(folder) / "picture.raw", Path(folder) / "sound.raw"
        shape = f"fps=1/{PICTURE_STEP:g}:start_time=0,scale={_SIDE}:{_SIDE}:flags=area,format=gray"
        # Pictures that no other needs, and smoothing, take most of the time and change few votes.
        args = ["-skip_frame:v", "noref", "-skip_loop_filter:v", "all"]
        args += [*LOOK_FURTHER, "-i", str(media.path)]
        args += ["-map", f"0:{pictures[0].index}", "-vf", shape]
        args += ["-f", "rawvideo", str(seen)]
        if sounds:
            args += ["-map", f"0:{sounds[0].index}", "-ac", "1"]
            args += ["-af", f"aresample={_RATE}:async=1:first_pts=0", "-f", "f32le", str(heard)]
        run_ffmpeg(args, on_progress=on_progress, cancel=cancel)
        frames = np.fromfile(seen, dtype=np.uint8).reshape(-1, _SIDE, _SIDE)
        sound = np.fromfile(heard, dtype=np.float32) if sounds else None
    if not len(frames):
        raise MediaError(f"No picture could be read from {media.path.name}.")
    return picture_votes(frames), None if sound is None else sound_votes(sound)


def picture_votes(frames: npt.NDArray[np.uint8]) -> Votes:
    """The sign of the low frequencies of each picture, without its black borders."""
    frames = _without_borders(frames)
    rows, columns = (_average(size, _SMALL) for size in frames.shape[1:])
    small = rows @ frames.astype(np.float32) @ columns.T
    waves = _cosines(_SMALL)[:_WAVES]
    found = (waves @ small @ waves.T).reshape(len(frames), -1)[:, 1:]  # the first is brightness
    votes = np.sign(found).astype(np.int8)
    votes[small.std(axis=(1, 2)) < _PLAIN] = 0
    return votes


def sound_votes(sound: npt.NDArray[np.float32]) -> Votes:
    """Whether the difference between neighbouring bands grows or shrinks (Haitsma and Kalker)."""
    count = max(0, (len(sound) - _WINDOW) // _HOP + 1)
    edges = np.geomspace(300, 3000, _BANDS + 1) * _WINDOW / _RATE
    bins = np.round(edges).astype(int)
    window = np.hanning(_WINDOW).astype(np.float32)
    energy = np.zeros((count, _BANDS), dtype=np.float32)
    level = np.zeros(count, dtype=np.float32)
    for first in range(0, count, 1024):  # an hour of sound at once does not fit well in memory
        rows = np.arange(first, min(count, first + 1024))
        pieces = sound[rows[:, None] * _HOP + np.arange(_WINDOW)]
        level[rows] = np.sqrt((pieces**2).mean(axis=1))
        power = np.abs(np.fft.rfft(pieces * window)) ** 2
        energy[rows] = np.add.reduceat(power, bins, axis=1)[:, :_BANDS]
    slope = np.diff(energy, axis=1)
    votes = np.sign(np.diff(slope, axis=0)).astype(np.int8)
    votes[np.minimum(level[1:], level[:-1]) < _QUIET] = 0
    return votes


def best_match(one: Votes, other: Votes, step: float, *, least: float) -> Match | None:
    """The shift at which two videos agree most, or None if they share less than ``least`` s."""
    if not len(one) or not len(other):
        return None
    size = 2 ** math.ceil(math.log2(len(one) + len(other)))

    def sliding(a: npt.NDArray[np.float32], b: npt.NDArray[np.float32]) -> npt.NDArray[np.float64]:
        product = np.fft.rfft(a, size, axis=0) * np.conj(np.fft.rfft(b, size, axis=0))
        return np.fft.irfft(product.sum(axis=1), size).astype(np.float64)

    agree = sliding(one.astype(np.float32), other.astype(np.float32))
    voted = [(votes != 0).any(axis=1, keepdims=True).astype(np.float32) for votes in (one, other)]
    shared = np.round(sliding(voted[0], voted[1]))
    enough = shared * step >= least
    if not enough.any():
        return None
    score = np.where(enough, agree / (np.maximum(shared, 1) * one.shape[1]), -1)
    best = int(score.argmax())
    shift = best if best < len(one) else best - size
    return Match(float(score[best]), shift * step, float(shared[best]) * step)


def _without_borders(frames: npt.NDArray[np.uint8]) -> npt.NDArray[np.uint8]:
    """Cut the rows and columns that are black in the whole video, up to a third on each side."""
    for axis in (1, 2):
        lit = np.flatnonzero(frames.max(axis=(0, 3 - axis)) > 40)
        if len(lit) and lit[0] <= _SIDE // 3 and lit[-1] >= _SIDE - _SIDE // 3:
            frames = np.take(frames, range(lit[0], lit[-1] + 1), axis=axis)
    return frames


def _average(size: int, parts: int) -> npt.NDArray[np.float32]:
    """A matrix that shrinks ``size`` values to ``parts`` averages."""
    edges = np.linspace(0, size, parts + 1)
    low, high = edges[:-1, None], edges[1:, None]
    cells = np.arange(size)
    share = np.clip(np.minimum(high, cells + 1) - np.maximum(low, cells), 0, None)
    return (share / (high - low)).astype(np.float32)


def _cosines(size: int) -> npt.NDArray[np.float32]:
    places = np.arange(size)
    return np.cos(np.pi * places[:, None] * (places + 0.5) / size).astype(np.float32)
