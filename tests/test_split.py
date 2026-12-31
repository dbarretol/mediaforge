"""Splitting, checked picture by picture against the original."""

from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

import samples
from mediaforge.cli import app
from mediaforge.errors import MediaError
from mediaforge.media.probe import keyframe_times, probe
from mediaforge.split.cuts import read_cuts
from mediaforge.split.plan import nearest_keyframes
from mediaforge.split.run import prepare, write

run = CliRunner().invoke


def together(parts: list[Path], read: Callable[[Path], list[str]]) -> list[str]:
    return [digest for part in parts for digest in read(part)]


@pytest.mark.parametrize("name", ["long.mp4", "long.mkv"])
def test_nothing_is_lost_nor_repeated(media: Path, tmp_path: Path, name: str) -> None:
    plan = prepare(media / name, [6.0, 11.0])
    assert [part.start for part in plan.parts] == pytest.approx([0, 5, 10], abs=0.01)
    parts = write(plan, tmp_path)
    assert [p.name for p in parts] == [f"long_part0{n}{parts[0].suffix}" for n in (1, 2, 3)]
    assert [len(samples.pictures_in(p)) for p in parts] == [100, 100, 200]
    assert together(parts, samples.pictures_in) == samples.pictures_in(media / name)
    assert together(parts, samples.packets_in) == samples.packets_in(media / name)


def test_exact_cuts_where_asked(media: Path, tmp_path: Path) -> None:
    parts = write(prepare(media / "long.mp4", [6.0, 11.3], exact=True), tmp_path)
    assert [len(samples.pictures_in(p)) for p in parts] == [120, 106, 174]
    assert together(parts, samples.packets_in) == samples.packets_in(media / "long.mp4")


@pytest.mark.parametrize("name", ["long.mp4", "long.mkv"])
@pytest.mark.parametrize("exact", [False, True])
def test_sound_stays_in_time(media: Path, tmp_path: Path, name: str, exact: bool) -> None:
    parts = write(prepare(media / name, [10.0], exact=exact), tmp_path)
    # In Matroska both start a moment later, together.
    picture = samples.picture_start(parts[1])
    assert picture < 0.15
    assert samples.beep_start(parts[1]) - picture == pytest.approx(samples.BEEP_AT, abs=0.03)


def make_late(media: Path, late: Path, delay: float) -> None:
    long = media / "long.mp4"
    samples.ffmpeg(
        *("-itsoffset", str(delay), "-i", long, "-i", long),
        *("-map", "0:v", "-map", "1:a", "-c", "copy", late),
    )
    assert samples.picture_start(late) == pytest.approx(delay, abs=0.01)


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
@pytest.mark.parametrize("delay", [0.15, 3])
@pytest.mark.parametrize("exact", [False, True])
def test_picture_that_starts_after_the_sound(
    media: Path, tmp_path: Path, exact: bool, delay: float, suffix: str
) -> None:
    late = tmp_path / f"late{suffix}"
    make_late(media, late, delay)
    # In exact mode, the picture shown at each point is the first of its part.
    plan = prepare(late, [delay + 5, delay + 10], exact=exact)
    assert plan.duration == pytest.approx(delay + 20, abs=0.1)
    parts = write(plan, tmp_path / "parts")
    assert [len(samples.pictures_in(p)) for p in parts] == [100, 100, 200]
    assert together(parts, samples.packets_in) == samples.packets_in(late)


def test_points_around_a_late_picture(media: Path, tmp_path: Path) -> None:
    late = tmp_path / "late.mp4"
    make_late(media, late, 3)
    for exact in (False, True):
        with pytest.raises(MediaError, match="does not start until"):
            prepare(late, [2, 10], exact=exact)
    # The picture lasts 20 s, but it ends at 23.
    parts = write(prepare(late, [21], exact=True), tmp_path / "parts")
    assert [len(samples.pictures_in(p)) for p in parts] == [360, 40]


def test_finds_keyframes(media: Path) -> None:
    for name in ("long.mp4", "long.mkv"):
        video = probe(media / name)
        times = keyframe_times(video, video.of_kind("video")[0])
        assert times == pytest.approx([2.5 * n for n in range(8)], abs=0.01)


def test_nearest_keyframes() -> None:
    assert nearest_keyframes([4, 11], [0, 5, 10, 15]) == [5, 10]
    with pytest.raises(MediaError, match="--exact"):
        nearest_keyframes([9, 11], [0, 5, 10, 15])  # both would be 10
    with pytest.raises(MediaError, match="--exact"):
        nearest_keyframes([1], [0, 5])  # an empty first part
    with pytest.raises(MediaError, match="--exact"):
        nearest_keyframes([1], [])


@pytest.mark.parametrize(
    ("points", "message"),
    [([], "at least one"), ([0], "after the start"), ([5, 5], "in order"), ([5, 99], "past")],
)
def test_wrong_points(media: Path, points: list[float], message: str) -> None:
    with pytest.raises(MediaError, match=message):
        prepare(media / "long.mp4", points)


def test_all_the_parts_or_none(media: Path, tmp_path: Path) -> None:
    (tmp_path / "long_part02.mp4").write_text("mine")
    with pytest.raises(MediaError, match="already exists"):
        write(prepare(media / "long.mp4", [10]), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["long_part02.mp4"]


def test_yaml(media: Path, tmp_path: Path) -> None:
    file = tmp_path / "cuts.yaml"
    video = media / "long.mp4"
    file.write_text(
        f"input: {video}\noutput_dir: 100% done\nbreakpoints:\n  - 00:00:05\n  - 0:10\n"
    )
    assert read_cuts(file).breakpoints == [5, 10]
    result = run(app, ["split", str(file)])
    assert result.exit_code == 0, result.output
    assert len(list((tmp_path / "100% done").iterdir())) == 3


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "mistakes"),
        ("input: v.mp4\nbreakpoints: []", "breakpoints"),
        ("input: v.mp4\nbreakpoints: [soon]", "is not a time"),
        ("input: v.mp4\nbreakpoints: [10:20:30]\nfast_mode: true", "fast_mode"),
        ('input: "C:\\Users\\v.mp4"\nbreakpoints: [5]', "not valid YAML"),
    ],
)
def test_wrong_yaml(tmp_path: Path, text: str, message: str) -> None:
    file = tmp_path / "cuts.yaml"
    file.write_text(text)
    with pytest.raises(MediaError, match=message):
        read_cuts(file)


def test_command_line_says_where_it_cuts(media: Path, tmp_path: Path) -> None:
    base = ["split", str(media / "long.mp4"), "--at", "6", "-o", str(tmp_path / "new")]
    result = run(app, [*base, "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "asked 00:00:06.0, -1.0 s" in result.output
    assert not (tmp_path / "new").exists()
