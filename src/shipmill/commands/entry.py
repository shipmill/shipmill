"""The console script, `shipmill.commands.entry:run` (spec 169 section 2, D-224 (5)), and the
runner of a moved command. It routes before it imports the old CLI: a moved command runs without
`shipmill.cli`, whose import is most of a short command's start, and any other is handed to
`cli.run`.

The runner prints and a command never does: it takes the result `run` returns, finds its view and
writes the output. It is the one module of `commands` that imports `present`, `views` and the old
CLI"""

import importlib
import os
import sys
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, TextIO, cast

from shipmill import commands, ops, present
from shipmill.commands import MOVED, Command, Found, Words
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item_rules import RulesFailed
from shipmill.domain.leaks import LeakRefused
from shipmill.ops.result import internal, refused
from shipmill.views import View

type Load = Callable[[str], Command]
type Old = Callable[[list[str]], int]
type ViewOf = Callable[[object], View[Any]]

HELP_FLAGS = frozenset({"-h", "--help"})


def load_module(name: str) -> Command:
    """A command's module by its name"""
    return cast(Command, importlib.import_module(f"shipmill.commands.{name}"))


def run(argv: Sequence[str] | None = None) -> None:
    """The console script: argv, else the process's arguments, run, and the process exited with
    its code"""
    given = list(sys.argv[1:] if argv is None else argv)
    found = commands.find(given)
    if found is None:
        from shipmill import cli

        cli.run(given)
    else:
        code = execute(found, sys.stdout, sys.stderr)
        try:
            sys.stdout.flush()
        except OSError:  # a reader gone: the interpreter's own flush at exit would change the code
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(code)


def execute(found: Found, out: TextIO, err: TextIO, load: Load = load_module, view_of: ViewOf = View.of) -> int:
    """A moved command run as the output rule says (spec 166 section 5, O-1, O-2), and its exit
    code: its result printed by its view, whose `exits` give the code; a `Refused` it raises as
    the refusal object, exit 2; any other exception as the same object with the one refusal
    `INTERNAL`, its traceback on `err`, exit 1. A command with
    `ERRORS_AS_LINES` has both on `err` alone, as lines. A `ShipmillError` is the refusal
    `ops.reported` makes of it. An operation that failed after a write, printing its result included, also names what it
    wrote, on `err` where `out` takes nothing, and exits 2"""
    name = " ".join(found.words)
    done = ops.NOTHING
    passes = as_lines = False
    try:
        module = load(found.module)
        passes = getattr(module, "PASSES_THROUGH", False)
        as_lines = passes or getattr(module, "ERRORS_AS_LINES", False)
        answer = module.run(found.passed if passes else found.rest)
        if isinstance(answer, ops.Effect):
            answer, done = answer.result, answer.done
        return written(name, answer, found.rest, out, view_of, own_text=getattr(module, "OWN_TEXT", False))
    except ShipmillError as exc:
        if as_lines:
            for line in said(exc):
                print(line, file=err)
            return 2
        failure = ops.failed(name, exc, done)
    except Exception as exc:  # noqa: BLE001 - an unexpected failure is a result too: INTERNAL, its traceback, exit 1
        if done.touched and isinstance(exc, OSError) and not as_lines:  # stdout took nothing: no fault of the command's
            failure = ops.failed(name, exc, done)
        else:
            traceback.print_exception(exc, file=err)
            if as_lines:
                return 1
            failure = ops.failed(name, exc, done) if done.touched else internal(name, exc)
    text = present.render(failure, present.Format.JSON)
    try:
        out.write(text)
        out.flush()
    except OSError, ValueError:  # a closed stdout; the writes still have to be told
        err.write(text)
    return failure.exit_code


def said(exc: ShipmillError) -> list[str]:
    """A refusal as its lines on stderr, for a command whose stdout is another program's or a log: each refusal with
    its code, and a leak's block, which names its own command, as it is"""
    if isinstance(exc, LeakRefused):
        return [str(exc)]
    if isinstance(exc, RulesFailed):  # #3114: as `cli.run` prints it
        return [f"error: {exc}"]
    return [f"shipmill: {line}" for line in (exc.lines() if isinstance(exc, ops.Refused) else [str(exc)])]


