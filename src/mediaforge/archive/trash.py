"""Sending a file to the Recycle Bin of Windows."""

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

from mediaforge.errors import MediaError

_DELETE = 3
_SILENT = 0x0004
_NO_CONFIRMATION = 0x0010
_ALLOW_UNDO = 0x0040
_NO_ERROR_WINDOW = 0x0400
_WARN_IF_PERMANENT = 0x4000

_IN_USE = 32
_WAIT = 2.0
"""Seconds for another program, such as a player just closed, to let the file go."""


class _Operation(ctypes.Structure):
    _fields_ = (
        ("window", wintypes.HWND),
        ("action", wintypes.UINT),
        ("source", wintypes.LPCWSTR),
        ("target", wintypes.LPCWSTR),
        ("flags", wintypes.WORD),
        ("aborted", wintypes.BOOL),
        ("mappings", wintypes.LPVOID),
        ("title", wintypes.LPCWSTR),
    )


def recycle(path: Path) -> None:
    """If the file does not fit in the Recycle Bin, Windows itself asks before destroying it."""
    if sys.platform != "win32":
        raise MediaError("Deleting only works on Windows. Delete the original yourself.")
    flags = _ALLOW_UNDO | _NO_CONFIRMATION | _WARN_IF_PERMANENT | _SILENT | _NO_ERROR_WINDOW
    # The list of files ends with an empty one.
    operation = _Operation(action=_DELETE, source=f"{path.resolve()}\0", flags=flags)
    end = time.monotonic() + _WAIT
    while True:
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
        if code != _IN_USE or time.monotonic() > end:
            break
        time.sleep(0.2)
    if code or operation.aborted or path.exists():
        raise MediaError(
            f"{path.name} was not deleted. It may be in use, or too large for the Recycle Bin."
        )
