"""Real muxing with FFmpeg, on small synthetic files."""

from pathlib import Path
from threading import Event, Timer
from time import monotonic

import pytest
from typer.testing import CliRunner

import samples
from mediaforge.cli import app
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.output import finished_file
from mediaforge.media.probe import probe
from mediaforge.mux.plan import Mode, MuxOptions
from mediaforge.mux.run import prepare, write

# One AAC packet, plus what the encoder smears.
SYNC = 0.04


def mux(
    media: Path, out: Path, options: MuxOptions, video: str = "talk.mp4", audio: str = "voice.m4a"
) -> Path:
    write(prepare(media / video, media / audio, out, options), out)
    return out


@pytest.mark.parametrize("name", ["o.mp4", "o.mkv"])
def test_copies_picture_and_sound_without_loss(media: Path, tmp_path: Path, name: str) -> None:
    out = mux(media, tmp_path / name, MuxOptions())
    assert samples.pictures(out) == samples.pictures(media / "talk.mp4")
    assert samples.copied(out, "a:0") == samples.copied(media / "voice.m4a", "a:0")
    assert len(probe(out).of_kind("audio")) == 1


def test_does_not_cut_the_video_when_the_audio_is_shorter(media: Path, tmp_path: Path) -> None:
    out = mux(media, tmp_path / "o.mp4", MuxOptions())
    assert probe(out).duration == pytest.approx(samples.VIDEO_SECONDS, abs=0.1)


def test_shortest_cuts(media: Path, tmp_path: Path) -> None:
    out = mux(media, tmp_path / "o.mp4", MuxOptions(shortest=True))
    assert probe(out).duration == pytest.approx(samples.AUDIO_SECONDS, abs=0.15)


@pytest.mark.parametrize("name", ["late.mp4", "late.mkv"])
def test_shortest_keeps_a_picture_that_starts_late(media: Path, tmp_path: Path, name: str) -> None:
    late = samples.make_late(media / "talk.mp4", tmp_path / name, 3)
    out = tmp_path / f"o{late.suffix}"
    plan = prepare(late, media / "long.mp4", out, MuxOptions(shortest=True))
    assert plan.duration == pytest.approx(samples.VIDEO_SECONDS + 3, abs=0.1)
    write(plan, out)
    assert samples.pictures_in(out) == samples.pictures_in(late)
    assert samples.picture_start(out) == pytest.approx(3, abs=0.05)
    assert probe(out).duration == pytest.approx(samples.VIDEO_SECONDS + 3, abs=0.15)


def test_shortest_keeps_a_sound_that_starts_late(media: Path, tmp_path: Path) -> None:
    late = samples.make_late(media / "talk.mp4", tmp_path / "late.mp4", 3, "a")
    out = tmp_path / "o.mp4"
    write(prepare(media / "long.mp4", late, out, MuxOptions(shortest=True)), out)
    assert samples.packets_in(out) == samples.packets_in(late)


@pytest.mark.parametrize("name", ["o.mp4", "o.mkv"])
@pytest.mark.parametrize("offset", [0.0, 0.6, -0.6])
def test_offset_moves_the_sound(media: Path, tmp_path: Path, name: str, offset: float) -> None:
    out = mux(media, tmp_path / name, MuxOptions(offset=offset))
    assert samples.beep_start(out) == pytest.approx(samples.BEEP_AT + offset, abs=SYNC)
    assert samples.pictures(out) == samples.pictures(media / "talk.mp4")


@pytest.mark.parametrize("name", ["o.mp4", "o.mkv"])
def test_leaves_out_the_start_of_the_sound_of_another_video(
    media: Path, tmp_path: Path, name: str
) -> None:
    # Its only keyframe near is at 5 s, and the sound before 6 s must not be kept.
    out = mux(media, tmp_path / name, MuxOptions(offset=-6), audio="long.mkv")
    assert samples.picture_start(out) == pytest.approx(0, abs=0.05)
    assert samples.beep_start(out) == pytest.approx(samples.BEEP_AT + 10 - 6, abs=SYNC)


def test_add_keeps_the_first_audio(media: Path, tmp_path: Path) -> None:
    out = mux(media, tmp_path / "o.mp4", MuxOptions(mode=Mode.ADD))
    assert samples.copied(out, "a:0") == samples.copied(media / "talk.mp4", "a:0")
    assert samples.copied(out, "a:1") == samples.copied(media / "voice.m4a", "a:0")


