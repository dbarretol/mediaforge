"""Pictures without background, with a pretend engine: the real models are too big for the tests."""

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageCms, ImageDraw
from typer.testing import CliRunner

from mediaforge import cli
from mediaforge.cutout import birefnet, models
from mediaforge.cutout.birefnet import Birefnet
from mediaforge.cutout.check import check_cutout
from mediaforge.cutout.engine import SIDE, Alpha, Stage
from mediaforge.cutout.picture import read_picture, without_background
from mediaforge.cutout.run import Cutout, cut_out, output_name
from mediaforge.cutout.tools import CutoutTools
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.files import find_pictures

RED, BLUE = (200, 30, 30), (20, 40, 220)


def draw(path: Path, size: tuple[int, int] = (300, 200), **options: Any) -> Path:
    """A red box in the middle of a blue background."""
    image = Image.new("RGB", size, BLUE)
    box = (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4)
    ImageDraw.Draw(image).rectangle(box, fill=RED)
    image.save(path, **options)
    return path


class Pretend:
    """Finds what is red."""

    name = "Pretend"

    def __init__(self, given: Alpha | None = None) -> None:
        self.notes: list[str] = []
        self.given = given
        self.seen: Image.Image | None = None

    def mask(self, picture: Image.Image, report: Stage) -> Alpha:
        report("Finding the subject", 0)
        self.seen = picture
        if self.given is not None:
            return self.given
        pixels = np.asarray(picture.resize((SIDE, SIDE)), np.float32)
        return ((pixels[..., 0] > 110) & (pixels[..., 1] < 110)).astype(np.float32)


def flat(value: float) -> Alpha:
    return np.full((SIDE, SIDE), value, np.float32)


def do(path: Path, engine: Pretend | None = None, **options: Any) -> Cutout:
    return cut_out(path, path.parent, lambda: engine or Pretend(), model="rmbg", **options)


def test_the_background_goes_and_the_subject_stays(tmp_path: Path) -> None:
    done = do(draw(tmp_path / "box.png"))
    assert done.file == tmp_path / "box_cutout_rmbg.png"
    assert done.checked.warnings == []
    result = Image.open(done.file)
    assert (result.mode, result.size) == ("RGBA", (300, 200))
    assert result.getpixel((150, 100)) == (*RED, 255)
    assert result.getpixel((5, 5)) == (0, 0, 0, 0)  # nothing is left of what was there


