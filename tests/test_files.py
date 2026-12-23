"""Finding the files to work on, and staying awake meanwhile."""

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mediaforge import awake
from mediaforge.archive import catalog
from mediaforge.cli import app
from mediaforge.media.files import ARCHIVE_MARKS, find_recordings, find_videos

run = CliRunner().invoke


def make(folder: Path, *names: str) -> None:
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_folders_inside_are_only_searched_when_asked(tmp_path: Path) -> None:
    make(tmp_path, "a.mp4", "x/b.MKV", "x/y/c.mp3", "x/notes.txt", ".hidden/d.mp4", "$BIN/e.mp4")
    assert [p.name for p in find_videos([tmp_path])] == ["a.mp4"]
    assert [p.name for p in find_videos([tmp_path], deep=True)] == ["a.mp4", "b.MKV"]
    assert [p.name for p in find_recordings([tmp_path], deep=True)][-1] == "c.mp3"


def test_the_summary_of_an_archive_is_not_a_video_to_work_on(tmp_path: Path) -> None:
    assert {catalog.RECORD, catalog.FINGERPRINT} == ARCHIVE_MARKS
    make(
        tmp_path, "a.mp4", *(f"archive/a_1234/{name}" for name in (catalog.SUMMARY, *ARCHIVE_MARKS))
    )
    assert [p.name for p in find_videos([tmp_path], deep=True)] == ["a.mp4"]


def test_results_keep_the_folders_they_came_from(media: Path, tmp_path: Path) -> None:
    for folder in ("one", "two"):
        (tmp_path / "in" / folder).mkdir(parents=True)
        (tmp_path / "in" / folder / "talk.mp4").write_bytes((media / "talk.mp4").read_bytes())
    out = tmp_path / "out"
    options = ["--columns", "1", "--rows", "1", "-o", str(out)]
    assert run(app, ["sheet", str(tmp_path / "in"), *options]).exit_code == 1  # none directly there
    result = run(app, ["sheet", str(tmp_path / "in"), "-r", *options])
    assert result.exit_code == 0, result.output
    made = sorted(p.relative_to(out).as_posix() for p in out.rglob("*.jpg"))
    assert made == ["one/talk_sheet.jpg", "two/talk_sheet.jpg"]


@pytest.mark.skipif(sys.platform != "win32", reason="only on Windows")
def test_awake_only_while_it_lasts() -> None:
    def required() -> bool:
        before = awake._ask(awake._CONTINUOUS)  # asking changes it, so it is put back
        awake._ask(before | awake._CONTINUOUS)
        return bool(before & awake._SYSTEM_REQUIRED)

    assert not required()
    with awake.awake():
        assert required()
        with awake.awake():
            pass
        assert required()
    assert not required()
