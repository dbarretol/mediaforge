"""Numbers, dates, times and money as they are said in Spanish.

The models read many figures wrong, and none of them knows that it is “doscientas personas”."""

import re
from datetime import date

_MONTHS = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]
_MONEY = {
    "US$": ("dólar", "dólares"),
    "S/": ("sol", "soles"),
    "$": ("dólar", "dólares"),
    "€": ("euro", "euros"),
    "£": ("libra", "libras"),
}
_BIG = "mil|millón|millones|billón|billones"

# 1.250 and 1,250 are the same number, and 47,5 and 47.5 too: both ways are usual in Spanish.
_NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:[.,]\d+)?"
_ALONE = r"(?<![\w.,])"
"""Before a number: not in the middle of a name, such as F10, or of another number."""

_ISO = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b")
_SLASHES = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_FIRST = re.compile(rf"\b1(?= de (?:{'|'.join(_MONTHS)})\b)", re.IGNORECASE)
_CLOCK = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_COINS = "|".join(re.escape(sign) for sign in _MONEY)
_PRICE = re.compile(
    rf"(?<!\w)(?P<before>{_COINS})\s?(?P<a>{_NUMBER})(?P<big_a>\s(?:{_BIG})\b)?"
    rf"|{_ALONE}(?P<b>{_NUMBER})(?P<big_b>\s(?:{_BIG})\b)?\s?(?P<after>[€£])"
)
_ORDINAL = re.compile(r"(?<![\w.,])(\d{1,3})\.?([ºª])")
_PERCENT = re.compile(r"(?<=\d)\s?%")
_PLAIN = re.compile(
    rf"(?P<minus>(?<![\w)])[-\u2212])?{_ALONE}(?P<n>{_NUMBER})(?!\w)(?= ?(?P<next>\w*))"
)

_WOMEN = re.compile(r"(?:as|[cs]iones|dades|mujeres|veces|imágenes|clases|noches|tardes|partes)$")
_MEN = re.compile(
    r"(?:^|.)(?:emas|gramas|días|mapas|idiomas|síntomas|aromas|diplomas|planetas|poetas|atletas)$"
)
_NOT_COUNTED = frozenset(
    ["es", "las", "los", "sus", "mis", "tus", "más", "tras", "pues", "entonces", "además", "nos"]
)
_ONE = {
    **dict.fromkeys(
        [
            "año",
            "mes",
            "día",
            "minuto",
            "segundo",
            "metro",
            "kilómetro",
            "kilo",
            "libro",
            "peso",
            "video",
        ],
        "un",
    ),
    **dict.fromkeys(["hora", "semana", "persona", "vez", "página", "palabra", "tonelada"], "una"),
}


def say_numbers(text: str) -> str:
    """The text with its figures in words. Those inside a name, such as F10, stay."""
    text = _ISO.sub(lambda m: _date(m[0], int(m[3]), int(m[2]), int(m[1])), text)
    text = _SLASHES.sub(lambda m: _date(m[0], int(m[1]), int(m[2]), int(m[3])), text)
    text = _FIRST.sub("primero", text)
    text = _CLOCK.sub(lambda m: _clock(int(m[1]), int(m[2])), text)
    text = _PRICE.sub(_price, text)
    text = _ORDINAL.sub(_ordinal, text)
    text = _PERCENT.sub(" por ciento", text)
    return _PLAIN.sub(_plain, text)


def _date(written: str, day: int, month: int, year: int) -> str:
    try:
        date(year, month, day)
    except ValueError:  # it is something else, or the month goes first
        return written
    said = "primero" if day == 1 else _whole(day)
    return f"{said} de {_MONTHS[month - 1]} de {_whole(year)}"


def _clock(hour: int, minute: int) -> str:
    said = _agree(_whole(hour), women=True)
    return f"{said} y {_whole(minute)}" if minute else said


def _price(found: re.Match[str]) -> str:
    one, many = _MONEY[found["before"] or found["after"]]
    number = found["a"] or found["b"]
    big = found["big_a"] or found["big_b"] or ""
    women = many == "libras"
    said = _agree(_say(number), women=women)
    if big:
        return f"{said}{big}{'' if big.strip() == 'mil' else ' de'} {many}"
    if said.endswith(("millón", "millones")):
        said += " de"
    return f"{said} {one if said in ('un', 'una') else many}"


def _ordinal(found: re.Match[str]) -> str:
    said = _in_words(int(found[1]), "ordinal")
    return re.sub(r"o\b", "a", said) if found[2] == "ª" else said


def _plain(found: re.Match[str]) -> str:
    number, after = found["n"], found["next"].lower()
    said = _say(number)
    if number == "1":
        said = _ONE.get(after, said)
    elif after in _BIG.split("|"):
        said = _agree(said, women=False)
    elif after.endswith("s") and after not in _NOT_COUNTED and " coma " not in said:
        said = _agree(said, women=bool(_WOMEN.search(after)) and not _MEN.search(after))
    return f"menos {said}" if found["minus"] else said


def _say(number: str) -> str:
    if re.fullmatch(r"[1-9]\d{0,2}([.,])\d{3}(\1\d{3})*", number):
        return _whole(int(re.sub(r"\D", "", number)))
    mark = max(number.rfind("."), number.rfind(","))
    if mark < 0:
        # A code or a telephone: a number does not start with zero.
        return " ".join(map(_whole, map(int, number))) if _is_code(number) else _whole(int(number))
    whole, rest = re.sub(r"\D", "", number[:mark]), number[mark + 1 :]
    point = "punto" if number[mark] == "." else "coma"
    digits = rest.startswith("0") or len(rest) > 2
    small = " ".join(_whole(int(digit)) for digit in rest) if digits else _whole(int(rest))
    return f"{_whole(int(whole))} {point} {small}"


def _is_code(number: str) -> bool:
    return (len(number) > 1 and number[0] == "0") or len(number) > 15


def _whole(number: int) -> str:
    return re.sub(r"(veinti|y )uno(?= (?:mil|mill|bill))", _short, _in_words(number, "cardinal"))


def _in_words(number: int, kind: str) -> str:
    from num2words import num2words  # only who wants to speak has it

    return str(num2words(number, lang="es", to=kind))


def _short(found: re.Match[str]) -> str:
    return "veintiún" if found[1] == "veinti" else "y un"


def _agree(said: str, *, women: bool) -> str:
    """A number before what it counts: doscientas personas, veintiún días."""
    if women:
        said = re.sub(r"cientos\b(?!.*\bmill)|(?<=quinient)os\b(?!.*\bmill)", _for_women, said)
        return re.sub(r"uno$", "una", said)
    return re.sub(r"uno$", "un", said).replace("veintiun", "veintiún")


def _for_women(found: re.Match[str]) -> str:
    return found[0][:-2] + "as"
