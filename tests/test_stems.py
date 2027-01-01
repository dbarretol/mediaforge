"""Separating songs, with a pretend engine: the real model is never downloaded here."""

from pathlib import Path
from threading import Event

import numpy as np
import pytest
from typer.testing import CliRunner

import samples
from mediaforge import cli
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.files import find_songs
from mediaforge.media.probe import probe
from mediaforge.stems import demucs, pieces, tools
from mediaforge.stems.check import check_mix, check_stems
from mediaforge.stems.engine import CHANNELS, RATE, Sound
from mediaforge.stems.mix import choose, last_result, mix
from mediaforge.stems.pieces import Song, separated
from mediaforge.stems.run import Format, Separated, find_results, outputs, separate

SECONDS = 5.0


class Pretend:
    """Takes the left side for the voice, and the right for two instruments."""

    name = "Pretend"
    parts = ("drums", "vocals", "other")

    def __init__(self, length: int = RATE, *, wrong: float = 1.0) -> None:
        self.length = length
        self.wrong = wrong
        self.calls = 0

    def separate(self, piece: Sound) -> Sound:
        assert piece.shape == (CHANNELS, self.length)
        self.calls += 1
        voice, music = piece.copy(), piece.copy()
        voice[1] = music[0] = 0
        return np.stack([music * 0.25, voice, music * 0.75]) * np.float32(self.wrong)


class PretendBand(Pretend):
    """Each instrument has a share of the right side, except for the piano."""

    parts = ("drums", "bass", "other", "vocals", "guitar", "piano")

    def separate(self, piece: Sound) -> Sound:
        music, voice, _ = super().separate(piece)
        shares = (0.4, 0.8, 1.2, 0, 1.6, 0)
        found = np.stack([music * np.float32(share) for share in shares])
        found[3] = voice
        return found


def make_song(path: Path, *codec: str, left: float = 0.4, right: float = 0.3) -> Path:
    """A low note on the left, and a high one on the right."""
    source = f"aevalsrc={left}*sin(2*PI*220*t)|{right}*sin(2*PI*1500*t):s={RATE}:d={SECONDS}"
    samples.ffmpeg("-f", "lavfi", "-i", source, *codec, path)
    return path


def heard(path: Path) -> Sound:
    args = ["-i", path, "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"]
    return np.frombuffer(samples.ffmpeg(*args), np.float32).reshape(-1, CHANNELS)


def go(
    path: Path,
    folder: Path,
    engine: Pretend | None = None,
    *,
    kind: Format = "wav",
    track: int = 1,
    overwrite: bool = False,
) -> Separated:
    made = engine or Pretend()
    return separate(path, folder, lambda: made, kind=kind, track=track, overwrite=overwrite)


def test_the_voice_and_the_music_make_the_song(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    before = song.read_bytes()
    engine = Pretend()
    done = go(song, tmp_path, engine)
    assert [file.name for file in done.files] == ["song_vocals.wav", "song_instrumental.wav"]
    assert engine.calls > 3
    voice, music, whole = heard(done.files[0]), heard(done.files[1]), heard(song)
    assert len(voice) == len(music) == len(whole)
    np.testing.assert_allclose(voice + music, whole, atol=2e-4)
    np.testing.assert_allclose(voice[:, 1], 0, atol=1e-4)
    np.testing.assert_allclose(music[:, 0], 0, atol=1e-4)
    assert not done.checked.warnings and not done.notes
    assert "together they make the song" in done.checked.text
    assert song.read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        *("song.wav", "song_instrumental.wav", "song_vocals.wav")
    ]


