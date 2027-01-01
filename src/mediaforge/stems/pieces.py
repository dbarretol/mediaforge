"""Separating a whole song piece by piece, so that a long one does not fill the memory."""

from collections.abc import Iterator
from pathlib import Path

import numpy as np

from mediaforge.errors import MediaError
from mediaforge.stems.engine import CHANNELS, Engine, Sound

_BLOCK = 1_000_000


class Song:
    """Samples in a file, read as they are needed. It is never left open, nor mapped in memory:
    Windows would not delete it when the work is stopped."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self._samples = file.stat().st_size // (4 * CHANNELS)

    def __len__(self) -> int:
        return self._samples

    def part(self, first: int, last: int) -> Sound:
        """``[time, channel]``"""
        found = np.fromfile(
            self._file, np.float32, (last - first) * CHANNELS, offset=first * 4 * CHANNELS
        )
        return found.reshape(-1, CHANNELS)


def count(samples: int, length: int) -> int:
    return len(range(0, samples, _step(length)))


def separated(song: Song, engine: Engine) -> Iterator[Sound]:
    """The parts of ``song``, each time a little more: ``[part, channel, time]``.

    Each piece overlaps the next by a quarter, and one fades into the other."""
    total, length, step = len(song), engine.length, _step(engine.length)
    middle, spread = _level(song)
    fade = _fade(length)
    kept = np.zeros((len(engine.parts), CHANNELS, length), np.float32)
    weight = np.zeros(length, np.float32)
    for start in range(0, total, step):
        size = min(length, total - start)
        # A short end is looked at with what comes before it, and with silence after.
        before = (length - size) // 2
        first, last = max(0, start - before), min(total, start - before + length)
        piece = np.zeros((CHANNELS, length), np.float32)
        offset = first - (start - before)
        piece[:, offset : offset + last - first] = (song.part(first, last).T - middle) / spread
        found = engine.separate(piece)[..., before : before + size]
        if not np.isfinite(found).all():
            raise MediaError("The model gave a result that is not a sound. Try again.")
        kept[..., :size] += found * fade[:size]
        weight[:size] += fade[:size]
        ready = min(step, total - start)
        yield kept[..., :ready] / weight[:ready] * spread + middle
        kept[..., :-step] = kept[..., step:]
        kept[..., -step:] = 0
        weight[:-step] = weight[step:]
        weight[-step:] = 0


def _step(length: int) -> int:
    return length * 3 // 4


def _fade(length: int) -> Sound:
    up = np.arange(1, length // 2 + 1)
    return (np.concatenate([up, np.arange(length - length // 2, 0, -1)]) / len(up)).astype(
        np.float32
    )


def _level(song: Song) -> tuple[np.float32, np.float32]:
    """The mean and the deviation of the whole song, as the model expects them."""
    total = squares = 0.0
    for start in range(0, len(song), _BLOCK):
        block = song.part(start, min(len(song), start + _BLOCK)).mean(axis=1, dtype=np.float64)
        total += float(block.sum())
        squares += float((block**2).sum())
    mean = total / len(song)
    deviation = max(0.0, squares / len(song) - mean**2) ** 0.5
    return np.float32(mean), np.float32(deviation + 1e-5)
