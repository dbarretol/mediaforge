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
    "MX$": ("peso", "pesos", "centavo"),
    "US$": ("dólar", "dólares", "centavo"),
    "S/": ("sol", "soles", "céntimo"),
    "$": ("dólar", "dólares", "centavo"),
    "€": ("euro", "euros", "céntimo"),
    "£": ("libra", "libras", "penique"),
}
_CODES = {
    "USD": "US$",
    "EUR": "€",
    "GBP": "£",
    "PEN": "S/",
    **dict.fromkeys(["MXN", "M.N.", "MN", "COP", "ARS", "CLP"], "MX$"),
}
"""Beside the number. They say more than a sign before it: $500 MXN is in pesos."""
_BIG = "mil|millón|millones|billón|billones"

# 1.250 and 1,250 are the same number, and 47,5 and 47.5 too: both ways are usual in Spanish.
_NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?(?!\d)|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:[.,]\d+)?"
_ALONE = r"(?<![\w.,])"
"""Before a number: not in the middle of a name, such as F10, or of another number."""

_ISO = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b")
_SLASHES = re.compile(r"(?<![\w./-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?![\w/-]|\.\d)")
_PHONE = re.compile(
    r"(?<![\w.,/-])(?:\+\d{1,3}(?:[ -]\(?\d{1,4}\)?){2,5}"
    r"|(?:1-)?\(?\d{2,3}\)?[ -]\d{3,4}[ -]\d{4})(?![\w/-]|[.,]\d)"
)
_VERSION = re.compile(r"(?<![\w.,/-])\d+(?:\.\d+){2,}(?![\w/-]|[.,]\d)")
_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+")
_ADDRESS = re.compile(r"(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?!$)|$)){4}")
_PARTS = {2: "medio", 3: "tercio", 4: "cuarto", 5: "quinto", 8: "octavo"}
_FRACTION = re.compile(
    r"(?<![\w.,/-])(?:(?P<whole>\d{1,3}) )?(?P<up>[1-7])/(?P<down>[23458])(?![\w/-]|[.,]\d)"
    r"(?= ?(?P<next>\w*))"
)
_FIRST = re.compile(rf"\b1(?= de (?:{'|'.join(_MONTHS)})\b)", re.IGNORECASE)
_CLOCK = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_COINS = "|".join(re.escape(sign) for sign in _MONEY)
_NAMED = "|".join(re.escape(code) for code in _CODES)
_LETTERS = "|".join(code for code in _CODES if len(code) == 3)
_SOLES = re.compile(r"(?<!\w)[Ss]/\.?\s?(?=\d)")
"""All the ways of writing it: S/ 5, s/5 and S/. 5."""
_PRICE = re.compile(
    rf"(?<!\w)(?P<before>{_COINS}|{_LETTERS})\s?(?P<a>{_NUMBER})(?P<big_a>\s(?:{_BIG})\b)?"
    rf"(?:\s?(?P<code>{_NAMED})(?!\w))?"
    rf"|{_ALONE}(?P<b>{_NUMBER})(?P<big_b>\s(?:{_BIG})\b)?\s?(?P<after>[€£]|(?:{_NAMED})(?!\w))"
)
_WORDED = re.compile(
    rf"{_ALONE}(?P<n>{_NUMBER}) (?P<word>{'|'.join(w for m in _MONEY.values() for w in m[:2])})\b"
)
_CENTS = re.compile(r"(.+)[.,](\d{1,2})")
_RANGE = re.compile(
    rf"(?:(?<!\w)(?P<coin>(?:{_COINS})\s?)|(?<![\w.,/-]))(?P<a>{_NUMBER})(?P<sign> ?%)?"
    rf"(?:[-\u2013]| [-\u2013] )(?=(?P<other>(?:{_COINS})\s?)?(?P<b>{_NUMBER})(?![\w/\u2013-]))"
)
_SAID = re.compile(
    rf"(?<!\w)(?:{_COINS})\s?(?=(?:{_NUMBER})(?: ?[-\u2013] ?(?:{_NUMBER}))?"
    rf"(?:\s(?:{_BIG}))?(?:\sde)?\s(?:(?:{_NAMED})(?!\w)|"
    r"(?:pesos?|dólar(?:es)?|euros?|libras?|sol(?:es)?|quetzal(?:es)?|colon(?:es)?|lempiras?)\b))"
)
"""A sign before an amount that already says its currency: $500 pesos."""
_ORDINAL = re.compile(r"(?<![\w.,])(\d{1,3})\.?([ºª])")
_ENDINGS = ["mo|ma", "er|ero|era|ro|ra", "do|da", "er|ero|era|ro|ra", *["to|ta"] * 3]
_ENDINGS += ["mo|ma", "vo|va", "no|na"]
_SHORT_ORDINAL = re.compile(
    r"(?<![\w.,])(?:"
    + "|".join(rf"\d{{0,2}}{last}\.?(?:{ends})" for last, ends in enumerate(_ENDINGS))
    + r")\b"
)
"""3.er, 1ra, 2do: each figure has its own endings, so that no other word is taken for one."""
_PERCENT = re.compile(r"(?<=\d)\s?%")
_PLAIN = re.compile(
    rf"(?P<minus>(?<![\w)])[-\u2212])?{_ALONE}(?P<n>{_NUMBER})(?!\w)"
    rf"(?= ?(?:a (?:{_NUMBER}) )?(?P<next>\w*)(?: (?P<second>\w*))?)"
)
"""What is counted can come after another number, as in 200 a 300 personas."""

