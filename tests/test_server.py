"""The API of the interface, with real files and without a browser."""

import asyncio
import hashlib
import io
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import samples
from mediaforge import downloads
from mediaforge.cutout import models as cutout_models
from mediaforge.cutout.engine import SIDE
from mediaforge.cutout.tools import CutoutTools
from mediaforge.errors import Cancelled, MediaError
from mediaforge.media.probe import probe
from mediaforge.server import dropped, picker
from mediaforge.server.app import Workspace, create_app
from mediaforge.server.jobs import Jobs, Report
from mediaforge.server.preview import RATE
from mediaforge.server.recent import Recent
from mediaforge.server.run import ClosedConnections
from mediaforge.speak import models as voice_models
from mediaforge.speak import run as speaking
from mediaforge.speak.text import pronunciations_file
from mediaforge.speak.tools import VoiceTools
from mediaforge.split.cuts import CutList, read_cuts, write_cuts
from mediaforge.stems import models as stem_models
from mediaforge.stems.engine import RATE as SONG_RATE
from mediaforge.stems.tools import StemTools
from mediaforge.transcribe import models
from mediaforge.transcribe.run import Tools
from mediaforge.transcribe.tools import SpeechTools
from mediaforge.transcribe.words import Sound, Word


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with Workspace(Recent(tmp_path / "state" / "recent.json")) as workspace:
        yield TestClient(create_app(workspace), base_url="http://127.0.0.1")


@pytest.fixture
def talk(media: Path, tmp_path: Path) -> Path:
    """A copy, as the results are written beside the video."""
    return Path(shutil.copy(media / "talk.mp4", tmp_path / "talk.mp4"))


def finish(client: TestClient, job_id: int) -> dict[str, Any]:
    end = time.monotonic() + 30
    while time.monotonic() < end:
        job = next(j for j in client.get("/api/jobs").json() if j["id"] == job_id)
        if job["state"] not in {"waiting", "working"}:
            return job
        time.sleep(0.05)
    raise AssertionError("The job did not end.")


def opened(client: TestClient, path: Path) -> dict[str, Any]:
    answer = client.post("/api/open", json={"path": str(path)})
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.example"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_other_sites_are_refused(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/recent", headers=headers).status_code == 403


def test_a_link_to_the_interface_works(client: TestClient) -> None:
    headers = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "document"}
    assert client.get("/api/health", headers=headers).status_code == 200
    assert client.delete("/api/recent", headers=headers).status_code == 403


def test_open_describes_and_remembers(client: TestClient, talk: Path) -> None:
    found = opened(client, talk)
    assert (found["picture"]["codec"], found["sounds"][0]["heard"]) == ("h264", True)
    assert client.get("/api/recent").json() == [str(talk.resolve())]
    client.delete("/api/recent")
    assert client.get("/api/recent").json() == []


def test_quoted_paths_work_and_relative_ones_do_not(client: TestClient, talk: Path) -> None:
    assert client.post("/api/open", json={"path": f'"{talk}"'}).status_code == 200
    assert client.post("/api/open", json={"path": "talk.mp4"}).status_code == 400


