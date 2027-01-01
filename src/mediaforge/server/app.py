"""The API of the interface, over the same tools that the command line uses.

Files are given as paths and read where they are: nothing is uploaded or copied."""

import io
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mediaforge import __version__, downloads
from mediaforge.archive import catalog
from mediaforge.archive.catalog import archive_folder, read_catalog
from mediaforge.archive.run import Done, Stage, archive, let_go, look_up
from mediaforge.cutout import models as cutout_models
from mediaforge.cutout.run import Format, cut_out, output_name
from mediaforge.cutout.tools import CutoutTools
from mediaforge.errors import MediaError
from mediaforge.history import recorded
from mediaforge.media.files import (
    PICTURE_SUFFIXES,
    find_pictures,
    find_recordings,
    find_songs,
    find_videos,
)
from mediaforge.media.packets import Checked, try_to_check
from mediaforge.media.probe import Media, audio_track, probe
from mediaforge.media.waves import waves
from mediaforge.mux import run as muxing
from mediaforge.mux.check import check_mux
from mediaforge.mux.plan import Mode, MuxOptions, default_output
from mediaforge.server import dropped, picker
from mediaforge.server.jobs import Job, Jobs, Outcome, Report
from mediaforge.server.preview import HEARD, Still, make_preview, open_still, show_still, sound
from mediaforge.server.recent import Recent
from mediaforge.server.security import LocalOnly
from mediaforge.sheet.moments import chosen, every, spread
from mediaforge.sheet.sheet import SheetOptions, make_sheet
from mediaforge.sheet.snapshots import make_snapshots
from mediaforge.speak import models as voice_models
from mediaforge.speak.dialogue import (
    MOST_PAUSE,
    PAUSE,
    Dialogue,
    Kept,
    from_turns,
    prepare_dialogue,
    say_turn,
    speak_dialogue,
)
from mediaforge.speak.run import Format as SoundFormat
from mediaforge.speak.run import (
    Prepared,
    as_m4a,
    check_text,
    prepare,
    speak,
    speech_folder,
    write_wav,
)
from mediaforge.speak.text import (
    own_list,
    pronunciations_file,
    read_pronunciations,
    read_text,
    save_list,
)
from mediaforge.speak.tools import VoiceTools, check_installed, is_installed
from mediaforge.split import run as splitting
from mediaforge.split.check import check_parts
from mediaforge.split.cuts import CutList, read_cuts, write_cuts
from mediaforge.split.plan import output_folder
from mediaforge.stems import models as stem_models
from mediaforge.stems.mix import LOUDEST, mix
from mediaforge.stems.run import Format as StemFormat
from mediaforge.stems.run import Found, Parts, find_results, free_number, separate
from mediaforge.stems.run import outputs as stem_files
from mediaforge.stems.tools import StemTools
from mediaforge.transcribe import models
from mediaforge.transcribe.run import Options, hear, transcribe
from mediaforge.transcribe.tools import SpeechTools
from mediaforge.transcribe.transcript import (
    Files,
    Names,
    Opened,
    Paragraphs,
    chosen_files,
    correct,
    files_of,
    open_transcript,
)

APP_ID = "mediaforge"
WAVE_COLUMNS = 1200
"""Of the drawing of a sound: about one for each dot of the screen."""
DIST = Path(__file__).parent / "dist"

# The tools name their options as on the command line; on the page they are boxes to tick.
_ON_SCREEN = {
    "--overwrite": "“Replace existing results”",
    "--encode-audio": "“Convert the audio”",
    "--shortest": "“End at the shorter one”",
    "--exact": "“Exact cuts”",
}

# As on the page, which finds the download of each model by this name.
AnyModel = models.Choice | cutout_models.Choice | voice_models.Choice | stem_models.Choice
_MODEL_NAMES: dict[AnyModel, str] = {
    "parakeet": "Parakeet",
    "cohere": "Cohere 2",
    "birefnet": "BiRefNet lite",
    "rmbg": "RMBG 1.4",
    "piper": "Piper",
    "kokoro": "Kokoro",
    "demucs": "HTDemucs 6s",
}

_FIND = {
    "videos": find_videos,
    "recordings": find_recordings,
    "songs": find_songs,
    "pictures": find_pictures,
}


def on_screen(text: str) -> str:
    for option, label in _ON_SCREEN.items():
        text = text.replace(option, label)
    return text


