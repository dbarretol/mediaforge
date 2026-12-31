"""Whether the result holds the picture and the new audio, and in step."""

from dataclasses import replace
from pathlib import Path
from threading import Event

from mediaforge.media.packets import Checked, Track, find_run, read_tracks, shift
from mediaforge.media.probe import probe
from mediaforge.mux.plan import Mode, MuxOptions
from mediaforge.times import format_time

_IN_STEP = 0.1
# Copied packets are cut where one ends, and a few pictures wait for others.
_CUT = 0.5


def check_mux(
    video: Path, audio: Path, out: Path, options: MuxOptions, cancel: Event | None = None
) -> Checked:
    """Compare the result with both originals."""
    first, second, result = probe(video), probe(audio), probe(out)
    # If nothing sounds or shows at zero, the file says that it starts later.
    result = replace(result, start=0.0)
    pictures = first.of_kind("video")
    kept = first.of_kind("audio") if options.mode is Mode.ADD else []
    before = read_tracks(first, [*pictures, *kept], cancel)
    new = read_tracks(second, second.of_kind("audio")[:1], cancel)[0]
    after = read_tracks(result, [*result.of_kind("video"), *result.of_kind("audio")], cancel)
    checked = Checked()
    if len(after) != len(before) + 1:
        checked.warnings.append("The result does not have all the tracks.")
        return checked

    # Where it should end, from what the originals really hold.
    ends = [max(track.end for track in before[: len(pictures)]), new.end + options.offset]
    limit = min(ends) if options.shortest else None
    if options.test is not None:
        limit = min(options.test, limit if limit is not None else max(ends))

    picture = after[0]
    for old, made in zip(before, after[:-1], strict=True):
        what = "pictures" if made is picture else "packets of the video's own sound"
        _start(checked, what, old, made, limit)
    _new_sound(checked, new, after[-1], options, limit)

    by_picture = shift(before[0], 0, picture)
    place = _place(new, after[-1], options)
    by_sound = None if place is None else shift(new, place, after[-1])
    if by_picture is not None and by_sound is not None:
        away = by_picture - by_sound - options.offset
        if abs(away) > _IN_STEP:
            checked.warnings.append(f"The new audio is {abs(away):.2f} s from where you asked.")
        else:
            checked.facts.append("the new audio starts where you asked")
    if limit is not None and not checked.warnings:
        checked.facts.append(f"it ends at {format_time(max(t.end for t in after))}, as you asked")
    return checked


def _start(checked: Checked, what: str, old: Track, made: Track, limit: float | None) -> None:
    """The result has this track from its start, up to ``limit``."""
    total, found = len(old.digests), len(made.digests)
    wanted = old.end if limit is None else min(limit, old.end)
    if (limit is None and found != total) or made.end < wanted - _CUT:
        checked.warnings.append(
            f"The result has {found} of {total} {what}: they end at {format_time(made.end)}, "
            f"and should at {format_time(wanted)}."
        )
        return
    how = "identical" if made.digests == old.digests[:found] else "stored in another way"
    checked.facts.append(f"{'all ' if found == total else f'{found} of '}{total} {what}, {how}")


def _place(new: Track, made: Track, options: MuxOptions) -> int | None:
    if options.encode_audio or not made.times:
        return None
    return find_run(new, made, made.times[0] - options.offset)


def _new_sound(
    checked: Checked, new: Track, made: Track, options: MuxOptions, limit: float | None
) -> None:
    wanted = new.end + options.offset
    if limit is not None:
        wanted = min(limit, wanted)
    if made.end < wanted - _CUT:
        checked.warnings.append(
            f"The new audio ends at {format_time(made.end)}, and should at {format_time(wanted)}."
        )
    elif options.encode_audio:
        checked.facts.append("the new audio reaches its end, converted")
    elif _place(new, made, options) is not None:
        checked.facts.append("the new audio, identical")
    elif len(made.digests) == len(new.digests):
        checked.facts.append("all the new audio, stored in another way")
    else:
        checked.warnings.append("The new audio is not the same as in its file.")
