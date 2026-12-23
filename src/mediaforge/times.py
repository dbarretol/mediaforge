"""Reading and writing times as people type them."""

import re

_CLOCK = re.compile(r"(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)")
_NUMBER = re.compile(r"(\d+(?:\.\d+)?)(ms|s)?")


def parse_time(text: str) -> float:
    """Seconds in ``90``, ``1.5s``, ``600ms``, ``1:30`` or ``00:01:30``, with an optional sign."""
    body = text.strip()
    sign = -1.0 if body.startswith("-") else 1.0
    body = body.removeprefix("-").removeprefix("+")
    if match := _NUMBER.fullmatch(body):
        return sign * float(match[1]) / (1000 if match[2] == "ms" else 1)
    if match := _CLOCK.fullmatch(body):
        hours, minutes, seconds = int(match[1] or 0), int(match[2]), float(match[3])
        if seconds < 60 and (match[1] is None or minutes < 60):
            return sign * (hours * 3600 + minutes * 60 + seconds)
    raise ValueError(f"'{text}' is not a time. Use seconds, 600ms, mm:ss or hh:mm:ss.")


def format_time(seconds: float) -> str:
    """``hh:mm:ss.t``, rounded to a tenth of a second."""
    tenths = round(abs(seconds) * 10)
    minutes, tenths = divmod(tenths, 600)
    hours, minutes = divmod(minutes, 60)
    sign = "-" if seconds < 0 else ""
    return f"{sign}{hours:02d}:{minutes:02d}:{tenths // 10:02d}.{tenths % 10}"


def format_exact(seconds: float) -> str:
    """``hh:mm:ss.mmm``, enough to tell one picture of a video from the next."""
    minutes, thousandths = divmod(round(seconds * 1000), 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{thousandths // 1000:02d}.{thousandths % 1000:03d}"
