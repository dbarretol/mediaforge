"""Changes to a sound already made, whatever the model."""

import numpy as np

from mediaforge.speak.engine import Sound

_SILENT = 0.003
"""Part of the loudest sample below which there is only silence."""
_MARGIN = 0.03
_LEVEL = 10 ** (-18 / 20)
"""How loud a voice is while it speaks, on average."""
_SPEAKS = 0.1
"""Part of the loudest stretch below which the voice is between words."""
_MOST = 0.97


def trimmed(sound: Sound, rate: int) -> Sound:
    """Without the silence around it, which can be of two seconds."""
    loud = np.abs(sound)
    heard = np.flatnonzero(loud > _SILENT * loud.max(initial=0))
    if not len(heard):
        return sound[:0]
    margin = int(_MARGIN * rate)
    return sound[max(0, heard[0] - margin) : heard[-1] + margin]


def levelled(sound: Sound, rate: int) -> Sound:
    """As loud as any other: in Kokoro, the woman is 9 dB louder than the man."""
    size = rate // 50
    if len(sound) < size or not sound.any():
        return sound
    stretches = sound[: len(sound) // size * size].reshape(-1, size)
    power = np.mean(stretches**2, axis=1)
    speaks = power[power >= _SPEAKS**2 * power.max()]
    gain = _LEVEL / np.sqrt(speaks.mean())
    return sound * np.float32(min(gain, _MOST / np.abs(sound).max()))
