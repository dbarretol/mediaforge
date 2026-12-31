"""Deciding how to mux: everything here is worked out before writing anything."""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from mediaforge.errors import MediaError
from mediaforge.media.packets import oddities
from mediaforge.media.probe import Media, Stream
from mediaforge.times import format_time

_MP4 = frozenset({"aac", "mp3", "ac3", "eac3", "alac"})
_PCM = frozenset({"pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le"})

# Audio copied as it is into each container. FFmpeg accepts a few more in MP4 (Opus, FLAC),
# but many players do not, so they are left out.
AUDIO_FOR: dict[str, frozenset[str]] = {
    ".mp4": _MP4,
    ".m4v": _MP4,
    ".mov": _MP4 | _PCM,
    ".mkv": _MP4 | _PCM | {"opus", "vorbis", "flac", "dts", "truehd", "mp2", "wmav1", "wmav2"},
    ".webm": frozenset({"opus", "vorbis"}),
}
_MP4_FAMILY = frozenset({".mp4", ".m4v", ".mov"})
_TEXT_SUBTITLES = frozenset({"subrip", "ass", "ssa", "mov_text", "webvtt", "text"})

# Shorter differences are normal, from how each codec rounds its length.
_LENGTH_TOLERANCE = 0.5


class Mode(StrEnum):
    REPLACE = "replace"
    ADD = "add"


@dataclass(frozen=True)
class MuxOptions:
    mode: Mode = Mode.REPLACE
    offset: float = 0.0
    """Seconds the new audio is delayed. Negative: it starts earlier."""
    encode_audio: bool = False
    shortest: bool = False
    test: float | None = None
    """Write only this many seconds from the start."""


@dataclass(frozen=True)
class MuxPlan:
    args: list[str]
    """FFmpeg arguments, without the output file."""
    duration: float
    video_streams: int
    audio_streams: int
    notes: list[str] = field(default_factory=list)


def default_output(video: Path, options: MuxOptions) -> Path:
    suffix = video.suffix.lower() if video.suffix.lower() in AUDIO_FOR else ".mkv"
    return video.with_name(f"{video.stem}_{'test' if options.test else 'mux'}{suffix}")


