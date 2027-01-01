"""Whether the speech written has what the text says. It only looks at the file, and at the text."""

from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.packets import Checked
from mediaforge.media.probe import probe
from mediaforge.speak.numbers import say_numbers
from mediaforge.speak.text import words
from mediaforge.times import format_time

_SLOWEST, _QUICKEST = 1.7, 4.5
"""Words for each second. In the tests, both voices said about 3."""
_FEW = 8
"""With less words than these, the speed says nothing."""
_SILENCE = 2.5
"""Seconds. The longest pause written is much shorter."""
_PAUSE = 0.2
"""Seconds. Inside a word, the silences are shorter."""
_QUIET = 0.01
_RATE = 16_000
_SHORTER = 0.15
"""Seconds. AAC goes in blocks, which add a little at the end."""
_LOST = 3
"""Words in a row that were not heard. One or two are often a mistake of who listens."""


def check_speech(written: Path, text: str, work: Path) -> Checked:
    """``work`` is a folder for what is only needed meanwhile."""
    checked = Checked()
    length = probe(written).duration
    raw = work / "check.f32"
    args = ["-i", str(written), "-ac", "1", "-ar", str(_RATE), "-f", "f32le", str(raw)]
    run_ffmpeg(args)
    loud = np.abs(np.fromfile(raw, np.float32)) > _QUIET
    if not loud.any():
        checked.warnings.append("The result is silent.")
        return checked

    count = len(words(say_numbers(text)))
    shown = format_time(length).partition(".")[0]
    heard = np.flatnonzero(loud)
    gaps = np.diff(heard) / _RATE
    # A conversation has many pauses, which do not mean that it is said slowly.
    spoken = length - gaps[gaps > _PAUSE].sum()
    quick, slow = count / length >= _QUICKEST, count / spoken <= _SLOWEST
    if count >= _FEW and (quick or slow):
        what = "some of the text may be missing" if quick else "something may be wrong"
        checked.warnings.append(f"{shown} for {count} words is unusual: {what}. Listen to it.")
    else:
        checked.facts.append(f"{shown} for {count} words, a usual speed")

    if len(gaps) and gaps.max() > _SILENCE:
        where = format_time(float(heard[gaps.argmax()]) / _RATE).partition(".")[0]
        checked.warnings.append(f"There is a silence of {gaps.max():.1f} s at {where}.")
    else:
        checked.facts.append("no long silences")
    return checked


def check_copy(written: Path, source: Path) -> Checked:
    checked = Checked()
    length, whole = probe(written).duration, probe(source).duration
    if abs(length - whole) > _SHORTER:
        checked.warnings.append(f"It lasts {length:.1f} s, and the original {whole:.1f} s.")
    else:
        checked.facts.append("as long as the original")
    return checked


def not_heard(text: str, heard: str) -> list[str]:
    """What the text says and another model did not hear, in stretches of several words."""
    said, got = (words(say_numbers(one)) for one in (text, heard))
    lost: list[str] = []
    for _, a, b, c, d in SequenceMatcher(None, said, got, autojunk=False).get_opcodes():
        # Words that were changed for others were said, only not understood.
        if (b - a) - (d - c) >= _LOST:
            lost.append(" ".join(said[a:b]))
    return lost
