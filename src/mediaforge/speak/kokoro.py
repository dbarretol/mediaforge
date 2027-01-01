"""Kokoro 82M, on the processor: about 30 seconds of work for each minute of sound."""

import json
import re
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import onnxruntime
from piper_tts.phonemize_espeak import EspeakPhonemizer

from mediaforge.speak.engine import ACCENT, Sound
from mediaforge.speak.models import KOKORO, Voice

_FILE: dict[Voice, str] = {"man": "em_alex.bin", "woman": "if_sara.bin"}
"""The voice of the woman was made for Italian. In the tests it was the best one in Spanish, and
that made for Spanish sounded like a man."""
MOST = 500
"""Symbols at once. The model takes 510."""
_PAUSE = 0.25
"""Seconds between two pieces, since the silence around each one is removed."""
_SILENT = 0.003
"""Part of the loudest sample below which there is only silence."""
_MARGIN = 0.03
_JOIN = "ʲ"
"""Espeak-ng writes it between two vowels here. The model was not heard with it."""


class Kokoro:
    name = "Kokoro 82M"
    rate = 24_000

    def __init__(self, root: Path, voice: Voice = "man") -> None:
        folder = root / KOKORO.folder
        symbols = (folder / "tokenizer.json").read_text(encoding="utf-8")
        self._symbols: dict[str, int] = json.loads(symbols)["model"]["vocab"]
        # One style for each length of text.
        self._styles = np.fromfile(folder / _FILE[voice], np.float32).reshape(-1, 256)
        self._session = onnxruntime.InferenceSession(
            str(folder / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self._phonemizer = EspeakPhonemizer()

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        sentences = self._phonemizer.phonemize(ACCENT, paragraph)
        known = [
            "".join(mark for mark in sentence if mark in self._symbols and mark != _JOIN).strip()
            for sentence in sentences
        ]
        pieces = pack([sentence for sentence in known if sentence], MOST)
        for number, piece in enumerate(pieces, 1):
            sound = trimmed(self._speak(piece), self.rate)
            if number < len(pieces):
                sound = np.append(sound, np.zeros(int(_PAUSE * self.rate), np.float32))
            yield sound, number / len(pieces)

    def _speak(self, piece: str) -> Sound:
        symbols = [self._symbols[mark] for mark in piece]
        given = {
            "input_ids": np.array([[0, *symbols, 0]], np.int64),
            "style": self._styles[None, min(len(symbols), len(self._styles)) - 1],
            "speed": np.ones(1, np.float32),
        }
        return np.asarray(self._session.run(None, given)[0], np.float32).ravel()


def pack(sentences: list[str], most: int) -> list[str]:
    """Join sentences in as few pieces as can be, and of a similar length: a short one
    would be said at another speed and loudness."""
    short = [part for sentence in sentences for part in _cut(sentence, most)]
    if not short:
        return []
    fewest = len(_fill(short, most))
    limit = next(
        size
        for size in range(max(len(part) for part in short), most + 1)
        if len(_fill(short, size)) == fewest
    )
    return _fill(short, limit)


def _fill(parts: list[str], limit: int) -> list[str]:
    pieces = [parts[0]]
    for part in parts[1:]:
        if len(pieces[-1]) + 1 + len(part) <= limit:
            pieces[-1] += f" {part}"
        else:
            pieces.append(part)
    return pieces


def _cut(sentence: str, most: int) -> Iterator[str]:
    """A sentence that is too long, in parts: after a comma or, without any, between words."""
    while len(sentence) > most:
        head = sentence[:most]
        marks = [found.end() for found in re.finditer(r"[,;:] ", head)]
        end = marks[-1] if marks else head.rfind(" ") + 1 or most
        yield sentence[:end].strip()
        sentence = sentence[end:].strip()
    if sentence:
        yield sentence


def trimmed(sound: Sound, rate: int) -> Sound:
    """Without the silence around it, which can be of two seconds."""
    loud = np.abs(sound)
    heard = np.flatnonzero(loud > _SILENT * loud.max(initial=0))
    if not len(heard):
        return sound[:0]
    margin = int(_MARGIN * rate)
    return sound[max(0, heard[0] - margin) : heard[-1] + margin]
