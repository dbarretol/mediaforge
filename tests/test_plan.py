"""Decisions that need no real files."""

from pathlib import Path

import pytest

from mediaforge.errors import MediaError
from mediaforge.media.probe import Media, Stream
from mediaforge.mux.plan import Mode, MuxOptions, default_output, plan_mux


def video(name: str = "v.mp4", *extra: Stream) -> Media:
    return Media(Path(name), 60, (Stream(0, "video", "h264", 60), *extra))


def audio(codec: str = "aac", duration: float = 60) -> Media:
    return Media(Path("a.x"), duration, (Stream(0, "audio", codec, duration, channels=2),))


def test_audio_that_does_not_fit_is_refused_with_a_way_out() -> None:
    with pytest.raises(MediaError, match=r"\.mkv.*--encode-audio"):
        plan_mux(video(), audio("opus"), Path("o.mp4"), MuxOptions())
    plan = plan_mux(video(), audio("opus"), Path("o.mp4"), MuxOptions(encode_audio=True))
    assert "aac" in plan.args
    assert any("re-encoded" in note for note in plan.notes)
    assert "aac" not in plan_mux(video(), audio("opus"), Path("o.mkv"), MuxOptions()).args


def test_mkv_is_not_advised_when_it_would_not_help() -> None:
    plan_mux(video(), audio("wmav2"), Path("o.mkv"), MuxOptions())
    with pytest.raises(MediaError, match=r"Use an \.mkv"):
        plan_mux(video(), audio("wmav2"), Path("o.mp4"), MuxOptions())
    with pytest.raises(MediaError) as problem:
        plan_mux(video(), audio("cook"), Path("o.mkv"), MuxOptions())
    assert "Use an .mkv" not in str(problem.value)


def test_leaving_out_the_old_audio_is_said() -> None:
    old = Stream(1, "audio", "aac", 60)
    plan = plan_mux(video("v.mp4", old), audio(), Path("o.mp4"), MuxOptions())
    assert any("own audio is left out" in note for note in plan.notes)
    added = plan_mux(video("v.mp4", old), audio(), Path("o.mp4"), MuxOptions(mode=Mode.ADD))
    assert added.audio_streams == 2


def test_different_lengths_are_said_and_nothing_is_cut() -> None:
    plan = plan_mux(video(), audio(duration=58), Path("o.mp4"), MuxOptions())
    assert "-t" not in plan.args
    assert plan.duration == 60
    assert any("nothing is cut" in note for note in plan.notes)


def test_similar_lengths_are_not_mentioned() -> None:
    assert plan_mux(video(), audio(duration=60.2), Path("o.mp4"), MuxOptions()).notes == []


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (MuxOptions(offset=-60), "whole audio"),
        (MuxOptions(test=0), "more than zero"),
    ],
)
def test_impossible_options(options: MuxOptions, message: str) -> None:
    with pytest.raises(MediaError, match=message):
        plan_mux(video(), audio(), Path("o.mp4"), options)


def test_files_without_the_needed_stream() -> None:
    with pytest.raises(MediaError, match="no video"):
        plan_mux(audio(), audio(), Path("o.mp4"), MuxOptions())
    with pytest.raises(MediaError, match="no audio"):
        plan_mux(video(), video(), Path("o.mp4"), MuxOptions())


def test_a_cover_image_is_not_the_video() -> None:
    song = Media(Path("s.m4a"), 60, (Stream(0, "video", "mjpeg", 60, cover=True),))
    with pytest.raises(MediaError, match="no video"):
        plan_mux(song, audio(), Path("o.mp4"), MuxOptions())


def test_subtitles_are_converted_or_reported() -> None:
    text = Stream(1, "subtitle", "subrip", 60)
    image = Stream(1, "subtitle", "hdmv_pgs_subtitle", 60)
    assert "mov_text" in plan_mux(video("v.mkv", text), audio(), Path("o.mp4"), MuxOptions()).args
    plan = plan_mux(video("v.mkv", image), audio(), Path("o.mp4"), MuxOptions())
    assert any("hdmv_pgs_subtitle" in note for note in plan.notes)


def test_default_name() -> None:
    assert default_output(Path("d/v.mp4"), MuxOptions()) == Path("d/v_mux.mp4")
    assert default_output(Path("d/v.avi"), MuxOptions()) == Path("d/v_mux.mkv")
    assert default_output(Path("d/v.mp4"), MuxOptions(test=60)) == Path("d/v_test.mp4")
