"""HTDemucs of six parts, with OpenVINO on the processor.

The Intel graphics card is not used: it saved little time, and with its usual settings every
result was not a number, without any error."""

import os
from pathlib import Path

import numpy as np
import numpy.typing as npt

# It would tell Intel, through Google, each time that it is loaded. Nothing leaves this computer.
os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"

import openvino as ov

from mediaforge.stems.engine import CHANNELS, Sound
from mediaforge.stems.models import DEMUCS

Waves = npt.NDArray[np.complex64]

LENGTH = 343_980
_WINDOW = 4096
_HOP = 1024
_FRAMES = 336
_MARGIN = 1536
"""Samples added before the piece, as the model was trained."""
_PADDED = (_FRAMES - 1) * _HOP + _WINDOW
_HANN = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(_WINDOW) / _WINDOW)).astype(np.float32)
_SCALE = np.float32(np.sqrt(_WINDOW))
_OVERLAP = np.float32(1.5)
"""What the squares of the windows add up to, as each one starts a quarter after the last."""


class Demucs:
    name = "HTDemucs 6s"
    parts = ("drums", "bass", "other", "vocals", "guitar", "piano")
    length = LENGTH

    def __init__(self, root: Path) -> None:
        core = ov.Core()
        network = core.read_model(root / DEMUCS.folder / DEMUCS.files[0].name)
        shape = [1, CHANNELS, _WINDOW // 2, _FRAMES]
        network.reshape({"spec_real": shape, "spec_imag": shape, "audio": [1, CHANNELS, LENGTH]})
        self._network = core.compile_model(network, "CPU", {"PERFORMANCE_HINT": "LATENCY"})

    def separate(self, piece: Sound) -> Sound:
        waves = spectrum(piece)
        found = self._network(
            {"spec_real": waves.real[None], "spec_imag": waves.imag[None], "audio": piece[None]}
        )
        real, imaginary, direct = (
            np.asarray(found[name])[0] for name in ("out_spec_real", "out_spec_imag", "out_wave")
        )
        return sound_of(real + 1j * imaginary) + direct


def spectrum(piece: Sound) -> Waves:
    """From ``[channel, time]`` to ``[channel, frequency, frame]``, without the last frequency."""
    after = _PADDED - _MARGIN - piece.shape[-1]
    padded = np.pad(piece, ((0, 0), (_MARGIN, after)), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, _WINDOW, axis=-1)[:, ::_HOP]
    waves = np.fft.rfft(frames * _HANN, axis=-1)[..., :-1] / _SCALE
    return waves.transpose(0, 2, 1).astype(np.complex64)


def sound_of(waves: Waves) -> Sound:
    """The way back, for any number of parts: ``[..., frequency, frame]`` to ``[..., time]``."""
    whole = np.pad(np.swapaxes(waves, -1, -2), [(0, 0)] * (waves.ndim - 1) + [(0, 1)])
    frames = np.fft.irfft(whole * _SCALE, n=_WINDOW, axis=-1).astype(np.float32) * _HANN
    sound = np.zeros((*waves.shape[:-2], _PADDED), np.float32)
    for number in range(_FRAMES):
        start = number * _HOP
        sound[..., start : start + _WINDOW] += frames[..., number, :]
    return sound[..., _MARGIN : _MARGIN + LENGTH] / _OVERLAP
