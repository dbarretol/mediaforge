"""Text to speech, with a pretend voice: the real models are too big for the tests."""

import json
import subprocess
import sys
import wave
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from typer.testing import CliRunner

from mediaforge import cli, downloads
from mediaforge.errors import Cancelled, MediaError
from mediaforge.history import history_file
from mediaforge.media.files import find_texts
from mediaforge.media.probe import probe
from mediaforge.speak import models, tools
from mediaforge.speak.check import check_speech, not_heard
from mediaforge.speak.engine import Sound
from mediaforge.speak.kokoro import pack
from mediaforge.speak.numbers import has_bare_dollars, say_numbers
from mediaforge.speak.run import ASK_OVER, Spoken, prepare, speak
from mediaforge.speak.sound import trimmed
from mediaforge.speak.text import (
    paragraphs,
    pronunciations_file,
    read_pronunciations,
    read_text,
    to_say,
    words,
)
from mediaforge.speak.tools import VoiceTools, check_installed

TEXT = "Hola, esta es una prueba de voz.\n\nTiene dos párrafos, y cada uno se dice aparte."


class Pretend:
    """A tone for each word, a third of a second long."""

    name = "Pretend"
    rate = 8000

    def __init__(self, seconds: float = 1 / 3, loud: float = 0.5) -> None:
        self.seconds, self.loud = seconds, loud
        self.said: list[str] = []

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        self.said.append(paragraph)
        count = len(words(paragraph))
        for number in range(1, count + 1):
            time = np.arange(int(self.seconds * self.rate)) / self.rate
            yield (self.loud * np.sin(time * 2764)).astype(np.float32), number / count


