"""Archiving, recognising and letting go. Nothing here reaches the real Recycle Bin."""

from pathlib import Path
from threading import Event
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

import samples
from mediaforge import cli
from mediaforge.archive import catalog
from mediaforge.archive import run as archiving
from mediaforge.archive.catalog import Likeness, check_archive, compare, read_catalog
from mediaforge.archive.fingerprint import best_match, picture_votes, sound_votes
from mediaforge.archive.run import archive, let_go, look_up
from mediaforge.archive.summary import CLIP_SECONDS, CLIPS, clip_starts, make_summary
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.frames import grab
from mediaforge.media.packets import Checked
from mediaforge.media.probe import probe

run = CliRunner().invoke


def film(path: Path, seed: int, *, seconds: int = 80) -> Path:
    """Blurred shapes that change every 2 s, with noise that goes up and down, all from a seed."""
    rng = np.random.default_rng(seed)
    cells = rng.integers(0, 255, (seconds // 2, 6, 8), dtype=np.uint8)
    raw, sound = path.with_suffix(".raw"), path.with_suffix(".f32")
    np.repeat(cells, 20, axis=0).tofile(raw)
    tones = rng.uniform(300, 3000, (seconds * 4, 5))
    times = np.arange(2000) / 8000
    waves = [np.sin(2 * np.pi * row[:, None] * times).sum(axis=0) / 10 for row in tones]
    np.concatenate(waves).astype(np.float32).tofile(sound)
    samples.ffmpeg(
        *("-f", "rawvideo", "-pix_fmt", "gray", "-s", "8x6", "-r", "10", "-i", raw),
        *("-f", "f32le", "-ar", "8000", "-ac", "1", "-i", sound),
        *("-vf", "scale=320:240:flags=bicubic", "-pix_fmt", "yuv420p", "-c:v", "libx264"),
        *("-preset", "ultrafast", "-c:a", "aac", path),
    )
    raw.unlink()
    sound.unlink()
    return path


@pytest.fixture(scope="session")
def films(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two films, a worse copy of the first without its start, and an archive with the first."""
    folder = tmp_path_factory.mktemp("films")
    film(folder / "one.mp4", 1)
    film(folder / "two.mp4", 2)
    worse = ("-vf", "scale=160:120,pad=160:160:0:20", "-crf", "36", "-ac", "1", "-b:a", "32k")
    samples.ffmpeg("-ss", "5", "-i", folder / "one.mp4", *worse, folder / "copy.mkv")
    samples.ffmpeg("-i", folder / "one.mp4", "-an", "-c", "copy", folder / "mute.mp4")
    archive(folder / "one.mp4", folder / "archive")
    return folder


def test_shift_and_agreement() -> None:
    rng = np.random.default_rng(0)
    votes = rng.choice(np.array([-1, 1], dtype=np.int8), (200, 32))
    match = best_match(votes, votes[30:], 0.5, least=10)
    assert match is not None
    assert (match.agreement, match.shift, match.overlap) == (pytest.approx(1), 15, 85)
    back = best_match(votes[30:], votes, 0.5, least=10)
    assert back is not None and back.shift == -15
    assert best_match(votes[:5], votes, 0.5, least=10) is None
    other = best_match(votes, rng.permuted(votes, axis=1), 0.5, least=20)
    assert other is not None and other.agreement < 0.2


def test_plain_pictures_and_silence_do_not_vote() -> None:
    assert not picture_votes(np.full((3, 128, 128), 90, dtype=np.uint8)).any()
    assert not sound_votes(np.zeros(20_000, dtype=np.float32)).any()
    assert len(sound_votes(np.zeros(100, dtype=np.float32))) == 0


def test_clips_are_inside_the_video() -> None:
    assert clip_starts(30) == [0]
    starts = clip_starts(3600)
    assert len(starts) == CLIPS
    assert starts[0] > 0 and starts[-1] + CLIP_SECONDS < 3600


def test_archive_holds_everything(films: Path) -> None:
    (one,), bad = read_catalog(films / "archive")
    assert not bad
    assert {path.name for path in one.folder.iterdir()} == {*catalog.NEEDED, catalog.RECORD}
    assert one.record.name == "one.mp4"
    assert str(films) not in (one.folder / catalog.METADATA).read_text(encoding="utf-8")
    summary = probe(one.folder / catalog.SUMMARY)
    assert summary.of_kind("video")[0].duration == pytest.approx(CLIPS * CLIP_SECONDS, abs=0.5)
    assert summary.of_kind("audio")[0].duration == pytest.approx(CLIPS * CLIP_SECONDS, abs=0.5)
    check_archive(one)


def test_look_up(films: Path) -> None:
    known, _ = read_catalog(films / "archive")

    def likeness(name: str) -> list[Likeness]:
        return [found.likeness for found in look_up(films / name, known)]

    assert likeness("one.mp4") == [Likeness.SAME_FILE]
    assert likeness("copy.mkv") == [Likeness.SAME_VIDEO]
    assert likeness("mute.mp4") == [Likeness.MAYBE]
    assert likeness("two.mp4") == []


def test_only_one_of_picture_and_sound_is_a_caution() -> None:
    rng = np.random.default_rng(0)
    a, b = (rng.choice(np.array([-1, 1], dtype=np.int8), (400, 32)) for _ in range(2))
    assert compare((a, a), (a, a)) == ""
    assert "sounds different" in (compare((a, a), (a, b)) or "")
    assert "looks different" in (compare((a, a), (b, a)) or "")
    assert compare((a, a), (b, b)) is None
    near = a.copy()
    near[:, :5] *= -1  # agreement of 0.69: enough only if the sound confirms it
    assert compare((a, a), (near, a)) == ""
    assert compare((a, None), (near, None)) is None


def test_summary_when_the_sound_ends_early(films: Path, tmp_path: Path) -> None:
    short = tmp_path / "short.mkv"
    samples.ffmpeg(
        *("-i", films / "one.mp4", "-t", "20", "-i", films / "one.mp4"),
        *("-map", "0:v", "-map", "1:a", "-c", "copy", short),
    )
    summary = probe(archive(short, tmp_path / "a").archived.folder / catalog.SUMMARY)
    for kind in ("video", "audio"):
        assert summary.of_kind(kind)[0].duration == pytest.approx(CLIPS * CLIP_SECONDS, abs=0.5)


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
def test_summary_of_a_picture_that_starts_after_the_sound(tmp_path: Path, suffix: str) -> None:
    video, late, out = tmp_path / "v.mp4", tmp_path / f"late{suffix}", tmp_path / "out.mp4"
    parts = [f"color={c}:s=160x120:r=10:d=30[{c}]" for c in ("red", "lime", "blue")]
    graph = ";".join([*parts, "[red][lime][blue]concat=n=3[v]"])
    samples.ffmpeg(
        *("-f", "lavfi", "-i", "sine=d=90", "-filter_complex", graph, "-map", "[v]"),
        *("-map", "0:a", "-pix_fmt", "yuv420p", video),
    )
    make_summary(probe(samples.make_late(video, late, 30)), out)
    # All of the picture is there, and nothing from before it.
    for moment, colour in ((1, 0), (18, 0), (30, 1), (42, 2), (58, 2)):
        frame = grab(probe(out), moment)
        assert frame is not None
        pixel = frame.getpixel((80, 60))
        assert isinstance(pixel, tuple)
        assert pixel.index(max(pixel)) == colour


@pytest.mark.parametrize("suffix", [".mp4", ".mkv"])
def test_short_summary_keeps_the_sound_in_time(media: Path, tmp_path: Path, suffix: str) -> None:
    late, out = tmp_path / f"late{suffix}", tmp_path / "out.mp4"
    make_summary(probe(samples.make_late(media / "long.mp4", late, 3)), out)
    assert probe(out).duration == pytest.approx(20, abs=0.2)
    # The beep comes 3 s sooner, as the picture does: the sound before it is left out.
    assert samples.beep_start(out) == pytest.approx(samples.BEEP_AT + 10 - 3, abs=0.05)


def test_nothing_is_left_when_it_fails(tmp_path: Path) -> None:
    plain = tmp_path / "plain.mp4"
    samples.ffmpeg("-f", "lavfi", "-i", "color=gray:s=160x120:r=5:d=20", plain)
    with pytest.raises(MediaError, match="nothing to recognise"):
        archive(plain, tmp_path / "a")

    def broken(*_: object) -> tuple[Path, Checked]:
        raise MediaError("No speech was found.")

    with pytest.raises(MediaError, match="No speech"):
        archive(film(tmp_path / "f.mp4", 3, seconds=20), tmp_path / "a", transcript=broken)
    cancel = Event()

    def stopped(video: Path, folder: Path, _: object) -> tuple[Path, Checked]:
        cancel.set()  # while the transcript was being checked, which only gives a warning
        return folder / "x.md", Checked()

    with pytest.raises(Cancelled):
        archive(tmp_path / "f.mp4", tmp_path / "a", transcript=stopped, cancel=cancel)
    assert list((tmp_path / "a").iterdir()) == []


def test_an_incomplete_transcript_is_said_before_letting_go(films: Path, tmp_path: Path) -> None:
    def partial(video: Path, folder: Path, _: object) -> tuple[Path, Checked]:
        text = folder / "text.md"
        text.write_text("some")
        return text, Checked(["the sound was read to its end"], ["Speech without text."])

    done = archive(films / "one.mp4", tmp_path / "a", transcript=partial)
    assert done.notes == ["In its transcript: Speech without text."]
    assert done.checked.warnings == ["Speech without text."]
    assert "in the transcript, the sound was read" in done.checked.text


def test_original_goes_only_with_a_good_archive(films: Path, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes((films / "one.mp4").read_bytes())
    done = archive(video, tmp_path / "a")
    gone: list[Path] = []
    let_go(done, gone.append)
    assert gone == [video.resolve()]

    with video.open("ab") as file:
        file.write(b"more")
    with pytest.raises(MediaError, match="changed after"):
        let_go(done, gone.append)
    (done.archived.folder / catalog.SUMMARY).write_bytes(b"broken")
    with pytest.raises(MediaError, match="has changed"):
        let_go(done, gone.append)
    (done.archived.folder / catalog.SUMMARY).unlink()
    with pytest.raises(MediaError, match="cannot be read"):
        let_go(done, gone.append)
    assert len(gone) == 1


def test_commands(films: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video, root = tmp_path / "v.mp4", tmp_path / "a"
    video.write_bytes((films / "one.mp4").read_bytes())
    gone: list[Path] = []
    monkeypatch.setattr(cli, "let_go", lambda done: gone.append(done.source))
    base = [str(video), "--archive-dir", str(root)]
    assert run(cli.app, ["lookup", *base]).exit_code == 1  # nothing archived yet

    result = run(cli.app, ["archive", *base, "--delete"], input="n\n")
    assert result.exit_code == 0, result.output
    assert "Archived:" in result.output and "were kept" in result.output
    run(cli.app, ["archive", *base, "--delete"], input="")  # nobody to ask
    assert gone == []
    result = run(cli.app, ["archive", *base, "--delete"], input="y\n")
    assert "Already archived" in result.output
    assert gone == [video.resolve()]

    assert run(cli.app, ["archive", *base, "--transcript"]).exit_code == 1
    assert run(cli.app, ["archive", *base, "--overwrite"]).exit_code == 0
    assert len(list(root.iterdir())) == 1
    copy = [str(films / "copy.mkv"), str(films / "two.mp4"), "--archive-dir", str(root)]
    output = run(cli.app, ["lookup", *copy]).output
    assert "copy.mkv: found" in output and "two.mp4: not in the archive" in output

    (next(root.iterdir()) / catalog.RECORD).write_text("{}")
    assert "cannot be read" in run(cli.app, ["lookup", *copy]).output


def test_archive_says_when_its_sheet_lacks_pictures(
    media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = archiving.make_sheet

    def lacking(*args: Any, **options: Any) -> Checked:
        real(*args, **options)
        return Checked(warnings=["2 of 20 pictures are missing"])

    monkeypatch.setattr(archiving, "make_sheet", lacking)
    result = run(cli.app, ["archive", str(media / "talk.mp4"), "--archive-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "Archived" in result.output
    assert "Warning: In its sheet: 2 of 20" in result.output
