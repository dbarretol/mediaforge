"""The speech models, and which ones each use needs."""

from typing import Literal

from mediaforge.downloads import Model, ModelFile

Choice = Literal["parakeet", "cohere"]
"""Which model turns the speech into text. Parakeet is the usual one."""

PARAKEET = Model(
    "parakeet-tdt-0.6b-v3-int8",
    "istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/2b137ccbd5ba5421c1e1391a227af0ab94a9beb5",
    (
        ModelFile(
            "encoder-model.int8.onnx",
            636_386_400,
            "e8d4ad9e39f32d3fa75d7b688bd125fb9e4e471f84ef633254d8407982c80642",
        ),
        ModelFile(
            "decoder_joint-model.int8.onnx",
            23_543_873,
            "d72f8bc415771d70a03ce0bc5cb4d585ea1affb38d6c8177b44552915e5863b6",
        ),
        ModelFile(
            "nemo128.onnx",
            138_778,
            "52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07",
        ),
        ModelFile(
            "vocab.txt",
            93_939,
            "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
        ),
        ModelFile(
            "config.json",
            221,
            "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c",
        ),
    ),
)
COHERE = Model(
    "cohere-transcribe-2.0-q4_k_m",
    "handy-computer/cohere-transcribe-2.0-gguf/resolve/c5ee570b152bafdede71a08da15a10526d889209",
    (
        ModelFile(
            "cohere-transcribe-2.0-Q4_K_M.gguf",
            1_404_711_296,
            "27ce7f9d9a69bf00353e8d69a17a4a79f070fad993a3e836ab76514589da8890",
        ),
    ),
)
SILERO = Model(
    "silero-vad",
    "istupakov/silero-vad-onnx/resolve/4eb445749f1adca3812a6a971e870c7d344d733d",
    (
        ModelFile(
            "silero_vad.onnx",
            2_204_103,
            "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
        ),
        ModelFile(
            "config.json",
            30,
            "1094039d370c82889582ba739a3d1caac5754c8b3a17a66a534200c9f72086e2",
        ),
    ),
)
SEGMENTATION = Model(
    "pyannote-segmentation-3.0",
    "csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/9403a6902bb58e3d5ae8c7e77c3422de279db2e0",
    (
        ModelFile(
            "model.onnx",
            5_992_913,
            "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079",
        ),
    ),
)
TITANET = Model(
    "titanet-small",
    "csukuangfj/speaker-embedding-models/resolve/7829dca2f727a909e19d85983779c16db91a8f98",
    (
        ModelFile(
            "nemo_en_titanet_small.onnx",
            40_257_283,
            "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e",
        ),
    ),
)

FOR_TEXT: dict[Choice, Model] = {"parakeet": PARAKEET, "cohere": COHERE}
FOR_ANY = (SILERO,)
"""Needed whichever is chosen."""
FOR_SPEAKERS = (SEGMENTATION, TITANET)


def every() -> tuple[Model, ...]:
    return (*FOR_TEXT.values(), *FOR_ANY, *FOR_SPEAKERS)


def needed(choice: Choice, *, tell_apart: bool) -> tuple[Model, ...]:
    return (FOR_TEXT[choice], *FOR_ANY, *(FOR_SPEAKERS if tell_apart else ()))