def do(
    source: Path | str, folder: Path, engine: Pretend | None = None, **options: object
) -> Spoken:
    return speak(source, folder, lambda: engine or Pretend(), model="piper", **options)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("el 15 de marzo de 2026", "el quince de marzo de dos mil veintiséis"),
        ("el 1 de mayo", "el primero de mayo"),
        ("15/03/2026 y 2026-03-15", " y ".join(["quince de marzo de dos mil veintiséis"] * 2)),
        ("a las 9:30 y a la 1:00", "a las nueve y treinta y a la una"),
        ("1.250 y 1,250", "mil doscientos cincuenta y mil doscientos cincuenta"),
        (
            "el 47,5 % y el 3.05",
            "el cuarenta y siete coma cinco por ciento y el tres punto cero cinco",
        ),
        ("0.125", "cero punto uno dos cinco"),
        ("200 personas, 300 problemas", "doscientas personas, trescientos problemas"),
        ("21 casas, 21 días, 21.000", "veintiuna casas, veintiún días, veintiún mil"),
        ("1 año, 1 hora, página 1", "un año, una hora, página uno"),
        ("$1, 50 € y US$ 3 millones", "un dólar, cincuenta euros y tres millones de dólares"),
        ("1.º y 3ª", "primero y tercera"),
        ("-5 grados", "menos cinco grados"),
        ("en 1999. Luego", "en mil novecientos noventa y nueve. Luego"),
        ("007", "cero cero siete"),
        ("200 mil personas, 200 mil pesos", "doscientas mil personas, doscientos mil pesos"),
        ("de 200 a 300 personas", "de doscientas a trescientas personas"),
        ("Versión 1.2.3.", "Versión uno punto dos punto tres."),
        (
            "192.168.1.10 y 1.250.000",
            "ciento noventa y dos punto ciento sesenta y ocho punto uno punto diez"
            " y un millón doscientos cincuenta mil",
        ),
        ("1/2 taza, 1/2 kilo y 1/2", "media taza, medio kilo y un medio"),
        ("3/4 de hora, 2 1/2 tazas", "tres cuartos de hora, dos y media tazas"),
        ("24/7", "veinticuatro/siete"),
        ("3.er lugar, 1er piso", "tercer lugar, primer piso"),
        ("1ra, 2do, 7ma y 10mo", "primera, segundo, séptima y décimo"),
        ("El 3.no", "El tres.no"),  # a missing space, not an ordinal
        ("MX$500, $500 MXN, $500 pesos", ", ".join(["quinientos pesos"] * 3)),
        ("$2 millones de pesos, 20 EUR", "dos millones de pesos, veinte euros"),
        ("S/ 5, s/5, S/. 5, s/.5, 5 PEN, PEN 5", ", ".join(["cinco soles"] * 6)),
        ("S/1, 1 PEN y S/. 12.50", "un sol, un sol y doce soles con cincuenta céntimos"),
        ("s/10-15 y S/10-S/15", "diez soles a quince soles y diez soles a quince soles"),
        ("S/ 2 millones, S/50 soles", "dos millones de soles, cincuenta soles"),
        ("En PEN o USD 20. Un PENdiente s/n", "En soles o veinte dólares. Un PENdiente s/n"),
        ("0.5 PEN, S/ 0.50, s/. 0,5, 0.50 soles", ", ".join(["cincuenta céntimos"] * 4)),
        ("S/ 0.10, S/. 0.05 y S/ 0.01", "diez céntimos, cinco céntimos y un céntimo"),
        ("S/ 0.21, $0.99, 0,20 €", "veintiún céntimos, noventa y nueve centavos, veinte céntimos"),
        (
            "$1,250 y MX$1.250,50",
            "mil doscientos cincuenta dólares y "
            "mil doscientos cincuenta pesos con cincuenta centavos",
        ),
        ("$1,250 pesos, 1,250 €", "mil doscientos cincuenta pesos, mil doscientos cincuenta euros"),
        ("1.50 soles, 12,5 €", "un sol con cincuenta céntimos, doce euros con cincuenta céntimos"),
        ("£21.01, 2.125 $", "veintiuna libras con un penique, dos mil ciento veinticinco $"),
        ("S/ 1.50-2.50", "un sol con cincuenta céntimos a dos soles con cincuenta céntimos"),
        ("$10-15 pesos, $10-15 MXN", "diez a quince pesos, diez a quince pesos"),
        ("S/ 1,000,000.50", "un millón de soles con cincuenta céntimos"),
        ("S/ 1.00, 1.0 PEN, S/ 50.00", "un sol, un sol, cincuenta soles"),
        ("S/ 1,250.00 y S/ 0.00", "mil doscientos cincuenta soles y cero soles"),
        (
            "£0.50, £1.00, S/ 0.5 millones",
            "cincuenta peniques, una libra, cero punto cinco millones de soles",
        ),
        ("555-123-4567", "cinco cinco cinco, uno dos tres, cuatro cinco seis siete"),
        ("(55) 1234 5678", "cinco cinco, uno dos tres cuatro, cinco seis siete ocho"),
        (
            "+52 55 1234 5678",
            "más cinco dos, cinco cinco, uno dos tres cuatro, cinco seis siete ocho",
        ),
        ("10-15 minutos, 10-15 €", "diez a quince minutos, diez a quince euros"),
        ("3-1", "tres-uno"),
        ("15-03-2026", "quince de marzo de dos mil veintiséis"),
        ("F10, mp3 y 4K", "F10, mp3 y 4K"),  # a name, which espeak-ng knows how to spell
    ],
)
def test_figures_are_said_in_words(written: str, said: str) -> None:
    assert say_numbers(written) == said


def test_what_is_not_a_date_is_not_said_as_one() -> None:
    assert "febrero" not in say_numbers("31/02/2026")


def test_words_are_written_as_they_sound() -> None:
    said = to_say("La ONU usa Software y PDF. La onu no.", {"pdf": "pedeefe", "ONU": "O ene u"})
    assert said == "La O ene u usa sófuer y pedeefe. La onu no."


def test_a_word_inside_another_is_left_alone() -> None:
    assert to_say("Los emails y el PDFs.", {}) == "Los emails y el PDFs."


