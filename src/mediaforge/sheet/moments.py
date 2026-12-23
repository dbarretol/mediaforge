"""Choosing which moments of a video to show."""

from mediaforge.errors import MediaError
from mediaforge.times import format_time

MOST = 1000


def spread(duration: float, count: int) -> list[float]:
    """Evenly spaced, without the very start and end, which are often black."""
    if not 1 <= count <= MOST:
        raise MediaError(f"Choose between 1 and {MOST} pictures.")
    step = duration / (count + 1)
    return [step * n for n in range(1, count + 1)]


def every(duration: float, step: float) -> list[float]:
    if step <= 0:
        raise MediaError("The time between pictures must be more than zero.")
    if duration / step > MOST:
        raise MediaError(f"That makes more than {MOST} pictures. Use a longer time between them.")
    moments: list[float] = []
    while (moment := len(moments) * step) < duration:
        moments.append(moment)
    return moments


def chosen(duration: float, moments: list[float]) -> list[float]:
    for moment in moments:
        if not 0 <= moment < duration:
            raise MediaError(
                f"{format_time(moment)} is outside the video ({format_time(duration)})."
            )
    return sorted(set(moments))