_WOMAN = re.compile(r"(?:a|[cs]ión|dad|vez|noche|tarde|clase|parte)$")
_MAN = re.compile(r"^(?:día|mapa|programa|idioma|planeta)$")
_NO_NOUN = frozenset(["", "a", "y", "o", "de", "del", "en", "es", "con", "que", "para", "por"])
_WOMEN = re.compile(r"(?:as|[cs]iones|dades|mujeres|veces|imágenes|clases|noches|tardes|partes)$")
_MEN = re.compile(
    r"(?:^|.)(?:emas|gramas|días|mapas|idiomas|síntomas|aromas|diplomas|planetas|poetas|atletas)$"
)
_HUNDREDS = re.compile(r"cientos\b(?!.*\bmill)|(?<=quinient)os\b(?!.*\bmill)")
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
    text = _SAID.sub("", _SOLES.sub("S/ ", text))
    text = _ISO.sub(lambda m: _date(m[0], int(m[3]), int(m[2]), int(m[1])), text)
    text = _SLASHES.sub(lambda m: _date(m[0], int(m[1]), int(m[3]), int(m[4])), text)
    text = _PHONE.sub(_phone, text)
    text = _VERSION.sub(_version, text)
    text = _FRACTION.sub(_fraction, text)
    text = _RANGE.sub(_range, text)
    text = _FIRST.sub("primero", text)
    text = _CLOCK.sub(lambda m: _clock(int(m[1]), int(m[2])), text)
    text = re.sub(r"\bPEN\b", "soles", _PRICE.sub(_price, text))
    text = _WORDED.sub(_worded, text)
    text = _ORDINAL.sub(_ordinal, text)
    text = _SHORT_ORDINAL.sub(_short_ordinal, text.replace("ᵉʳ", "er"))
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


def _phone(found: re.Match[str]) -> str:
    groups = [" ".join(_whole(int(one)) for one in group) for group in re.findall(r"\d+", found[0])]
    return ("más " if found[0].startswith("+") else "") + ", ".join(groups)


def _version(found: re.Match[str]) -> str:
    """Of a program, or the address of a computer. 1.250.000 is a number."""
    if _THOUSANDS.fullmatch(found[0]) and not _ADDRESS.fullmatch(found[0]):
        return found[0]
    return " punto ".join(_say(part) for part in found[0].split("."))


def _fraction(found: re.Match[str]) -> str:
    up, down, after = int(found["up"]), int(found["down"]), found["next"].lower()
    if up >= down:
        return found[0]
    counted = after not in _NO_NOUN
    if down == 2:
        several = _WOMEN.search(after) and not _MEN.search(after)
        woman = counted and (several or (_WOMAN.search(after) and not _MAN.search(after)))
        said = "media" if woman else "medio"
        if not found["whole"]:
            return said if counted else "un medio"
        return f"{_agree(_say(found['whole']), women=bool(woman))} y {said}"
    said = f"un {_PARTS[down]}" if up == 1 else f"{_whole(up)} {_PARTS[down]}s"
    if found["whole"]:
        said = f"{_say(found['whole'])} y {said}"
    return f"{said} de" if counted else said


