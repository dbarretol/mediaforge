import pytest

from mediaforge.times import format_time, parse_time


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("90", 90),
        ("0.6", 0.6),
        ("600ms", 0.6),
        ("-600ms", -0.6),
        ("+1.5s", 1.5),
        ("1:30", 90),
        ("90:00", 5400),
        ("01:02:03.5", 3723.5),
    ],
)
def test_reads_times(text: str, seconds: float) -> None:
    assert parse_time(text) == pytest.approx(seconds)


@pytest.mark.parametrize("text", ["", "abc", "1:60", "1:60:00", "1:2:3:4", "--5", "nan", "1,5"])
def test_refuses_what_is_not_a_time(text: str) -> None:
    with pytest.raises(ValueError, match="is not a time"):
        parse_time(text)


def test_writes_times() -> None:
    assert format_time(3723.46) == "01:02:03.5"
    assert format_time(59.96) == "00:01:00.0"
    assert format_time(-0.6) == "-00:00:00.6"