def test_only_opened_files_are_served_and_by_ranges(client: TestClient, talk: Path) -> None:
    path = str(talk.resolve())
    assert client.get("/api/file", params={"path": path}).status_code == 404
    opened(client, talk)
    part = client.get("/api/file", params={"path": path}, headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.content == talk.read_bytes()[100:200]


def test_sound_pieces_are_in_their_place(client: TestClient, media: Path) -> None:
    voice = opened(client, media / "voice.wav")
    asked = {"path": voice["path"], "stream": 0, "length": 1.0}

    def piece(start: float) -> memoryview:
        answer = client.get("/api/sound", params={**asked, "start": start})
        return memoryview(answer.content).cast("h")

    beep = piece(1.5)
    assert len(beep) == 2 * RATE
    first = next(i for i, value in enumerate(beep) if abs(value) > 1000) / 2 / RATE
    assert first + 1.5 == pytest.approx(samples.beep_start(media / "voice.wav"), abs=0.002)
    assert len(piece(samples.AUDIO_SECONDS + 1)) == 0


def test_mux(client: TestClient, media: Path, talk: Path) -> None:
    body = {"video": str(talk), "audio": str(media / "voice.m4a"), "offset": 0.2}
    plan = client.post("/api/mux/plan", json=body).json()
    assert not plan["exists"]
    assert any("End at the shorter one" in note for note in plan["notes"])
    job = finish(client, client.post("/api/mux", json=body).json()["id"])
    assert (job["state"], job["progress"], job["outputs"]) == ("done", 1.0, [plan["out"]])
    assert samples.beep_start(Path(plan["out"])) == pytest.approx(samples.BEEP_AT + 0.2, abs=0.03)

    again = client.post("/api/mux", json=body)
    assert again.status_code == 400
    assert "Replace existing results" in again.json()["detail"]
    assert client.post("/api/mux/plan", json=body).json()["exists"]


def test_split_plans_writes_and_saves_the_cuts(
    client: TestClient, media: Path, tmp_path: Path
) -> None:
    video = Path(shutil.copy(media / "long.mkv", tmp_path / "long.mkv"))
    body = {"video": str(video), "breakpoints": [5.4, 12.0]}
    plan = client.post("/api/split/plan", json=body).json()
    assert [part["start"] for part in plan["parts"]] == pytest.approx([0, 5.0, 12.5], abs=0.01)
    job = finish(client, client.post("/api/split", json=body).json()["id"])
    assert [Path(p).name for p in job["outputs"]] == [part["name"] for part in plan["parts"]]
    assert client.post("/api/split/plan", json=body).json()["exists"]

    saved = client.post("/api/cuts/save", json=body).json()["path"]
    assert client.post("/api/cuts/save", json=body).status_code == 400
    found = client.post("/api/cuts/open", json={"path": saved}).json()
    assert found["breakpoints"] == [5.4, 12.0]
    assert Path(found["video"]) == video.resolve()


def test_pictures_of_several_videos(client: TestClient, media: Path, tmp_path: Path) -> None:
    videos = [str(shutil.copy(media / name, tmp_path)) for name in ("talk.mp4", "long.mkv")]
    videos.append(str(tmp_path / "missing.mp4"))
    asked = client.post("/api/sheet", json={"videos": videos, "columns": 2, "rows": 1}).json()
    jobs = [finish(client, job["id"]) for job in asked]
    assert [job["state"] for job in jobs] == ["done", "done", "failed"]
    assert "2 pictures" in jobs[1]["checked"] and jobs[1]["warnings"] == []
    picture = client.get(f"/api/jobs/{jobs[0]['id']}/picture")
    assert picture.headers["content-type"] == "image/jpeg"

    body = {"videos": videos[:1], "at": [1.0, 2.5]}
    (job,) = client.post("/api/snapshots", json=body).json()
    assert len(finish(client, job["id"])["outputs"]) == 2
    (job,) = client.post("/api/snapshots", json={**body, "zipped": True}).json()
    assert [Path(p).name for p in finish(client, job["id"])["outputs"]] == ["talk_snapshots.zip"]


@pytest.fixture
def pretend_speech(monkeypatch: pytest.MonkeyPatch) -> list[SpeechTools]:
    """The real models are too big for the tests."""
    loaded: list[SpeechTools] = []

    class Engine:
        name = "Pretend"
        caution = ""

        def words(self, sound: Sound) -> Iterator[Word]:
            yield Word(0, 1, "Hello.", 1)

    def pretend(self: SpeechTools, *_: object) -> Tools:
        loaded.append(self)
        return Tools(Engine())

    monkeypatch.setattr(SpeechTools, "_open", pretend)
    return loaded


def test_transcripts_of_video_and_audio(
    client: TestClient, media: Path, talk: Path, pretend_speech: list[SpeechTools]
) -> None:
    voice = Path(shutil.copy(media / "voice.m4a", talk.parent))
    assert opened(client, voice)["picture"] is None
    assert client.get("/api/recent").json() == [str(voice.resolve())]
    both = client.post(
        "/api/videos", json={"paths": [str(talk.parent)], "kind": "recordings"}
    ).json()
    assert [Path(path).name for path in both] == ["talk.mp4", "voice.m4a"]
    body = {"videos": both, "speakers": 2, "subtitles": True, "model": "cohere"}
    jobs = [finish(client, j["id"]) for j in client.post("/api/transcribe", json=body).json()]
    assert [j["state"] for j in jobs] == ["done", "done"]
    assert [(t.choice, t.people) for t in pretend_speech] == [("cohere", 2)]  # once for both
    assert [Path(p).name for p in jobs[1]["outputs"]] == [
        "voice_transcript.md",
        "voice.srt",
        "voice_transcript.json",
    ]
    assert all("read to its end" in j["checked"] and j["warnings"] == [] for j in jobs)
    assert client.post("/api/transcribe", json={**body, "speakers": 0}).status_code == 422


def test_a_transcript_is_opened_and_corrected(
    client: TestClient, talk: Path, tmp_path: Path, pretend_speech: list[SpeechTools]
) -> None:
    folder = tmp_path / "texts"
    folder.mkdir()
    look = {"path": opened(client, talk)["path"]}
    assert client.post("/api/transcript/open", json=look).json() is None
    body = {"videos": [str(talk)], "output_dir": str(folder)}
    job = finish(client, client.post("/api/transcribe", json=body).json()[0]["id"])
    assert job["state"] == "done" and job["source"] == str(talk)
    twice = {**body, "videos": [str(talk), str(talk.with_suffix(".mkv"))]}
    assert "same name" in client.post("/api/transcribe", json=twice).json()["detail"]

    save = {"path": str(folder / "talk_transcript.json"), "version": "", "names": {"1": "Ana"}}
    save["paragraphs"] = [[[0, 1, "Hello,", 1, 1]]]
    assert client.post("/api/transcript/save", json=save).status_code == 404  # not open
    look["transcript"] = job["outputs"][0]
    found = client.post("/api/transcript/open", json=look).json()
    assert found["paragraphs"] == [[[0, 1, "Hello.", 1, None]]] and found["exact"]
    save |= {"path": found["path"], "version": found["version"]}
    assert client.post("/api/transcript/save", json=save).status_code == 200
    assert "Ana**\n\nHello," in (folder / "talk_transcript.md").read_text(encoding="utf-8")
    assert client.post("/api/transcript/save", json=save).status_code == 400  # an old version
    save["paragraphs"] = [[[2, 1, " ", 1, 1]]]
    assert client.post("/api/transcript/save", json=save).status_code == 422


def test_archive_look_up_and_let_go(
    client: TestClient,
    talk: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pretend_speech: list[SpeechTools],
) -> None:
    gone: list[Path] = []
    monkeypatch.setattr("mediaforge.server.app.let_go", lambda done: gone.append(done.source))
    body = {"videos": [str(talk)], "archive_dir": str(tmp_path / "archive")}

    def ask(tool: str, **more: object) -> dict[str, Any]:
        (job,) = client.post(f"/api/{tool}", json={**body, **more}).json()
        return finish(client, job["id"])

    lookup = ask("lookup")
    assert (lookup["notes"], lookup["outputs"]) == (["It is not in the archive."], [])
    job = ask("archive", transcript=True)
    assert job["state"] == "done", job["error"]
    assert job["original"] == {"path": str(talk.resolve()), "size": talk.stat().st_size}
    for what, kind in (("picture", "image/jpeg"), ("summary", "video/mp4")):
        answer = client.get(f"/api/jobs/{job['id']}/{what}")
        assert answer.status_code == 200 and answer.headers["content-type"].startswith(kind)
    lookup = ask("lookup")
    assert "the same file" in lookup["notes"][0] and lookup["original"] is None
    assert client.post(f"/api/jobs/{lookup['id']}/let-go").status_code == 400

    assert client.post(f"/api/jobs/{job['id']}/let-go").status_code == 200
    assert gone == [talk.resolve()]
    assert client.post(f"/api/jobs/{job['id']}/let-go").status_code == 400  # only once
    assert client.post("/api/lookup", json={**body, "archive_dir": "here"}).status_code == 400


def test_a_file_that_a_job_needs_is_known(tmp_path: Path) -> None:
    jobs = Jobs()

    def wait(_: Report, cancel: Event) -> list[Path]:
        cancel.wait(10)
        raise Cancelled

    jobs.add("sheet", "video", wait, tmp_path / "v.mp4")
    assert jobs.needed((tmp_path / "v.mp4").resolve())
    assert not jobs.needed((tmp_path / "other.mp4").resolve())
    jobs.close()
    assert not jobs.needed((tmp_path / "v.mp4").resolve())


def test_preview_of_what_the_browser_cannot_show(client: TestClient, tmp_path: Path) -> None:
    old = tmp_path / "old.avi"
    samples.ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=25:d=2", "-c:v", "mpeg4", old)
    path = opened(client, old)["path"]
    assert client.get("/api/preview", params={"path": path}).status_code == 404
    job = client.post("/api/preview", json={"path": path}).json()
    assert client.post("/api/preview", json={"path": path}).json()["id"] == job["id"]
    made = finish(client, job["id"])
    picture = probe(Path(made["outputs"][0])).of_kind("video")[0]
    assert (picture.codec, picture.height) == ("h264", 480)
    assert client.get("/api/preview", params={"path": path}).status_code == 200


def test_jobs_run_in_turn_and_stop() -> None:
    jobs = Jobs()
    started = Event()

    def wait(_: Report, cancel: Event) -> list[Path]:
        started.set()
        cancel.wait(10)
        raise Cancelled

    first = jobs.add("mux", "first", wait)
    second = jobs.add("mux", "second", wait)
    assert started.wait(5)
    jobs.cancel(second.id)
    assert (first.state, second.state) == ("working", "cancelled")
    jobs.close()
    assert first.state == "cancelled"
    jobs.forget_ended()
    assert jobs.all() == []
    with pytest.raises(MediaError):
        jobs.cancel(first.id)


def test_dropped_files_are_found_by_what_the_browser_knows(tmp_path: Path) -> None:
    near, deep = tmp_path / "near", tmp_path / "home" / "a" / "b"
    skipped = tmp_path / "home" / "AppData"
    for folder in (near, deep, skipped):
        folder.mkdir(parents=True)
        (folder / "talk.mp4").write_bytes(b"12345")
    changed = (deep / "talk.mp4").stat().st_mtime
    home = tmp_path / "home"
    assert dropped.find("talk.mp4", 5, changed, [near], home) == [near / "talk.mp4"]
    assert dropped.find("talk.mp4", 5, changed, [], home) == [deep / "talk.mp4"]
    assert dropped.find("talk.mp4", 6, changed, [near], home) == []
    assert dropped.find("talk.mp4", 5, changed - 60, [near], home) == []
    assert dropped.find("../near/talk.mp4", 5, changed, [home], home) == []


def test_written_cuts_are_read_back(tmp_path: Path) -> None:
    cuts = CutList(
        input=tmp_path / "talk: año.mkv",
        breakpoints=[41.367, 3723.5],
        exact=True,
        output_dir=tmp_path / "parts",
    )
    write_cuts(cuts, tmp_path / "cuts.yaml")
    assert read_cuts(tmp_path / "cuts.yaml") == cuts
    assert "input: 'talk: año.mkv'" in (tmp_path / "cuts.yaml").read_text(encoding="utf-8")


def test_a_missing_file_cannot_be_shown(tmp_path: Path) -> None:
    with pytest.raises(MediaError):
        picker.reveal(tmp_path / "gone.mp4")


def test_folders_inside_and_what_a_sheet_lacks(client: TestClient, tmp_path: Path) -> None:
    whole, cut = tmp_path / "whole.mkv", tmp_path / "in" / "deeper" / "cut.mkv"
    source = ["-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=20"]
    samples.ffmpeg(*source, "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", whole)
    cut.parent.mkdir(parents=True)
    cut.write_bytes(whole.read_bytes()[: whole.stat().st_size // 2])
    paths = [str(tmp_path / "in")]
    assert client.post("/api/videos", json={"paths": paths}).status_code == 400
    found = client.post("/api/videos", json={"paths": paths, "deep": True}).json()
    assert [Path(path).name for path in found] == ["cut.mkv"]
    [job] = client.post("/api/sheet", json={"videos": found}).json()
    done = finish(client, job["id"])
    assert done["state"] == "done"
    assert "pictures are missing" in done["warnings"][0]


def test_models_are_downloaded_and_removed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = downloads.ModelFile("a.onnx", 5, hashlib.sha256(b"right").hexdigest())
    model = downloads.Model("text", "someone/text", (file,))
    other = downloads.Model("other", "someone/other", (file,))
    monkeypatch.setattr(models, "FOR_TEXT", {"parakeet": model, "cohere": other})
    monkeypatch.setattr(models, "FOR_ANY", ())
    monkeypatch.setattr(models, "FOR_SPEAKERS", ())
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path / "models"))
    ready = Event()

    def answer(url: str, timeout: float) -> io.BytesIO:
        assert ready.wait(10)
        return io.BytesIO(b"right")

    monkeypatch.setattr(downloads.urllib.request, "urlopen", answer)
    before = client.get("/api/defaults").json()["models"]
    assert before["cohere"] == {"to_download": 5, "to_download_speakers": 5, "size": 0}
    job = client.post("/api/models/download", json={}).json()
    assert job["title"] == "Parakeet"
    refused = client.post("/api/models/remove", json={})
    assert refused.status_code == 400 and "Wait" in refused.json()["detail"]
    ready.set()
    assert finish(client, job["id"])["state"] == "done"
    assert client.get("/api/defaults").json()["models_size"] == 5
    finish(client, client.post("/api/models/download", json={"model": "cohere"}).json()["id"])
    assert client.get("/api/defaults").json()["models_size"] == 10
    one = client.post("/api/models/remove", json={"model": "cohere"})
    assert one.json() == {"size": 5, "freed": 5}
    assert client.get("/api/defaults").json()["models"]["parakeet"]["size"] == 5
    assert client.post("/api/models/remove", json={}).json() == {"size": 5, "freed": 5}
    assert client.get("/api/defaults").json()["models_size"] == 0


def draw(path: Path, **options: Any) -> Path:
    image = Image.new("RGB", (120, 80), (20, 40, 220))
    image.paste((200, 30, 30), (30, 20, 90, 60))
    image.save(path, **options)
    return path


def test_a_picture_is_shown_and_cut_out(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Pretend:
        name = "Pretend"
        notes: list[str]

        def __init__(self) -> None:
            self.notes = ["Said once."]

        def mask(self, picture: Image.Image, report: Any) -> Any:
            return (np.asarray(picture.resize((SIDE, SIDE)))[..., 0] > 110).astype(np.float32)

    engine = Pretend()
    asked: list[bool] = []

    def load(self: CutoutTools, report: Any, cancel: Any = None) -> Pretend:
        asked.append(self.graphics)
        return engine

    monkeypatch.setattr(CutoutTools, "load", load)
    turned = Image.Exif()
    turned[0x0112] = 6
    photo = draw(tmp_path / "photo.tif", exif=turned)
    assert client.get("/api/still", params={"path": str(photo)}).status_code == 404
    found = opened(client, photo)
    assert found["still"] and not found["sounds"]
    assert (found["picture"]["width"], found["picture"]["height"]) == (80, 120)
    shown = client.get("/api/still", params={"path": found["path"]})
    assert shown.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(shown.content)).size == (80, 120)

    body = {"pictures": [str(photo)], "processor": True}
    [job] = client.post("/api/cutout", json=body).json()
    done = finish(client, job["id"])
    assert (done["state"], done["notes"], asked) == ("done", ["Said once."], [False])
    assert done["outputs"] == [str(tmp_path / "photo_cutout_rmbg.png")]
    assert done["cutout"] == {"model": "rmbg", "drawn": False}
    result = client.get(f"/api/jobs/{job['id']}/cutout")
    assert "photo_cutout_rmbg.png" in result.headers["content-disposition"]
    assert Image.open(io.BytesIO(result.content)).mode == "RGBA"

    [light] = client.post("/api/cutout", json={**body, "format": "webp"}).json()
    assert finish(client, light["id"])["outputs"] == [str(tmp_path / "photo_cutout_rmbg.webp")]
    result = client.get(f"/api/jobs/{light['id']}/cutout")
    assert result.headers["content-type"] == "image/webp"

    [again] = client.post("/api/cutout", json=body).json()
    assert finish(client, again["id"])["outputs"] == [str(tmp_path / "photo_cutout_rmbg_2.png")]
    drawn = {**body, "outlines": [[[0, 0], [1, 0], [1, 0.5], [0, 0.5]]]}
    [half] = client.post("/api/cutout", json=drawn).json()
    done = finish(client, half["id"])
    assert done["cutout"] == {"model": "rmbg", "drawn": True}
    bottom = Image.open(done["outputs"][0]).getchannel("A").crop((0, 62, 80, 120))
    assert bottom.getextrema() == (0, 0)
    wrong = {**body, "outlines": [[[0, 0], [2, 0], [1, 1]]]}
    assert client.post("/api/cutout", json=wrong).status_code == 422
    twin = draw(tmp_path / "photo.jpg")
    several = client.post("/api/cutout", json={**drawn, "pictures": [str(photo), str(twin)]})
    assert several.status_code == 400 and "one picture" in several.json()["detail"]
    both = {"pictures": [str(photo), str(twin)], "overwrite": True}
    refused = client.post("/api/cutout", json=both)
    assert refused.status_code == 400 and "same name" in refused.json()["detail"]
    inside = client.post("/api/videos", json={"paths": [str(tmp_path)], "kind": "pictures"})
    assert [Path(path).name for path in inside.json()] == ["photo.jpg", "photo.tif"]


def test_a_transparent_picture_is_shown_as_it_is(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "logo.png"
    Image.new("RGBA", (40, 40), (200, 30, 30, 100)).save(path)
    shown = client.get("/api/still", params={"path": opened(client, path)["path"]})
    assert shown.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(shown.content)).getpixel((5, 5)) == (200, 30, 30, 100)
    (tmp_path / "bad.jpg").write_bytes(b"no")
    bad = client.post("/api/open", json={"path": str(tmp_path / "bad.jpg")})
    assert bad.status_code == 400 and "cannot be read" in bad.json()["detail"]


def test_a_cutout_model_is_downloaded_and_removed_by_itself(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = downloads.ModelFile("a.onnx", 5, hashlib.sha256(b"right").hexdigest())
    speech = downloads.Model("text", "someone/text", (file,))
    both = {
        name: downloads.Model(name, f"someone/{name}", (file,)) for name in ("birefnet", "rmbg")
    }
    monkeypatch.setattr(models, "FOR_TEXT", {"parakeet": speech})
    monkeypatch.setattr(cutout_models, "FOR_CUTOUT", both)
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path / "models"))
    ready = Event()

    def answer(url: str, timeout: float) -> io.BytesIO:
        assert ready.wait(10)
        return io.BytesIO(b"right")

    monkeypatch.setattr(downloads.urllib.request, "urlopen", answer)
    before = client.get("/api/defaults").json()["cutout_models"]
    assert before["rmbg"]["to_download"] == 5 and "non-commercial" in before["rmbg"]["licence"]
    assert not before["birefnet"]["licence"]
    job = client.post("/api/models/download", json={"model": "rmbg"}).json()
    assert job["title"] == "RMBG 1.4"
    refused = client.post("/api/models/remove", json={"model": "rmbg"})
    assert refused.status_code == 400 and "Wait" in refused.json()["detail"]
    ready.set()
    assert finish(client, job["id"])["notes"] == ["RMBG 1.4 is ready."]
    for name in ("birefnet", "parakeet"):
        finish(client, client.post("/api/models/download", json={"model": name}).json()["id"])
    gone = client.post("/api/models/remove", json={"model": "rmbg"})
    assert gone.json() == {"size": 5, "freed": 5}
    after = client.get("/api/defaults").json()
    assert (after["cutout_models"]["rmbg"]["size"], after["models_size"]) == (0, 5)
    assert after["cutout_models"]["birefnet"]["size"] == 5