def test_a_photo_of_a_phone_is_turned_as_it_is_shown(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    done = do(draw(tmp_path / "phone.jpg", exif=exif, quality=95))
    assert Image.open(done.file).size == (200, 300)
    assert done.checked.warnings == []


def test_what_was_transparent_stays_transparent(tmp_path: Path) -> None:
    image = Image.new("RGBA", (100, 100), (*RED, 255))
    image.paste((0, 255, 0, 0), (0, 0, 50, 100))  # a hidden green
    image.save(tmp_path / "half.png")
    engine = Pretend(flat(1))
    done = do(tmp_path / "half.png", engine)
    assert engine.seen is not None
    assert engine.seen.getpixel((10, 50)) == (255, 255, 255)
    result = Image.open(done.file)
    assert (result.getpixel((10, 50)), result.getpixel((90, 50))) == ((0, 0, 0, 0), (*RED, 255))
    assert "transparent parts already" in done.notes[0]


def test_the_colour_profile_is_kept(tmp_path: Path) -> None:
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    done = do(draw(tmp_path / "box.png", icc_profile=profile))
    assert Image.open(done.file).info["icc_profile"] == profile


def test_other_kinds_of_picture_say_what_is_lost(tmp_path: Path) -> None:
    Image.new("CMYK", (40, 40), (0, 255, 255, 0)).save(tmp_path / "print.jpg")
    assert "CMYK" in read_picture(tmp_path / "print.jpg").notes[0]
    deep = np.linspace(0, 65535, 1600).reshape(40, 40).astype(np.uint16)
    Image.fromarray(deep).save(tmp_path / "deep.png")
    picture = read_picture(tmp_path / "deep.png")
    assert "8 bits" in picture.notes[0]
    assert np.asarray(picture.image).max() == 255
    assert np.asarray(picture.image)[20, 0, 0] == pytest.approx(128, abs=2)
    frames = [Image.new("RGB", (20, 20), colour) for colour in (RED, BLUE)]
    frames[0].save(tmp_path / "moving.gif", save_all=True, append_images=frames[1:])
    assert any("several pictures" in note for note in read_picture(tmp_path / "moving.gif").notes)
    draw(tmp_path / "plain.jpg")
    assert read_picture(tmp_path / "plain.jpg").notes == []


@pytest.mark.parametrize("name", ["phone.heic", "broken.jpg"])
def test_what_cannot_be_read_is_said(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_bytes(b"not a picture")
    with pytest.raises(MediaError, match="cannot be read"):
        do(tmp_path / name)
    assert [path.name for path in tmp_path.iterdir()] == [name]


def test_the_edge_loses_the_colour_of_the_background() -> None:
    row = np.concatenate([np.zeros(200), np.linspace(0, 255, 12), np.full(200, 255)])
    levels = np.tile(row.astype(np.uint8), (100, 1))
    seen = levels[..., None] / 255
    mixed = np.rint(np.array(RED) * seen + np.array(BLUE) * (1 - seen)).astype(np.uint8)
    clean = without_background(mixed, levels)
    edge = (levels > 60) & (levels < 200)
    before = np.abs(mixed[edge].astype(int) - RED).mean()
    after = np.abs(clean[edge].astype(int) - RED).mean()
    assert after < before / 3
    assert np.array_equal(clean[levels == 255], mixed[levels == 255])


@pytest.mark.parametrize(
    ("mask", "warning"),
    [(flat(0), "empty"), (flat(1), "whole picture stays"), (np.tri(SIDE) / 2, "Glass")],
)
def test_doubtful_cutouts_are_kept_with_a_warning(
    tmp_path: Path, mask: Alpha, warning: str
) -> None:
    done = do(draw(tmp_path / "box.png"), Pretend(mask))
    assert warning in done.checked.warnings[0]
    assert done.file.exists()


def test_the_check_notices_another_size_or_other_colours(tmp_path: Path) -> None:
    original = draw(tmp_path / "box.png")
    draw(tmp_path / "small.png", (30, 20))
    assert "30x20" in check_cutout(original, tmp_path / "small.png").warnings[0]
    Image.new("RGBA", (300, 200), (1, 2, 3, 255)).save(tmp_path / "other.png")
    assert "colours" in check_cutout(original, tmp_path / "other.png").warnings[0]


def test_nothing_is_left_when_cancelled_or_replaced_without_asking(tmp_path: Path) -> None:
    original = draw(tmp_path / "box.png")
    cancel = Event()

    def stop(stage: str, done: float) -> None:
        if done >= 0.8:
            cancel.set()

    with pytest.raises(Cancelled):
        do(original, on_stage=stop, cancel=cancel)
    assert list(tmp_path.iterdir()) == [original]


def test_earlier_cutouts_stay_unless_asked(tmp_path: Path) -> None:
    original = draw(tmp_path / "box.png")
    mine = tmp_path / "box_cutout_rmbg.png"
    mine.write_text("mine")
    names = [do(original).file.name for _ in range(2)]
    assert names == ["box_cutout_rmbg_2.png", "box_cutout_rmbg_3.png"]
    assert mine.read_text() == "mine"
    other = cut_out(original, tmp_path, Pretend, model="birefnet")
    assert other.file.name == "box_cutout_birefnet.png"
    assert do(original, overwrite=True).file == mine
    assert Image.open(mine).size == (300, 200)
    assert find_pictures([tmp_path]) == [original.resolve()]


def test_cutouts_in_a_folder_are_not_cut_again(tmp_path: Path) -> None:
    one, result = draw(tmp_path / "a.png"), draw(tmp_path / "a_cutout.png")
    (tmp_path / "notes.txt").write_text("no")
    for model in models.FOR_CUTOUT:
        draw(tmp_path / output_name(one, model, number=12))
    assert find_pictures([tmp_path]) == [one.resolve()]
    assert find_pictures([result]) == [result.resolve()]
    mine = draw(tmp_path / "a_cutout_final.png")  # a name that a person gave
    assert find_pictures([tmp_path]) == [one.resolve(), mine.resolve()]
    one.unlink()
    mine.unlink()
    with pytest.raises(MediaError, match="except for cutouts"):
        find_pictures([tmp_path])


def test_only_what_was_drawn_around_is_looked_at_and_kept(tmp_path: Path) -> None:
    image = Image.new("RGB", (300, 200), BLUE)
    for left in (20, 120, 220):
        image.paste(RED, (left, 60, left + 60, 140))
    image.save(tmp_path / "three.png")

    def square(left: float, right: float) -> list[tuple[float, float]]:
        return [(left, 0.1), (right, 0.1), (right, 0.9), (left, 0.9)]

    engine = Pretend()
    done = do(tmp_path / "three.png", engine, outlines=[square(0, 1 / 3)])
    assert engine.seen is not None and engine.seen.size == (101, 161)  # nothing else
    alpha = np.asarray(Image.open(done.file).getchannel("A"))
    assert alpha[100, 50] == 255 and not alpha[:, 102:].any()

    steps: list[float] = []
    both = do(
        tmp_path / "three.png",
        outlines=[square(0, 1 / 3), square(2 / 3, 1)],
        on_stage=lambda _, done: steps.append(done),
    )
    alpha = np.asarray(Image.open(both.file).getchannel("A"))
    assert (alpha[100, 50], alpha[100, 150], alpha[100, 250]) == (255, 0, 255)
    assert steps == sorted(steps)

    for small in ([(0.5, 0.5), (0.51, 0.5), (0.51, 0.51)], [(0.1, 0.1), (0.9, 0.9)]):
        with pytest.raises(MediaError, match="too small"):
            do(tmp_path / "three.png", outlines=[small])


def test_webp_is_smaller_and_says_what_it_loses(tmp_path: Path) -> None:
    original = tmp_path / "noise.png"
    pixels = np.random.default_rng(1).normal(120, 8, (200, 300, 3)).clip(0, 255).astype(np.uint8)
    Image.fromarray(pixels).save(original)
    half = np.zeros((SIDE, SIDE), np.float32)
    half[:, : SIDE // 2] = 1
    png = do(original, Pretend(half))
    webp = do(original, Pretend(half), kind="webp")
    assert webp.file == tmp_path / "noise_cutout_rmbg.webp"
    assert webp.file.stat().st_size < png.file.stat().st_size / 2
    assert "WebP loses" in webp.notes[-1] and not png.notes
    assert "almost its colours" in webp.checked.text and not webp.checked.warnings
    with Image.open(png.file) as one, Image.open(webp.file) as other:
        assert np.array_equal(np.asarray(one.getchannel("A")), np.asarray(other.getchannel("A")))
    draw(tmp_path / "wrong.png", (300, 200))
    assert "colours" in check_cutout(tmp_path / "wrong.png", webp.file).warnings[0]

    wide = draw(tmp_path / "wide.png", (16400, 8))
    with pytest.raises(MediaError, match="Choose PNG"):
        do(wide, kind="webp")


def test_the_command_says_the_licence_only_before_the_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path / "models"))
    monkeypatch.setattr(CutoutTools, "_open", lambda *_: Pretend())
    original = draw(tmp_path / "box.png")
    run = CliRunner().invoke
    first = run(cli.app, ["cutout", str(original)])
    assert first.exit_code == 0, first.output
    assert "non-commercial" in first.output
    assert "Checked: 300x200" in first.output
    other = run(cli.app, ["cutout", str(original), "--model", "birefnet", "--overwrite"])
    assert "non-commercial" not in other.output
    monkeypatch.setattr(CutoutTools, "to_download", lambda _: 0)
    again = run(cli.app, ["cutout", str(original), "--overwrite"])
    assert "non-commercial" not in again.output


def test_removing_the_model_removes_what_was_prepared(tmp_path: Path) -> None:
    prepared = models.prepared_folder(tmp_path)
    prepared.mkdir(parents=True)
    (prepared / "big.blob").write_bytes(b"12345")
    assert models.on_disk((models.BIREFNET,), tmp_path) == 5
    assert models.remove((models.RMBG,), tmp_path).size == 0
    assert models.remove((models.BIREFNET,), tmp_path).freed == 5
    assert list(tmp_path.iterdir()) == []


class PretendCore:
    """An OpenVINO whose graphics card can be right, wrong or broken."""

    def __init__(self, card: str) -> None:
        self.card = card
        self.used: list[str] = []
        self.available_devices = ["CPU", "GPU"]

    def get_property(self, *_: str) -> str:
        return "A card"

    def compile_model(self, model: Path, device: str, options: dict[str, Any]) -> Any:
        if "CACHE_DIR" in options:
            Path(options["CACHE_DIR"], "1.blob").write_bytes(b"prepared")
        votes = np.full((1, 1, SIDE, SIDE), -20.0, np.float32)
        votes[..., : SIDE // 2] = 20

        def infer(_: Alpha) -> list[Alpha]:
            self.used.append(device)
            if device == "GPU" and self.card == "broken":
                raise RuntimeError("out of memory")
            wrong = device == "GPU" and self.card == "wrong"
            return [-votes if wrong else votes]

        return infer


@pytest.mark.parametrize(
    ("card", "first", "later", "next_time"),
    [
        ("right", ["GPU", "CPU"], ["GPU"], ["GPU"]),
        ("wrong", ["GPU", "CPU"], ["CPU"], ["CPU"]),
        ("broken", ["GPU", "CPU"], ["CPU"], ["GPU", "CPU"]),
    ],
)
def test_the_graphics_card_is_only_used_while_it_agrees(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    card: str,
    first: list[str],
    later: list[str],
    next_time: list[str],
) -> None:
    core = PretendCore(card)
    monkeypatch.setattr(birefnet, "ov", SimpleNamespace(Core=lambda: core, __version__="1"))
    picture = Image.new("RGB", (50, 50))
    said: list[str] = []

    def use(engine: Birefnet) -> list[str]:
        core.used.clear()
        said.clear()
        mask = engine.mask(picture, lambda text, _: said.append(text))
        assert (mask[0, 0], mask[0, -1]) == (pytest.approx(1), pytest.approx(0, abs=1e-6))
        return list(core.used)

    engine = Birefnet(tmp_path)
    assert use(engine) == first
    assert "only this time" in said[0]  # it takes about a minute
    assert use(engine) == later
    assert not any("only this time" in text for text in said)
    assert bool(engine.notes) == (card != "right")
    assert use(Birefnet(tmp_path)) == next_time
    assert use(Birefnet(tmp_path, graphics=False)) == ["CPU"]

    if card == "right":  # another version of OpenVINO is not trusted
        monkeypatch.setattr(birefnet, "ov", SimpleNamespace(Core=lambda: core, __version__="2"))
        assert use(Birefnet(tmp_path)) == first
        known = json.loads((models.prepared_folder(tmp_path) / "compared.json").read_text())
        assert known["versions"]["openvino"] == "2"


def test_openvino_tells_nobody_that_it_is_used() -> None:
    code = (
        "import socket, time\n"
        "def no(*a, **k): print('NETWORK', a); raise OSError\n"
        "socket.getaddrinfo = socket.create_connection = no\n"
        "import mediaforge.cutout.birefnet\n"
        "time.sleep(1)\n"
    )
    clean = {
        key: value for key, value in os.environ.items() if "OPENVINO" not in key and key != "CI"
    }
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=clean)
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


def test_what_was_prepared_is_removed_though_it_is_read_only(tmp_path: Path) -> None:
    prepared = models.prepared_folder(tmp_path)
    prepared.mkdir(parents=True)
    (prepared / "1.blob").write_bytes(b"12345")
    (prepared / "1.blob").chmod(0o400)  # as OpenVINO leaves it
    removed = models.remove((models.BIREFNET,), tmp_path)
    assert (removed.size, removed.freed) == (5, 5)
    assert not prepared.exists()
