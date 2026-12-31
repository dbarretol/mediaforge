"""What a file really holds, packet by packet, to compare a result with its original.

It reads the files themselves and never what was planned: a mistake in the plan would go unseen."""

import subprocess
from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from statistics import median
from threading import Event

from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.ffmpeg import LOOK_FURTHER, NO_WINDOW, find_tool
from mediaforge.media.probe import Media, Stream

_LOOK_EVERY = 2000
# Silence repeats the same packet, so where a run starts is only looked for near its moment.
_NEAR = 1.0


@dataclass(frozen=True)
class Checked:
    """What was compared with the original once the result was written."""

    facts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    """What is not as it should be. The result is kept, for a person to look at."""

    @property
    def text(self) -> str:
        return f"Checked: {'; '.join(self.facts)}." if self.facts else ""


def try_to_check(check: Callable[[], Checked]) -> Checked:
    """The result is already written, so a check that cannot finish is only a warning."""
    try:
        return check()
    except Cancelled:
        return Checked(warnings=["The result is complete, but the check was stopped."])
    except (MediaError, OSError, ValueError) as error:
        return Checked(warnings=[f"The result could not be checked: {error}"])


@dataclass(frozen=True)
class Track:
    digests: list[int]
    """One for each packet, in the order of the file."""
    times: list[float]
    """When each one is shown, in order, counting from the start of the file."""

    @property
    def end(self) -> float:
        """When the last packet ends, taking it to be as long as the one before."""
        if len(self.times) < 2:
            return self.times[-1] if self.times else 0.0
        return self.times[-1] + max(0.0, self.times[-1] - self.times[-2])


def read_tracks(
    media: Media, streams: Sequence[Stream], cancel: Event | None = None
) -> list[Track]:
    """The packets of these streams. Reads the whole file, without decoding it."""
    command = [find_tool("ffprobe"), "-v", "error", *LOOK_FURTHER, "-show_data_hash", "CRC32"]
    command += ["-show_entries", "packet=stream_index,pts_time,data_hash", "-of", "csv=p=0"]
    digests: dict[int, list[int]] = {stream.index: [] for stream in streams}
    times: dict[int, list[float]] = {stream.index: [] for stream in streams}
    with subprocess.Popen(
        [*command, str(media.path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        creationflags=NO_WINDOW,
    ) as process:
        assert process.stdout is not None
        try:
            for n, line in enumerate(process.stdout):
                if n % _LOOK_EVERY == 0 and cancel is not None and cancel.is_set():
                    raise Cancelled
                number, moment, digest = line.rstrip().split(",")[:3]
                if (index := int(number)) not in digests:
                    continue
                digests[index].append(int(digest.rpartition(":")[2], 16))
                if moment != "N/A":
                    times[index].append(float(moment) - media.start)
        except BaseException:
            process.kill()
            raise
    if process.returncode:
        raise MediaError(f"{media.path.name} could not be read to the end.")
    return [Track(digests[s.index], sorted(times[s.index])) for s in streams]


def find_ends(media: Media, stream: Stream, cancel: Event | None = None) -> tuple[float, float]:
    """When a stream really starts and ends. Reads only its ends, if that is enough."""
    first, last = _some_times(media, stream, "%+#50"), _some_times(media, stream, "9999999%")
    if first and len(last) > 1:
        end = 2 * last[-1] - last[-2]
        # A file with a bad index can be read at the wrong place: then, all of it is read.
        if abs(first[0] - stream.start) <= _NEAR and abs(end - stream.end) <= _NEAR:
            return first[0], end
    track = read_tracks(media, [stream], cancel)[0]
    if not track.times:
        raise MediaError(f"{media.path.name} does not say when its pictures are shown.")
    return track.times[0], track.end


def _some_times(media: Media, stream: Stream, where: str) -> list[float]:
    command = [find_tool("ffprobe"), "-v", "error", *LOOK_FURTHER, "-read_intervals", where]
    command += ["-select_streams", str(stream.index), "-show_entries", "packet=pts_time"]
    done = subprocess.run(
        [*command, "-of", "csv=p=0", str(media.path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        creationflags=NO_WINDOW,
    )
    found = (line.strip().strip(",") for line in done.stdout.splitlines())
    return sorted(float(moment) - media.start for moment in found if moment not in {"", "N/A"})


def shift(original: Track, first: int, part: Track) -> float | None:
    """How much sooner a run of packets is shown in the part than in the original."""
    pairs = zip(original.times[first:], part.times, strict=False)
    moved = [before - after for before, after in pairs]
    return median(moved) if moved else None


def find_run(original: Track, part: Track, start: float) -> int | None:
    """Where all the packets of ``part`` are in the original, in a row, near ``start``."""
    size = len(part.digests)
    first = bisect_left(original.times, start - _NEAR)
    last = bisect_left(original.times, start + _NEAR)
    places = [n for n in range(first, last + 1) if original.digests[n : n + size] == part.digests]
    return min(places, key=lambda n: abs(original.times[n] - start), default=None)


def oddities(media: Media) -> list[str]:
    """What is unusual in an original, and could surprise in a result."""
    pictures, sounds = media.of_kind("video"), media.of_kind("audio")
    if not pictures or not sounds:
        return []
    late = pictures[0].start - sounds[0].start
    if abs(late) < 0.5:
        return []
    first, second = ("picture", "sound") if late > 0 else ("sound", "picture")
    return [f"In {media.path.name}, the {first} starts {abs(late):.1f} s after the {second}."]
