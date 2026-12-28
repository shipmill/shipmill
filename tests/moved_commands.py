"""Stand-in moved commands run through `commands.entry` (spec 169 section 2): each its words and a
function from its arguments to its result, its view given or found as the runner finds it. And the
shipped ones, `command`, run the same way with stand-ins for what they read outside the checkout"""

import importlib
import io
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import redirect_stdout
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from shipmill import ops
from shipmill.commands import Words, entry
from shipmill.views import View

type Run = Callable[[Sequence[str]], ops.Result | ops.Effect[Any] | Iterable[ops.Result]]


class Terminal(io.StringIO):
    """A stdout that is a terminal"""

    def isatty(self) -> bool:
        return True


@dataclass
class StandIn:
    """A command module as the runner reads one"""

    HELP: str
    run: Run
    ERRORS_AS_LINES: bool = False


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
    left: Mapping[Words, str] = MappingProxyType({}),
    tty: bool = False,
    as_lines: bool = False,
    out: io.StringIO | None = None,
) -> Ran:
    """argv through `entry.answered` with commands the moved ones: the exit code and what was
    printed. left are the commands `old` runs. view is every result's, else each type's own. as_lines: each
    prints its errors as lines. out: the stdout they write to, in place of a terminal's or a plain one"""
    names = {words: "_".join(words) for words in commands}
    by_name = {names[words]: StandIn(f"help of {' '.join(words)}", run, as_lines) for words, run in commands.items()}
    out, err = out or (Terminal() if tty else io.StringIO()), io.StringIO()
    view_of = View.of if view is None else lambda answer: view
    code = entry.answered(argv, old, left, names, out, err, by_name.__getitem__, view_of)
    return Ran(code, out.getvalue(), err.getvalue())


def ran(*argv: str, tty: bool = False) -> Ran:
    """argv through `entry.answered` as the CLI runs it, a command of `commands/` it must name"""
    out, err = Terminal() if tty else io.StringIO(), io.StringIO()
    code = entry.answered(argv, no_old, out=out, err=err)
    return Ran(code, out.getvalue(), err.getvalue())


def pair_printed(*argv: str) -> str:
    """What `marker render` prints off a terminal: its pair, as a session pastes it (S-171-22)"""
    done = ran("marker", "render", *argv)
    assert (done.code, done.err) == (0, ""), done
    return done.out


def refusal(*argv: str) -> str:
    """The one refusal's message of a command that exits 2"""
    done = ran(*argv)
    assert done.code == 2, done
    (found,) = json.loads(done.out)["refusals"]
    message = found["message"]
    assert isinstance(message, str)
    return message


def command(module: Any, *argv: str, tty: bool = False, **given: Any) -> Ran:
    """A shipped command's module run as the runner runs it, given passed to its `run`"""
    words = tuple(module.NAME.split())
    as_lines = getattr(module, "ERRORS_AS_LINES", False)
    return moved({words: partial(module.run, **given)}, [*words, *argv], tty=tty, as_lines=as_lines)


def answer(ran: Ran) -> dict[str, Any]:
    """The JSON object a command answered with, without the two keys every result has"""
    assert (ran.code, ran.err) == (0, ""), ran
    found: dict[str, Any] = json.loads(ran.out)
    assert found.pop("ok") is True
    assert isinstance(found.pop("command"), str)
    return found


def text(ran: Ran) -> str:
    """What a command printed as text"""
    assert (ran.code, ran.err) == (0, ""), ran
    return ran.out


def refused_by(ran: Ran) -> str:
    """The one refusal a command stopped with, exit 2, as its message and its fix"""
    assert (ran.code, ran.err) == (2, ""), ran
    found = json.loads(ran.out)
    assert found["ok"] is False
    [only] = found["refusals"]
    return str(only["message"]) if only["fix"] is None else f"{only['message']}; fix: {only['fix']}"


def product(root: Path, *argv: str, **given: Any) -> int:
    """`product <argv>` by its module, with what it prints on stdout: as text, but `--json` where it is
    asked. given goes to the command's `run`"""
    return _printed("product", root, argv, given)


def review(root: Path, *argv: str) -> int:
    """`review <argv>` the same way"""
    return _printed("review", root, argv, {})


def _printed(area: str, root: Path, argv: Sequence[str], given: Mapping[str, Any]) -> int:
    module = importlib.import_module(f"shipmill.commands.{area}_{argv[0].replace('-', '__')}")
    how = () if "--json" in argv or argv[0] == "ids" else ("--text",)
    found = command(module, "--repo", str(root), *how, *argv[1:], **given)
    print(found.out, end="")
    return found.code


def refuses(pattern: str, run: Callable[..., int], *argv: Any) -> str:
    """The refusal of a run that exits 2 printing nothing else, its message and its fix, which hold the
    pattern"""
    out = io.StringIO()
    with redirect_stdout(out):
        code = run(*argv)
    said = refused_by(Ran(code, out.getvalue(), ""))
    assert re.search(pattern, said), said
    return said


def asked(shown: dict[str, Any]) -> dict[str, Any]:
    """A `product show` object without the sections it leaves null, those not asked"""
    return {key: value for key, value in shown.items() if value is not None and key not in ("ok", "command")}


def help_of(*words: str) -> str:
    """What `shipmill <words> --help` prints, on one line"""
    out = io.StringIO()
    with redirect_stdout(out), pytest.raises(SystemExit) as stopped:
        ran(*words, "--help")
    assert stopped.value.code in (0, None)
    return " ".join(out.getvalue().split())
