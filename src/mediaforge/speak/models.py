"""The models that read a text aloud. Each one has one voice, of a man, in Spanish."""

from typing import Literal

from mediaforge.downloads import Model, ModelFile

Choice = Literal["piper", "kokoro"]
"""Which model speaks. Piper is much lighter, and Kokoro sounds more natural."""

_KOKORO = "onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231"

PIPER = Model(
    "piper-es-davefx",
    "rhasspy/piper-voices/resolve/8d2c956a41f53fda9e69322732b123196795ab29/es/es_ES/davefx/medium",
    (
        ModelFile(
            "es_ES-davefx-medium.onnx",
            63_221_984,
            "d2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07",
        ),
        ModelFile(
            "es_ES-davefx-medium.onnx.json",
            6_175,
            "7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256",
        ),
    ),
)
# In one folder, but the repository has them in several.
KOKORO = Model(
    "kokoro-82m",
    f"{_KOKORO}/onnx",
    (
        ModelFile(
            "model.onnx",
            325_532_232,
            "8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb",
        ),
    ),
)
KOKORO_VOICE = Model(
    "kokoro-82m",
    f"{_KOKORO}/voices",
    (
        ModelFile(
            "em_alex.bin",
            522_240,
            "27809e9eafdcbcfff90a3016c697568676531de2a2c39cee29c96c7bd6b83e95",
        ),
    ),
)
KOKORO_SYMBOLS = Model(
    "kokoro-82m",
    _KOKORO,
    (
        ModelFile(
            "tokenizer.json",
            3_497,
            "77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34",
        ),
    ),
)

FOR_SPEECH: dict[Choice, tuple[Model, ...]] = {
    "piper": (PIPER,),
    "kokoro": (KOKORO, KOKORO_VOICE, KOKORO_SYMBOLS),
}


def every() -> tuple[Model, ...]:
    return tuple(model for group in FOR_SPEECH.values() for model in group)