class PretendSeparator:
    """Half of the sound is the voice."""

    name = "Pretend"
    parts = ("vocals", "other")
    length = SONG_RATE

    def separate(self, piece: Sound) -> Sound:
        return np.stack([piece, piece]) * np.float32(0.5)


def test_a_song_is_separated_by_instrument(
    client: TestClient, talk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Band(PretendSeparator):
        parts = ("drums", "bass", "other", "vocals", "guitar", "piano")

        def separate(self, piece: Sound) -> Sound:
            return np.stack([piece] * 6) / np.float32(6)

    monkeypatch.setattr(StemTools, "load", lambda *_: Band())
    body = {"songs": [str(talk)], "parts": "instruments", "format": "flac"}
    [job] = client.post("/api/stems", json=body).json()
    done = finish(client, job["id"])
    assert done["state"] == "done", done["error"]
    names = [Path(file).stem for file in done["outputs"]]
    assert names == [
        f"talk_{part}"
        for part in ("vocals", "instrumental", "drums", "bass", "guitar", "piano", "other")
    ]
    # The voice and the music are shared, so the other way needs an answer too.
    [found] = client.post("/api/stems/found", json={**body, "parts": "voice"}).json()
    assert found["number"] == 2 and [one["parts"] for one in found["results"]] == ["instruments"]
    client.post("/api/open", json={"path": str(talk)})
    drawn = client.post("/api/stems/waves", json={"song": str(talk), "files": done["outputs"]})
    assert len(drawn.json()["sounds"]) == 8

    unsung = client.post("/api/stems", json={**body, "parts": "no-voice", "overwrite": True})
    made = finish(client, unsung.json()[0]["id"])
    assert made["outputs"][0].endswith("talk_rest.flac") and not made["warnings"]
    [found] = client.post("/api/stems/found", json=body).json()
    assert {one["parts"] for one in found["results"]} == {"instruments", "no-voice"}

    asked = {"song": str(talk), "files": done["outputs"], "volumes": {"vocals": 0, "drums": 0.5}}
    mixed = finish(client, client.post("/api/remix", json=asked).json()["id"])
    assert mixed["state"] == "done", mixed["error"]
    assert mixed["tool"] == "remix" and mixed["source"] == str(talk)
    assert mixed["outputs"] == [str(talk.parent / "talk_mix.wav")] and not mixed["warnings"]
    # Only the parts of that song are read, and the song has to be open.
    wrong = {**asked, "files": [str(talk)]}
    assert client.post("/api/remix", json=wrong).status_code == 404
    assert client.post("/api/remix", json={**asked, "volumes": {"drums": 3}}).status_code == 422
    other = {**asked, "song": str(talk.parent / "other.mp4")}
    assert client.post("/api/remix", json=other).status_code == 404


def test_a_song_is_separated_and_heard(
    client: TestClient, talk: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(StemTools, "load", lambda *_: PretendSeparator())
    body = {"songs": [str(talk)], "format": "flac"}
    [job] = client.post("/api/stems", json=body).json()
    done = finish(client, job["id"])
    assert done["state"] == "done", done["error"]
    names = ["talk_vocals.flac", "talk_instrumental.flac"]
    assert done["outputs"] == [str(tmp_path / name) for name in names]
    assert "together they make the song" in done["checked"] and not done["warnings"]

    client.post("/api/open", json={"path": str(talk)})
    [found] = client.post("/api/stems/found", json=body).json()
    assert found["number"] == 2 and found["results"][0]["files"] == done["outputs"]
    asked = {"song": str(talk), "files": done["outputs"]}
    drawn = client.post("/api/stems/waves", json=asked).json()
    song, voice, music = (np.array(one) for one in drawn["sounds"])
    assert drawn["stream"] == 1 and len(song) == len(voice) == len(music) and song.max() > 0.01
    assert np.allclose(voice, song / 2, atol=0.01) and np.allclose(music, song / 2, atol=0.01)
    # Only the results of that song are drawn.
    wrong = {**asked, "files": [str(talk), str(talk)]}
    assert client.post("/api/stems/waves", json=wrong).status_code == 404

    [both] = client.post("/api/stems", json={**body, "keep": True}).json()
    assert finish(client, both["id"])["outputs"][0].endswith("talk_vocals_2.flac")
    [found] = client.post("/api/stems/found", json=body).json()
    assert [one["number"] for one in found["results"]] == [2, 1] and found["number"] == 3
    [again] = client.post("/api/stems", json=body).json()
    assert "Replace existing results" in finish(client, again["id"])["error"]
    twin = shutil.copy(talk, tmp_path / "talk.mkv")
    both = {**body, "songs": [str(talk), str(twin)], "overwrite": True}
    assert "same name" in client.post("/api/stems", json=both).json()["detail"]
    asked = {"paths": [str(tmp_path)], "kind": "songs"}
    assert len(client.post("/api/videos", json=asked).json()) == 2


def test_the_model_for_songs_is_downloaded_and_removed(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = downloads.ModelFile("a.onnx", 5, hashlib.sha256(b"right").hexdigest())
    model = downloads.Model("songs", "someone/songs", (file,))
    monkeypatch.setitem(stem_models.FOR_STEMS, "demucs", model)
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path / "models"))
    monkeypatch.setattr(downloads.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"right"))
    before = client.get("/api/defaults").json()["stem_models"]["demucs"]
    assert before["to_download"] == 5 and "no license" in before["licence"]
    job = client.post("/api/models/download", json={"model": "demucs"}).json()
    assert finish(client, job["id"])["notes"] == ["HTDemucs 6s is ready."]
    gone = client.post("/api/models/remove", json={"model": "demucs"})
    assert gone.json() == {"size": 5, "freed": 5}


