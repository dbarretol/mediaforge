"""Getting the speech models ready: downloaded the first time, and loaded once."""

from threading import Event

from mediaforge import downloads
from mediaforge.transcribe import models
from mediaforge.transcribe.run import Stage, Tools


class SpeechTools:
    """Shared by all the files of one request, so that the models are loaded only once."""

    def __init__(
        self,
        choice: models.Choice = "parakeet",
        *,
        tell_apart: bool = False,
        people: int | None = None,
    ) -> None:
        self.choice: models.Choice = choice
        self.tell_apart = tell_apart
        self.people = people
        self._tools: Tools | None = None

    def load(self, report: Stage, cancel: Event | None = None) -> Tools:
        if self._tools is None:
            self._tools = self._open(report, cancel)
        return self._tools

    def to_download(self) -> int:
        """Bytes that are still to be downloaded."""
        return sum(file.size for _, file in self._missing())

    def _missing(self) -> list[tuple[downloads.Model, downloads.ModelFile]]:
        needed = models.needed(self.choice, tell_apart=self.tell_apart)
        return downloads.missing(needed, downloads.models_folder())

    def download(self, report: Stage, cancel: Event | None = None) -> None:
        """Fetch what is not here yet."""
        if files := self._missing():
            size = sum(file.size for _, file in files)
            stage = f"Downloading the speech models ({size / 1e6:.0f} MB)"
            downloads.download(
                files,
                downloads.models_folder(),
                on_progress=lambda done: report(stage, done / size),
                cancel=cancel,
            )

    def _open(self, report: Stage, cancel: Event | None) -> Tools:
        root = downloads.models_folder()
        self.download(report, cancel)
        report("Loading the speech models", 0)
        # These libraries take a while to load, and the other tools do not need them.
        if self.choice == "cohere":
            from mediaforge.transcribe.cohere import Cohere as Engine
        else:
            from mediaforge.transcribe.parakeet import Parakeet as Engine
        from mediaforge.transcribe.voice import Voice

        engine, voice = Engine(root), Voice(root)
        if not self.tell_apart:
            return Tools(engine, voice=voice)
        from mediaforge.transcribe.speaker_models import Speakers

        return Tools(engine, Speakers(root, self.people), voice)
