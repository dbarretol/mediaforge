"""When each stream ends: containers and programs count it in different ways."""

from typing import Any

import pytest

from mediaforge.media.probe import _stream  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("facts", "end"),
    [
        ({"duration": "20"}, 23),
        ({"tags": {"DURATION": "00:00:23.0"}}, 23),
        ({"tags": {"DURATION": "00:00:20.0", "_STATISTICS_TAGS": "BPS DURATION"}}, 23),
        ({}, 30),
    ],
    ids=["mp4", "mkv from FFmpeg", "mkv from mkvmerge", "unknown: the whole file"],
)
def test_end_of_a_late_stream(facts: dict[str, Any], end: float) -> None:
    stream = _stream({"index": 0, "start_time": "3", **facts}, whole=30, start=0)
    assert stream.end == pytest.approx(end)
