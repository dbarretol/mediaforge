"""Archiving a video, looking for it later, and letting go of the original."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

import numpy as np

from mediaforge import __version__
from mediaforge.archive import catalog
from mediaforge.archive.catalog import Archived, Found, Likeness, Record
from mediaforge.archive.check import check_cover
from mediaforge.archive.fingerprint import PICTURE_STEP, Votes, read_votes
from mediaforge.archive.summary import make_summary, make_thumbnail
from mediaforge.archive.trash import recycle
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.output import finished_folder
from mediaforge.media.packets import Checked, oddities
from mediaforge.media.probe import Media, probe, raw_facts
from mediaforge.sheet.sheet import SheetOptions, make_sheet

Stage = Callable[[str, float], None]
"""Called with what is being done, and the part of it done, from 0 to 1."""
WriteTranscript = Callable[[Path, Path, Stage], tuple[Path, Checked]]
"""Writes the transcript of a video in a folder, and says where, and what was checked."""

_SHEET = SheetOptions()


@dataclass(frozen=True)
class Done:
    source: Path
    stamp: tuple[int, int]
    """Size and time of the original when it was read, to notice if it changes."""
    archived: Archived
    new: bool
    """False if this same file was already archived."""
    alike: list[Found]
    notes: list[str] = field(default_factory=list)
    """What the archive lacks, to know before letting go of the original."""
    remarks: list[str] = field(default_factory=list)
    """What is unusual in the original."""
    checked: Checked = field(default_factory=Checked)


def archive(
    video: Path,
    root: Path,
    *,
    transcript: WriteTranscript | None = None,
    overwrite: bool = False,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> Done:
    """Keep the essence of ``video`` in its own folder inside ``root``: all of it, or nothing."""
    report = on_stage or (lambda stage, done: None)
    video, root = video.resolve(), root.resolve()
    if video.is_relative_to(root):
        raise MediaError(f"{video.name} is already inside the archive.")
    media = probe(video)
    if not media.of_kind("video"):
        raise MediaError(f"{video.name} has no video.")
    stamp = _stamp(video)
    digest = catalog.hash_file(
        video, on_progress=lambda done: report("Reading the file", done), cancel=cancel
    )
    known, _ = catalog.read_catalog(root)
    twin = next((one for one in known if one.record.sha256 == digest), None)
    if twin is not None and not overwrite:
        if transcript is not None and catalog.TRANSCRIPT not in twin.record.files:
            raise MediaError(
                "It is already archived, without a transcript. Use --overwrite to archive it again."
            )
        return Done(video, stamp, twin, False, [])

    votes = _votes(media, report, cancel)
    alike = catalog.find_alike(votes, [one for one in known if one is not twin])
    folder = twin.folder if twin else root / f"{video.stem[:80]}_{digest[:8]}"
    root.mkdir(parents=True, exist_ok=True)
    with finished_folder(folder, overwrite=twin is not None) as work:
        notes, checked = _write(media, work, votes, report, cancel)
        if transcript is not None:
            text, heard = transcript(video, work, report)
            if cancel is not None and cancel.is_set():
                raise Cancelled
            text.rename(work / catalog.TRANSCRIPT)
            facts = [f"in the transcript, {fact}" for fact in heard.facts]
            checked = Checked(checked.facts + facts, checked.warnings + heard.warnings)
            notes += [f"In its transcript: {warning}" for warning in heard.warnings]
        record = Record(
            name=video.name,
            size=stamp[0],
            modified=datetime.fromtimestamp(stamp[1] / 1e9, UTC),
            sha256=digest,
            duration=media.duration,
            archived=datetime.now(UTC),
            made_with=f"mediaforge {__version__}",
            files={path.name: catalog.hash_file(path) for path in sorted(work.iterdir())},
        )
        (work / catalog.RECORD).write_text(
            record.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        report("Checking", 0)
        catalog.check_archive(Archived(work, record))
        if _stamp(video) != stamp:
            raise MediaError(f"{video.name} changed while it was being archived. Try again.")
    made = Archived(folder, record)
    return Done(video, stamp, made, True, alike, notes, oddities(media), checked)


def look_up(
    video: Path,
    known: list[Archived],
    *,
    on_stage: Stage | None = None,
    cancel: Event | None = None,
) -> list[Found]:
    """The archived videos that are the same as ``video``, or may be."""
    report = on_stage or (lambda stage, done: None)
    media = probe(video)
    if any(one.record.size == media.size for one in known):
        digest = catalog.hash_file(
            video, on_progress=lambda done: report("Reading the file", done), cancel=cancel
        )
        if same := [one for one in known if one.record.sha256 == digest]:
            return [Found(one, Likeness.SAME_FILE) for one in same]
    return catalog.find_alike(_votes(media, report, cancel), known)


def let_go(done: Done, throw_away: Callable[[Path], None] = recycle) -> None:
    """Send the original to the Recycle Bin, once its archive is checked again."""
    if not done.source.is_file():
        raise MediaError(f"{done.source.name} is no longer there.")
    catalog.check_archive(done.archived)
    if _stamp(done.source) != done.stamp:
        raise MediaError(f"{done.source.name} changed after it was archived, so it was kept.")
    throw_away(done.source)


def _write(
    media: Media,
    work: Path,
    votes: tuple[Votes, Votes | None],
    report: Stage,
    cancel: Event | None,
) -> tuple[list[str], Checked]:
    picture, sound = votes
    tables = {"picture": picture} if sound is None else {"picture": picture, "sound": sound}
    np.savez_compressed(work / catalog.FINGERPRINT, allow_pickle=False, **tables)
    facts = json.dumps(raw_facts(media.path), indent=2, ensure_ascii=False)
    (work / catalog.METADATA).write_text(facts + "\n", encoding="utf-8", newline="\n")
    clips = make_summary(
        media,
        work / catalog.SUMMARY,
        on_progress=lambda done: report("Making the summary", done),
        cancel=cancel,
    )
    pictures = _SHEET.columns * _SHEET.rows
    sheet = make_sheet(
        media.path,
        work / catalog.SHEET,
        _SHEET,
        on_progress=lambda done: report("Making the sheet", done / pictures),
        cancel=cancel,
    )
    make_thumbnail(media, work / catalog.THUMBNAIL, cancel=cancel)
    report("Checking", 0)
    checked = check_cover(media, clips, work / catalog.SUMMARY, len(picture), cancel)
    facts = [f"in the sheet, {fact}" for fact in sheet.facts]
    notes = [f"In its sheet: {warning}" for warning in sheet.warnings] + checked.warnings
    return notes, Checked(checked.facts + facts, notes)


def _votes(media: Media, report: Stage, cancel: Event | None) -> tuple[Votes, Votes | None]:
    length = media.duration or 1
    picture, sound = read_votes(
        media,
        on_progress=lambda done: report("Watching it", min(1.0, done / length)),
        cancel=cancel,
    )
    expected = media.of_kind("video")[0].end
    if len(picture) * PICTURE_STEP < expected * 0.9 - PICTURE_STEP:
        raise MediaError(f"Only a part of {media.path.name} can be read: it may be damaged.")
    if not picture.any() and (sound is None or not sound.any()):
        raise MediaError(
            f"{media.path.name} has only plain pictures and silence: nothing to recognise it by."
        )
    return picture, sound


def _stamp(path: Path) -> tuple[int, int]:
    facts = path.stat()
    return facts.st_size, facts.st_mtime_ns
