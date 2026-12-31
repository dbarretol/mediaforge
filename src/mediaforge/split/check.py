"""Whether the parts hold everything that the original does."""

from itertools import chain
from pathlib import Path
from threading import Event

from mediaforge.media.packets import Checked, Track, read_tracks, shift
from mediaforge.media.probe import Media, probe

# More than a rounding, and less than anyone notices between lips and voice.
_IN_STEP = 0.1


def check_parts(
    video: Path, parts: list[Path], *, exact: bool, cancel: Event | None = None
) -> Checked:
    """Compare every packet of the parts, one after another, with those of the original."""
    original = _tracks(probe(video), cancel)
    made = [_tracks(probe(part), cancel) for part in parts]
    # A part from where the sound has ended has none. If it should have some, it will be missed.
    silent = [Track([], []) for _ in original[1]]
    made = [(pictures, sounds or silent) for pictures, sounds in made]
    checked = Checked()
    _count(checked, "pictures", original[0], [part[0] for part in made], same=not exact)
    if original[1]:
        _count(checked, "packets of sound", original[1], [part[1] for part in made], same=True)
        _in_step(checked, original, made, parts)
    return checked


def _tracks(media: Media, cancel: Event | None) -> tuple[list[Track], list[Track]]:
    pictures, sounds = media.of_kind("video"), media.of_kind("audio")
    tracks = read_tracks(media, [*pictures, *sounds], cancel)
    return tracks[: len(pictures)], tracks[len(pictures) :]


def _count(
    checked: Checked, what: str, original: list[Track], made: list[list[Track]], *, same: bool
) -> None:
    if any(len(part) != len(original) for part in made):
        checked.warnings.append(f"A part does not have all the tracks of {what}.")
        return
    total = found = 0
    identical = True
    for n, track in enumerate(original):
        joined = list(chain.from_iterable(part[n].digests for part in made))
        total += len(track.digests)
        found += len(joined)
        identical = identical and joined == track.digests
    if found != total:
        checked.warnings.append(f"The parts have {found} {what}, and the original {total}.")
    elif identical:
        checked.facts.append(f"all {total} {what}, identical")
    else:
        how = "stored in another way" if same else "re-encoded"
        checked.facts.append(f"all {total} {what}, {how}")


def _in_step(
    checked: Checked,
    original: tuple[list[Track], list[Track]],
    made: list[tuple[list[Track], list[Track]]],
    parts: list[Path],
) -> None:
    """Each part moves the picture and the sound by the same time."""
    if checked.warnings:  # without all the packets, their places are not known
        return
    seen = heard = 0
    for part, path in zip(made, parts, strict=True):
        picture, sound = part[0][0], part[1][0]
        by_picture = shift(original[0][0], seen, picture)
        by_sound = shift(original[1][0], heard, sound)
        seen, heard = seen + len(picture.digests), heard + len(sound.digests)
        if by_picture is None or by_sound is None:
            continue
        if abs(by_picture - by_sound) > _IN_STEP:
            checked.warnings.append(
                f"In {path.name}, the sound moved {abs(by_picture - by_sound):.2f} s "
                "from the picture."
            )
    if not checked.warnings:
        checked.facts.append("sound in step with the picture")