def _range(found: re.Match[str]) -> str:
    """10-15 is “diez a quince”. Without it, 3-1 or 1990-91, which are something else."""
    low, high = found["a"], found["b"]
    if _is_code(low) or _is_code(high) or _value(low) >= _value(high):
        return found[0]
    coin = found["coin"] or ""
    return f"{coin}{low}{found['sign'] or ''} a {'' if found['other'] else coin}"


def _value(number: str) -> float:
    if re.fullmatch(r"\d{1,3}([.,])\d{3}(\1\d{3})*", number):
        return float(re.sub(r"\D", "", number))
    whole, mark, rest = re.fullmatch(r"(.*?)(?:([.,])(\d+))?", number).groups("")  # type: ignore
    return float(re.sub(r"\D", "", whole) + ("." + rest if mark else ""))


def has_bare_dollars(text: str) -> bool:
    """Whether a “$” alone is read as dollars, which may not be what was meant."""
    return any(
        found["before"] == "$" and not found["code"]
        for found in _PRICE.finditer(_SAID.sub("", text))
    )


def _price(found: re.Match[str]) -> str:
    sign = found["code"] or found["before"] or found["after"]
    money = _MONEY[_CODES.get(sign, sign)]
    number = found["a"] or found["b"]
    big = found["big_a"] or found["big_b"]
    if not big:
        return _amount(number, money)
    said = _agree(_say(number), women=money[1] == "libras")
    return f"{said}{big}{'' if big.strip() == 'mil' else ' de'} {money[1]}"


def _amount(number: str, money: tuple[str, str, str]) -> str:
    """12.50 is “doce soles con cincuenta céntimos”. 12.5 is the same, and 12.00 has no cents."""
    one, many, cent = money
    if parts := _CENTS.fullmatch(number):
        count = int(parts[2].ljust(2, "0"))
        cents = f"{_agree(_whole(count), women=False)} {cent}{'' if count == 1 else 's'}"
        if not count:
            return _amount(parts[1], money)
        return f"{_amount(parts[1], money)} con {cents}" if int(parts[1][0]) else cents
    said = _agree(_say(number), women=many == "libras")
    if said.endswith(("millón", "millones")):
        said += " de"
    return f"{said} {one if said in ('un', 'una') else many}"


def _worded(found: re.Match[str]) -> str:
    """With the currency in words: 12.50 soles."""
    if not _CENTS.fullmatch(found["n"]):
        return found[0]
    return _amount(found["n"], next(one for one in _MONEY.values() if found["word"] in one))


def _ordinal(found: re.Match[str]) -> str:
    said = _in_words(int(found[1]), "ordinal")
    return re.sub(r"o\b", "a", said) if found[2] == "ª" else said


def _short_ordinal(found: re.Match[str]) -> str:
    number, ending = re.fullmatch(r"(\d+)\.?(\w+)", found[0]).groups()  # type: ignore
    if int(number) == 0:
        return found[0]
    said = _in_words(int(number), "ordinal")
    if ending == "er":
        return said.removesuffix("o")
    return re.sub(r"o\b", "a", said) if ending.endswith("a") else said


def _plain(found: re.Match[str]) -> str:
    number, after = found["n"], found["next"].lower()
    said = _say(number)
    if number == "1":
        said = _ONE.get(after, said)
    elif after in _BIG.split("|"):
        said = _agree(said, women=False)
        if after == "mil" and _counts_women((found["second"] or "").lower()):
            said = _HUNDREDS.sub(_for_women, said)
    elif after.endswith("s") and after not in _NOT_COUNTED and " coma " not in said:
        said = _agree(said, women=_counts_women(after))
    return f"menos {said}" if found["minus"] else said


def _counts_women(word: str) -> bool:
    if word in _NOT_COUNTED:
        return False
    return bool(_WOMEN.search(word)) and not _MEN.search(word)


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
        said = _HUNDREDS.sub(_for_women, said)
        return re.sub(r"uno$", "una", said)
    return re.sub(r"uno$", "un", said).replace("veintiun", "veintiún")


def _for_women(found: re.Match[str]) -> str:
    return found[0][:-2] + "as"
