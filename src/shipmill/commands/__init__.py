"""v2's commands (spec 166 section 2): `MOVED` names each command that runs on the core, by its
words, and `cli.run` runs a command it names from here and any other through the old parser.
It is empty through 4.0; 4.1 moves the first command"""

from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

type Command = Callable[[Sequence[str]], int]
"""A moved command: it takes the arguments after its words and returns the exit code"""

MOVED: Mapping[tuple[str, ...], Command] = MappingProxyType({})
"""The moved commands, each under its words (`("items", "show")`); empty after 4.0"""


def find(argv: Sequence[str], moved: Mapping[tuple[str, ...], Command]) -> tuple[Command, Sequence[str]] | None:
    """The moved command `argv` starts with, the one with the most words when two match, and the
    arguments after its words; None when `argv` names no moved command"""
    matches = [words for words in moved if words and tuple(argv[: len(words)]) == words]
    if not matches:
        return None
    words = max(matches, key=len)
    return moved[words], argv[len(words) :]