def test_own_pronunciations_are_read(tmp_path: Path) -> None:
    file = tmp_path / "own.txt"
    assert read_pronunciations(file) == {}
    file.write_text("# mine\n\nOTI = oficina\n", encoding="utf-8")
    assert read_pronunciations(file) == {"OTI": "oficina"}
    file.write_text("OTI oficina\n", encoding="utf-8")
    with pytest.raises(MediaError, match="Line 1"):
        read_pronunciations(file)


def test_markdown_is_read_without_its_marks(tmp_path: Path) -> None:
    file = tmp_path / "notes.md"
    file.write_text(
        "---\ntitle: x\n---\n# Título\nUn **texto** con [enlace](https://a.b) y `código`.\n\n"
        "- uno\n- dos\n\n![foto](a.png)\n\nsnake_case_name sigue\n",
        encoding="utf-8",
    )
    assert paragraphs(read_text(file)) == [
        "Título.",
        "Un texto con enlace y código.",
        "uno.",
        "dos.",
        "snake_case_name sigue.",
    ]


def test_lists_and_tables_are_read_point_by_point(tmp_path: Path) -> None:
    assert paragraphs("Compra:\n1. Pan\n2) Huevos\n- Leche") == [
        "Compra:",
        "1. Pan.",
        "2. Huevos.",
        "Leche.",
    ]
    assert paragraphs("A las\n8:30, con\n-5 grados") == ["A las 8:30, con -5 grados."]
    file = tmp_path / "table.md"
    file.write_text(
        "Precios\n\n| Día | Precio |\n|:---|---:|\n| **Lunes** | 20 |\n| Martes | |\n\nA | B\n",
        encoding="utf-8",
    )
    assert paragraphs(read_text(file)) == [
        "Precios.",
        "Día, Precio.",
        "Lunes, 20.",
        "Martes.",
        "A | B.",
    ]


def test_only_a_bare_dollar_sign_is_warned_about() -> None:
    assert has_bare_dollars("Cuesta $500.")
    assert not any(map(has_bare_dollars, ["US$5", "MX$5", "$5 MXN", "$5 pesos", "nada"]))


def test_a_text_in_another_encoding_says_what_to_do(tmp_path: Path) -> None:
    (tmp_path / "old.txt").write_bytes("mañana".encode("latin-1"))
    with pytest.raises(MediaError, match="UTF-8"):
        do(tmp_path / "old.txt", tmp_path)


def test_a_text_is_spoken_with_a_pause_between_paragraphs(tmp_path: Path) -> None:
    source = tmp_path / "hello.txt"
    source.write_text(TEXT, encoding="utf-8")
    engine, stages = Pretend(), []
    done = do(source, tmp_path, engine, on_stage=lambda text, part: stages.append(part))
    assert done.file == tmp_path / "hello_speech_piper.wav"
    assert len(engine.said) == 2
    assert done.checked.warnings == []
    with wave.open(str(done.file)) as sound:
        seconds = sound.getnframes() / sound.getframerate()
    assert seconds == pytest.approx(len(words(TEXT)) / 3 + 0.6, abs=0.05)
    assert stages == sorted(stages)
    assert source.read_text(encoding="utf-8") == TEXT


def test_it_can_be_written_as_m4a(tmp_path: Path) -> None:
    done = do(TEXT, tmp_path, kind="m4a")
    assert done.file == tmp_path / "speech_piper.m4a"
    assert probe(done.file).of_kind("audio")[0].codec == "aac"


def test_an_existing_result_is_kept(tmp_path: Path) -> None:
    do(TEXT, tmp_path)
    with pytest.raises(MediaError, match="--overwrite"):
        do(TEXT, tmp_path)
    do(TEXT, tmp_path, overwrite=True)


@pytest.mark.parametrize("text", ["", " \n\n ", "***"])
def test_an_empty_text_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(MediaError, match="empty"):
        do(text, tmp_path)


