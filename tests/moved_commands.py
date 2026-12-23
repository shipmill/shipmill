"""Stand-in moved commands run through `commands.entry` (spec 169 section 2): each its words and a
function from its arguments to its result, its view given or found as the runner finds it"""

import io
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill import ops
from shipmill.commands import Words, entry
from shipmill.views import View

type Run = Callable[[Sequence[str]], ops.Result | Iterable[ops.Result]]


class Terminal(io.StringIO):
    """A stdout that is a terminal"""

    def isatty(self) -> bool:
        return True


@dataclass
class StandIn:
    """A command module as the runner reads one"""

    HELP: str
    run: Run


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str


def no_old(given: list[str]) -> int:
    raise AssertionError(f"the old parser ran on {given}")


def moved(
    commands: Mapping[Words, Run],
    argv: Sequence[str],
    view: View[Any] | None = None,
    old: Callable[[list[str]], int] = no_old,
    knows: Callable[[Words], bool] = lambda words: False,
    tty: bool = False,
) -> Ran:
    """argv through `entry.route` with commands the moved ones: the exit code and what was
    printed. view is every result's, else each type's own"""
    names = {words: "_".join(words) for words in commands}
    by_name = {names[words]: StandIn(f"help of {' '.join(words)}", run) for words, run in commands.items()}
    out, err = Terminal() if tty else io.StringIO(), io.StringIO()
    view_of = View.of if view is None else lambda answer: view
    code = entry.route(argv, old, knows, names, out, err, by_name.__getitem__, view_of)
    return Ran(code, out.getvalue(), err.getvalue())


def ran(*argv: str, tty: bool = False) -> Ran:
    """argv through `entry.route` as the CLI runs it, a command of `commands/` it must name"""
    out, err = Terminal() if tty else io.StringIO(), io.StringIO()
    code = entry.route(argv, no_old, lambda words: False, out=out, err=err)
    return Ran(code, out.getvalue(), err.getvalue())


def refusal(*argv: str) -> str:
    """The one refusal's message of a command that exits 2"""
    done = ran(*argv)
    assert done.code == 2, done
    (found,) = json.loads(done.out)["refusals"]
    message = found["message"]
    assert isinstance(message, str)
    return message
