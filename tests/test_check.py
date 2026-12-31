"""The checks against the original: silent when all is well, and never when something is lost."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import samples
from mediaforge.archive.check import check_cover
from mediaforge.archive.run import archive
from mediaforge.cli import app
from mediaforge.errors import Cancelled, MediaError
from mediaforge.history import history_file, recorded, without_folders
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Stream, probe
from mediaforge.mux.check import check_mux
from mediaforge.mux.plan import Mode, MuxOptions
from mediaforge.mux.run import prepare as prepare_mux
from mediaforge.mux.run import write as write_mux
from mediaforge.split.check import check_parts
from mediaforge.split.run import prepare, write

run = CliRunner().invoke


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
@pytest.mark.parametrize("delay", [0, 3, 8])
@pytest.mark.parametrize("exact", [False, True])
def test_good_parts(media: Path, tmp_path: Path, exact: bool, delay: float, suffix: str) -> None:
    video = samples.make_late(media / "long.mp4", tmp_path / f"v{suffix}", delay)
    parts = write(prepare(video, [delay + 5, delay + 12], exact=exact), tmp_path / "parts")
    checked = check_parts(video, parts, exact=exact)
    assert checked.warnings == []
    assert "all 400 pictures" in checked.text
    assert "in step" in checked.text


def test_bad_parts(media: Path, tmp_path: Path) -> None:
    video = media / "long.mp4"
    one, two = write(prepare(video, [10]), tmp_path)
    assert (
        "200 pictures, and the original 400" in check_parts(video, [one], exact=False).warnings[0]
    )
    moved = samples.make_late(two, tmp_path / "moved.mp4", 0.4, "a")
    warnings = check_parts(video, [one, moved], exact=False).warnings
    assert len(warnings) == 1 and "0.40 s from the picture" in warnings[0]


OPTIONS = [
    MuxOptions(),
    MuxOptions(shortest=True),
    MuxOptions(offset=0.6),
    MuxOptions(offset=-2.5, shortest=True),
    MuxOptions(mode=Mode.ADD, test=4),
    MuxOptions(encode_audio=True, shortest=True),
]


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
@pytest.mark.parametrize("delay", [0, 3])
@pytest.mark.parametrize("options", OPTIONS, ids=str)
def test_good_mux(
    media: Path, tmp_path: Path, options: MuxOptions, delay: float, suffix: str
) -> None:
    video = samples.make_late(media / "talk.mp4", tmp_path / f"v{suffix}", delay)
    audio, out = media / "long.mkv", tmp_path / f"o{suffix}"
    write_mux(prepare_mux(video, audio, out, options), out)
    checked = check_mux(video, audio, out, options)
    assert checked.warnings == []
    assert "pictures" in checked.text


def test_bad_mux(media: Path, tmp_path: Path) -> None:
    video, audio, out = media / "talk.mp4", media / "long.mkv", tmp_path / "o.mp4"
    write_mux(prepare_mux(video, audio, out, MuxOptions(offset=0.6)), out)
    assert "0.60 s from where" in check_mux(video, audio, out, MuxOptions()).warnings[0]
    other = check_mux(video, media / "voice.m4a", out, MuxOptions(offset=0.6))
    assert any("not the same" in warning for warning in other.warnings)


def test_a_mistake_in_the_plan_is_seen(
    media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As before, when the length of a stream was taken for the moment when it ends."""
    monkeypatch.setattr(Stream, "end", property(lambda self: self.duration))
    video = samples.make_late(media / "talk.mp4", tmp_path / "late.mp4", 3)
    out, options = tmp_path / "o.mp4", MuxOptions(shortest=True)
    write_mux(prepare_mux(video, media / "long.mp4", out, options), out)
    warnings = check_mux(video, media / "long.mp4", out, options).warnings
    assert "of 150 pictures" in warnings[0]
    seen = check_cover(probe(video), [(3, 6)], video, 4, None).warnings
    assert "can lack a part" in seen[0]


def test_archive_says_what_it_covers(media: Path, tmp_path: Path) -> None:
    late = samples.make_late(media / "long.mp4", tmp_path / "late.mkv", 3)
    done = archive(late, tmp_path / "a")
    assert done.notes == []
    assert "00:00:03.0 to 00:00:23.0" in done.checked.text
    assert "the picture starts 3.0 s after the sound" in done.remarks[0]


def test_a_check_that_fails_is_a_warning() -> None:
    def stopped() -> Checked:
        raise Cancelled

    def broken() -> Checked:
        raise MediaError("unreadable")

    assert "stopped" in try_to_check(stopped).warnings[0]
    assert "unreadable" in try_to_check(broken).warnings[0]


def test_history_has_no_folders(media: Path, tmp_path: Path) -> None:
    args = ["split", str(media / "long.mp4"), "--at", "10", "-o", str(tmp_path)]
    result = run(app, args)
    assert result.exit_code == 0, result.output
    assert "Checked: all 400 pictures, identical" in result.output
    with pytest.raises(MediaError), recorded("mux", media / "a b.mp4"):
        raise MediaError(f"{media / 'a b.mp4'} is in use by another program.")
    good, bad = map(json.loads, history_file().read_text(encoding="utf-8").splitlines())
    assert (good["tool"], good["state"], good["files"]) == ("split", "done", ["long.mp4"])
    assert good["checked"] and good["warnings"] == []
    assert bad["state"] == "failed"
    assert bad["error"] == "MediaError: a b.mp4 is in use by another program."
    assert str(media.name) not in history_file().read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("text", "left"),
    [
        (r"C:\My Videos\a b.mp4 is", "a b.mp4 is"),
        (r"\\nas\share\x\v.mkv", "v.mkv"),
        ("/home/me/v.mkv: gone", "v.mkv: gone"),
        ("30 kb/s and 1/2", "30 kb/s and 1/2"),
    ],
)
def test_without_folders(text: str, left: str) -> None:
    assert without_folders(text) == left


def test_history_does_not_grow_for_ever(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mediaforge.history._MOST_BYTES", 2000)
    for n in range(40):
        with recorded("split", Path(f"{n}.mp4")):
            pass
    lines = history_file().read_text(encoding="utf-8").splitlines()
    assert len(lines) < 20
    assert json.loads(lines[-1])["files"] == ["39.mp4"]
