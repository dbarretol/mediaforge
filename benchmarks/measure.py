"""Transcribe the samples with one engine, and keep its words, its speed and its memory.

    uv run python benchmarks/measure.py parakeet
    uv run python benchmarks/measure.py cohere meeting radio
    uv run python benchmarks/measure.py candidate:Candidate

An engine is ``parakeet``, ``cohere`` or ``module:Class``, to try a model before it is part of
mediaforge: README.md says how. With no samples named, it goes through all of them. Close other
programs first, or the speed says little.
"""

from __future__ import annotations

import argparse
import importlib
import json
import time
import wave
from pathlib import Path
from typing import cast, get_args

import numpy as np
import psutil

from mediaforge.downloads import models_folder
from mediaforge.transcribe.models import Choice
from mediaforge.transcribe.tools import SpeechTools
from mediaforge.transcribe.words import RATE, Engine, Sound

DATA = Path(__file__).resolve().parent / "data"


def open_engine(name: str) -> Engine:
    if name in get_args(Choice):
        tools = SpeechTools(cast(Choice, name))
        if size := tools.to_download():
            print(f"Downloading the model ({size / 1e6:.0f} MB)", flush=True)
        return tools.load(lambda stage, done: None).engine
    module, _, kind = name.partition(":")
    if not kind:
        raise SystemExit(f"{name}: write {', '.join(get_args(Choice))} or module:Class")
    return getattr(importlib.import_module(module), kind)(models_folder())


def read(path: Path) -> Sound:
    with wave.open(str(path), "rb") as file:
        data = np.frombuffer(file.readframes(file.getnframes()), np.int16)
    return data.astype(np.float32) / np.float32(32768)


def peak_memory() -> int:
    """Bytes that this process has used at most, or uses now where the system does not say."""
    memory = psutil.Process().memory_info()
    return getattr(memory, "peak_wset", memory.rss)


def main() -> None:
    parser = argparse.ArgumentParser(description="Transcribe the samples with one engine.")
    parser.add_argument("engine", help="parakeet, cohere or module:Class")
    parser.add_argument("samples", nargs="*", help="all of them if none is named")
    args = parser.parse_args()

    there = sorted(path.stem for path in (DATA / "samples").glob("*.wav"))
    if not there:
        raise SystemExit("There are no samples yet. Run benchmarks/samples.py first.")
    if unknown := set(args.samples) - set(there):
        raise SystemExit(f"No such sample: {', '.join(sorted(unknown))}. There are {there}")

    engine = open_engine(args.engine)
    out = DATA / "results" / args.engine.replace(":", ".")
    out.mkdir(parents=True, exist_ok=True)
    for name in args.samples or there:
        sound = read(DATA / "samples" / f"{name}.wav")
        start = time.perf_counter()
        words = list(engine.words(sound))
        speed = len(sound) / RATE / (time.perf_counter() - start)
        result = {
            "speed": speed,
            "memory": peak_memory(),
            "words": [
                {"start": w.start, "end": w.end, "text": w.text, "confidence": w.confidence}
                for w in words
            ],
        }
        (out / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print(f"{name:12} {speed:5.1f}x real time  {len(words)} words", flush=True)


if __name__ == "__main__":
    main()
