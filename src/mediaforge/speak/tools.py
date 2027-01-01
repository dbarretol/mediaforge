"""Getting the model ready: downloaded the first time, and loaded once."""

from collections.abc import Callable
from importlib.util import find_spec
from threading import Event

from mediaforge import downloads
from mediaforge.errors import MediaError
from mediaforge.speak import models
from mediaforge.speak.engine import Engine

Stage = Callable[[str, float], None]
"""Called with what is being done, and the part of it that is finished, from 0 to 1."""


def is_installed() -> bool:
    """The libraries to speak are apart: one of them, espeak-ng, has another licence (GPL)."""
    return all(find_spec(name) is not None for name in ("piper_tts", "num2words"))


def check_installed() -> None:
    if not is_installed():
        raise MediaError(
            "The part that speaks is not installed. In a clone of the repository: "
            "uv sync --extra speak\n"
            "If you installed mediaforge, repeat the command of the release, with "
            '"mediaforge[speak] @ URL" instead of the URL.'
        )


class VoiceTools:
    """Shared by all the texts of one request, so that the model is loaded only once."""

    def __init__(self, choice: models.Choice = "piper", voice: models.Voice = "man") -> None:
        self.choice: models.Choice = choice
        self.voice: models.Voice = voice
        self._engine: Engine | None = None
        self._other: Engine | None = None

    def load(self, report: Stage, cancel: Event | None = None) -> Engine:
        if self._engine is None:
            self._engine = self._open(report, cancel)
        return self._engine

    def to_download(self) -> int:
        """Bytes that are still to be downloaded."""
        return sum(file.size for _, file in self._missing())

    def _missing(self) -> list[tuple[downloads.Model, downloads.ModelFile]]:
        return downloads.missing(
            (models.FOR_SPEECH[self.choice][self.voice],), downloads.models_folder()
        )

    def download(self, report: Stage, cancel: Event | None = None) -> None:
        """Fetch what is not here yet."""
        if files := self._missing():
            size = sum(file.size for _, file in files)
            stage = f"Downloading the voice ({size / 1e6:.0f} MB)"
            downloads.download(
                files,
                downloads.models_folder(),
                on_progress=lambda done: report(stage, done / size),
                cancel=cancel,
            )

    def load_both(self, report: Stage, cancel: Event | None = None) -> dict[models.Voice, Engine]:
        """The voices of the man and of the woman, for a conversation."""
        other: models.Voice = "woman" if self.voice == "man" else "man"
        mine = self.load(report, cancel)
        if self._other is None:
            if self.choice == "kokoro":
                from mediaforge.speak.kokoro import Kokoro

                if isinstance(mine, Kokoro):
                    self._other = mine.other(other)
            if self._other is None:
                self._other = VoiceTools(self.choice, other).load(report, cancel)
        return {self.voice: mine, other: self._other}

    def _open(self, report: Stage, cancel: Event | None) -> Engine:
        self.download(report, cancel)
        report("Loading the voice", 0)
        # These libraries take a while to load, and the other tools do not need them.
        root = downloads.models_folder()
        if self.choice == "kokoro":
            from mediaforge.speak.kokoro import Kokoro

            return Kokoro(root, self.voice)
        from mediaforge.speak.piper import Piper

        return Piper(root, self.voice)