def written(
    name: str,
    answer: ops.Result | Iterable[ops.Result],
    rest: Sequence[str],
    out: TextIO,
    view_of: ViewOf,
    *,
    own_text: bool = False,
) -> int:
    """The answer printed on out, each result of a stream as it comes, and its exit code, a
    stream's the highest of its results'. With own_text, `--text` is the command's and picks no form"""
    options = rest[: rest.index("--")] if "--" in rest else rest
    single = isinstance(answer, ops.Result)
    code = 0
    for result in (answer,) if isinstance(answer, ops.Result) else answer:
        if not isinstance(result, ops.Result) or result.command != name:
            raise TypeError(f"{name} returns its own ops.Result, not {result!r}")
        view = view_of(result)
        if view.passed is not None:  # its output went out as it came
            code = max(code, view.exit_code(result))
            continue
        if not single and not view.stream:
            raise TypeError(f"{name} returns many {type(result).__name__}, whose view declares no stream")
        as_text = "--text" in options and not own_text
        bare = view.bare is not None or view.record is not None
        how = present.chosen(as_json="--json" in options, as_text=as_text, tty=out.isatty(), bare=bare)
        out.write(present.render(result, how, view=view))
        out.flush()
        code = max(code, view.exit_code(result))
    return code


def route(
    argv: Sequence[str],
    old: Old,
    knows: Callable[[Words], bool],
    moved: Mapping[Words, str] = MOVED,
    out: TextIO | None = None,
    err: TextIO | None = None,
    load: Load = load_module,
    view_of: ViewOf = View.of,
) -> int:
    """What `cli.run` runs: a moved command here, and any other by `old`, the old CLI's main,
    given the very arguments. Two answers join both: the help of `shipmill`, or of a group with
    moved commands, lists them after the old CLI's; and a group with moved commands alone, one
    the old CLI doesn't know (`knows`), is answered here"""
    out, err = out or sys.stdout, err or sys.stderr
    found = commands.find(argv, moved)
    if found is not None:
        return execute(found, out, err, load, view_of)
    rest = commands.ahead(argv)[1]
    if rest and rest[-1] in HELP_FLAGS and under(rest[:-1], moved):
        group = rest[:-1]
        if group and not knows(group):
            out.write(f"usage: shipmill {' '.join(group)} <command> [options]\n\n{listing(group, moved, load)}")
            return 0
        code = exited(old, argv)
        if code == 0:
            out.write(f"\nmore commands, each with its own --help:\n{listing(group, moved, load)}")
        return code
    if rest and under(rest[:1], moved) and not knows(rest[:1]):
        names = ", ".join(" ".join(words) for words in under(rest[:1], moved))
        refusal = ops.refuse(ops.Code.BAD_ARGUMENTS, f"shipmill {rest[0]} takes a command: {names}")
        failure = refused(rest[0], refusal)
        out.write(present.render(failure, present.Format.JSON))
        return failure.exit_code
    return old(list(argv))


def under(group: Words, moved: Mapping[Words, str]) -> list[Words]:
    """The moved commands of a group, every one for no words"""
    return [words for words in moved if len(words) > len(group) and words[: len(group)] == group]


def listing(group: Words, moved: Mapping[Words, str], load: Load) -> str:
    """One line per moved command of a group: its words and its help"""
    about = {" ".join(words): load(moved[words]).HELP for words in under(group, moved)}
    width = max(len(name) for name in about)
    return "".join(f"  {name:<{width}}  {text}\n" for name, text in about.items())


def exited(old: Old, argv: Sequence[str]) -> int:
    """The old CLI's exit code, argparse's exit after printing its help read as one"""
    try:
        return old(list(argv))
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            return exc.code or 0
        raise
