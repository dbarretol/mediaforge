"""Make the samples that the speech models are compared with, from public recordings.

They are not in the repository: this downloads the recordings, about 400 MB at most, and joins
them as ``recipe.json`` says. FFmpeg must be in the PATH. The result is always the same, and it is
checked. Run it again to continue a download that failed.

    uv run python benchmarks/samples.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
import numpy.typing as npt

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
RAW = DATA / "raw"
SAMPLES = DATA / "samples"
RATE = 16_000

_HF = "https://huggingface.co/datasets"
_FLEURS = f"{_HF}/google/fleurs/resolve/70bb2e84b976b7e960aa89f1c648e09c59f894dd/data"
_RADIO = f"{_HF}/ciempiess/ciempiess_test/resolve/c134fff8e3358fe542ea22384356d32634fb9b69/corpus"
_AMI = "https://groups.inf.ed.ac.uk/ami"

#: Name in ``raw``, address and SHA-256.
FILES = (
    (
        "fleurs_es.tsv",
        f"{_FLEURS}/es_419/test.tsv",
        "d107a93a4f54a18ac25cd470bb4cdadce14fb075b0c1d1542258e274d209ec09",
    ),
    (
        "fleurs_en.tsv",
        f"{_FLEURS}/en_us/test.tsv",
        "74c046239374deeb60fa63f258f907388093a32bcaa3140965f70ef05c79f7ca",
    ),
    (
        "ciempiess.tsv",
        f"{_RADIO}/files/metadata_test.tsv",
        "28d6965e154913a2393ea9bc59bf42adb3e7e9790f189fdc7cc9e960c53bdf94",
    ),
    (
        "ami/words.zip",
        f"{_AMI}/AMICorpusAnnotations/ami_public_manual_1.6.2.zip",
        "b56e5babb2496b8795deeeda7e71178d7fbc9963f94276cf2a3f4b56ebbc9f9d",
    ),
    (
        "ami/ES2004a.wav",
        f"{_AMI}/AMICorpusMirror/amicorpus/ES2004a/audio/ES2004a.Mix-Headset.wav",
        "3e2560b19bee6952c7c7ce041b0f1ea8a7ea9468044c4eea79d2a2c67e24ab0f",
    ),
)
#: Archives of many clips: read only until the ones of the recipe have arrived.
ARCHIVES = {
    "fleurs_es": f"{_FLEURS}/es_419/audio/test.tar.gz",
    "fleurs_en": f"{_FLEURS}/en_us/audio/test.tar.gz",
    "ciempiess": f"{_RADIO}/speech/test.tar.gz",
}

Audio = npt.NDArray[np.int16]
Segment = dict[str, Any]
"""``start``, ``end``, ``text``, ``lang`` and ``speaker``."""


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(name: str, url: str, digest: str) -> None:
    out = RAW / name
    if out.is_file() and sha256(out) == digest:
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as answer, part.open("wb") as file:
            shutil.copyfileobj(answer, file, 1 << 20)
    except OSError as error:
        sys.exit(
            f"{url} could not be downloaded: {error}\nTry again later, or find another copy with "
            f"SHA-256 {digest} and save it as {out}"
        )
    if sha256(part) != digest:
        sys.exit(f"{url} is not the file that was used, or it arrived damaged: see {part}")
    part.replace(out)
    print("  ", name, flush=True)


def fetch_clips(folder: str, url: str, clips: set[str]) -> None:
    wanted = {name for name in clips if not (RAW / folder / name).is_file()}
    if not wanted:
        return
    (RAW / folder).mkdir(parents=True, exist_ok=True)
    try:
        with (
            urllib.request.urlopen(url, timeout=60) as answer,
            tarfile.open(fileobj=answer, mode="r|gz") as archive,
        ):
            for member in archive:
                name = Path(member.name).name
                if name in wanted and (content := archive.extractfile(member)):
                    part = RAW / folder / f"{name}.part"
                    part.write_bytes(content.read())
                    part.replace(RAW / folder / name)
                    wanted.remove(name)
                    if not wanted:
                        break
    except (OSError, tarfile.TarError) as error:
        sys.exit(f"{url} could not be read: {error}\nRun this again to continue.")
    if wanted:
        sys.exit(f"{url} no longer has {len(wanted)} of the clips, such as {min(wanted)}")
    print("  ", folder, flush=True)


def listen(path: Path) -> Audio:
    command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path)]
    command += ["-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    return np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, np.int16)


def clip_texts() -> dict[str, tuple[str, str, str]]:
    """The text, the language and the voice of every clip."""
    texts: dict[str, tuple[str, str, str]] = {}
    for lang in ("es", "en"):
        with (RAW / f"fleurs_{lang}.tsv").open(encoding="utf-8", newline="") as file:
            for row in csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE):
                texts[f"fleurs_{lang}/{row[1]}"] = (row[2], lang, "reader")
    with (RAW / "ciempiess.tsv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            clip = f"ciempiess/{row['audio_id']}.flac"
            texts[clip] = (row["normalized_text"], "es", row["speaker_id"])
    return texts


def meeting_segments() -> list[Segment]:
    """What each person of the meeting says, cut where they are silent for a second."""
    segments: list[Segment] = []
    with zipfile.ZipFile(RAW / "ami/words.zip") as archive:
        for who in "ABCD":
            last: Segment | None = None
            root = ElementTree.fromstring(archive.read(f"words/ES2004a.{who}.words.xml"))
            for word in root.iter("w"):
                start, end = word.get("starttime"), word.get("endtime")
                if word.get("punc") == "true" or not (start and end and word.text):
                    continue
                if last and float(start) - last["end"] < 1:
                    last["end"] = float(end)
                    last["text"] += " " + word.text
                else:
                    last = {
                        "start": float(start),
                        "end": float(end),
                        "text": word.text,
                        "lang": "en",
                        "speaker": who,
                    }
                    segments.append(last)
    return sorted(segments, key=lambda segment: segment["start"])


def make(name: str, recipe: dict[str, Any], texts: dict[str, tuple[str, str, str]]) -> None:
    meeting = listen(RAW / "ami/ES2004a.wav")
    said = meeting_segments()
    if name == "meeting":
        sound, reference = meeting, said
    else:
        silence = np.zeros(int(recipe["gap"] * RATE), np.int16)
        pieces: list[Audio] = []
        reference = []
        at = 0
        for part in recipe["parts"]:
            if isinstance(part, str):
                piece = listen(RAW / part)
                text, lang, speaker = texts[part]
            else:  # a passage of the meeting, from one second to another
                start, end = part
                piece = meeting[int((start - 0.1) * RATE) : int((end + 0.1) * RATE)]
                inside = [s for s in said if s["start"] >= start - 0.01 and s["end"] <= end + 0.01]
                text, lang, speaker = " ".join(s["text"] for s in inside), "en", "meeting"
            reference.append(
                {
                    "start": round(at / RATE, 2),
                    "end": round((at + len(piece)) / RATE, 2),
                    "text": text,
                    "lang": lang,
                    "speaker": speaker,
                }
            )
            pieces += [piece, silence]
            at += len(piece) + len(silence)
        sound = np.concatenate(pieces)
    with wave.open(str(SAMPLES / f"{name}.wav"), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(sound.tobytes())
    (SAMPLES / f"{name}.json").write_text(
        json.dumps(reference, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    voices = len({segment["speaker"] for segment in reference})
    words = sum(len(segment["text"].split()) for segment in reference)
    print(f"  {name:12} {len(sound) / RATE / 60:5.1f} min {words:5} words {voices:3} voices")


def main() -> None:
    recipes: dict[str, Any] = json.loads((HERE / "recipe.json").read_text(encoding="utf-8"))
    parts = {p for recipe in recipes.values() for p in recipe["parts"] if isinstance(p, str)}
    SAMPLES.mkdir(parents=True, exist_ok=True)

    print("Downloading", flush=True)
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(fetch, *file) for file in FILES]
        for folder, url in ARCHIVES.items():
            clips = {part.split("/")[1] for part in parts if part.startswith(folder + "/")}
            jobs.append(pool.submit(fetch_clips, folder, url, clips))
        for job in jobs:
            job.result()

    print("Joining", flush=True)
    texts = clip_texts()
    different: list[str] = []
    for name, recipe in recipes.items():
        make(name, recipe, texts)
        for kind, digest in recipe["sha256"].items():
            if sha256(SAMPLES / f"{name}.{kind}") != digest:
                different.append(f"{name}.{kind}")
    if different:
        sys.exit(f"Not the same as in the published results: {', '.join(different)}")
    print(f"Ready, and the same as in the published results: {SAMPLES}")


if __name__ == "__main__":
    main()