class Workspace:
    """What the server remembers while it runs."""

    def __init__(self, recent: Recent) -> None:
        self.recent = recent
        self.jobs = Jobs()
        self._media: dict[Path, Media] = {}
        self._stills: dict[Path, Still] = {}
        self._previews: dict[Path, Job] = {}
        self._transcripts: dict[Path, Files] = {}
        self._folder = tempfile.TemporaryDirectory(prefix="mediaforge-", ignore_cleanup_errors=True)
        self._lock = Lock()
        self.mouth = Lock()
        """Held while a voice speaks: espeak-ng, which both models use, takes one text at a time."""
        self.turns = Kept()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.jobs.close()
        self._folder.cleanup()

    def open(self, text: str) -> Media | Still:
        # Explorer's "Copy as path" puts quotes around it.
        path = Path(text.strip().strip('"'))
        if not path.is_absolute():
            raise MediaError("Give the whole path, such as C:\\Videos\\talk.mkv.")
        if path.suffix.lower() in PICTURE_SUFFIXES:
            still = open_still(path)
            self._stills[still.path] = still
            return still
        media = probe(path)
        self._media[media.path] = media
        return media

    def opened(self, path: str) -> Media:
        """Only what was opened can be played, not any file of the computer."""
        media = self._media.get(Path(path))
        if media is None:
            raise HTTPException(404, "That file is not open.")
        return media

    def still(self, path: str) -> Still:
        found = self._stills.get(Path(path))
        if found is None:
            raise HTTPException(404, "That picture is not open.")
        return found

    def preview(self, media: Media) -> Job:
        with self._lock:
            job = self._previews.get(media.path)
            if job is None or job.state in {"failed", "cancelled"}:
                out = Path(self._folder.name) / f"{len(self._previews)}-{media.path.stem[:40]}.mp4"

                def work(report: Report, cancel: Event) -> list[Path]:
                    return make_preview(media, out, report, cancel)

                job = self.jobs.add("preview", media.path.name, work, media.path)
                self._previews[media.path] = job
        return job

    def transcript(self, media: Media, chosen: str | None) -> dict[str, Any] | None:
        """The one chosen, or the one beside the recording if there is one."""
        files = files_of(media.path, media.path.parent)
        if chosen is not None:
            files = chosen_files(Path(chosen).resolve())
        found = open_transcript(files)
        if found is None:
            if chosen is not None:
                raise MediaError(f"{files.markdown.name} is no longer there.")
            return None
        self._transcripts[files.data] = files
        return {"path": str(files.data), "file": str(files.markdown), **show_transcript(found)}

    def correct(self, body: "CorrectIn") -> dict[str, Any]:
        files = self._transcripts.get(Path(body.path))
        if files is None:
            raise HTTPException(404, "That transcript is not open.")
        with self._lock:
            saved = correct(
                files, body.version, body.paragraphs, body.names, overwrite=body.overwrite
            )
        return {"version": saved.version}

    def let_go(self, job_id: int) -> None:
        """Send to the Recycle Bin the original of an archive that was just made."""
        job = self.jobs.get(job_id)
        with self._lock:  # a second click finds nothing left to do
            if not isinstance(job.kept, Done):
                raise MediaError("There is no original to delete.")
            source = job.kept.source
            if self.jobs.needed(source):
                raise MediaError(f"Another job still needs {source.name}. Wait until it ends.")
            let_go(job.kept)
            job.kept = None
            job.notes = [*job.notes, "The original is in the Recycle Bin."]
            self._media.pop(source, None)

    def preview_file(self, path: str) -> Path:
        job = self._previews.get(Path(path))
        if job is None or job.state != "done":
            raise HTTPException(404, "There is no preview yet.")
        return job.outputs[0]


class PickIn(BaseModel):
    kind: Literal[
        "any",
        "videos",
        "recordings",
        "songs",
        "pictures",
        "sound",
        "text",
        "cuts",
        "transcript",
        "folder",
    ]


class DroppedIn(BaseModel):
    name: str
    size: int
    modified: float


class ModelsIn(BaseModel):
    model: AnyModel = "parakeet"
    voice: voice_models.Voice = "man"
    """Which one of a model that speaks."""
    speakers: bool = False
    """Whether to get the ones that tell speakers apart as well."""


class RemoveIn(BaseModel):
    model: AnyModel | None = None
    """Only this one, or all the speech models."""
    voice: voice_models.Voice = "man"


class PathIn(BaseModel):
    path: str


class OpenIn(PathIn):
    aside: bool = False
    """Opened to go with a video, so it does not belong in the recent ones."""


class TranscriptIn(PathIn):
    transcript: str | None = None
    """Another one than that beside the recording."""


class CorrectIn(PathIn):
    version: str
    names: Names
    paragraphs: Paragraphs
    overwrite: bool = False


class PathsIn(BaseModel):
    paths: list[str]
    kind: Literal["videos", "recordings", "songs", "pictures"] = "videos"
    deep: bool = False
    """Whether to look in the folders inside the folders."""


class MuxIn(BaseModel):
    video: Path
    audio: Path
    add: bool = False
    offset: Annotated[float, Field(allow_inf_nan=False)] = 0.0
    encode_audio: bool = False
    shortest: bool = False
    container: Literal["", ".mp4", ".mkv", ".mov", ".webm"] = ""
    overwrite: bool = False

    def options(self) -> MuxOptions:
        return MuxOptions(
            mode=Mode.ADD if self.add else Mode.REPLACE,
            offset=self.offset,
            encode_audio=self.encode_audio,
            shortest=self.shortest,
        )

    def out(self) -> Path:
        out = default_output(self.video, self.options())
        return out.with_suffix(self.container) if self.container else out


class SplitIn(BaseModel):
    video: Path
    breakpoints: list[Annotated[float, Field(allow_inf_nan=False)]]
    exact: bool = False
    output_dir: Path | None = None
    overwrite: bool = False


class SheetIn(BaseModel):
    videos: Annotated[list[Path], Field(min_length=1)]
    columns: Annotated[int, Field(ge=1, le=20)] = 5
    rows: Annotated[int, Field(ge=1, le=50)] = 4
    width: Annotated[int, Field(ge=64, le=1920)] = 320
    overwrite: bool = False


class SnapshotsIn(BaseModel):
    videos: Annotated[list[Path], Field(min_length=1)]
    count: Annotated[int, Field(ge=1)] | None = None
    every: Annotated[float, Field(gt=0)] | None = None
    at: list[float] | None = None
    zipped: bool = False
    overwrite: bool = False

    def choose(self, start: float, end: float) -> list[float]:
        if self.at is not None:
            if not self.at:
                raise MediaError("Mark at least one moment.")
            return chosen(end, self.at, start)
        if self.every:
            return every(end, self.every, start)
        return spread(end, self.count or 10, start)


