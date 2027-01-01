"""Whether the models can still be downloaded, without downloading them."""

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from email.message import Message
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO, Literal

from mediaforge.downloads import Model, ModelFile, address

State = Literal["there", "gone", "changed", "unknown"]
"""``unknown`` is for a problem that may pass, such as having no network."""

OFTEN = 30
"""Days after which it is worth asking again."""

_SMALL = 1_000_000
"""Bytes. Up to here, the file is read whole."""
_GONE = frozenset({401, 403, 404, 410, 451})
"""Hugging Face says 401 of a repository that does not exist, or is private now."""


@dataclass(frozen=True)
class Answer:
    state: State
    why: str = ""


@dataclass(frozen=True)
class LastCheck:
    day: date
    lost: tuple[str, ...]
    """The folders of the models that could not be downloaded any more."""


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Hugging Face gives the SHA-256 of a big file just before sending to where it is."""

    def __init__(self) -> None:
        self.sha256 = ""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        self.sha256 = self.sha256 or _sha256(headers)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check(models: tuple[Model, ...]) -> list[Answer]:
    """One answer for each model: the worst of those of its files."""
    files = [(model, file) for model in models for file in model.files]
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda one: _ask(*one), files))
    order: tuple[State, ...] = ("gone", "changed", "unknown", "there")
    return [
        min(
            (answer for (one, _), answer in zip(files, answers, strict=True) if one is model),
            key=lambda answer: order.index(answer.state),
        )
        for model in models
    ]


def _ask(model: Model, file: ModelFile) -> Answer:
    small = file.size <= _SMALL
    request = urllib.request.Request(address(model, file))
    if not small:
        request.add_header("Range", "bytes=0-0")
    redirects = _Redirects()
    try:
        with urllib.request.build_opener(redirects).open(request, timeout=30) as answer:
            received = answer.read(_SMALL + 1 if small else 1)
            size = _size(answer.headers, len(received) if small else None)
            sha256 = redirects.sha256 or _sha256(answer.headers)
    except urllib.error.HTTPError as error:
        state: State = "gone" if error.code in _GONE else "unknown"
        return Answer(state, f"{file.name}: the server answers {error.code}")
    except (OSError, HTTPException) as error:
        return Answer("unknown", f"{file.name}: {error}")
    if small:
        sha256 = hashlib.sha256(received).hexdigest()
    if not sha256 or size is None:
        return Answer("unknown", f"{file.name}: the server does not say what it has")
    if (size, sha256) != (file.size, file.sha256):
        return Answer("changed", f"{file.name}: it is not the same file any more")
    return Answer("there")


def _sha256(headers: Message) -> str:
    tag = (headers.get("X-Linked-ETag") or "").strip('"')
    return tag if re.fullmatch(r"[0-9a-f]{64}", tag) else ""


def _size(headers: Message, received: int | None) -> int | None:
    if received is not None:
        return received
    total = (headers.get("Content-Range") or "").rpartition("/")[2]
    return int(total) if total.isdigit() else None


def _record() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "mediaforge" / "models-check.json"


def remember(models: tuple[Model, ...], answers: list[Answer]) -> None:
    """Write down the day, unless some model got no answer: that check is still to be done."""
    if any(answer.state == "unknown" for answer in answers):
        return
    pairs = zip(models, answers, strict=True)
    lost = [model.folder for model, answer in pairs if answer.state != "there"]
    file = _record()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps({"day": date.today().isoformat(), "lost": lost}), encoding="utf-8", newline="\n"
    )


def last_check() -> LastCheck | None:
    try:
        kept = json.loads(_record().read_text(encoding="utf-8"))
        return LastCheck(date.fromisoformat(kept["day"]), tuple(kept["lost"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