def plan_mux(video: Media, audio: Media, out: Path, options: MuxOptions) -> MuxPlan:
    container = out.suffix.lower()
    if container not in AUDIO_FOR:
        known = ", ".join(sorted(AUDIO_FOR))
        raise MediaError(f"The result must be one of {known}, not '{out.suffix}'.")
    pictures, new = video.of_kind("video"), audio.of_kind("audio")
    if not pictures:
        raise MediaError(f"{video.path.name} has no video.")
    if not new:
        raise MediaError(f"{audio.path.name} has no audio.")
    if options.test is not None and options.test <= 0:
        raise MediaError("The length of the test must be more than zero.")
    track = new[0]
    if -options.offset >= track.end:
        raise MediaError("The offset leaves out the whole audio.")

    notes = oddities(video)
    if len(new) > 1:
        notes.append(f"{audio.path.name} has {len(new)} audio tracks: only the first is used.")
    kept = video.of_kind("audio") if options.mode is Mode.ADD else []
    if options.mode is Mode.REPLACE and (gone := len(video.of_kind("audio"))):
        notes.append(f"The video's own audio is left out ({gone} track{'s' * (gone > 1)}).")
    for stream in kept:
        if stream.codec not in AUDIO_FOR[container]:
            raise MediaError(
                f"The video's own audio ({stream.codec}) cannot be copied into {container}."
                + (" Use an .mkv result." if _fits_mkv(stream) else "")
            )

    args = ["-i", str(video.path)]
    if options.offset > 0:
        args += ["-itsoffset", f"{options.offset:.3f}"]
    elif options.offset < 0:
        # Skipping the start of the audio, not delaying the picture, keeps the video at zero.
        args += ["-ss", f"{-options.offset:.3f}"]
        notes.append(f"The first {-options.offset:g} s of the new audio are left out.")
    args += ["-i", str(audio.path)]

    for stream in [*pictures, *kept]:
        args += ["-map", f"0:{stream.index}"]
    args += ["-map", f"1:{track.index}"]
    args += ["-c", "copy"]
    if options.offset < 0:
        # From a video, FFmpeg starts at a keyframe before that point, and Matroska would keep it.
        args += [f"-copypriorss:a:{len(kept)}", "0"]
    args += _extras(video, container, notes)
    args += _audio_codec(track, len(kept), container, options, notes)
    if kept:
        args += [f"-disposition:a:{len(kept)}", "0"]
    else:
        args += ["-disposition:a:0", "default"]
    args += ["-map_metadata", "0", "-map_chapters", "0"]

    picture_end = max(s.end for s in pictures)
    audio_end = track.end + options.offset
    duration = max([picture_end, audio_end, *(s.end for s in kept)])
    limit = None
    if abs(picture_end - audio_end) > _LENGTH_TOLERANCE:
        lengths = f"video {format_time(picture_end)}, new audio {format_time(audio_end)}"
        if options.shortest:
            limit = min(picture_end, audio_end)
            notes.append(f"Different ends ({lengths}): cut at the shorter one.")
        else:
            notes.append(f"Different ends ({lengths}): nothing is cut. --shortest cuts it.")
    if options.test is not None and options.test < (limit or duration):
        limit = options.test
        notes.append(f"Test: only the first {format_time(limit)}.")
    if limit is not None:
        # Not FFmpeg's -shortest: it does not cut reliably when streams are copied.
        args += ["-t", f"{limit:.3f}"]
        duration = limit
    return MuxPlan(args, duration, len(pictures), len(kept) + 1, notes)


def _audio_codec(
    track: Stream, position: int, container: str, options: MuxOptions, notes: list[str]
) -> list[str]:
    if options.encode_audio:
        codec = "libopus" if container == ".webm" else "aac"
        rate = min(512, 96 * max(1, track.channels))
        notes.append(f"The new audio is re-encoded: {track.codec} to {codec}, {rate} kb/s.")
        return [f"-c:a:{position}", codec, f"-b:a:{position}", f"{rate}k"]
    if track.codec not in AUDIO_FOR[container]:
        keep = "Use an .mkv result to keep it as it is, or" if _fits_mkv(track) else "Use"
        raise MediaError(
            f"{track.codec} audio cannot be copied into {container}. "
            f"{keep} --encode-audio to convert only the audio."
        )
    return []


def _fits_mkv(stream: Stream) -> bool:
    return stream.codec in AUDIO_FOR[".mkv"]


def _extras(video: Media, container: str, notes: list[str]) -> list[str]:
    """Subtitles, covers and fonts of the video, when the result can hold them."""
    source = video.path.suffix.lower()
    same_family = container == source or {container, source} <= _MP4_FAMILY
    args: list[str] = []
    lost: list[str] = []
    for stream in video.streams:
        if stream.kind == "subtitle":
            text = stream.codec in _TEXT_SUBTITLES
            if same_family or (container == ".mkv" and not text):
                args += ["-map", f"0:{stream.index}"]
            elif text and container != ".webm":
                codec = "mov_text" if container in _MP4_FAMILY else "srt"
                args += ["-map", f"0:{stream.index}", "-c:s", codec]
            else:
                lost.append(f"{stream.codec} subtitles")
        elif stream.cover:
            if same_family and container in _MP4_FAMILY:
                args += ["-map", f"0:{stream.index}"]
            else:
                lost.append("the cover image")
        elif stream.kind == "attachment":
            if container == ".mkv":
                args += ["-map", f"0:{stream.index}"]
            else:
                lost.append("an attached file")
    if lost:
        notes.append(f"Left out, as {container} cannot hold them: {', '.join(lost)}.")
    return args