class TranscribeIn(BaseModel):
    videos: Annotated[list[Path], Field(min_length=1)]
    model: models.Choice = "parakeet"
    speakers: Literal["auto"] | Annotated[int, Field(ge=1, le=20)] | None = None
    subtitles: bool = False
    track: Annotated[int, Field(ge=1)] = 1
    output_dir: Path | None = None
    overwrite: bool = False


class StemsIn(BaseModel):
    songs: Annotated[list[Path], Field(min_length=1)]
    parts: Parts = "voice"
    format: StemFormat = "wav"
    track: Annotated[int, Field(ge=1)] = 1
    output_dir: Path | None = None
    overwrite: bool = False
    keep: bool = False
    """Number the new results if there are some already, instead of replacing them."""


class RemixIn(BaseModel):
    song: str
    files: Annotated[list[Path], Field(min_length=1)]
    """All those of the result, as it was found."""
    volumes: dict[str, Annotated[float, Field(ge=0, le=LOUDEST)]]
    format: StemFormat = "wav"


class StemWavesIn(BaseModel):
    song: str
    files: Annotated[list[Path], Field(min_length=1)]
    track: Annotated[int, Field(ge=1)] = 1


Part = Annotated[float, Field(ge=0, le=1)]


class CutoutIn(BaseModel):
    pictures: Annotated[list[Path], Field(min_length=1)]
    model: cutout_models.Choice = "rmbg"
    processor: bool = False
    format: Format = "png"
    outlines: Annotated[
        list[Annotated[list[tuple[Part, Part]], Field(min_length=3, max_length=5000)]],
        Field(max_length=20),
    ] = []
    """What a person drew around in the only picture, to keep nothing else."""
    output_dir: Path | None = None
    overwrite: bool = False


Text = Annotated[str, Field(max_length=100_000)]


class TextIn(BaseModel):
    text: Text


class AloudIn(BaseModel):
    file: Path | None = None
    """Where the text comes from, for the name. What is read aloud comes apart."""
    model: voice_models.Choice = "piper"
    format: SoundFormat = "wav"
    listen: bool = False
    output_dir: Path | None = None
    overwrite: bool = False

    def folder(self) -> Path:
        if self.output_dir:
            return self.output_dir
        if self.file:
            return self.file.parent
        folder = speech_folder()
        folder.mkdir(parents=True, exist_ok=True)
        return folder


class SpeakIn(TextIn, AloudIn):
    voice: voice_models.Voice = "man"


class TurnIn(TextIn):
    voice: voice_models.Voice


class OneTurnIn(TurnIn):
    model: voice_models.Choice = "piper"


class TurnsIn(BaseModel):
    turns: list[TurnIn]
    pause: Annotated[float, Field(ge=0, le=MOST_PAUSE)] = PAUSE

    def dialogue(self) -> Dialogue:
        turns: list[tuple[voice_models.Voice, str]] = [(one.voice, one.text) for one in self.turns]
        return from_turns(turns, read_pronunciations(pronunciations_file()), self.pause)


class DialogueIn(TurnsIn, AloudIn):
    pass


class LookupIn(BaseModel):
    videos: Annotated[list[Path], Field(min_length=1)]
    archive_dir: Path | None = None

    def root(self) -> Path:
        root = self.archive_dir or archive_folder()
        if not root.is_absolute():
            raise MediaError("Give the whole path of the archive folder.")
        return root


class ArchiveIn(LookupIn):
    transcript: bool = False
    overwrite: bool = False


