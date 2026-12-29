"""v2's commands (spec 166 section 2, spec 169 section 2, D-224): one module per command, named by
its words joined by `_`, such as `commands/state_triage.py` for `state triage`. A hyphen in a word is
two underscores: `commands/script_pr__gate.py` is `script pr-gate`. A command module holds:

- `HELP`: its one line in `shipmill --help` and its group's
- `read(...)`: the typed result, which another command may call
- `run(argv)`: parses the arguments with `arguments` and returns `read`'s result, or the
  `ops.Effect` of an operation that writes, which `commands.frame` runs
- `OWN_TEXT = True` where its `--text` takes a value, so it chooses no output
- `PASSES_THROUGH = True` where it runs another program on that program's own words: they reach `run`
  after a `--`, and a refusal is lines on stderr, since stdout is the program's
- `ERRORS_AS_LINES = True` where a log keeps its output and is read by line: a refusal is lines on
  stderr, `shipmill: <reason>`, and an unexpected failure its traceback there, with nothing on stdout

It prints nothing: the runner, `commands.entry`, finds the result's view and prints it. `MOVED`
is read from the names of the folder's own files, so adding a command edits no table.

A command's own pure logic lives in a helper package `commands/_<owner>/` (spec 170 section 3,
D-226 (3)), such as `commands/_history/` for `history`: a subpackage, so `MOVED` never reads it"""

import argparse
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, NoReturn, Protocol

from shipmill import ops

type Words = tuple[str, ...]
"""A command's words, such as `("state", "triage")`"""

NOT_COMMANDS = frozenset({"__init__", "entry", "frame", "item_read"})


type Answer = ops.Result | ops.Effect[Any] | Iterable[ops.Result]
"""What a command returns: its result, what its operation did, or a stream's results"""


class Command(Protocol):
    """What a command module holds"""

    HELP: str

    def run(self, argv: Sequence[str], /) -> Answer:
        """What the command answers to the arguments after its words"""


def words_of(module: str) -> Words:
    """A module's name as its command's words: `script_pr__gate` is `script pr-gate`"""
    return tuple(module.replace("__", "-").split("_"))


def modules(folder: Path) -> Mapping[Words, str]:
    """Each command of the folder by its words, with its module's name in the package"""
    names = sorted(path.stem for path in folder.glob("*.py") if path.stem not in NOT_COMMANDS)
    return MappingProxyType({words_of(name): name for name in names})


MOVED: Mapping[Words, str] = modules(Path(__file__).parent)
"""The moved commands, each under its words, with its module's name"""


@dataclass(frozen=True, slots=True)
class Found:
    """A moved command an argument list names: its words, its module's name, and the arguments it
    gets, a `--repo` given before its words first, so one given after them wins. ahead counts the
    arguments given before its words"""

    words: Words
    module: str
    rest: tuple[str, ...]
    ahead: int = 0

    @property
    def passed(self) -> tuple[str, ...]:
        """The arguments of a command that `PASSES_THROUGH`: a `--` before the other program's words"""
        return (*self.rest[: self.ahead], "--", *self.rest[self.ahead :])


def ahead(argv: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The `--repo PATH` before a command, as `("--repo", PATH)` or nothing, and what follows it.
    argparse's spellings are read: `--repo=PATH`, an abbreviation, the last of several. One with
    no value is left in place for `commands.entry` to refuse"""
    repo: tuple[str, ...] = ()
    rest = tuple(argv)
    while rest:
        flag, joined, value = rest[0].partition("=")
        if len(flag) <= 2 or not "--repo".startswith(flag):
            break
        if joined:
            repo, rest = ("--repo", value), rest[1:]
        elif len(rest) > 1:
            repo, rest = ("--repo", rest[1]), rest[2:]
        else:
            break
    return repo, rest


def find(argv: Sequence[str], moved: Mapping[Words, str] = MOVED) -> Found | None:
    """The moved command `argv` names, the one with the most words when two match; None when it
    names none"""
    repo, rest = ahead(argv)
    matches = [words for words in moved if words and rest[: len(words)] == words]
    if not matches:
        return None
    words = max(matches, key=len)
    return Found(words, moved[words], (*repo, *rest[len(words) :]), len(repo))


class Arguments(argparse.ArgumentParser):
    """An argument parser whose error is a refusal, `BAD_ARGUMENTS`, printed as every other one"""

    def error(self, message: str) -> NoReturn:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, message, " ".join(self.format_usage().split()))


def arguments(command: str, about: str, *, checkout: bool = True, own_text: bool = False) -> Arguments:
    """A moved command's parser, with the options every one takes: `--repo`, and `--json` or
    `--text`, which the runner reads. No option is read by its first letters. With checkout False
    it takes no `--repo PATH`, for a command that reads none and whose own `--repo` names a repo. With
    own_text it takes no output `--text`, for a command that declares `OWN_TEXT`"""
    parser = Arguments(prog=f"shipmill {command}", description=about, allow_abbrev=False)
    if checkout:
        parser.add_argument("--repo", type=Path, default=Path("."), help="the repository checkout (default: .)")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--json", action="store_true", help="print JSON, the default when stdout is not a terminal")
    if not own_text:
        how.add_argument("--text", action="store_true", help="print text, the default on a terminal")
    return parser