def test_each_instrument_has_its_file(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    done = separate(song, tmp_path, PretendBand, parts="instruments")
    names = ["vocals", "instrumental", "drums", "bass", "guitar", "piano", "other"]
    assert [file.stem for file in done.files] == [f"song_{name}" for name in names]
    sounds = dict(zip(names, map(heard, done.files), strict=True))
    voice, music = sounds.pop("vocals"), sounds.pop("instrumental")
    np.testing.assert_allclose(voice + music, heard(song), atol=5e-4)
    np.testing.assert_allclose(sum(sounds.values()), music, atol=5e-4)
    loud = {name: float(np.abs(sound[:, 1]).max()) for name, sound in sounds.items()}
    assert loud["guitar"] == pytest.approx(0.3 * 0.4, abs=0.01)
    assert loud["bass"] == pytest.approx(0.3 * 0.2, abs=0.01)
    # A song without piano is not a problem, but it is said.
    assert not done.checked.warnings
    assert "almost silent" in done.checked.text and "song_piano.wav" in done.checked.text
    assert "all last" in done.checked.text and "together they make" in done.checked.text


def test_both_ways_of_separating_are_one_result(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    separate(song, tmp_path, PretendBand)
    with pytest.raises(MediaError, match=r"song_vocals\.wav already exists"):
        separate(song, tmp_path, PretendBand, parts="instruments")
    separate(song, tmp_path, PretendBand, parts="instruments", overwrite=True)
    [found] = find_results(song, tmp_path)
    assert found.parts == "instruments" and len(found.files) == 7
    # Without the music, as the first version left them.
    found.files[1].unlink()
    [older] = find_results(song, tmp_path)
    assert older.parts == "instruments" and older.files == [found.files[0], *found.files[2:]]
    # The voice and the music again, beside the instruments that were there.
    separate(song, tmp_path, PretendBand, overwrite=True)
    [again] = find_results(song, tmp_path)
    assert again.files == found.files and again.modified >= found.modified
    second = separate(song, tmp_path, PretendBand, parts="instruments", keep=True)
    assert second.files == outputs(song, tmp_path, "wav", 2, "instruments")
    assert find_results(song, tmp_path)[0].files == second.files
    assert find_songs([tmp_path]) == [song]


@pytest.mark.parametrize("samples_in", [1, 700, 1000, 1001, 1750, 2600])
def test_any_length_comes_back_whole(tmp_path: Path, samples_in: int) -> None:
    given = np.random.default_rng(1).normal(0.1, 0.2, (samples_in, CHANNELS)).astype(np.float32)
    file = tmp_path / "song.f32"
    file.write_bytes(given.tobytes())
    engine = Pretend(1000)
    found = np.concatenate(list(separated(Song(file), engine)), axis=-1)
    assert engine.calls == pieces.count(samples_in, 1000)
    # The mean of the song is added to each part, as the model was trained to expect.
    middle = given.mean(dtype=np.float64)
    np.testing.assert_allclose(found.sum(axis=0).T - 2 * middle, given, atol=1e-5)


@pytest.mark.parametrize("kind", ["flac", "m4a"])
def test_other_formats(tmp_path: Path, kind: Format) -> None:
    done = go(make_song(tmp_path / "song.wav"), tmp_path, kind=kind)
    assert [file.suffix for file in done.files] == [f".{kind}"] * 2
    assert not done.checked.warnings
    assert bool(done.notes) == (kind == "m4a")


def test_a_video_with_a_late_sound_stays_in_step(tmp_path: Path, media: Path) -> None:
    late = samples.make_late(media / "talk.mp4", tmp_path / "late.mkv", 1.5, "a")
    done = go(late, tmp_path, Pretend())
    voice = heard(done.files[0])
    assert np.abs(voice[: int(1.4 * RATE)]).max() < 1e-3 < np.abs(voice[2 * RATE :]).max()
    assert not done.checked.warnings


def test_what_changes_is_said(tmp_path: Path) -> None:
    codec = ("-ar", "48000", "-c:a", "pcm_s24le")
    done = go(make_song(tmp_path / "song.wav", *codec), tmp_path)
    assert any("48000 Hz" in note for note in done.notes)
    assert any("16 bits" in note for note in done.notes)


def test_too_loud_parts_are_lowered_together(tmp_path: Path) -> None:
    done = go(make_song(tmp_path / "song.wav", left=0.9), tmp_path, Pretend(wrong=2))
    assert "dB quieter" in done.notes[0]
    voice, music = (float(np.abs(heard(file)).max()) for file in done.files)
    assert 0.98 < voice <= 1
    assert music / voice == pytest.approx(0.3 / 0.9, abs=0.01)
    assert not done.checked.warnings


def test_a_part_that_is_not_there_is_said(tmp_path: Path) -> None:
    done = go(make_song(tmp_path / "song.wav", left=0), tmp_path)
    assert "song_vocals.wav is almost silent" in done.checked.warnings[0]


def test_the_check_notices_other_sounds_and_lengths(tmp_path: Path) -> None:
    song = probe(make_song(tmp_path / "song.wav"))
    other = make_song(tmp_path / "other.wav", left=0.01, right=0.01)
    short = tmp_path / "short.wav"
    samples.ffmpeg("-i", song.path, "-t", "3", short)
    stream = song.of_kind("audio")[0]
    noise = tmp_path / "noise.wav"
    samples.ffmpeg("-f", "lavfi", "-i", f"anoisesrc=d={SECONDS}:r={RATE}", "-ac", "2", noise)
    assert "do not sound like" in check_stems(song, stream, [noise, other]).warnings[0]
    assert "short.wav lasts" in check_stems(song, stream, [short, other]).warnings[0]
    # The music and the instruments are looked at apart: one cannot hide what is wrong in the other.
    for music, one in ((other, noise), (noise, other)):
        found = check_stems(song, stream, [song.path, music], instruments=[one])
        assert any("do not sound like" in warning for warning in found.warnings)
    assert not check_stems(song, stream, [song.path, other], instruments=[other]).warnings


def test_a_result_that_is_not_a_sound_is_not_kept(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    with pytest.raises(MediaError, match="not a sound"):
        go(song, tmp_path, Pretend(wrong=float("nan")))
    assert list(tmp_path.iterdir()) == [song]


def test_stopping_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    place = tmp_path / "temporary"
    place.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(place))
    song, cancel = make_song(tmp_path / "song.wav"), Event()

    def stop(stage: str, done: float) -> None:
        if stage == "Separating" and done > 0.3:
            cancel.set()

    with pytest.raises(Cancelled):
        separate(song, tmp_path, Pretend, on_stage=stop, cancel=cancel)
    assert sorted(tmp_path.iterdir()) == [song, place]
    assert not list(place.iterdir())


def test_what_cannot_be_done_is_said_before_loading(tmp_path: Path, media: Path) -> None:
    def never() -> Pretend:
        raise AssertionError("it was loaded")

    song = make_song(tmp_path / "song.wav")
    with pytest.raises(MediaError, match="no audio"):
        separate(media / "silent.mp4", tmp_path, never)
    with pytest.raises(MediaError, match="not 2"):
        separate(song, tmp_path, never, track=2)
    (tmp_path / "song_instrumental.wav").write_bytes(b"mine")
    with pytest.raises(MediaError, match="--overwrite"):
        separate(song, tmp_path, never)
    assert go(song, tmp_path, overwrite=True).files[1].stat().st_size > 1000


def test_in_a_folder_the_parts_are_not_separated_again(tmp_path: Path) -> None:
    names = ("a.mp3", "a_vocals.wav", "a_instrumental.wav", "b_vocals.wav")
    files = [tmp_path / name for name in names]
    for file in files:
        file.touch()
    assert find_songs([tmp_path]) == [files[0], files[3]]  # nobody knows where b comes from
    assert find_songs([files[1]]) == [files[1]]
    # Without a voice with them, these are the names of other songs.
    others = [tmp_path / name for name in ("b.mp3", "c.mp3", "c_piano.mp3")]
    for file in others:
        file.touch()
    assert find_songs([tmp_path]) == [files[0], *others]


def test_earlier_results_are_found_and_can_stay(tmp_path: Path) -> None:
    song = make_song(tmp_path / "a [1].wav")
    first = go(song, tmp_path).files
    assert [one.files for one in find_results(song, tmp_path)] == [first]
    before = first[0].read_bytes()
    second = separate(song, tmp_path, Pretend, keep=True).files
    assert [file.name for file in second] == ["a [1]_vocals_2.wav", "a [1]_instrumental_2.wav"]
    assert first[0].read_bytes() == before
    # A name that is half taken is not free, and is not a result either.
    half = outputs(song, tmp_path, "wav", 3)[0]
    half.touch()
    assert separate(song, tmp_path, Pretend, keep=True).files == outputs(song, tmp_path, "wav", 4)
    assert sorted(one.number for one in find_results(song, tmp_path)) == [1, 2, 4]
    # Without an earlier one in that format, there is no number.
    other = separate(song, tmp_path, Pretend, kind="flac", keep=True).files
    assert other == outputs(song, tmp_path, "flac")
    assert find_songs([tmp_path]) == [song]
    assert find_results(song, tmp_path / "nowhere") == []


def test_the_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def load(*_: object) -> Pretend:
        return Pretend()

    monkeypatch.setattr(tools.StemTools, "load", load)
    song = make_song(tmp_path / "song.wav")
    result = CliRunner().invoke(cli.app, ["stems", str(song), "--format", "flac"])
    assert result.exit_code == 0, result.output
    assert "declare no license" in result.output
    assert "song_vocals.flac and song_instrumental.flac" in result.output.replace("\n", "")
    monkeypatch.setattr(tools.StemTools, "load", lambda *_: PretendBand())
    asked = ["stems", str(song), "--parts", "instruments"]
    result = CliRunner().invoke(cli.app, asked)
    assert result.exit_code == 0, result.output
    assert "song_piano.wav and song_other.wav" in result.output.replace("\n", "")
    assert "demucs" in CliRunner().invoke(cli.app, ["models"]).output


def test_the_spectrum_has_a_way_back() -> None:
    piece = np.random.default_rng(1).normal(0, 0.2, (CHANNELS, demucs.LENGTH)).astype(np.float32)
    # Without the highest frequency, which the model does not see.
    waves = demucs.spectrum(piece)
    assert waves.shape == (CHANNELS, 2048, 336)
    back = demucs.sound_of(waves[None])[0]
    np.testing.assert_allclose(
        demucs.spectrum(back)[:, :2000, 5:-5], waves[:, :2000, 5:-5], atol=0.02
    )


def test_the_parts_are_mixed_again(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    separate(song, tmp_path, PretendBand, parts="instruments")
    found = last_result(song, tmp_path)
    assert found.names == ["vocals", "instrumental", "drums", "bass", "guitar", "piano", "other"]
    parts = dict(zip(found.names, map(heard, found.files), strict=True))
    done = mix(song, found, {"vocals": 0.5, "guitar": 0, "bass": 2})
    assert done.file == tmp_path / "song_mix.wav" and not done.notes
    wanted = parts["vocals"] / 2 + parts["drums"] + 2 * parts["bass"] + parts["other"]
    np.testing.assert_allclose(heard(done.file), wanted, atol=2e-4)
    assert not done.checked.warnings and "each part with its volume" in done.checked.text
    # Later ones stay beside it, and a mix is not one more song, nor one more part.
    second = mix(song, found, {"vocals": 0}, kind="m4a")
    assert second.file.name == "song_mix.m4a" and not second.checked.warnings
    assert mix(song, found, {"vocals": 0}).file.name == "song_mix_2.wav"
    assert mix(song, found, {"vocals": 0}, overwrite=True).file.name == "song_mix.wav"
    np.testing.assert_allclose(heard(tmp_path / "song_mix.wav"), parts["instrumental"], atol=1e-4)
    assert find_songs([tmp_path]) == [song]
    assert [one.files for one in find_results(song, tmp_path)] == [found.files]


def test_the_music_is_never_counted_twice(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    separate(song, tmp_path, PretendBand, parts="instruments")
    found = last_result(song, tmp_path)
    file = dict(zip(found.names, found.files, strict=True))
    instruments = found.names[2:]
    half = dict.fromkeys(instruments, 0.5)
    halves = [(file["vocals"], 1.0), (file["instrumental"], 0.5)]
    assert choose(found, {"instrumental": 0.5}) == choose(found, half) == halves
    assert choose(found, dict.fromkeys(instruments, 0)) == halves[:1]
    assert choose(found, {"drums": 0}) == [
        (file[name], 1.0) for name in ("vocals", "bass", "guitar", "piano", "other")
    ]
    # Without the file of the music, as the first version left them.
    file["instrumental"].unlink()
    older = last_result(song, tmp_path)
    assert [one for one, _ in choose(older, {})] == older.files
    for wrong, why in (
        ({"instrumental": 0.5, "drums": 1}, "sum of the instruments"),
        (dict.fromkeys(["vocals", *instruments], 0), "Nothing would be heard"),
        ({"trumpet": 1}, "no trumpet here"),
        ({"vocals": 2.1}, "from 0 to 200%"),
    ):
        with pytest.raises(MediaError, match=why):
            choose(found, wrong)


def test_a_mix_that_is_too_loud_is_lowered(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav", left=0.8)
    go(song, tmp_path)
    done = mix(song, last_result(song, tmp_path), {"vocals": 2})
    assert "4.1 dB quieter than you asked" in done.notes[0]
    sound = heard(done.file)
    assert np.abs(sound[:, 0]).max() == pytest.approx(1, abs=0.001)
    assert np.abs(sound[:, 1]).max() == pytest.approx(0.3 / 1.6, abs=0.001)
    assert not done.checked.warnings


def test_the_check_of_a_mix_notices_another_volume(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    voice, music = go(song, tmp_path).files
    assert not check_mix([(voice, 1), (music, 1)], song).warnings
    assert "not sound like" in check_mix([(voice, 1), (music, 0.5)], song).warnings[0]
    assert "not sound like" in check_mix([(voice, 1)], song).warnings[0]
    short = tmp_path / "short.wav"
    samples.ffmpeg("-i", song, "-t", "3", short)
    assert "short.wav lasts" in check_mix([(voice, 1), (music, 1)], short).warnings[0]


def test_stopping_a_mix_leaves_nothing(tmp_path: Path) -> None:
    song, cancel = make_song(tmp_path / "song.wav"), Event()
    go(song, tmp_path)
    before = sorted(tmp_path.iterdir())

    def stop(stage: str, _: float) -> None:
        if stage == "Writing":
            cancel.set()

    with pytest.raises(Cancelled):
        mix(song, last_result(song, tmp_path), {}, on_stage=stop, cancel=cancel)
    assert sorted(tmp_path.iterdir()) == before


def test_the_command_to_mix(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")

    def ask(*options: str) -> tuple[int, str]:
        result = CliRunner().invoke(cli.app, ["remix", str(song), *options])
        return result.exit_code, result.output.replace("\n", "")

    code, said = ask("--without", "vocals")
    assert code == 1 and "Separate it first" in said
    go(song, tmp_path)
    code, said = ask("--without", "Vocals", "--volume", "instrumental=50%", "--format", "flac")
    assert code == 0 and "song_mix.flac" in said
    assert np.abs(heard(tmp_path / "song_mix.flac")).max() == pytest.approx(0.15, abs=0.001)
    for wrong in ([], ["--volume", "vocals"], ["--volume", "vocals=300"]):
        assert ask(*wrong)[0] == 2
    assert ask("--without", "vocals", "--volume", "vocals=30")[0] == 2


def test_if_nobody_sings_what_seems_a_voice_stays_with_the_rest(tmp_path: Path) -> None:
    song = make_song(tmp_path / "song.wav")
    done = separate(song, tmp_path, PretendBand, parts="no-voice")
    names = ["rest", "drums", "bass", "guitar", "piano"]
    assert [file.stem for file in done.files] == [f"song_{name}" for name in names]
    sounds = dict(zip(names, map(heard, done.files), strict=True))
    np.testing.assert_allclose(sum(sounds.values()), heard(song), atol=5e-4)
    assert np.abs(sounds["rest"][:, 0]).max() == pytest.approx(0.4, abs=0.01)
    assert not done.checked.warnings and "together they make the song" in done.checked.text
    [found] = find_results(song, tmp_path)
    assert found.parts == "no-voice" and found.names == names and found.files == done.files
    mixed = mix(song, found, {"rest": 0})
    assert np.abs(heard(mixed.file)[:, 0]).max() < 1e-3
    with pytest.raises(MediaError, match="no vocals here"):
        choose(found, {"vocals": 0})
    assert find_songs([tmp_path]) == [song]
    # Both ways can be there at once, and neither is taken for the other.
    separate(song, tmp_path, PretendBand, parts="instruments", overwrite=True)
    both = {one.parts: one.files for one in find_results(song, tmp_path)}
    assert set(both) == {"no-voice", "instruments"} and len(both["instruments"]) == 7
    done.files[1].unlink()
    assert all(one.parts != "no-voice" for one in find_results(song, tmp_path))