class Interface(StaticFiles):
    """Asks the browser to check for changes, or it would show an earlier version."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def describe(media: Media | Still) -> dict[str, Any]:
    if isinstance(media, Still):
        return {
            "path": str(media.path),
            "name": media.path.name,
            "folder": str(media.path.parent),
            "size": media.size,
            "duration": 0,
            "still": True,
            "picture": {"codec": "", "width": media.width, "height": media.height, "rate": 0},
            "sounds": [],
        }
    pictures = media.of_kind("video")
    first = pictures[0] if pictures else None
    return {
        "path": str(media.path),
        "name": media.path.name,
        "folder": str(media.path.parent),
        "size": media.size,
        "duration": first.end if first else media.duration,
        "still": False,
        "picture": first
        and {
            "codec": first.codec,
            "width": first.width,
            "height": first.height,
            "rate": first.frame_rate,
        },
        "sounds": [
            {
                "index": s.index,
                "codec": s.codec,
                "channels": s.channels,
                "duration": s.end,
                "heard": s.codec in HEARD,
            }
            for s in media.of_kind("audio")
        ],
    }


def show_transcript(found: Opened) -> dict[str, Any]:
    transcript = found.transcript
    return {
        "version": found.version,
        "changed": found.changed,
        "exact": transcript.exact,
        "subtitles": transcript.subtitles,
        "names": transcript.names,
        "paragraphs": transcript.paragraphs,
        "original": transcript.original or transcript.paragraphs,
    }


def _named(name: str) -> str:
    return f"inline; filename*=utf-8''{quote(name)}"


def result_of(song: Path, files: list[Path]) -> Found:
    """Only the parts of that song are read, and not any file that is asked for."""
    for one in find_results(song, files[0].parent):
        if one.files == files:
            return one
    raise HTTPException(404, "Some of the parts are no longer there.")


def staged(report: Report) -> Stage:
    return lambda stage, done: report(done, stage)


def show(job: Job) -> dict[str, Any]:
    original = job.kept if isinstance(job.kept, Done) else None
    cutout = job.kept if isinstance(job.kept, CutoutIn) else None
    speech = job.kept if isinstance(job.kept, AloudIn) else None
    voice = speech.voice if isinstance(speech, SpeakIn) else None
    return {
        "id": job.id,
        "tool": job.tool,
        "title": job.title,
        "source": str(job.sources[0]) if job.sources else None,
        "state": job.state,
        "stage": job.stage,
        "progress": job.progress,
        "notes": job.notes,
        "checked": job.checked.text,
        "warnings": job.checked.warnings,
        "original": original and {"path": str(original.source), "size": original.stamp[0]},
        "error": on_screen(job.error),
        "cutout": cutout and {"model": cutout.model, "drawn": bool(cutout.outlines)},
        "speech": speech and {"model": speech.model, "voice": voice},
        "outputs": [str(path) for path in job.outputs],
    }


def create_app(workspace: Workspace) -> FastAPI:
    app = FastAPI(title="mediaforge", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)
    jobs = workspace.jobs

    @app.exception_handler(MediaError)
    def _explain(_: Request, error: MediaError) -> JSONResponse:
        return JSONResponse({"detail": on_screen(str(error))}, 400)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"app": APP_ID, "version": __version__}

    # --- Files ---

    @app.post("/api/pick")
    def pick(body: PickIn) -> list[str]:
        return picker.pick(body.kind)

    @app.post("/api/dropped")
    def find_dropped(body: DroppedIn) -> list[str]:
        near = [path.parent for path in workspace.recent.paths()]
        return [str(p) for p in dropped.find(body.name, body.size, body.modified, near)]

    @app.get("/api/recent")
    def recent() -> list[str]:
        return [str(path) for path in workspace.recent.paths()]

    @app.delete("/api/recent")
    def clear_recent() -> None:
        workspace.recent.clear()

    @app.post("/api/open")
    def open_file(body: OpenIn) -> dict[str, Any]:
        media = workspace.open(body.path)
        if not body.aside:
            workspace.recent.add(media.path)
        return describe(media)

    @app.post("/api/videos")
    def videos(body: PathsIn) -> list[str]:
        """The files given, and those of that kind inside the folders given."""
        found = _FIND[body.kind]([Path(p) for p in body.paths], deep=body.deep)
        return [str(path) for path in found]

    @app.get("/api/still")
    def still(path: str) -> Response:
        data, kind = show_still(workspace.still(path).path)
        return Response(data, media_type=kind, headers={"Cache-Control": "no-cache"})

    @app.get("/api/file")
    def file(path: str) -> FileResponse:
        return FileResponse(workspace.opened(path).path, media_type="video/mp4")

    @app.get("/api/sound")
    def piece(path: str, stream: int, start: float, length: float) -> Response:
        if start < 0 or not 0 < length <= 60:
            raise HTTPException(422, "That piece is not valid.")
        samples = sound(workspace.opened(path).path, stream, start, length)
        return Response(samples, media_type="application/octet-stream")

    @app.post("/api/preview")
    def preview(body: PathIn) -> dict[str, Any]:
        return show(workspace.preview(workspace.opened(body.path)))

    @app.get("/api/preview")
    def preview_file(path: str) -> FileResponse:
        return FileResponse(workspace.preview_file(path), media_type="video/mp4")

    @app.post("/api/reveal")
    def reveal(body: PathIn) -> None:
        picker.reveal(Path(body.path))

    # --- Tools ---

    @app.post("/api/mux/plan")
    def mux_plan(body: MuxIn) -> dict[str, Any]:
        out = body.out()
        plan = muxing.prepare(body.video, body.audio, out, body.options(), overwrite=True)
        return {"out": str(out), "exists": out.exists(), "notes": [*map(on_screen, plan.notes)]}

    @app.post("/api/mux")
    def mux(body: MuxIn) -> dict[str, Any]:
        out = body.out()
        plan = muxing.prepare(body.video, body.audio, out, body.options(), overwrite=body.overwrite)

        options = body.options()

        def work(report: Report, cancel: Event) -> Outcome:
            total = plan.duration or 1.0
            with recorded("mux", body.video, body.audio, out=out.name, **asdict(options)) as diary:
                muxing.write(
                    plan,
                    out,
                    overwrite=body.overwrite,
                    on_progress=lambda done: report(done / total),
                    cancel=cancel,
                )
                report(1, "Checking the result")
                checked = try_to_check(
                    lambda: check_mux(body.video, body.audio, out, options, cancel)
                )
                diary.append(checked)
            return Outcome([out], checked=checked)

        return show(jobs.add("mux", out.name, work, body.video, body.audio))

    @app.post("/api/split/plan")
    def split_plan(body: SplitIn) -> dict[str, Any]:
        plan = splitting.prepare(body.video, body.breakpoints, exact=body.exact)
        folder = output_folder(body.video, body.output_dir)
        return {
            "folder": str(folder),
            "exists": any((folder / part.name).exists() for part in plan.parts),
            "notes": [*map(on_screen, plan.notes)],
            "parts": [
                {"name": p.name, "start": p.start, "end": p.end, "asked": p.asked}
                for p in plan.parts
            ],
        }

    @app.post("/api/split")
    def split(body: SplitIn) -> dict[str, Any]:
        plan = splitting.prepare(body.video, body.breakpoints, exact=body.exact)
        folder = output_folder(body.video, body.output_dir)

        def work(report: Report, cancel: Event) -> Outcome:
            total = plan.duration or 1.0
            with recorded("split", body.video, points=body.breakpoints, exact=body.exact) as diary:
                made = splitting.write(
                    plan,
                    folder,
                    overwrite=body.overwrite,
                    on_progress=lambda done: report(done / total),
                    cancel=cancel,
                )
                report(1, "Checking the result")
                checked = try_to_check(
                    lambda: check_parts(body.video, made, exact=body.exact, cancel=cancel)
                )
                diary.append(checked)
            return Outcome(made, checked=checked)

        title = f"{body.video.name} in {len(plan.parts)} parts"
        return show(jobs.add("split", title, work, body.video))

    @app.post("/api/cuts/save")
    def save_cuts(body: SplitIn) -> dict[str, str]:
        out = body.video.with_name(f"{body.video.stem}_cuts.yaml")
        cuts = CutList(
            input=body.video,
            breakpoints=body.breakpoints,
            exact=body.exact,
            output_dir=body.output_dir,
        )
        write_cuts(cuts, out, overwrite=body.overwrite)
        return {"path": str(out)}

    @app.post("/api/cuts/open")
    def open_cuts(body: PathIn) -> dict[str, Any]:
        cuts = read_cuts(Path(body.path.strip().strip('"')))
        return {
            "video": str(cuts.input),
            "breakpoints": cuts.breakpoints,
            "exact": cuts.exact,
            "output_dir": str(cuts.output_dir) if cuts.output_dir else None,
        }

    @app.post("/api/sheet")
    def sheet(body: SheetIn) -> list[dict[str, Any]]:
        options = SheetOptions(body.columns, body.rows, body.width)

        def job(video: Path) -> Job:
            out = video.with_name(f"{video.stem}_sheet.jpg")

            def work(report: Report, cancel: Event) -> Outcome:
                with recorded("sheet", video, **asdict(options)) as diary:
                    checked = make_sheet(
                        video,
                        out,
                        options,
                        overwrite=body.overwrite,
                        on_progress=lambda done: report(done / (body.columns * body.rows)),
                        cancel=cancel,
                    )
                    diary.append(checked)
                return Outcome([out], checked=checked)

            return jobs.add("sheet", video.name, work, video)

        return [show(job(video)) for video in body.videos]

    @app.post("/api/snapshots")
    def snapshots(body: SnapshotsIn) -> list[dict[str, Any]]:
        def job(video: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                total = 1.0

                def count(pictures: float) -> None:
                    nonlocal total
                    total = pictures

                asked = body.model_dump(include={"count", "every", "at", "zipped"})
                with recorded("snapshots", video, **asked) as diary:
                    made = make_snapshots(
                        video,
                        video.with_name(f"{video.stem}_snapshots"),
                        body.choose,
                        zipped=body.zipped,
                        whole=body.at is None,
                        overwrite=body.overwrite,
                        on_total=count,
                        on_progress=lambda done: report(done / total),
                        cancel=cancel,
                    )
                    diary.append(made.checked)
                return Outcome(made.files, checked=made.checked)

            return jobs.add("snapshots", video.name, work, video)

        return [show(job(video)) for video in body.videos]

    @app.get("/api/defaults")
    def defaults() -> dict[str, Any]:
        """What the page cannot know: where the archives go, and what is left to download."""
        root = downloads.models_folder()
        return {
            "archive_dir": str(archive_folder()),
            "models": {
                choice: {
                    "to_download": SpeechTools(choice).to_download(),
                    "to_download_speakers": SpeechTools(choice, tell_apart=True).to_download(),
                    "size": downloads.on_disk((model,), root),
                }
                for choice, model in models.FOR_TEXT.items()
            },
            "models_size": downloads.on_disk(models.every(), root),
            "cutout_models": {
                choice: {
                    "to_download": CutoutTools(choice).to_download(),
                    "size": cutout_models.on_disk((model,), root),
                    "licence": cutout_models.LICENCE_NOTES[choice],
                }
                for choice, model in cutout_models.FOR_CUTOUT.items()
            },
            "stem_models": {
                choice: {
                    "to_download": StemTools(choice).to_download(),
                    "size": downloads.on_disk((model,), root),
                    "licence": stem_models.LICENCE_NOTES[choice],
                }
                for choice, model in stem_models.FOR_STEMS.items()
            },
            "voices": {
                choice: {
                    voice: {
                        "to_download": VoiceTools(choice, voice).to_download(),
                        "size": downloads.on_disk((model,), root),
                    }
                    for voice, model in both.items()
                }
                for choice, both in voice_models.FOR_SPEECH.items()
            },
            "can_speak": is_installed(),
            "speech_dir": str(speech_folder()),
        }

    @app.post("/api/models/download")
    def download_models(body: ModelsIn) -> dict[str, Any]:
        choice, name = body.model, _MODEL_NAMES[body.model]

        def work(report: Report, cancel: Event) -> Outcome:
            if choice == "birefnet" or choice == "rmbg":
                CutoutTools(choice).download(staged(report), cancel)
                return Outcome([], [f"{name} is ready."])
            if choice == "demucs":
                StemTools(choice).download(staged(report), cancel)
                return Outcome([], [f"{name} is ready."])
            if choice == "piper" or choice == "kokoro":
                VoiceTools(choice, body.voice).download(staged(report), cancel)
                return Outcome([], [f"{name} is ready."])
            SpeechTools(choice, tell_apart=body.speakers).download(staged(report), cancel)
            return Outcome([], ["The speech models are ready."])

        return show(jobs.add("models", name, work))

    @app.post("/api/models/remove")
    def remove_models(body: RemoveIn) -> dict[str, int]:
        if body.model == "birefnet" or body.model == "rmbg":
            if jobs.busy({"models", "cutout"}):
                raise MediaError("A job may need this model. Wait until it ends, or stop it.")
            one = (cutout_models.FOR_CUTOUT[body.model],)
            gone = cutout_models.remove(one, downloads.models_folder())
            return {"size": gone.size, "freed": gone.freed}
        if body.model == "demucs":
            if jobs.busy({"models", "stems"}):
                raise MediaError("A job may need this model. Wait until it ends, or stop it.")
            separator = (stem_models.FOR_STEMS[body.model],)
            gone = downloads.remove(separator, downloads.models_folder())
            return {"size": gone.size, "freed": gone.freed}
        if body.model == "piper" or body.model == "kokoro":
            if jobs.busy({"models", "speak", "dialogue"}):
                raise MediaError("A job may need this voice. Wait until it ends, or stop it.")
            voice = (voice_models.FOR_SPEECH[body.model][body.voice],)
            gone = downloads.remove(voice, downloads.models_folder())
            return {"size": gone.size, "freed": gone.freed}
        if jobs.busy({"models", "transcribe", "archive", "speak", "dialogue"}):
            raise MediaError("A job may need the speech models. Wait until it ends, or stop it.")
        chosen = (models.FOR_TEXT[body.model],) if body.model else models.every()
        removed = downloads.remove(chosen, downloads.models_folder())
        return {"size": removed.size, "freed": removed.freed}

    @app.post("/api/transcribe")
    def transcripts(body: TranscribeIn) -> list[dict[str, Any]]:
        people = body.speakers if isinstance(body.speakers, int) else None
        tools = SpeechTools(body.model, tell_apart=body.speakers is not None, people=people)
        options = Options(track=body.track, subtitles=body.subtitles)
        folder = body.output_dir
        if folder is not None and len({path.stem for path in body.videos}) < len(body.videos):
            raise MediaError("Two of these files have the same name: do them separately.")

        def job(path: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                stage = staged(report)
                with recorded(
                    "transcribe",
                    path,
                    model=body.model,
                    speakers=body.speakers,
                    **asdict(options),
                ) as diary:
                    done = transcribe(
                        path,
                        folder or path.parent,
                        options,
                        lambda: tools.load(stage, cancel),
                        overwrite=body.overwrite,
                        on_stage=stage,
                        cancel=cancel,
                    )
                    diary.append(done.checked)
                return Outcome(done.files, checked=done.checked)

            return jobs.add("transcribe", path.name, work, path)

        return [show(job(path)) for path in body.videos]

    @app.post("/api/transcript/open")
    def open_transcripts(body: TranscriptIn) -> dict[str, Any] | None:
        return workspace.transcript(workspace.opened(body.path), body.transcript)

    @app.post("/api/transcript/save")
    def save_transcript(body: CorrectIn) -> dict[str, Any]:
        return workspace.correct(body)

    @app.post("/api/stems")
    def stems(body: StemsIn) -> list[dict[str, Any]]:
        tools = StemTools()
        folders = [(path, body.output_dir or path.parent) for path in body.songs]
        results = {str(stem_files(*one, body.format)[0]).lower() for one in folders}
        if len(results) < len(body.songs):
            raise MediaError("Two of these files have the same name: do them separately.")

        def job(path: Path, folder: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                stage = staged(report)
                with recorded(
                    "stems",
                    path,
                    model=tools.choice,
                    parts=body.parts,
                    format=body.format,
                    track=body.track,
                ) as diary:
                    done = separate(
                        path,
                        folder,
                        lambda: tools.load(stage, cancel),
                        parts=body.parts,
                        kind=body.format,
                        track=body.track,
                        overwrite=body.overwrite,
                        keep=body.keep,
                        on_stage=stage,
                        cancel=cancel,
                    )
                    diary.append(done.checked)
                return Outcome(done.files, done.notes, done.checked)

            return jobs.add("stems", path.name, work, path)

        return [show(job(*one)) for one in folders]

    @app.post("/api/stems/found")
    def found_stems(body: StemsIn) -> list[dict[str, Any]]:
        """For each song, what was separated before, and the number that the next one would get."""
        return [
            {
                "song": str(song),
                "number": free_number(song, folder, body.format, body.parts),
                "results": [asdict(one) for one in find_results(song, folder)],
            }
            for song in body.songs
            for folder in [body.output_dir or song.parent]
        ]

    @app.post("/api/stems/waves")
    def stem_waves(body: StemWavesIn) -> dict[str, Any]:
        """How loud a song and its parts are along its time, and the track they come from."""
        media = workspace.opened(body.song)
        result_of(media.path, body.files)
        track = audio_track(media, body.track).index
        sounds = [(media.path, track), *((file, 0) for file in body.files)]
        with ThreadPoolExecutor(len(sounds)) as pool:
            drawn = pool.map(
                lambda one: waves(one[0], one[1], media.duration, WAVE_COLUMNS), sounds
            )
            return {"stream": track, "sounds": list(drawn)}

    @app.post("/api/remix")
    def remix(body: RemixIn) -> dict[str, Any]:
        """Join the parts of a song again, each with its volume. Earlier mixes stay."""
        path = workspace.opened(body.song).path
        found = result_of(path, body.files)

        def work(report: Report, cancel: Event) -> Outcome:
            with recorded("remix", path, volumes=body.volumes, format=body.format) as diary:
                done = mix(
                    path,
                    found,
                    body.volumes,
                    kind=body.format,
                    on_stage=staged(report),
                    cancel=cancel,
                )
                diary.append(done.checked)
            return Outcome([done.file], done.notes, done.checked)

        return show(jobs.add("remix", path.name, work, path, *found.files))

    @app.post("/api/cutout")
    def cutouts(body: CutoutIn) -> list[dict[str, Any]]:
        tools = CutoutTools(body.model, graphics=not body.processor)
        if body.outlines and len(body.pictures) > 1:
            raise MediaError("What you drew is for one picture: do the others separately.")
        names = [(p, output_name(p, body.model, body.format).lower()) for p in body.pictures]
        results = {(body.output_dir or path.parent) / name for path, name in names}
        if body.overwrite and len(results) < len(body.pictures):
            raise MediaError(
                "Two of these pictures have the same name, and one result would replace the other. "
                "Do not replace the existing results: the second will get a number."
            )

        def job(path: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                stage = staged(report)
                with recorded(
                    "cutout",
                    path,
                    model=body.model,
                    processor=body.processor,
                    format=body.format,
                    outlines=len(body.outlines),
                ) as diary:
                    done = cut_out(
                        path,
                        body.output_dir or path.parent,
                        lambda: tools.load(stage, cancel),
                        model=body.model,
                        kind=body.format,
                        outlines=body.outlines,
                        overwrite=body.overwrite,
                        on_stage=stage,
                        cancel=cancel,
                    )
                    diary.append(done.checked)
                return Outcome([done.file], done.notes, done.checked, kept=body)

            return jobs.add("cutout", path.name, work, path)

        return [show(job(path)) for path in body.pictures]

    @app.post("/api/text/open")
    def open_text(body: PathIn) -> dict[str, str]:
        path = Path(body.path.strip().strip('"'))
        if not path.is_absolute():
            raise MediaError("Give the whole path, such as C:\\Texts\\notes.txt.")
        if not path.is_file():
            raise MediaError(f"{path} does not exist.")
        text = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", read_text(path)).strip()
        workspace.recent.add(path)
        return {"path": str(path), "name": path.name, "folder": str(path.parent), "text": text}

    @app.get("/api/pronunciations")
    def pronunciations() -> dict[str, str]:
        return {"text": own_list(pronunciations_file())}

    @app.post("/api/pronunciations")
    def save_pronunciations(body: TextIn) -> None:
        save_list(body.text, pronunciations_file())

    @app.post("/api/speak/plan")
    def speak_plan(body: TextIn) -> dict[str, Any]:
        check_installed()
        return plan_of(prepare(body.text, read_pronunciations(pronunciations_file())))

    def plan_of(text: Prepared) -> dict[str, Any]:
        return {
            "words": text.count,
            "seconds": text.seconds,
            "long": text.long,
            "work": {choice: text.work(choice) for choice in voice_models.FOR_SPEECH},
            "said": text.said,
        }

    @app.post("/api/speak")
    def speech(body: SpeakIn) -> dict[str, Any]:
        check_installed()
        ways = read_pronunciations(pronunciations_file())
        check_text(prepare(body.text, ways))
        folder = body.folder()
        tools, ears = VoiceTools(body.model, body.voice), SpeechTools()
        files = [body.file] if body.file else []

        def work(report: Report, cancel: Event) -> Outcome:
            stage = staged(report)

            def listen(path: Path) -> str:
                return hear(path, lambda: ears.load(stage, cancel), stage, cancel)

            asked = body.model_dump(include={"model", "voice", "format", "listen"})
            with recorded("speak", *files, **asked) as diary, workspace.mouth:
                done = speak(
                    body.text,
                    folder,
                    lambda: tools.load(stage, cancel),
                    model=body.model,
                    voice=body.voice,
                    kind=body.format,
                    pronunciations=ways,
                    listen=listen if body.listen else None,
                    name=body.file.stem if body.file else "",
                    numbered=True,
                    overwrite=body.overwrite,
                    on_stage=stage,
                    cancel=cancel,
                )
                diary.append(done.checked)
            # Its text is not kept: it is no longer needed.
            kept = body.model_copy(update={"text": ""})
            return Outcome([done.file], done.notes, done.checked, kept)

        return show(jobs.add("speak", body.file.name if body.file else "Text", work, *files))

    @app.post("/api/dialogue/script")
    def script(body: TextIn) -> dict[str, Any]:
        """The turns of a script that was pasted, and who has each voice."""
        found = prepare_dialogue(body.text, {})
        turns = zip(found.voices, found.written, strict=True)
        return {
            "turns": [{"voice": voice, "text": text} for voice, text in turns],
            "speakers": found.speakers if found.guessed else {},
        }

    @app.post("/api/dialogue/plan")
    def dialogue_plan(body: TurnsIn) -> dict[str, Any]:
        check_installed()
        return plan_of(body.dialogue())

    @app.post("/api/dialogue/turn")
    def turn(body: OneTurnIn) -> Response:
        """One turn by itself, to hear it at once. Nothing is written."""
        check_installed()
        one = TurnsIn(turns=[body]).dialogue()
        check_text(one)
        model, voice, said = body.model, body.voice, one.said[0]
        found = workspace.turns.get(model, voice, said)
        if not found:
            tools = VoiceTools(model, voice)
            if tools.to_download():
                raise MediaError(f"{_MODEL_NAMES[model]} is not here yet. Download it first.")
            if jobs.busy({"models", "speak", "dialogue"}):
                raise MediaError("The voices are busy. Wait until the job ends, or stop it.")
            with workspace.mouth:
                engine = tools.load(lambda *_: None)
                found = engine.rate, say_turn(engine, said)
            workspace.turns.put(model, voice, said, *found)
        file = io.BytesIO()
        write_wav(file, found[0], iter([found[1]]))
        return Response(file.getvalue(), media_type="audio/wav")

    @app.post("/api/dialogue")
    def conversation(body: DialogueIn) -> dict[str, Any]:
        check_installed()
        dialogue = body.dialogue()
        check_text(dialogue)
        folder = body.folder()
        tools, ears = VoiceTools(body.model), SpeechTools()
        files = [body.file] if body.file else []

        def work(report: Report, cancel: Event) -> Outcome:
            stage = staged(report)

            def listen(path: Path) -> str:
                return hear(path, lambda: ears.load(stage, cancel), stage, cancel)

            asked = body.model_dump(include={"model", "pause", "format", "listen"})
            with recorded("dialogue", *files, **asked) as diary, workspace.mouth:
                done = speak_dialogue(
                    body.file,
                    folder,
                    dialogue,
                    lambda: tools.load_both(stage, cancel),
                    model=body.model,
                    kind=body.format,
                    listen=listen if body.listen else None,
                    kept=workspace.turns,
                    numbered=True,
                    overwrite=body.overwrite,
                    on_stage=stage,
                    cancel=cancel,
                )
                diary.append(done.checked)
            # What they say is not kept with the job: it is no longer needed.
            kept = body.model_copy(update={"turns": []})
            return Outcome([done.file], done.notes, done.checked, kept)

        name = body.file.name if body.file else "Conversation"
        return show(jobs.add("dialogue", name, work, *files))

    @app.post("/api/archive")
    def archives(body: ArchiveIn) -> list[dict[str, Any]]:
        root, tools = body.root(), SpeechTools()

        def job(video: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                def transcript(video: Path, folder: Path, stage: Stage) -> tuple[Path, Checked]:
                    text = transcribe(
                        video,
                        folder,
                        Options(data=False),
                        lambda: tools.load(stage, cancel),
                        on_stage=stage,
                        cancel=cancel,
                    )
                    return text.files[0], text.checked

                with recorded("archive", video, transcript=body.transcript) as diary:
                    done = archive(
                        video,
                        root,
                        transcript=transcript if body.transcript else None,
                        overwrite=body.overwrite,
                        on_stage=staged(report),
                        cancel=cancel,
                    )
                    diary.append(done.checked)
                notes = [] if done.new else ["This file was already archived."]
                notes += [f"It looks like {found.text}" for found in done.alike]
                notes += done.remarks
                checked = Checked(done.checked.facts, done.notes)
                return Outcome([done.archived.folder], notes, checked, done)

            return jobs.add("archive", video.name, work, video)

        return [show(job(video)) for video in body.videos]

    @app.post("/api/lookup")
    def lookups(body: LookupIn) -> list[dict[str, Any]]:
        root = body.root()

        def job(video: Path) -> Job:
            def work(report: Report, cancel: Event) -> Outcome:
                known, unreadable = read_catalog(root)
                found = look_up(video, known, on_stage=staged(report), cancel=cancel)
                notes = [f"It is {one.text}" for one in found] or ["It is not in the archive."]
                notes += [f"The archive in {folder} cannot be read." for folder in unreadable]
                return Outcome([one.archived.folder for one in found], notes)

            return jobs.add("lookup", video.name, work, video)

        return [show(job(video)) for video in body.videos]

    @app.post("/api/jobs/{job_id}/let-go")
    def delete_original(job_id: int) -> None:
        workspace.let_go(job_id)

    # --- Jobs ---

    @app.get("/api/jobs/{job_id}/picture")
    def picture(job_id: int) -> FileResponse:
        return result(job_id, {".jpg"}, catalog.SHEET)

    @app.get("/api/jobs/{job_id}/cutout")
    def cutout_picture(job_id: int) -> FileResponse:
        found = result(job_id, {".png", ".webp"}, "")
        # Its own name, to save it or drag it from the page.
        found.headers["Content-Disposition"] = _named(Path(found.path).name)
        return found

    @app.get("/api/jobs/{job_id}/speech")
    def speech_sound(job_id: int) -> FileResponse:
        return result(job_id, {".wav", ".m4a"}, "")

    @app.post("/api/jobs/{job_id}/m4a")
    def smaller(job_id: int) -> dict[str, Any]:
        """A smaller copy of a speech that was made as WAV, without making it again."""
        made = jobs.get(job_id)
        sound = made.outputs[0] if made.outputs else None
        if not isinstance(made.kept, AloudIn) or sound is None or sound.suffix != ".wav":
            raise MediaError("Only a speech saved as WAV can be converted.")
        if not sound.is_file():
            raise MediaError(f"{sound.name} is no longer there.")
        kept = made.kept.model_copy(update={"format": "m4a"})

        def work(report: Report, cancel: Event) -> Outcome:
            with recorded("m4a", sound) as diary:
                file, checked = as_m4a(sound, on_stage=staged(report), cancel=cancel)
                diary.append(checked)
            return Outcome([file], [], checked, kept)

        return show(jobs.add(made.tool, made.title, work, *made.sources))

    @app.get("/api/jobs/{job_id}/summary")
    def summary(job_id: int) -> FileResponse:
        return result(job_id, {".mp4"}, catalog.SUMMARY)

    def result(job_id: int, suffixes: set[str], archived: str) -> FileResponse:
        """The first file that a job wrote, or one of those in the archive it made or found."""
        for job in jobs.all():
            if job.id == job_id and job.outputs:
                archives = job.tool in {"archive", "lookup"}
                file = job.outputs[0] / archived if archives else job.outputs[0]
                if file.suffix in suffixes and file.is_file():
                    return FileResponse(file, headers={"Cache-Control": "no-cache"})
        raise HTTPException(404, "There is no such result.")

    @app.get("/api/jobs")
    def list_jobs() -> list[dict[str, Any]]:
        return [show(job) for job in jobs.all()]

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: int) -> None:
        jobs.cancel(job_id)

    @app.delete("/api/jobs")
    def forget_jobs() -> None:
        jobs.forget_ended()

    if DIST.is_dir():
        app.mount("/", Interface(directory=DIST, html=True))
    return app
