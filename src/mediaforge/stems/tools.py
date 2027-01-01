"""Getting the model ready: downloaded the first time, and loaded once."""

from threading import Event

from mediaforge import downloads
from mediaforge.stems import models
from mediaforge.stems.engine import Engine, Stage


class StemTools:
    """Shared by all the songs of one request, so that the model is loaded only once."""

    def __init__(self, choice: models.Choice = "demucs") -> None:
        self.choice: models.Choice = choice
        self._engine: Engine | None = None

    def load(self, report: Stage, cancel: Event | None = None) -> Engine:
        if self._engine is None:
            self.download(report, cancel)
            report("Loading the model", 0)
            # Its library takes a while to load, and the other tools do not need it.
            from mediaforge.stems.demucs import Demucs

            self._engine = Demucs(downloads.models_folder())
        return self._engine

    def to_download(self) -> int:
        """Bytes that are still to be downloaded."""
        return sum(file.size for _, file in self._missing())

    def _missing(self) -> list[tuple[downloads.Model, downloads.ModelFile]]:
        return downloads.missing((models.FOR_STEMS[self.choice],), downloads.models_folder())

    def download(self, report: Stage, cancel: Event | None = None) -> None:
        """Fetch what is not here yet."""
        if files := self._missing():
            size = sum(file.size for _, file in files)
            stage = f"Downloading the model ({size / 1e6:.0f} MB)"
            downloads.download(
                files,
                downloads.models_folder(),
                on_progress=lambda done: report(stage, done / size),
                cancel=cancel,
            )