def test_a_long_text_is_known_and_read_whole(tmp_path: Path) -> None:
    assert not prepare("palabra " * 300, {}).long and not prepare(" ", {}).long
    long = prepare("palabra " * 500, {})
    assert long.long and long.work("piper") < long.work("kokoro") < long.seconds
    # Figures count as what they are said in, not as what they take on the page.
    assert prepare("1999 " * 100, {}).long
    done = do("palabra " * 500, tmp_path)
    assert probe(done.file).duration > ASK_OVER and not done.checked.warnings


def test_long_texts_are_asked_about_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(VoiceTools, "load", lambda *_: Pretend(seconds=0.3))
    for name in ("a", "b"):
        (tmp_path / f"{name}.txt").write_text("palabra " * 500, encoding="utf-8")
    (tmp_path / "short.txt").write_text(TEXT, encoding="utf-8")

    def run(*options: str, answer: str = ""):
        return CliRunner().invoke(cli.app, ["speak", str(tmp_path), *options], input=answer)

    asked = run(answer="n\n")
    assert asked.exit_code == 0 and asked.output.count("Go on?") == 1
    assert "a.txt is long" in asked.output and "short.txt" not in asked.output
    assert not list(tmp_path.glob("*.wav"))
    assert run().exit_code == 1  # nobody to answer
    assert not list(tmp_path.glob("*.wav"))
    done = run("--yes")
    assert done.exit_code == 0 and "Go on?" not in done.output, done.output
    assert len(list(tmp_path.glob("*.wav"))) == 3


def test_names_with_a_mexican_x_are_said_well() -> None:
    written = "Ximena, oaxaqueña, fue de OAXACA a Texas y Taxco, en México, en taxi."
    said = "Jimena, huajaqueña, fue de Huajaca a Tejas y Tasco, en México, en taxi."
    assert to_say(written, {}) == said
    assert to_say("Oaxaca", {"oaxaca": "Uajaca"}) == "Uajaca"


def test_each_voice_has_its_model_and_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    def load(self: VoiceTools, *_: object) -> Pretend:
        asked.append((self.choice, self.voice))
        return Pretend()

    monkeypatch.setattr(VoiceTools, "load", load)
    for voice in ("man", "woman"):
        options = ["--text", "Hola a todos.", "--voice", voice, "-o", str(tmp_path)]
        assert CliRunner().invoke(cli.app, ["speak", *options]).exit_code == 0
    assert asked == [("piper", "man"), ("piper", "woman")]
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == ["speech_piper.wav", "speech_piper_woman.wav"]
    sizes = [VoiceTools("piper", voice).to_download() for voice in ("man", "woman")]
    assert sizes == [63_228_159, 76_760_001]
    assert VoiceTools("kokoro").to_download() == VoiceTools("kokoro", "woman").to_download()


def test_stopping_leaves_nothing(tmp_path: Path) -> None:
    cancel = Event()

    def stop(text: str, done: float) -> None:
        if text == "Speaking" and done > 0.3:
            cancel.set()

    with pytest.raises(Cancelled):
        do(TEXT, tmp_path, on_stage=stop, cancel=cancel)
    assert list(tmp_path.iterdir()) == []


def test_a_silent_or_short_result_is_noticed(tmp_path: Path) -> None:
    assert "silent" in do(TEXT, tmp_path, Pretend(loud=0)).checked.warnings[0]
    short = do(TEXT, tmp_path, Pretend(seconds=0.05), overwrite=True)
    assert "missing" in short.checked.warnings[0]


