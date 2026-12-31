"""Running FFmpeg, with progress and cancellation."""

import queue
import shutil
import subprocess
import threading
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event
from typing import IO

from mediaforge.errors import Cancelled, MediaError

Progress = Callable[[float], None]
"""Called with the seconds of output written so far."""

# Without this, each FFmpeg run flashes a console window when the caller has none.
NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Before an input. By default FFmpeg looks at the first 5 s of a file, and in Matroska it knows
# neither the start nor the format of a picture that comes later. Other files do not take longer.
LOOK_FURTHER = ("-analyzeduration", "60M", "-probesize", "20M")

_POLL_SECONDS = 0.2


def find_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise MediaError(
            f"{name} was not found. Install FFmpeg and add it to PATH "
            "(on Windows: winget install Gyan.FFmpeg)."
        )
    return path


def run_ffmpeg(
    args: Sequence[str],
    *,
    on_progress: Progress | None = None,
    cancel: Event | None = None,
    cwd: Path | None = None,
) -> None:
    """Run FFmpeg with ``args``. Raises MediaError if it fails and Cancelled if asked to stop."""
    command = [find_tool("ffmpeg"), "-hide_banner", "-nostdin", "-nostats", "-v", "error"]
    command += ["-progress", "pipe:1", *args]
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        creationflags=NO_WINDOW,
    )
    assert process.stdout is not None and process.stderr is not None
    lines: queue.SimpleQueue[str | None] = queue.SimpleQueue()
    errors: deque[str] = deque(maxlen=8)
    readers = [
        threading.Thread(target=_forward, args=(process.stdout, lines), daemon=True),
        threading.Thread(target=errors.extend, args=(process.stderr,), daemon=True),
    ]
    try:
        for reader in readers:
            reader.start()
        # Polling, instead of waiting for a line, so that a stuck FFmpeg can still be cancelled.
        while True:
            if cancel is not None and cancel.is_set():
                raise Cancelled
            try:
                line = lines.get(timeout=_POLL_SECONDS)
            except queue.Empty:
                continue
            if line is None:
                break
            seconds = _written(line)
            if seconds is not None and on_progress is not None:
                on_progress(seconds)
        code = process.wait()
    finally:
        # Also on Ctrl+C: never leave FFmpeg running, or holding the file about to be removed.
        if process.poll() is None:
            process.kill()
            process.wait()
        for reader in readers:
            if reader.ident is not None:
                reader.join()
        process.stdout.close()
        process.stderr.close()
    if code != 0:
        detail = "".join(errors).strip() or f"exit code {code}"
        raise MediaError(f"FFmpeg could not finish:\n{detail}")


def _forward(stream: IO[str], lines: "queue.SimpleQueue[str | None]") -> None:
    for line in stream:
        lines.put(line)
    lines.put(None)


def _written(line: str) -> float | None:
    key, _, value = line.strip().partition("=")
    if key != "out_time_us":
        return None
    try:
        return max(0.0, int(value) / 1_000_000)
    except ValueError:  # "N/A" until the first packet is written
        return None
