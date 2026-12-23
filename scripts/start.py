"""Start the web interface from a checkout of the repository (``mediaforge.cmd`` runs it).

1. Builds the interface with npm when ``src/mediaforge/server/dist`` is missing or older than
   ``frontend/``: a hash of the frontend's sources is kept in ``dist/.source-hash``.
   Node is needed only then; without it, an existing build is used as it is.
2. Runs ``mediaforge ui`` with the arguments given (a video, ``--port N``, ``--no-browser``). If
   it is already running, that only opens the browser on it.

With ``--dev``, to work on the interface: the server and Vite run together, and the browser opens
on Vite, which shows each change to ``frontend/`` at once. Ctrl+C stops both.

With ``MEDIAFORGE_PAUSE=1`` (set by ``mediaforge.cmd``), a failure waits for Enter, so that
the window does not close before the message can be read.

Examples:
    uv run python scripts/start.py
    uv run python scripts/start.py --port 8800 --no-browser
    uv run python scripts/start.py --dev talk.mkv
"""

from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
DIST = ROOT / "src" / "mediaforge" / "server" / "dist"
STAMP = DIST / ".source-hash"
#: What the build depends on, besides ``src/`` and ``public/``.
FRONTEND_FILES = (
    "index.html",
    "package.json",
    "package-lock.json",
    "svelte.config.js",
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "vite.config.ts",
)


VITE_PORT = 5213  # as in frontend/vite.config.ts
VITE_WAIT = 30  # seconds for Vite to start

#: Exit codes of a server stopped with Ctrl+C: no reason to keep the window open.
STOPPED = (0, 130, 0xC000013A)  # the last one is STATUS_CONTROL_C_EXIT on Windows


class StartError(Exception):
    """The interface cannot start; the message says what to do."""


def source_hash(frontend: Path = FRONTEND) -> str:
    """A hash of the files the interface is built from (tests excluded)."""
    files = [frontend / name for name in FRONTEND_FILES]
    for folder in ("src", "public"):
        files += (p for p in (frontend / folder).rglob("*") if p.is_file())
    digest = hashlib.sha256()
    for path in sorted(f for f in files if f.is_file() and not f.name.endswith(".test.ts")):
        digest.update(path.relative_to(frontend).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def build_is_current(dist: Path = DIST, frontend: Path = FRONTEND) -> bool:
    stamp = dist / STAMP.name
    if not (dist / "index.html").is_file() or not stamp.is_file():
        return False
    return stamp.read_text(encoding="ascii").strip() == source_hash(frontend)


def build(say: Callable[[str], None] = print) -> None:
    """Build the interface if it is missing or out of date.

    Raises:
        StartError: If it must be built and cannot be.
    """
    if build_is_current():
        return
    npm = shutil.which("npm")
    built = (DIST / "index.html").is_file()
    if npm is None:
        if built:
            say("Node.js is not installed: using the interface as it was last built.")
            return
        raise StartError(
            "The interface has not been built, and building it needs Node.js (https://nodejs.org)."
        )
    if not (FRONTEND / "node_modules").is_dir():
        say("Installing the interface's dependencies (once)...")
        _npm(npm, "ci")
    say("Building the interface...")
    _npm(npm, "run", "build")
    STAMP.write_text(source_hash() + "\n", encoding="ascii")


def _npm(npm: str, *args: str) -> None:
    result = subprocess.run([npm, *args], cwd=FRONTEND, check=False)
    if result.returncode != 0:
        raise StartError(f"'npm {' '.join(args)}' failed (exit code {result.returncode}).")


def main(argv: list[str]) -> int:
    if "--dev" in argv:
        return develop([a for a in argv if a != "--dev"])
    try:
        build()
    except StartError as exc:
        print(f"Cannot start mediaforge: {exc}", file=sys.stderr)
        return 1
    child = subprocess.Popen([sys.executable, "-m", "mediaforge", "ui", *argv], cwd=ROOT)
    while True:
        try:
            return child.wait()
        except KeyboardInterrupt:
            continue  # the server got Ctrl+C too, and is stopping


def develop(argv: list[str]) -> int:
    """The server, and Vite in front of it. The interface is built only if it never was: the
    server needs it to start, but Vite shows the sources."""
    npm = shutil.which("npm")
    if npm is None:
        print("Cannot start: working on the interface needs Node.js.", file=sys.stderr)
        return 1
    try:
        if not (FRONTEND / "node_modules").is_dir():
            print("Installing the interface's dependencies (once)...")
            _npm(npm, "ci")
        if not (DIST / "index.html").is_file():
            build()
    except StartError as exc:
        print(f"Cannot start mediaforge: {exc}", file=sys.stderr)
        return 1
    port, video, browser = _options(argv)
    env = {**os.environ, "MEDIAFORGE_BACKEND": f"http://127.0.0.1:{port}"}
    server = subprocess.Popen(
        [sys.executable, "-m", "mediaforge", "ui", "--no-browser", *argv], cwd=ROOT
    )
    vite = subprocess.Popen([npm, "run", "dev"], cwd=FRONTEND, env=env)
    children = [server, vite]
    try:
        if browser and _wait_for(VITE_PORT, children):
            query = f"?open={quote(str(Path(video).resolve()), safe='')}" if video else ""
            webbrowser.open(f"http://127.0.0.1:{VITE_PORT}/{query}")
        while all(child.poll() is None for child in children):
            try:
                time.sleep(0.2)
            except KeyboardInterrupt:
                break  # both got Ctrl+C too
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
    return 0 if server.returncode in STOPPED else server.returncode


def _options(argv: list[str]) -> tuple[int, str | None, bool]:
    """The port of the server, the video to open and whether to open the browser."""
    port, video = 8040, None
    rest = iter(argv)
    for arg in rest:
        if arg == "--port":
            port = int(next(rest, "8040"))
        elif arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
        elif not arg.startswith("-"):
            video = arg
    return port, video, "--no-browser" not in argv


def _wait_for(port: int, children: list[subprocess.Popen[bytes]]) -> bool:
    """Whether something listens on the port before the time is up and while all run."""
    end = time.monotonic() + VITE_WAIT
    while time.monotonic() < end and all(child.poll() is None for child in children):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


if __name__ == "__main__":
    code = main(sys.argv[1:])
    if code not in STOPPED and os.environ.get("MEDIAFORGE_PAUSE") == "1":
        input("Press Enter to close this window.")
    sys.exit(code)
