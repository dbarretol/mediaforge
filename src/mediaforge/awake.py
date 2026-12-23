"""Keeping the computer from going to sleep in the middle of a long job."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager

_CONTINUOUS = 0x80000000
_SYSTEM_REQUIRED = 0x00000001


@contextmanager
def awake() -> Iterator[None]:
    """Only while it lasts, and only on Windows. The screen can still turn off."""
    before = _ask(_CONTINUOUS | _SYSTEM_REQUIRED)
    try:
        yield
    finally:
        _ask(before | _CONTINUOUS)


def _ask(state: int) -> int:
    """Windows keeps this for each thread. Returns what it was, or 0 if nothing was changed."""
    if sys.platform != "win32":
        return 0
    import ctypes

    set_state = ctypes.windll.kernel32.SetThreadExecutionState
    set_state.argtypes, set_state.restype = [ctypes.c_uint], ctypes.c_uint
    return set_state(state)
