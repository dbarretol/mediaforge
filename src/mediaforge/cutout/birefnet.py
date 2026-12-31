"""BiRefNet lite, with OpenVINO: on an Intel graphics card if there is one, or on the processor.

A graphics card can give wrong cutouts without any error: it happened with another model. So the
first picture is done on both, and the graphics card is only used if they agree. It is done again
when OpenVINO, the graphics card or the model change."""

import gc
import json
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

# It would tell Intel, through Google, each time that it is loaded. Nothing leaves this computer.
os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"

import openvino as ov

from mediaforge.cutout.engine import SIDE, Alpha, Stage, as_input
from mediaforge.cutout.models import BIREFNET, forget_prepared, prepared_folder

_MEAN = [0.485, 0.456, 0.406]
_DEVIATION = [0.229, 0.224, 0.225]
_SAME = 0.02
"""Of 1. They differ by less than 0.003 when both are right, and by 0.3 when one is not."""
_WRONG = "The graphics card gave a wrong cutout, so the processor is used, which is slower."
_FAILED = "The graphics card could not be used, so the processor is, which is slower."


class Birefnet:
    name = "BiRefNet lite"

    def __init__(self, root: Path, *, graphics: bool = True) -> None:
        self.notes: list[str] = []
        self._model = root / BIREFNET.folder / BIREFNET.files[0].name
        self._root = root
        self._prepared = prepared_folder(root)
        self._core = ov.Core()
        self._loaded: Any = None
        self._device = "CPU"
        self._trusted = False
        if graphics and "GPU" in self._core.available_devices:
            agreed = self._remembered()
            if agreed is False:
                self.notes.append(_WRONG)
            else:
                self._device, self._trusted = "GPU", agreed is True

    def mask(self, picture: Image.Image, report: Stage) -> Alpha:
        given = as_input(picture, _MEAN, _DEVIATION)
        if self._device == "CPU":
            return self._run(given, report)
        try:
            found = self._run(given, report)
        except RuntimeError:
            self._change("CPU", _FAILED)
            return self._run(given, report)
        return found if self._trusted else self._compare(given, found, report)

    def _compare(self, given: Alpha, found: Alpha, report: Stage) -> Alpha:
        """Do it on the processor too, and decide which of them to use from now on."""
        self._change("CPU")  # first, as both do not fit in the memory of many computers
        report("Comparing the graphics card with the processor, only this time", 0.7)
        right = self._run(given)
        agreed = bool(np.abs(found - right).mean() < _SAME)  # False if it is not a number
        if not agreed:
            self.notes.append(_WRONG)
            self._remember(False)
        else:
            # Two empty masks say nothing about the next picture.
            if 0.005 < right.mean() < 0.995:
                self._trusted = True
                self._remember(True)
            self._change("GPU")
        return right

    def _change(self, device: str, note: str = "") -> None:
        self._loaded = None
        gc.collect()
        self._device = device
        if note:
            self.notes.append(note)

    def _run(self, given: Alpha, report: Stage | None = None) -> Alpha:
        if self._loaded is None:
            if report is not None:
                report(self._loading(), 0)
            self._loaded = self._load()
        if report is not None:
            report("Finding the subject", 0.6)
        votes = np.asarray(self._loaded(given)[0], np.float32).reshape(SIDE, SIDE)
        return 1 / (1 + np.exp(-np.clip(votes, -50, 50)))

    def _loading(self) -> str:
        """It cannot be known how much is done, so at least it is said how long it takes."""
        if self._device == "GPU" and not any(self._prepared.glob("*.blob")):
            return "Preparing the model for the graphics card: about a minute, only this time"
        return "Loading the model"

    def _load(self) -> Any:
        options: dict[str, Any] = {"PERFORMANCE_HINT": "LATENCY"}
        if self._device == "GPU":
            self._prepared.mkdir(parents=True, exist_ok=True)
            options["CACHE_DIR"] = str(self._prepared)
        return self._core.compile_model(self._model, self._device, options)

    @property
    def _versions(self) -> dict[str, str]:
        card = str(self._core.get_property("GPU", "FULL_DEVICE_NAME"))
        return {"openvino": ov.__version__, "card": card, "model": BIREFNET.files[0].sha256}

    def _remembered(self) -> bool | None:
        """Whether they agreed, or None if it is not known for these versions."""
        try:
            known = json.loads((self._prepared / "compared.json").read_text(encoding="utf-8"))
            if known["versions"] == self._versions:
                return bool(known["agreed"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # What was prepared by another version is of no use, and takes hundreds of megabytes.
        forget_prepared(self._root)
        return None

    def _remember(self, agreed: bool) -> None:
        known = json.dumps({"versions": self._versions, "agreed": agreed})
        try:
            self._prepared.mkdir(parents=True, exist_ok=True)
            (self._prepared / "compared.json").write_text(known, encoding="utf-8")
        except OSError:
            pass  # it is compared again the next time
