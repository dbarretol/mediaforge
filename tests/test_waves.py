"""Drawing how loud a sound is."""

from pathlib import Path

import numpy as np
import pytest

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import run_ffmpeg
from mediaforge.media.waves import waves


def test_each_column_has_the_loudest_of_its_time(tmp_path: Path) -> None:
    song = tmp_path / "song.wav"
    # Silence for a second, and a tone for another, only on the right.
    tone = "aevalsrc=0|if(gte(t\\,1)\\,0.5*sin(2764*t)):s=44100:d=2"
    run_ffmpeg(["-f", "lavfi", "-i", tone, str(song)])
    assert np.allclose(waves(song, 0, 2, 10), [0] * 5 + [0.5] * 5, atol=0.01)
    # Drawn with the time of a longer file, the rest is silence.
    assert np.allclose(waves(song, 0, 4, 4), [0, 0.5, 0, 0], atol=0.01)
    # More columns than measures.
    assert len(waves(song, 0, 0.05, 100)) == 100


def test_a_file_without_sound_is_said(tmp_path: Path) -> None:
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    with pytest.raises(MediaError, match=r"empty\.wav"):
        waves(empty, 0, 1, 10)
