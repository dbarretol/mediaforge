"""Which words belong to each speaker."""

from dataclasses import replace

from mediaforge.transcribe.words import Turn, Word


def assign(words: list[Word], turns: list[Turn]) -> list[Word]:
    """Give each word its speaker, numbered from 1 in the order in which they first speak."""
    if not turns:
        return words
    owners = [_owner(word, turns) for word in words]
    for i in range(1, len(owners) - 1):
        # One loose word in the middle of a sentence is a slip, not a turn.
        same = owners[i - 1] == owners[i + 1]
        if same and not ends_sentence(words[i - 1]) and not ends_sentence(words[i]):
            owners[i] = owners[i - 1]
    numbers: dict[int, int] = {}
    for owner in owners:
        numbers.setdefault(owner, len(numbers) + 1)
    return [
        replace(word, speaker=numbers[owner]) for word, owner in zip(words, owners, strict=True)
    ]


def ends_sentence(word: Word) -> bool:
    return word.text.endswith((".", "?", "!", "…"))


def _owner(word: Word, turns: list[Turn]) -> int:
    """The speaker who covers most of the word or, if nobody does, the nearest one."""

    def shared(turn: Turn) -> float:  # negative: how far away it is
        return min(word.end, turn.end) - max(word.start, turn.start)

    return max(turns, key=shared).speaker
