"""The system's dialog to choose files, and its file manager to show a result.

A browser never tells a page the path of a file, so the server shows the dialog. It runs in a
process of its own, because tkinter must live in a main thread."""

import json
import subprocess
import sys
import threading
from pathlib import Path

from mediaforge.errors import MediaError
from mediaforge.media.ffmpeg import NO_WINDOW
from mediaforge.media.files import AUDIO_SUFFIXES, PICTURE_SUFFIXES, TEXT_SUFFIXES, VIDEO_SUFFIXES

_open = threading.Lock()

_KINDS = {
    "any": (
        "Open a video, a recording, a picture or a text",
        VIDEO_SUFFIXES | AUDIO_SUFFIXES | PICTURE_SUFFIXES | TEXT_SUFFIXES,
    ),
    "videos": ("Choose videos", VIDEO_SUFFIXES),
    "recordings": ("Choose videos or audio files", VIDEO_SUFFIXES | AUDIO_SUFFIXES),
    "songs": ("Choose songs or videos", VIDEO_SUFFIXES | AUDIO_SUFFIXES),
    "pictures": ("Choose pictures", PICTURE_SUFFIXES),
    "sound": ("Choose the new audio", AUDIO_SUFFIXES | VIDEO_SUFFIXES),
    "text": ("Open a text", TEXT_SUFFIXES),
    "cuts": ("Open a list of cuts", frozenset({".yaml", ".yml"})),
    "transcript": ("Open a transcript", frozenset({"_transcript.md", "_transcript.json"})),
}


def pick(kind: str) -> list[str]:
    """The paths chosen: none if the dialog was closed. ``kind`` is one of _KINDS or ``folder``."""
    if not _open.acquire(blocking=False):
        raise MediaError("A dialog is already open: look for it behind this window.")
    try:
        done = subprocess.run(
            [sys.executable, "-m", "mediaforge.server.picker", kind],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            creationflags=NO_WINDOW,
        )
    finally:
        _open.release()
    if done.returncode:
        raise MediaError("The dialog is not available here: paste the path instead.")
    return json.loads(done.stdout)


def reveal(path: Path) -> None:
    """Show a file in the system's file manager. It does not wait."""
    if not path.exists():
        raise MediaError(f"{path.name} is no longer there.")
    if sys.platform == "win32":
        # One string: Explorer does not understand the quotes Python puts around "/select,".
        command: str | list[str] = f'explorer /select,"{path}"'
    elif sys.platform == "darwin":
        command = ["open", "-R", str(path)]
    else:
        command = ["xdg-open", str(path.parent)]
    try:
        subprocess.Popen(command)
    except OSError as error:
        raise MediaError(f"The folder cannot be shown here: {error.strerror}") from error


def _dialog(kind: str) -> list[str]:
    import tkinter
    from tkinter import filedialog

    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)  # in front of the browser
    root.update()
    if kind == "folder":
        chosen = [filedialog.askdirectory(parent=root, title="Choose a folder", mustexist=True)]
    else:
        title, suffixes = _KINDS[kind]
        name = {
            "cuts": "YAML",
            "transcript": "Transcripts",
            "pictures": "Pictures",
            "text": "Texts",
        }.get(kind, "Media")
        types = [(name, " ".join(f"*{s}" for s in suffixes))]
        types.append(("All files", "*.*"))
        if kind in {"videos", "recordings", "songs", "pictures"}:
            chosen = filedialog.askopenfilenames(parent=root, title=title, filetypes=types)
        else:
            chosen = [filedialog.askopenfilename(parent=root, title=title, filetypes=types)]
    return [str(Path(path)) for path in chosen if path]


if __name__ == "__main__":
    sys.stdout.buffer.write(json.dumps(_dialog(sys.argv[1])).encode())
