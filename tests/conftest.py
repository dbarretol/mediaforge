from pathlib import Path

import pytest

import samples


@pytest.fixture(autouse=True)
def own_folder(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests do not write in the real folder of the user."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("local")))


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the originals, shared by all tests: none may change it."""
    folder = tmp_path_factory.mktemp("media")
    samples.make_video(folder / "talk.mp4")
    samples.make_video(folder / "silent.mp4", audio=False)
    samples.make_video(folder / "talk.mkv")
    samples.make_audio(folder / "voice.m4a", "-c:a", "aac")
    samples.make_audio(folder / "voice.wav")
    samples.make_long(folder / "long.mp4")
    samples.ffmpeg("-i", folder / "long.mp4", "-c", "copy", folder / "long.mkv")
    return folder