def test_video_without_audio_from_mkv(media: Path, tmp_path: Path) -> None:
    out = mux(media, tmp_path / "o.mkv", MuxOptions(mode=Mode.ADD), video="silent.mp4")
    assert len(probe(out).of_kind("audio")) == 1
    out = mux(media, tmp_path / "p.mkv", MuxOptions(), video="talk.mkv")
    assert samples.pictures(out) == samples.pictures(media / "talk.mkv")


def test_encodes_only_the_audio_when_asked(media: Path, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="--encode-audio"):
        mux(media, tmp_path / "o.mp4", MuxOptions(), audio="voice.wav")
    out = mux(media, tmp_path / "o.mp4", MuxOptions(encode_audio=True), audio="voice.wav")
    assert probe(out).of_kind("audio")[0].codec == "aac"
    assert samples.pictures(out) == samples.pictures(media / "talk.mp4")
    assert samples.beep_start(out) == pytest.approx(samples.BEEP_AT, abs=SYNC)


def test_test_writes_only_the_start(media: Path, tmp_path: Path) -> None:
    out = mux(media, tmp_path / "o.mp4", MuxOptions(test=3))
    assert probe(out).duration == pytest.approx(3, abs=0.15)


def test_never_replaces_without_asking(media: Path, tmp_path: Path) -> None:
    out = tmp_path / "o.mp4"
    out.write_text("mine")
    with pytest.raises(MediaError, match="already exists"):
        mux(media, out, MuxOptions())
    assert out.read_text() == "mine"


def test_never_replaces_an_original(media: Path) -> None:
    talk = media / "talk.mp4"
    with pytest.raises(MediaError, match="originals"):
        prepare(talk, media / "voice.m4a", talk, MuxOptions(), overwrite=True)


def test_cancelling_leaves_nothing(tmp_path: Path) -> None:
    out, cancel = tmp_path / "o.mp4", Event()
    Timer(0.7, cancel.set).start()
    start = monotonic()
    with pytest.raises(Cancelled), finished_file(out, overwrite=False) as part:
        # -re writes at normal speed: it would take a minute.
        source = ["-re", "-f", "lavfi", "-i", "testsrc2=s=160x120:d=60"]
        run_ffmpeg([*source, str(part)], cancel=cancel)
    assert monotonic() - start < 10
    assert list(tmp_path.iterdir()) == []


def test_failing_leaves_nothing_and_keeps_the_old_result(tmp_path: Path) -> None:
    out = tmp_path / "o.mp4"
    out.write_text("old")
    with (
        pytest.raises(MediaError, match="could not finish"),
        finished_file(out, overwrite=True) as p,
    ):
        run_ffmpeg(["-i", str(tmp_path / "missing.mp4"), str(p)])
    assert [f.name for f in tmp_path.iterdir()] == ["o.mp4"]
    assert out.read_text() == "old"


def test_ctrl_c_leaves_nothing(media: Path, tmp_path: Path) -> None:
    def interrupt(_: float) -> None:
        raise KeyboardInterrupt

    out = tmp_path / "o.mp4"
    plan = prepare(media / "talk.mp4", media / "voice.m4a", out, MuxOptions())
    with pytest.raises(KeyboardInterrupt):
        write(plan, out, on_progress=interrupt)
    assert list(tmp_path.iterdir()) == []


def test_reports_progress(media: Path, tmp_path: Path) -> None:
    seen: list[float] = []
    out = tmp_path / "o.mp4"
    plan = prepare(media / "talk.mp4", media / "voice.m4a", out, MuxOptions())
    write(plan, out, on_progress=seen.append)
    assert seen
    assert seen[-1] == pytest.approx(plan.duration, abs=0.2)


def test_command_line(media: Path, tmp_path: Path) -> None:
    out = tmp_path / "año 'nuevo' [1] 100%.mp4"
    base = ["mux", str(media / "talk.mp4"), str(media / "voice.m4a"), "-o", str(out)]
    run = CliRunner().invoke
    shown = run(app, [*base, "--offset", "-600ms", "--dry-run"])
    assert shown.exit_code == 0
    assert "-ss 0.600" in shown.output
    assert not out.exists()
    assert run(app, base).exit_code == 0
    assert out.is_file()
    again = run(app, base)
    assert again.exit_code == 1
    assert "already exists" in again.output
    assert run(app, [*base, "--offset", "soon"]).exit_code == 2


def test_a_file_that_is_not_media(media: Path, tmp_path: Path) -> None:
    fake = tmp_path / "fake.mp4"
    fake.write_text("not a video")
    result = CliRunner().invoke(app, ["mux", str(fake), str(media / "voice.m4a")])
    assert result.exit_code == 1
    assert "could not be read" in result.output
