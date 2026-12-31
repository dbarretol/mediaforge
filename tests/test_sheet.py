"""Contact sheets and snapshots."""

import zipfile
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest
from PIL import Image
from typer.testing import CliRunner

import samples
from mediaforge.cli import app
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.frames import grab, grab_near
from mediaforge.media.probe import probe
from mediaforge.sheet.check import check_pictures
from mediaforge.sheet.moments import chosen, every, spread
from mediaforge.sheet.sheet import SheetOptions, make_sheet
from mediaforge.sheet.snapshots import make_snapshots

run = CliRunner().invoke


@pytest.fixture(scope="session")
def colours(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """9 s: red, then green, then blue, three seconds each."""
    out = tmp_path_factory.mktemp("colours") / "colours.mp4"
    parts = [f"color={c}:s=160x120:r=10:d=3[{c}]" for c in ("red", "lime", "blue")]
    graph = ";".join([*parts, "[red][lime][blue]concat=n=3[v]"])
    samples.ffmpeg("-filter_complex", graph, "-map", "[v]", "-pix_fmt", "yuv420p", out)
    return out


def strongest(image: Image.Image, spot: tuple[int, int]) -> int:
    pixel = image.getpixel(spot)
    assert isinstance(pixel, tuple)
    return pixel.index(max(pixel))


def test_moments() -> None:
    assert spread(10, 4) == [2, 4, 6, 8]
    assert every(10, 4) == [0, 4, 8]
    assert chosen(10, [5, 2, 5]) == [2, 5]
    for wrong in (lambda: every(10, 0), lambda: every(1e6, 1), lambda: chosen(10, [10])):
        with pytest.raises(MediaError):
            wrong()


def test_sheet_shows_each_moment_in_its_place(colours: Path, tmp_path: Path) -> None:
    out = tmp_path / "s.jpg"
    make_sheet(colours, out, SheetOptions(columns=2, rows=1, width=100))
    # Two pictures, at 3 s (green) and 6 s (blue).
    with Image.open(out) as sheet:
        assert sheet.width == 2 * 104 + 4
        assert strongest(sheet, (50, sheet.height - 50)) == 1
        assert strongest(sheet, (150, sheet.height - 50)) == 2


def test_picture_is_upright_with_square_pixels(tmp_path: Path) -> None:
    plain, turned = tmp_path / "p.mp4", tmp_path / "t.mp4"
    source = ["-f", "lavfi", "-i", "testsrc2=s=160x120:r=5:d=1,setsar=2"]
    samples.ffmpeg(*source, "-pix_fmt", "yuv420p", plain)
    samples.ffmpeg("-display_rotation", "90", "-i", plain, "-c", "copy", turned)
    wide, tall = grab(probe(plain), 0), grab(probe(turned), 0)
    assert wide is not None and wide.size == (320, 120)
    assert tall is not None and tall.height > tall.width


def test_sheet_command_goes_on_after_a_bad_file(colours: Path, tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "a.mp4").write_text("not a video")
    (folder / "b.mp4").write_bytes(colours.read_bytes())
    (folder / "b.mkv").write_bytes(colours.read_bytes())
    (folder / "notes.txt").write_text("ignored")
    out = tmp_path / "out"
    result = run(app, ["sheet", str(folder), "-o", str(out), "--columns", "2", "--rows", "2"])
    assert result.exit_code == 1
    assert "2 of 3 files failed" in result.output
    assert "same name" in result.output
    assert [p.name for p in out.iterdir()] == ["b_sheet.jpg"]


def test_snapshots(colours: Path, tmp_path: Path) -> None:
    base = ["snapshots", str(colours), "-o", str(tmp_path)]
    result = run(app, [*base, "--at", "1", "--at", "7.5"])
    assert result.exit_code == 0, result.output
    files = sorted((tmp_path / "colours_snapshots").iterdir())
    assert [f.name for f in files] == ["001_00-00-01.0.jpg", "002_00-00-07.5.jpg"]
    with Image.open(files[1]) as picture:
        assert picture.size == (160, 120)
        assert strongest(picture, (80, 60)) == 2
    assert run(app, [*base, "--at", "1"]).exit_code == 1  # already there
    assert run(app, [*base, "--every", "3", "--count", "2"]).exit_code == 2


def test_snapshots_in_a_zip_file(colours: Path, tmp_path: Path) -> None:
    video = tmp_path / "in" / "Mañana v1.5.mp4"
    video.parent.mkdir()
    video.write_bytes(colours.read_bytes())
    out = tmp_path / "out"
    base = ["snapshots", str(video), "-o", str(out), "--zip"]
    result = run(app, [*base, "--every", "4"])
    assert result.exit_code == 0, result.output
    assert "_snapshots.zip" in result.output.replace("\n", "")
    pack = out / "Mañana v1.5_snapshots.zip"
    assert list(out.iterdir()) == [pack]  # no loose pictures
    with zipfile.ZipFile(pack) as inside:
        assert inside.testzip() is None
        times = ("001_00-00-00.0", "002_00-00-04.0", "003_00-00-08.0")
        assert inside.namelist() == [f"Mañana v1.5_snapshots/{time}.jpg" for time in times]
        for n, name in enumerate(inside.namelist()):
            with inside.open(name) as file, Image.open(file) as picture:
                assert picture.size == (160, 120)
                assert strongest(picture, (80, 60)) == n

    before = pack.read_bytes()
    assert run(app, [*base, "--at", "1"]).exit_code == 1  # already there
    assert run(app, [*base, "--at", "99", "--overwrite"]).exit_code == 1
    assert pack.read_bytes() == before
    assert run(app, [*base, "--at", "1", "--overwrite"]).exit_code == 0
    with zipfile.ZipFile(pack) as inside:
        assert len(inside.namelist()) == 1
    assert list(out.iterdir()) == [pack]


def test_a_cancelled_zip_leaves_nothing(colours: Path, tmp_path: Path) -> None:
    cancel = Event()

    def stop(_: float) -> None:
        cancel.set()

    with pytest.raises(Cancelled):
        make_snapshots(
            colours,
            tmp_path / "x_snapshots",
            lambda *_: [1, 4, 7],
            zipped=True,
            on_progress=stop,
            cancel=cancel,
        )
    assert list(tmp_path.iterdir()) == []


def test_failed_snapshots_leave_nothing(colours: Path, tmp_path: Path) -> None:
    result = run(app, ["snapshots", str(colours), "-o", str(tmp_path), "--at", "8.99"])
    if result.exit_code:  # past the last picture, though inside the length
        assert list(tmp_path.iterdir()) == []
    result = run(app, ["snapshots", str(colours), "-o", str(tmp_path / "x"), "--at", "99"])
    assert result.exit_code == 1
    assert list((tmp_path / "x").iterdir()) == []


def test_a_near_picture_is_a_keyframe_unless_it_is_too_far(media: Path) -> None:
    long = probe(media / "long.mp4")  # a keyframe every 2.5 s
    near, exact = grab_near(long, 6, 160, reach=1.5), grab_near(long, 6, 160, reach=0.5)
    assert near is not None and near[1] == pytest.approx(5, abs=0.01)
    assert exact is not None and exact[1] == 6
    assert near[0].tobytes() != exact[0].tobytes()


def test_a_near_picture_is_the_one_of_its_moment(tmp_path: Path) -> None:
    """FFmpeg used to give the next keyframe, with the time of the one before."""
    video = tmp_path / "v.mkv"
    source = ["-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=8"]
    samples.ffmpeg(*source, "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", video)
    found = probe(video)
    for moment in (2.3, 4.7, 5.9):
        near = grab_near(found, moment, 320, reach=1)
        assert near is not None and near[1] == pytest.approx(int(moment), abs=0.01)
        exact = grab(found, int(moment), 320)
        assert exact is not None and near[0].tobytes() == exact.tobytes()


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
def test_snapshots_start_with_the_picture(media: Path, tmp_path: Path, suffix: str) -> None:
    late = samples.make_late(media / "long.mp4", tmp_path / f"v{suffix}", 8)

    def names(*options: str) -> list[str]:
        base = ["snapshots", str(late), "-o", str(tmp_path / "out"), "--overwrite", "--zip"]
        result = run(app, [*base, *options])
        assert result.exit_code == 0, result.output
        assert "of a video that goes from 00:00:08.0 to 00:00:28.0" in result.output
        with zipfile.ZipFile(tmp_path / "out" / "v_snapshots.zip") as pack:
            return [Path(name).stem.partition("_")[2] for name in pack.namelist()]

    assert names("--count", "3") == ["00-00-13.0", "00-00-18.0", "00-00-23.0"]
    assert names("--every", "8") == ["00-00-08.0", "00-00-16.0", "00-00-24.0"]
    assert names("--at", "9") == ["00-00-09.0"]
    early = run(app, ["snapshots", str(late), "-o", str(tmp_path), "--at", "4"])
    assert early.exit_code == 1 and "it starts at 00:00:08.0" in early.output


def test_pictures_that_are_not_what_they_say(media: Path) -> None:
    video = probe(media / "long.mp4")
    images = [(moment, grab(video, moment)) for moment in (4, 10, 16)]
    good = [(moment, image) for moment, image in images if image is not None]
    assert check_pictures(video, [4, 10, 16], good, whole=True).warnings == []
    swapped = [(4, good[1][1]), *good[1:]]
    warnings = check_pictures(video, [4, 10, 16], swapped, whole=True).warnings
    assert warnings == ["The video does not show the same picture at 00:00:04.0."]
    assert "but the video has them" in check_pictures(video, [4, 25], [], whole=True).warnings[0]

    short = replace(video, streams=tuple(replace(s, duration=12) for s in video.streams))
    assert "a part can be missing" in check_pictures(short, [4], [], whole=True).warnings[0]
    assert check_pictures(short, [4], [], whole=False).warnings == []


def test_sheet_of_a_cut_video_says_what_is_missing(tmp_path: Path) -> None:
    whole, cut = tmp_path / "whole.mkv", tmp_path / "cut.mkv"
    source = ["-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=30"]
    samples.ffmpeg(*source, "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", whole)
    cut.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    result = run(app, ["sheet", str(whole), str(cut), "--columns", "5", "--rows", "2"])
    assert result.exit_code == 1
    assert (tmp_path / "cut_sheet.jpg").exists()
    assert result.output.count("Warning") == 1
    assert "of 10 pictures are missing" in result.output
    # The last places are empty: the last picture that can be read is not repeated there.
    with Image.open(tmp_path / "cut_sheet.jpg") as sheet:
        corner = sheet.getpixel((sheet.width - 160, sheet.height - 120))
    assert isinstance(corner, tuple) and max(corner) < 60


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
def test_sheet_of_a_picture_that_starts_after_the_sound(
    colours: Path, tmp_path: Path, suffix: str
) -> None:
    sound, late = tmp_path / "sound.mp4", tmp_path / f"late{suffix}"
    samples.ffmpeg("-i", colours, "-f", "lavfi", "-i", "sine=d=9", "-c:v", "copy", sound)
    samples.make_late(sound, late, 6)
    out = tmp_path / "s.jpg"
    make_sheet(late, out, SheetOptions(columns=2, rows=1, width=100))
    # The picture goes from 6 s to 15 s: at 9 s it is green, and at 12 s blue.
    with Image.open(out) as sheet:
        assert strongest(sheet, (50, sheet.height - 50)) == 1
        assert strongest(sheet, (150, sheet.height - 50)) == 2