class PretendVoice:
    """A tone for each letter that is not a space."""

    rate = 8000

    def say(self, paragraph: str) -> Iterator[tuple[Sound, float]]:
        time = np.arange(len(paragraph.split()) * self.rate // 3) / self.rate
        yield (0.5 * np.sin(time * 2764)).astype(np.float32), 1.0


@pytest.fixture
def voice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(VoiceTools, "load", lambda *_: PretendVoice())
    monkeypatch.setattr("mediaforge.server.app.speech_folder", lambda: tmp_path / "speech")
    return tmp_path / "speech"


def test_a_text_is_read_aloud_and_heard_on_the_page(client: TestClient, voice: Path) -> None:
    body = {"text": "Son 3 palabras.\n\nY un secreto."}
    plan = client.post("/api/speak/plan", json=body).json()
    assert plan["said"] == ["Son tres palabras.", "Y un secreto."] and plan["words"] == 6
    assert plan["seconds"] > 1 and not plan["long"]
    both = [client.post("/api/speak", json=body).json()["id"] for _ in range(2)]
    first, job = (finish(client, one) for one in both)  # the second does not replace the first
    assert job["state"] == "done", job["error"]
    names = [Path(one["outputs"][0]).name for one in (first, job)]
    assert names == ["speech_piper.wav", "speech_piper_2.wav"]
    assert (job["title"], job["speech"]["model"], job["source"]) == ("Text", "piper", None)
    assert "secreto" not in str(job)
    heard = client.get(f"/api/jobs/{job['id']}/speech", headers={"Range": "bytes=0-3"})
    assert (heard.status_code, heard.content) == (206, b"RIFF")
    job = finish(client, client.post("/api/speak", json={**body, "overwrite": True}).json()["id"])
    assert Path(job["outputs"][0]).name == names[0] and len(list(voice.iterdir())) == 2


def test_a_speech_is_made_smaller_without_making_it_again(client: TestClient, voice: Path) -> None:
    def post(path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return finish(client, client.post(path, json=body).json()["id"])

    first = post("/api/speak", {"text": "Son tres palabras."})
    copies = [post(f"/api/jobs/{first['id']}/m4a") for _ in range(2)]
    names = [Path(one["outputs"][0]).name for one in copies]
    assert names == ["speech_piper.m4a", "speech_piper_2.m4a"]
    assert copies[0]["tool"] == "speak" and "as long as" in copies[0]["checked"]
    assert copies[0]["speech"] == first["speech"]
    assert Path(first["outputs"][0]).is_file()
    again = client.post(f"/api/jobs/{copies[0]['id']}/m4a")
    assert again.status_code == 400 and "WAV" in again.json()["detail"]
    Path(first["outputs"][0]).unlink()
    gone = client.post(f"/api/jobs/{first['id']}/m4a")
    assert gone.status_code == 400 and "no longer" in gone.json()["detail"]


def test_a_text_file_is_opened_and_never_changed(
    client: TestClient, voice: Path, tmp_path: Path
) -> None:
    file = tmp_path / "notes.md"
    file.write_text("# Hola\n\nEs **importante**.", encoding="utf-8")
    opened = client.post("/api/text/open", json={"path": f'"{file}"'}).json()
    assert opened["name"] == "notes.md" and opened["text"] == "Hola\n\nEs importante."
    assert str(file) in client.get("/api/recent").json()
    body = {"text": "Otra cosa.", "file": str(file), "format": "m4a", "model": "kokoro"}
    body["voice"] = "woman"
    job = finish(client, client.post("/api/speak", json=body).json()["id"])
    assert job["outputs"] == [str(tmp_path / "notes_speech_kokoro_woman.m4a")], job["error"]
    assert job["speech"] == {"model": "kokoro", "voice": "woman"}
    assert file.read_text(encoding="utf-8").startswith("# Hola") and not voice.exists()
    for path in ("notes.md", str(tmp_path / "none.txt")):
        assert client.post("/api/text/open", json={"path": path}).status_code == 400


def test_what_cannot_be_read_aloud_is_refused_at_once(
    client: TestClient, voice: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.post("/api/speak/plan", json={"text": " "}).json()["seconds"] == 0
    refused = client.post("/api/speak", json={"text": " "})
    assert refused.status_code == 400 and "empty" in refused.json()["detail"]
    monkeypatch.setattr("mediaforge.speak.tools.find_spec", lambda _: None)
    refused = client.post("/api/speak", json={"text": "Hola."})
    assert refused.status_code == 400 and "not installed" in refused.json()["detail"]
    assert client.get("/api/defaults").json()["can_speak"] is False
    assert client.get("/api/jobs").json() == [] and not voice.exists()


def test_a_long_text_is_said_to_be_long_and_can_be_read(client: TestClient, voice: Path) -> None:
    body = {"text": "palabra " * 500}
    plan = client.post("/api/speak/plan", json=body).json()
    assert plan["long"] and plan["work"]["piper"] < plan["work"]["kokoro"]
    assert finish(client, client.post("/api/speak", json=body).json()["id"])["state"] == "done"


def test_the_speech_is_listened_to_if_asked(
    client: TestClient, voice: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("mediaforge.server.app.hear", lambda *_: "hola")
    body = {"text": "Hola, aquí faltan bastantes palabras.", "listen": True}
    job = finish(client, client.post("/api/speak", json=body).json()["id"])
    assert any("not heard" in warning for warning in job["warnings"])
    assert any("faltan bastantes palabras" in note for note in job["notes"])


TURNS = [
    {"voice": "man", "text": "Son 3 palabras."},
    {"voice": "woman", "text": "  "},
    {"voice": "woman", "text": "Y un secreto."},
]


def test_a_conversation_is_made_and_only_what_changed_is_said_again(
    client: TestClient, voice: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    real = PretendVoice.say
    monkeypatch.setattr(PretendVoice, "say", lambda self, one: said.append(one) or real(self, one))
    monkeypatch.setattr(VoiceTools, "to_download", lambda _: 0)
    plan = client.post("/api/dialogue/plan", json={"turns": TURNS, "pause": 1}).json()
    assert plan["said"] == ["Son tres palabras.", "Y un secreto."] and plan["words"] == 6
    heard = client.post("/api/dialogue/turn", json=TURNS[0])
    assert heard.status_code == 200 and heard.content[:4] == b"RIFF"
    assert said == ["Son tres palabras."]

    def make(**more: object) -> dict[str, Any]:
        body = {"turns": TURNS, **more}
        return finish(client, client.post("/api/dialogue", json=body).json()["id"])

    job = make()
    assert job["state"] == "done", job["error"]
    assert said == ["Son tres palabras.", "Y un secreto."]
    assert Path(job["outputs"][0]).name == "dialogue_piper.wav"
    assert (job["tool"], job["title"]) == ("dialogue", "Conversation")
    assert job["speech"] == {"model": "piper", "voice": None} and "secreto" not in str(job)
    assert Path(make(pause=0)["outputs"][0]).name == "dialogue_piper_2.wav" and len(said) == 2
    assert client.get(f"/api/jobs/{job['id']}/speech").content[:4] == b"RIFF"
    make(model="kokoro")
    assert len(said) == 4


def test_a_conversation_that_cannot_be_made_is_refused(client: TestClient, voice: Path) -> None:
    for body in ({"turns": []}, {"turns": [TURNS[1]]}):
        assert client.post("/api/dialogue", json=body).status_code == 400
    assert client.post("/api/dialogue", json={"turns": TURNS, "pause": 9}).status_code == 422
    alone = client.post("/api/dialogue/turn", json=TURNS[0])
    assert alone.status_code == 400 and "Download it first" in alone.json()["detail"]
    assert not voice.exists()


def test_a_pasted_script_becomes_turns(client: TestClient) -> None:
    text = "=== Luis ===\nHola: pan.\n=== Ana ===\nVale."
    assert client.post("/api/dialogue/script", json={"text": text}).json() == {
        "turns": [{"voice": "man", "text": "Hola: pan."}, {"voice": "woman", "text": "Vale."}],
        "speakers": {"Luis": "man", "Ana": "woman"},
    }
    wrong = client.post("/api/dialogue/script", json={"text": "Hola."})
    assert wrong.status_code == 400 and "who starts" in wrong.json()["detail"]


def test_the_pronunciations_are_changed_from_the_page(client: TestClient, voice: Path) -> None:
    assert client.get("/api/pronunciations").json() == {"text": ""}
    text = "# Mine\nOTI = oficina de tecnología\n"
    assert client.post("/api/pronunciations", json={"text": text}).status_code == 200
    plan = client.post("/api/speak/plan", json={"text": "La OTI"}).json()
    assert plan["said"] == ["La oficina de tecnología."]
    wrong = client.post("/api/pronunciations", json={"text": text + "without equals"})
    assert wrong.status_code == 400 and "Line 3" in wrong.json()["detail"]
    assert pronunciations_file().read_text(encoding="utf-8") == text


def test_a_voice_is_removed_by_itself(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIAFORGE_MODELS", str(tmp_path))
    small = downloads.Model("piper", "", (downloads.ModelFile("a.onnx", 3, ""),))
    other = downloads.Model("other", "", small.files)
    monkeypatch.setitem(voice_models.FOR_SPEECH, "piper", {"man": small, "woman": other})
    (tmp_path / "piper").mkdir()
    (tmp_path / "piper" / "a.onnx").write_bytes(b"abc")
    assert client.get("/api/defaults").json()["voices"]["piper"] == {
        "man": {"to_download": 0, "size": 3},
        "woman": {"to_download": 3, "size": 0},
    }
    gone = client.post("/api/models/remove", json={"model": "piper"})
    assert gone.json() == {"size": 3, "freed": 3} and not (tmp_path / "piper").exists()


def test_the_usual_folder_for_speech_is_in_the_user_folder() -> None:
    assert Path.home() in speaking.speech_folder().parents


def test_closed_connection_is_a_short_note(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    class Transport:
        def _call_connection_lost(self, error: Exception) -> None:
            raise error

    async def fail(*errors: Exception) -> None:
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(ClosedConnections())
        for error in errors:
            loop.call_soon(Transport()._call_connection_lost, error)
        await asyncio.sleep(0)

    asyncio.run(fail(ConnectionResetError(10054, "reset"), ConnectionResetError(10054, "reset")))
    assert capsys.readouterr().err.count("the browser closed a connection early") == 1
    assert not caplog.records

    asyncio.run(fail(ValueError("a real mistake")))
    assert "a real mistake" in caplog.text
