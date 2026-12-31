"""Whether an archive shows the whole video, before anyone lets go of the original."""

from pathlib import Path
from threading import Event

from mediaforge.archive.fingerprint import PICTURE_STEP
from mediaforge.media.packets import Checked, read_tracks
from mediaforge.media.probe import Media, probe
from mediaforge.times import format_time

_NEAR = 1.0


def check_cover(
    media: Media, clips: list[tuple[float, float]], summary: Path, rows: int, cancel: Event | None
) -> Checked:
    """Compare where the picture really is, packet by packet, with what the archive shows of it.

    ``clips`` are the start and end of each clip, and ``rows`` the pictures of the fingerprint."""
    picture = media.of_kind("video")[0]
    track = read_tracks(media, [picture], cancel)[0]
    checked = Checked()
    if not track.times:
        checked.warnings.append("The picture has no times, so what it shows was not checked.")
        return checked
    start, end = track.times[0], track.end
    span = f"{format_time(start)} to {format_time(end)}"
    # The sheet, the thumbnail and the summary are spread between these two.
    if abs(picture.start - start) > _NEAR or abs(picture.end - end) > _NEAR + end * 0.01:
        checked.warnings.append(
            f"The picture goes from {span}, but it was taken to go from "
            f"{format_time(picture.start)} to {format_time(picture.end)}: "
            "the summary and the sheet can lack a part."
        )
    first, last = clips[0][0], clips[-1][1]
    space = (end - start) / len(clips)
    if first < start - _NEAR or first - start > space or end - last > space + _NEAR:
        checked.warnings.append(
            f"The summary goes from {format_time(first)} to {format_time(last)}, "
            f"and the picture from {span}."
        )
    wanted = sum(stop - begin for begin, stop in clips)
    for stream in probe(summary).streams:
        if abs(stream.end - wanted) > _NEAR:
            checked.warnings.append(
                f"The {stream.kind} of the summary lasts {stream.end:.1f} s, not {wanted:.1f}."
            )
    if abs(rows * PICTURE_STEP - end) > 2 * PICTURE_STEP + end * 0.01:
        checked.warnings.append(
            f"The fingerprint reaches {format_time(rows * PICTURE_STEP)}, "
            f"and the picture ends at {format_time(end)}."
        )
    if not checked.warnings:
        checked.facts.append(f"the picture goes from {span}")
        what = "all of it" if len(clips) == 1 else f"{len(clips)} clips from start to end"
        checked.facts.append(f"the summary has {what}")
        checked.facts.append("the fingerprint covers it whole")
    return checked
