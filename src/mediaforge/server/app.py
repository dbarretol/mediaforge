"""The API of the interface, over the same tools that the command line uses.

Files are given as paths and read where they are: nothing is uploaded or copied."""

import tempfile
from pathlib import Path
from threading import Event, Lock
from typing import Annotated, Any, Literal, Self

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mediaforge import __version__
from mediaforge.errors import MediaError
from mediaforge.media.files import find_videos
from mediaforge.media.probe import Media, probe
from mediaforge.mux import run as muxing
from mediaforge.mux.plan import Mode, MuxOptions, default_output
from mediaforge.server import dropped, picker
from mediaforge.server.jobs import Job, Jobs, Report
from mediaforge.server.preview import HEARD, make_preview, sound
from mediaforge.server.recent import Recent
from mediaforge.server.security import LocalOnly
from mediaforge.sheet.moments import chosen, every, spread
from mediaforge.sheet.sheet import SheetOptions, make_sheet
from mediaforge.sheet.snapshots import make_snapshots
from mediaforge.split import run as splitting
from mediaforge.split.cuts import CutList, read_cuts, write_cuts
from mediaforge.split.plan import output_folder

APP_ID = "mediaforge"
DIST = Path(__file__).parent / "dist"

# The tools name their options as on the command line; on the page they are boxes to tick.
_ON_SCREEN = {
    "--overwrite": "“Replace existing results”",
    "--encode-audio": "“Convert the audio”",
    "--shortest": "“End at the shorter one”",
    "--exact": "“Exact cuts”",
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
        self._previews: dict[Path, Job] = {}
        self._folder = tempfile.TemporaryDirectory(prefix="mediaforge-", ignore_cleanup_errors=True)
        self._lock = Lock()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.jobs.close()
        self._folder.cleanup()

    def open(self, text: str) -> Media:
        # Explorer's "Copy as path" puts quotes around it.
        path = Path(text.strip().strip('"'))
        if not path.is_absolute():
            raise MediaError("Give the whole path, such as C:\\Videos\\talk.mkv.")
        media = probe(path)
        self._media[media.path] = media
        return media

    def opened(self, path: str) -> Media:
        """Only what was opened can be played, not any file of the computer."""
        media = self._media.get(Path(path))
        if media is None:
            raise HTTPException(404, "That file is not open.")
        return media

    def preview(self, media: Media) -> Job:
        with self._lock:
            job = self._previews.get(media.path)
            if job is None or job.state in {"failed", "cancelled"}:
                out = Path(self._folder.name) / f"{len(self._previews)}-{media.path.stem[:40]}.mp4"

                def work(report: Report, cancel: Event) -> list[Path]:
                    return make_preview(media, out, report, cancel)

                job = self.jobs.add("preview", media.path.name, work)
                self._previews[media.path] = job
        return job

    def preview_file(self, path: str) -> Path:
        job = self._previews.get(Path(path))
        if job is None or job.state != "done":
            raise HTTPException(404, "There is no preview yet.")
        return job.outputs[0]


class PickIn(BaseModel):
    kind: Literal["video", "videos", "sound", "cuts", "folder"]


class DroppedIn(BaseModel):
    name: str
    size: int
    modified: float


class PathIn(BaseModel):
    path: str


class PathsIn(BaseModel):
    paths: list[str]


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
    overwrite: bool = False

    def choose(self, duration: float) -> list[float]:
        if self.at is not None:
            if not self.at:
                raise MediaError("Mark at least one moment.")
            return chosen(duration, self.at)
        return every(duration, self.every) if self.every else spread(duration, self.count or 10)


class Interface(StaticFiles):
    """Asks the browser to check for changes, or it would show an earlier version."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def describe(media: Media) -> dict[str, Any]:
    pictures = media.of_kind("video")
    first = pictures[0] if pictures else None
    return {
        "path": str(media.path),
        "name": media.path.name,
        "folder": str(media.path.parent),
        "size": media.size,
        "duration": first.duration if first else media.duration,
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
                "duration": s.duration,
                "heard": s.codec in HEARD,
            }
            for s in media.of_kind("audio")
        ],
    }


def show(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "tool": job.tool,
        "title": job.title,
        "state": job.state,
        "progress": job.progress,
        "error": on_screen(job.error),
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
    def open_file(body: PathIn) -> dict[str, Any]:
        media = workspace.open(body.path)
        if media.of_kind("video"):
            workspace.recent.add(media.path)
        return describe(media)

    @app.post("/api/videos")
    def videos(body: PathsIn) -> list[str]:
        """The videos given, and those directly inside the folders given."""
        return [str(path) for path in find_videos([Path(p) for p in body.paths])]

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

        def work(report: Report, cancel: Event) -> list[Path]:
            total = plan.duration or 1.0
            muxing.write(
                plan,
                out,
                overwrite=body.overwrite,
                on_progress=lambda done: report(done / total),
                cancel=cancel,
            )
            return [out]

        return show(jobs.add("mux", out.name, work))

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

        def work(report: Report, cancel: Event) -> list[Path]:
            total = plan.duration or 1.0
            return splitting.write(
                plan,
                folder,
                overwrite=body.overwrite,
                on_progress=lambda done: report(done / total),
                cancel=cancel,
            )

        return show(jobs.add("split", f"{body.video.name} in {len(plan.parts)} parts", work))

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

            def work(report: Report, cancel: Event) -> list[Path]:
                make_sheet(
                    video,
                    out,
                    options,
                    overwrite=body.overwrite,
                    on_progress=lambda done: report(done / (body.columns * body.rows)),
                    cancel=cancel,
                )
                return [out]

            return jobs.add("sheet", video.name, work)

        return [show(job(video)) for video in body.videos]

    @app.post("/api/snapshots")
    def snapshots(body: SnapshotsIn) -> list[dict[str, Any]]:
        def job(video: Path) -> Job:
            def work(report: Report, cancel: Event) -> list[Path]:
                total = 1.0

                def count(pictures: float) -> None:
                    nonlocal total
                    total = pictures

                return make_snapshots(
                    video,
                    video.with_name(f"{video.stem}_snapshots"),
                    body.choose,
                    overwrite=body.overwrite,
                    on_total=count,
                    on_progress=lambda done: report(done / total),
                    cancel=cancel,
                )

            return jobs.add("snapshots", video.name, work)

        return [show(job(video)) for video in body.videos]

    # --- Jobs ---

    @app.get("/api/jobs/{job_id}/picture")
    def picture(job_id: int) -> FileResponse:
        for job in jobs.all():
            if job.id == job_id and job.outputs and job.outputs[0].suffix == ".jpg":
                return FileResponse(job.outputs[0], headers={"Cache-Control": "no-cache"})
        raise HTTPException(404, "There is no picture.")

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
