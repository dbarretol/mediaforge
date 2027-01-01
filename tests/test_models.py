"""The inventory of the models, and the check that they are still there, with a pretend server."""

import hashlib
import json
import re
import threading
from collections.abc import Iterator
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from typer.testing import CliRunner

from mediaforge import availability, cli, downloads, inventory
from mediaforge.cutout import models as cutout_models
from mediaforge.downloads import Model, ModelFile
from mediaforge.speak import models as voice_models
from mediaforge.stems import models as stem_models
from mediaforge.transcribe import models as speech_models

BIG = 5_000_000
SHA = "a" * 64


def test_the_inventory_has_exactly_what_the_tools_use() -> None:
    used = (
        *speech_models.every(),
        *cutout_models.every(),
        *voice_models.every(),
        *stem_models.every(),
    )
    assert sorted(one.folder for one in used) == sorted(one.folder for one in inventory.every())
    assert set(used) == set(inventory.every())


def test_every_model_is_pinned_and_explained() -> None:
    entries = inventory.tomllib.loads(inventory.FILE.read_text(encoding="utf-8"))["model"]
    for entry in entries:
        assert re.fullmatch(r"[0-9a-f]{40}", entry["revision"]), entry["title"]
        assert entry["page"].startswith("https://") and entry["license"] and entry["use"]
        assert entry["tool"] in ("transcribe", "cutout", "speak", "stems")
        names = [one["path"].rpartition("/")[2] for one in entry["file"]]
        assert len(set(names)) == len(names), "two files would have the same name here"
        for one in entry["file"]:
            assert one["size"] > 0 and re.fullmatch(r"[0-9a-f]{64}", one["sha256"])


class Pretend(BaseHTTPRequestHandler):
    """Like Hugging Face: it says what a big file is, and sends to another address for it."""

    def do_GET(self) -> None:
        name = self.path.rpartition("/")[2]
        if name == "stored":
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-0/{BIG}")
            self._end(b"x")
        elif name in ("big", "other", "lost-store", "no-sha"):
            self.send_response(302)
            self.send_header("Location", "/nowhere" if name == "lost-store" else "/stored")
            if name != "no-sha":
                self.send_header("X-Linked-ETag", f'"{SHA if name != "other" else "b" * 64}"')
            self._end(b"")
        elif name == "small":
            self.send_response(200)
            self._end(b"right")
        else:
            self.send_response(503 if name == "busy" else 401 if name == "private" else 404)
            self._end(b"")

    def _end(self, body: bytes) -> None:
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    with ThreadingHTTPServer(("127.0.0.1", 0), Pretend) as running:
        threading.Thread(target=running.serve_forever, daemon=True).start()
        root = f"http://127.0.0.1:{running.server_port}"
        monkeypatch.setattr(availability, "address", lambda _, file: f"{root}/{file.path}")
        yield
        running.shutdown()


def big(name: str) -> Model:
    return Model(name, "", (ModelFile(name, BIG, SHA),), name)


@pytest.mark.usefixtures("server")
def test_each_answer_is_told_apart() -> None:
    small = ModelFile("small", 5, hashlib.sha256(b"right").hexdigest())
    models = (
        big("big"),
        Model("small", "", (small,)),
        big("other"),
        big("private"),
        big("missing"),
        big("lost-store"),
        big("busy"),
        big("no-sha"),
        Model("half", "", (small, ModelFile("missing", 5, SHA))),
        Model("edited", "", (ModelFile("small", 5, SHA),)),
    )
    states = [answer.state for answer in availability.check(models)]
    assert states == [
        *("there", "there", "changed", "gone", "gone"),
        *("gone", "unknown", "unknown", "gone", "changed"),
    ]


def test_without_a_network_nothing_is_taken_for_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(availability, "address", lambda *_: "http://127.0.0.1:1/none")
    answers = availability.check((big("big"),))
    assert answers[0].state == "unknown"
    availability.remember((big("big"),), answers)
    assert availability.last_check() is None


@pytest.mark.usefixtures("server")
def test_a_lost_model_is_said_and_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = Model("rmbg-1.4", "", (ModelFile("missing", 3, SHA),))
    monkeypatch.setattr(inventory, "every", lambda: (big("big"), kept))
    monkeypatch.setitem(cutout_models.FOR_CUTOUT, "rmbg", kept)
    folder = downloads.models_folder() / kept.folder
    folder.mkdir(parents=True)
    (folder / "missing").write_bytes(b"abc")

    assert "mediaforge models check" in run("models").output
    result = run("models", "check")
    assert result.exit_code == 1
    assert "CANNOT BE DOWNLOADED" in result.output and "do not delete it" in result.output
    assert "Do not delete it" in run("models").output
    asked = CliRunner().invoke(cli.app, ["models", "remove", "--model", "rmbg"], input="n\n")
    assert "could not be downloaded any more" in asked.output
    assert (folder / "missing").exists()


@pytest.mark.usefixtures("server")
def test_all_there_and_an_old_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inventory, "every", lambda: (big("big"),))
    result = run("models", "check")
    assert result.exit_code == 0 and "All 1 can still be downloaded" in result.output
    assert "a while ago" not in run("models").output
    old = date.today() - timedelta(days=availability.OFTEN)
    record = downloads.models_folder().parent / "models-check.json"
    record.write_text(json.dumps({"day": old.isoformat(), "lost": []}), encoding="utf-8")
    assert "a while ago" in run("models").output
    record.write_text("damaged", encoding="utf-8")
    assert availability.last_check() is None


def run(*args: str):
    return CliRunner().invoke(cli.app, list(args))
