"""Choosing which moments of a video to show."""

from mediaforge.errors import MediaError
from mediaforge.times import format_time

MOST = 1000


def spread(end: float, count: int, start: float = 0.0) -> list[float]:
    """Evenly spaced, without the very start and end, which are often black."""
    if not 1 <= count <= MOST:
        raise MediaError(f"Choose between 1 and {MOST} pictures.")
    step = (end - start) / (count + 1)
    return [start + step * n for n in range(1, count + 1)]


def every(end: float, step: float, start: float = 0.0) -> list[float]:
    if step <= 0:
        raise MediaError("The time between pictures must be more than zero.")
    if (end - start) / step > MOST:
        raise MediaError(f"That makes more than {MOST} pictures. Use a longer time between them.")
    moments: list[float] = []
    while (moment := start + len(moments) * step) < end:
        moments.append(moment)
    return moments


def chosen(end: float, moments: list[float], start: float = 0.0) -> list[float]:
    for moment in moments:
        if not 0 <= moment < end:
            raise MediaError(f"{format_time(moment)} is outside the video ({format_time(end)}).")
        if moment < start:
            raise MediaError(
                f"There is no picture at {format_time(moment)}: it starts at {format_time(start)}."
            )
    return sorted(set(moments))
