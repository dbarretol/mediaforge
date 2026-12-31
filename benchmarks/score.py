"""Compare what the engines wrote with what was said.

    uv run python benchmarks/score.py

For each sample and engine: the wrong words, out of 100 (WER); how many are changed, left out and
added; and the gaps, of five words or more left out in a row. Then, how each engine compares with
the first one: a range of the difference that does not include 0 is hardly chance.

Capital letters, punctuation, accents and hesitations do not count, and numbers become words.
"""

from __future__ import annotations

import json
import random
import re
import unicodedata
from pathlib import Path
from typing import Any

import jiwer
from num2words import num2words

DATA = Path(__file__).resolve().parent / "data"
FIRST = "parakeet"
HESITATIONS = {
    "en": {"uh", "um", "hmm", "hm", "mm", "mmm", "mhm", "uhhuh", "ah", "eh", "er", "oh"},
    "es": {"e", "eh", "em", "m", "mm", "mmm", "ah"},
}
STRETCH = 40
"""Words that are drawn together to estimate the range: errors come in groups."""


def clean(text: str, lang: str) -> list[str]:
    text = text.lower().replace("\u2019", "'")
    text = text.replace("%", " por ciento " if lang == "es" else " percent ")
    text = re.sub(r"(?<=\d)[.,\s](?=\d{3}\b)", "", text)
    text = re.sub(r"\d+", lambda number: f" {num2words(int(number[0]), lang=lang)} ", text)
    # The acute accent goes away, but not the tilde of the letter n.
    text = unicodedata.normalize("NFD", text).replace("\u0301", "")
    text = re.sub(r"[^\w\s']|_", " ", unicodedata.normalize("NFC", text))
    return [word for word in text.split() if word not in HESITATIONS[lang]]


def compare(reference: list[dict[str, Any]], words: list[dict[str, Any]]) -> tuple[list[int], str]:
    """The errors at each word of the reference, and a line that sums them up."""
    said = [word for part in reference for word in clean(part["text"], part["lang"])]
    written: list[str] = []
    for word in words:  # its numbers are read in the language of that moment
        middle = (word["start"] + word["end"]) / 2
        near = (p["lang"] for p in reference if p["start"] - 0.2 <= middle <= p["end"] + 0.2)
        written += clean(word["text"], next(near, reference[0]["lang"]))

    result = jiwer.process_words(" ".join(said), " ".join(written))
    errors = [0] * (len(said) + 1)
    gaps: list[int] = []
    for chunk in result.alignments[0]:
        length = chunk.ref_end_idx - chunk.ref_start_idx
        if chunk.type == "insert":
            errors[chunk.ref_start_idx] += chunk.hyp_end_idx - chunk.hyp_start_idx
        elif chunk.type != "equal":
            for at in range(chunk.ref_start_idx, chunk.ref_end_idx):
                errors[at] += 1
            if chunk.type == "delete" and length >= 5:
                gaps.append(length)
    line = (
        f"{100 * sum(errors) / len(said):5.1f}%  changed {result.substitutions:4}  "
        f"left out {result.deletions:4}  added {result.insertions:4}  "
        f"gaps {len(gaps):2} ({sum(gaps)} words)"
    )
    return errors, line


def difference(errors: list[int], others: list[int]) -> tuple[float, float]:
    """Between which points the difference is, with a probability of 95 %."""
    stretches = [
        sum(errors[at : at + STRETCH]) - sum(others[at : at + STRETCH])
        for at in range(0, len(errors), STRETCH)
    ]
    draw = random.Random(1)
    draws = sorted(sum(draw.choices(stretches, k=len(stretches))) for _ in range(4000))
    return 100 * draws[100] / (len(errors) - 1), 100 * draws[3900] / (len(errors) - 1)


def main() -> None:
    engines = sorted(
        (path.name for path in (DATA / "results").glob("*") if path.is_dir()),
        key=lambda name: (name != FIRST, name),
    )
    if not engines:
        raise SystemExit("There are no results yet. Run benchmarks/measure.py first.")
    for path in sorted((DATA / "samples").glob("*.json")):
        reference = json.loads(path.read_text(encoding="utf-8"))
        errors: dict[str, list[int]] = {}
        for engine in engines:
            file = DATA / "results" / engine / path.name
            if not file.is_file():
                continue
            result = json.loads(file.read_text(encoding="utf-8"))
            errors[engine], line = compare(reference, result["words"])
            memory = result["memory"] / 1e9
            if len(errors) == 1:
                print(f"\n{path.stem}")
            print(f"  {engine:12} {line}  {result['speed']:4.1f}x  {memory:.1f} GB")
        for engine in list(errors)[1:]:
            low, high = difference(errors[engine], errors[(first := next(iter(errors)))])
            print(f"  {engine} against {first}: {low:+.1f} to {high:+.1f} points")


if __name__ == "__main__":
    main()
