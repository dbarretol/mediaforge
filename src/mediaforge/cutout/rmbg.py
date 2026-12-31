"""RMBG 1.4, on the processor. Its licence only allows non-commercial use."""

from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image

from mediaforge.cutout.engine import SIDE, Alpha, Stage, as_input
from mediaforge.cutout.models import RMBG


class Rmbg:
    name = "RMBG 1.4"

    def __init__(self, root: Path) -> None:
        self.notes: list[str] = []
        self._session = onnxruntime.InferenceSession(
            str(root / RMBG.folder / RMBG.files[0].name), providers=["CPUExecutionProvider"]
        )

    def mask(self, picture: Image.Image, report: Stage) -> Alpha:
        report("Finding the subject", 0)
        given = {self._session.get_inputs()[0].name: as_input(picture, [0.5] * 3, [1.0] * 3)}
        votes = np.asarray(self._session.run(None, given)[0], np.float32).reshape(SIDE, SIDE)
        # Its authors stretch the votes, so that the surest pixel is always 1.
        low, high = float(votes.min()), float(votes.max())
        return (votes - low) / max(high - low, 1e-6)
