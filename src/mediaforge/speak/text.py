"""From what a person wrote to what the model reads."""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from mediaforge.errors import MediaError
from mediaforge.media.output import finished_file
from mediaforge.speak.numbers import say_numbers

# Only what espeak-ng says wrong. It spells by itself most acronyms, such as OMS or USB.
USUAL = {
    "ONU": "Onu",
    "IVA": "iva",
    "PIB": "pib",
    "RAE": "Rae",
    "PDF": "pe de efe",
    "EE.UU.": "Estados Unidos",
    "EE. UU.": "Estados Unidos",
    "marketing": "márquetin",
    "software": "sófuer",
    "hardware": "járduer",
    "email": "imeil",
    "online": "onláin",
    "streaming": "estrímin",
    "feedback": "fídbak",
    "smartphone": "smártfon",
}

# Names of Mexico and around it, where the x is not said as in “taxi”. México is said well.
USUAL |= {
    "Oaxaca": "Huajaca",
    "Texas": "Tejas",
    "Xalapa": "Jalapa",
    "Taxco": "Tasco",
    "Xcaret": "Ishcaret",
    "Uxmal": "Ushmal",
    "Ximena": "Jimena",
    "Ximénez": "Jiménez",
    "Xavier": "Javier",
    "mexiquense": "mejiquense",
    "mexiquenses": "mejiquenses",
}
for _written, _said in (("oaxaqueñ", "huajaqueñ"), ("xalapeñ", "jalapeñ"), ("texan", "tejan")):
    USUAL |= {_written + end: _said + end for end in ("o", "a", "os", "as")}

_POINT = re.compile(r"^[ \t]*(?:[-*+•][ \t]+|(\d{1,3})[.)][ \t]+)(?=\S)", re.MULTILINE)
_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*")
_MARKDOWN = frozenset({".md", ".markdown"})
_END = re.compile(r"[.!?…:;,][\"'”»)\]]*$")


def pronunciations_file() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "mediaforge" / "pronunciations.txt"


def read_pronunciations(file: Path) -> dict[str, str]:
    """The person's own list, of lines such as ``PDF = pe de efe``. There may be none."""
    return _pronunciations(_read(file), file) if file.is_file() else {}


def own_list(file: Path) -> str:
    """The same list as it was written, to change it."""
    return _read(file) if file.is_file() else ""


def save_list(text: str, file: Path) -> None:
    """A list with a mistake is not saved: it would stop every speech after it."""
    _pronunciations(text, file)
    file.parent.mkdir(parents=True, exist_ok=True)
    with finished_file(file, overwrite=True) as part:
        part.write_text(text, encoding="utf-8", newline="\n")


def _pronunciations(text: str, file: Path) -> dict[str, str]:
    own: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            word, said = pronunciation(line)
        except ValueError as error:
            raise MediaError(f"Line {number} of {file.name} is not right. {error}") from error
        own[word] = said
    return own


def pronunciation(line: str) -> tuple[str, str]:
    word, _, said = (part.strip() for part in line.partition("="))
    if not word or not said:
        raise ValueError("Write the word, = and how it is said, such as: PDF = pe de efe")
    return word, said


def read_text(path: Path) -> str:
    """What is to be read aloud, without the marks of Markdown."""
    text = _read(path)
    return without_marks(text) if path.suffix.lower() in _MARKDOWN else text


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise MediaError(
            f"{path.name} is not a text in UTF-8. Save it again as plain text, in UTF-8."
        ) from error


def without_marks(text: str) -> str:
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"^\s*(?:```|~~~).*$", "", text, flags=re.MULTILINE)
    text = _without_tables(text)
    text = re.sub(r"^\s*(?:[-*_]\s*){3,}$", "", text, flags=re.MULTILINE)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    # Each title and each point is said apart.
    text = re.sub(r"^\s*(?:#{1,6}|>|[-*+])\s+(.*)$", r"\n\1\n", text, flags=re.MULTILINE)
    text = re.sub(r"(\*\*|__|`)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    return re.sub(r"(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", text)


def _without_tables(text: str) -> str:
    """Each row apart, with commas between its cells."""
    lines = text.split("\n")
    for at in range(1, len(lines)):
        if "|" not in lines[at] or "|" not in lines[at - 1] or not _RULE.fullmatch(lines[at]):
            continue
        lines[at] = ""
        lines[at - 1] = _row(lines[at - 1])
        for row in range(at + 1, len(lines)):
            if "|" not in lines[row]:
                break
            lines[row] = _row(lines[row])
    return "\n".join(lines)


def _row(line: str) -> str:
    cells = (cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line))
    return f"\n{', '.join(cell for cell in cells if cell)}\n"


def paragraphs(text: str) -> list[str]:
    """Separated by an empty line, as in Markdown, or points of a list. One without a full stop at
    its end gets it."""
    text = _POINT.sub(lambda found: f"\n\n{found[1]}. " if found[1] else "\n\n", text)
    found = (" ".join(block.split()) for block in re.split(r"\n\s*\n", text))
    return [one if _END.search(one) else f"{one}." for one in found if re.search(r"\w", one)]


def to_say(paragraph: str, own: Mapping[str, str]) -> str:
    """With the figures in words, and the words of the list written as they sound."""
    mine = {word.lower() for word in own}  # “pdf” in the own list also takes the place of “PDF”
    usual = {word: way for word, way in USUAL.items() if word.lower() not in mine}
    return " ".join(say_numbers(_as_it_sounds(paragraph, {**usual, **own})).split())


def _as_it_sounds(text: str, said: Mapping[str, str]) -> str:
    # The longest first, so that one inside another does not spoil it. Acronyms only in capitals.
    exact = {word: way for word, way in said.items() if word.isupper()}
    loose = {word.lower(): way for word, way in said.items() if word not in exact}
    for words, flags in ((exact, 0), (loose, re.IGNORECASE)):
        if words:
            ordered = sorted(words, key=len, reverse=True)
            either = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, ordered))})(?!\w)", flags)
            text = either.sub(lambda found, ways=words: _way(ways, found[0]), text)
    return text


def _way(ways: Mapping[str, str], word: str) -> str:
    return ways[word] if word in ways else ways[word.lower()]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())
