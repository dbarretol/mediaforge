"""Getting the speech models ready: downloaded the first time, and loaded once."""

from threading import Event

from mediaforge.transcribe import models
from mediaforge.transcribe.run import Stage, Tools


class SpeechTools:
    """Shared by all the files of one request, so that the models are loaded only once."""

    def __init__(self, *, tell_apart: bool = False, people: int | None = None) -> None:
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

    def _missing(self) -> list[tuple[models.Model, models.ModelFile]]:
        needed = (models.PARAKEET, models.SILERO)
        if self.tell_apart:
            needed += (models.SEGMENTATION, models.TITANET)
        return models.missing(needed, models.models_folder())

    def _open(self, report: Stage, cancel: Event | None) -> Tools:
        root = models.models_folder()
        if files := self._missing():
            size = self.to_download()
            stage = f"Downloading the speech models ({size / 1e6:.0f} MB)"
            models.download(
                files, root, on_progress=lambda done: report(stage, done / size), cancel=cancel
            )
        report("Loading the speech models", 0)
        # These libraries take a while to load, and the other tools do not need them.
        from mediaforge.transcribe.parakeet import Parakeet
        from mediaforge.transcribe.speaker_models import Speakers

        speakers = Speakers(root, self.people) if self.tell_apart else None
        return Tools(Parakeet(root), speakers)
