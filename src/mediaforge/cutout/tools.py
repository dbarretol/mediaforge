"""Getting the model ready: downloaded the first time, and loaded once."""

from threading import Event

from mediaforge import downloads
from mediaforge.cutout import models
from mediaforge.cutout.engine import Engine, Stage


class CutoutTools:
    """Shared by all the pictures of one request, so that the model is loaded only once."""

    def __init__(self, choice: models.Choice = "birefnet", *, graphics: bool = True) -> None:
        self.choice: models.Choice = choice
        self.graphics = graphics
        self._engine: Engine | None = None

    def load(self, report: Stage, cancel: Event | None = None) -> Engine:
        if self._engine is None:
            self._engine = self._open(report, cancel)
        return self._engine

    def to_download(self) -> int:
        """Bytes that are still to be downloaded."""
        return sum(file.size for _, file in self._missing())

    def _missing(self) -> list[tuple[downloads.Model, downloads.ModelFile]]:
        return downloads.missing((models.FOR_CUTOUT[self.choice],), downloads.models_folder())

    def download(self, report: Stage, cancel: Event | None = None) -> None:
        """Fetch what is not here yet."""
        if files := self._missing():
            size = sum(file.size for _, file in files)
            stage = f"Downloading the cutout model ({size / 1e6:.0f} MB)"
            downloads.download(
                files,
                downloads.models_folder(),
                on_progress=lambda done: report(stage, done / size),
                cancel=cancel,
            )

    def _open(self, report: Stage, cancel: Event | None) -> Engine:
        self.download(report, cancel)
        report("Loading the cutout model", 0)
        # These libraries take a while to load, and the other tools do not need them.
        root = downloads.models_folder()
        if self.choice == "rmbg":
            from mediaforge.cutout.rmbg import Rmbg

            return Rmbg(root)
        from mediaforge.cutout.birefnet import Birefnet

        return Birefnet(root, graphics=self.graphics)