def test_a_long_silence_is_noticed(tmp_path: Path) -> None:
    file = tmp_path / "gap.wav"
    tone = np.full(16_000 * 2, 9000, "<i2")
    with wave.open(str(file), "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(16_000)
        sound.writeframes(np.concatenate([tone, np.zeros(48_000, "<i2"), tone]).tobytes())
    warnings = check_speech(file, "una dos tres", tmp_path).warnings
    assert warnings == ["There is a silence of 3.0 s at 00:00:02."]


def test_what_was_not_heard_is_found() -> None:
    text = "Pagó 1.250 dólares por el equipo. Luego volvió a su casa muy contento."
    assert not_heard(text, "pagó mil doscientos cincuenta dólares por el equipo luego volvió") == [
        "a su casa muy contento"
    ]
    # A name that was understood in another way was said.
    assert (
        not_heard("La doctora Ximena Echeverría habló", "la doctora simena echevaría habló") == []
    )


def test_what_was_not_heard_does_not_reach_the_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = do(TEXT, tmp_path, listen=lambda _: "Hola")
    assert any("párrafos" in note for note in done.notes)
    assert "párrafos" not in " ".join(done.checked.warnings)

    monkeypatch.setattr(VoiceTools, "_open", lambda *_: Pretend())
    given = ["speak", "--text", "Un secreto muy bien guardado.", "-o", str(tmp_path / "new")]
    result = CliRunner().invoke(cli.app, given)
    assert result.exit_code == 0, result.output
    assert "--model kokoro" in result.output
    entry = json.loads(history_file().read_text(encoding="utf-8").splitlines()[-1])
    assert entry["tool"] == "speak"
    assert "secreto" not in json.dumps(entry, ensure_ascii=False)


def test_the_command_reads_folders_and_the_own_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = Pretend()
    monkeypatch.setattr(VoiceTools, "_open", lambda *_: engine)
    pronunciations_file().parent.mkdir(parents=True, exist_ok=True)
    pronunciations_file().write_text("OTI = de la lista\nTIC = tic\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text("La OTI y las TIC.", encoding="utf-8")
    (tmp_path / "b.md").write_text("# Otro", encoding="utf-8")
    result = CliRunner().invoke(cli.app, ["speak", str(tmp_path), "--say", "OTI=de la orden"])
    assert result.exit_code == 0, result.output
    assert engine.said == ["La de la orden y las tic.", "Otro."]
    assert [path.name for path in find_texts([tmp_path])] == ["a.txt", "b.md"]


@pytest.mark.parametrize("given", [[], ["--text", "Hola", "--say", "PDF"]])
def test_the_command_says_what_is_missing(given: list[str]) -> None:
    assert CliRunner().invoke(cli.app, ["speak", *given]).exit_code == 2


def test_without_its_libraries_it_says_how_to_get_them(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools, "find_spec", lambda _: None)
    with pytest.raises(MediaError, match="uv sync --extra speak"):
        check_installed()


def test_the_other_commands_do_not_need_its_libraries() -> None:
    code = (
        "import sys; sys.modules['num2words'] = sys.modules['piper_tts'] = None; "
        "import mediaforge.cli, mediaforge.server.app"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_sentences_are_joined_in_pieces_of_a_similar_length() -> None:
    assert pack([], 10) == []
    assert pack(["aaaa", "bbbb", "cccc", "dddd"], 15) == ["aaaa bbbb", "cccc dddd"]
    long = "uno, dos tres cuatro cinco"
    pieces = pack([long], 12)
    assert all(len(piece) <= 12 for piece in pieces)
    assert " ".join(pieces) == long


def test_the_silence_around_a_piece_goes() -> None:
    quiet, loud = np.zeros(1000, np.float32), np.ones(500, np.float32)
    assert len(trimmed(np.concatenate([quiet, loud, quiet]), 1000)) == 500 + 2 * 30 - 1
    assert len(trimmed(quiet, 1000)) == 0


def test_the_voices_are_listed_and_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    real = models.KOKORO
    files = tuple(downloads.ModelFile(one.path, 3, "") for one in real.files)
    small = downloads.Model(real.folder, "", files)
    monkeypatch.setitem(models.FOR_SPEECH, "kokoro", {"man": small, "woman": small})
    folder = downloads.models_folder() / "kokoro-82m"
    folder.mkdir(parents=True)
    for one in files:
        (folder / one.name).write_bytes(b"abc")
    listed = CliRunner().invoke(cli.app, ["models"]).output.splitlines()
    assert [line.endswith("on this computer") for line in listed if "kokoro" in line] == [True]
    result = CliRunner().invoke(cli.app, ["models", "remove", "--model", "kokoro", "--yes"])
    assert result.exit_code == 0, result.output
    assert not folder.exists()
