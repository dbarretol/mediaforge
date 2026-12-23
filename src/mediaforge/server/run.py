"""Start the server and open the browser (``mediaforge ui``)."""

import json
import socket
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from types import FrameType
from urllib.parse import quote

import uvicorn

from mediaforge.errors import MediaError
from mediaforge.server.app import APP_ID, DIST, Workspace, create_app
from mediaforge.server.recent import Recent, default_file

HOST = "127.0.0.1"
DEFAULT_PORT = 8040


def serve(video: Path | None, *, port: int = DEFAULT_PORT, browser: bool = True) -> None:
    """Serve until Ctrl+C. If it is already running on that port, only open the browser."""
    url = address(port, video)
    if not _is_free(port):
        if not _is_running(port):
            raise MediaError(f"Port {port} is used by another program: choose one with --port.")
        print(f"mediaforge is already running: {url}")
        if browser:
            webbrowser.open(url)
        return
    if not (DIST / "index.html").is_file():
        raise MediaError("The interface is not built: use `uv run python scripts/start.py`.")
    with Workspace(Recent(default_file())) as workspace:
        server = make_server(workspace, port)
        if browser:
            threading.Thread(target=_open_when_ready, args=(server, url), daemon=True).start()
        print(f"mediaforge is at {url}  (Ctrl+C to stop)", flush=True)
        server.run()


def address(port: int, video: Path | None = None) -> str:
    query = f"?open={quote(str(video.resolve()), safe='')}" if video else ""
    return f"http://{HOST}:{port}/{query}"


def make_server(workspace: Workspace, port: int) -> uvicorn.Server:
    class Server(uvicorn.Server):
        def handle_exit(self, sig: int, frame: FrameType | None) -> None:
            workspace.jobs.cancel_all()
            super().handle_exit(sig, frame)

    config = uvicorn.Config(
        create_app(workspace),
        host=HOST,
        port=port,
        log_level="warning",
        timeout_graceful_shutdown=3,
    )
    return Server(config)


def _is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


def _is_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"{address(port)}api/health", timeout=2) as response:
            body = json.load(response)
    except (OSError, ValueError):
        return False
    return isinstance(body, dict) and body.get("app") == APP_ID


def _open_when_ready(server: uvicorn.Server, url: str) -> None:
    for _ in range(200):
        if server.started:
            webbrowser.open(url)
            return
        time.sleep(0.05)
