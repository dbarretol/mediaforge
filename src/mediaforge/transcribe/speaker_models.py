"""Who speaks when, by the sound of each voice."""

import os
from pathlib import Path
from threading import Event

import sherpa_onnx

from mediaforge.errors import Cancelled, MediaError
from mediaforge.transcribe.models import SEGMENTATION, TITANET
from mediaforge.transcribe.words import Fraction, Sound, Turn

# Only used to guess how many people there are. Chosen by measuring: lower splits one person into
# several, above all in long recordings, and higher joins different people.
_THRESHOLD = 0.8


class Speakers:
    """``count`` is how many people speak, or None to guess it."""

    def __init__(self, root: Path, count: int | None) -> None:
        threads = min(4, os.cpu_count() or 1)
        segmentation = sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(root / SEGMENTATION.folder / SEGMENTATION.files[0].name)
            ),
            num_threads=threads,
        )
        config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=segmentation,
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(root / TITANET.folder / TITANET.files[0].name), num_threads=threads
            ),
            clustering=sherpa_onnx.FastClusteringConfig(
                num_clusters=count or -1, threshold=_THRESHOLD
            ),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        if not config.validate():
            raise MediaError("The speaker models could not be loaded.")
        self._finder = sherpa_onnx.OfflineSpeakerDiarization(config)

    def turns(
        self, sound: Sound, *, on_progress: Fraction | None = None, cancel: Event | None = None
    ) -> list[Turn]:
        def step(done: int, total: int) -> int:
            if on_progress is not None:
                on_progress(done / total)
            return int(cancel is not None and cancel.is_set())

        found = self._finder.process(sound, step)
        if cancel is not None and cancel.is_set():
            raise Cancelled
        return [Turn(t.start, t.end, t.speaker) for t in found.sort_by_start_time()]
