"""The console script, `shipmill.commands.entry:run` (spec 169 section 2, D-224 (5)), and the
runner of a command. It answers what names no command too: `--help`, `--version`, an unknown
command, the dropped `queue` (S-175-29), a renamed group.

The runner prints and a command never does: it takes the result `run` returns, finds its view and
writes the output. It is the one module of `commands` that imports `present` and `views`"""

import importlib
import importlib.metadata
import os
import sys
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO, cast

from shipmill import cli_command, commands, ops, present
from shipmill.commands import MOVED, Command, Found, Words
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import is_plain_repo
from shipmill.domain.items.item_rules import RulesFailed
from shipmill.domain.leaks import LeakRefused
from shipmill.ops.result import internal, refused
from shipmill.policy.table import Invalid
from shipmill.views import View

type Load = Callable[[str], Command]
type ViewOf = Callable[[object], View[Any]]

HELP_FLAGS = frozenset({"-h", "--help"})
VERSION_FLAG = "--version"
PROGRAM = "shipmill"
"""What a refusal names as its command when the arguments name none"""

RENAMED: Mapping[Words, Words] = {
    ("script", "specs"): ("spec",),
    ("specs",): ("spec",),
    ("script", "decisions"): ("adr",),
    ("decisions",): ("adr",),
    ("decide",): ("zone",),
}
"""The groups that have another name since a release, and a guess at one, each to the group its commands are in now
(#3825 to #3827). A name that is gone writes nothing and says the new one"""

ABOUT_GROUP: Mapping[Words, str] = {
    ("adr",): """The decisions log: the repository's standing rules, D-n, each with its reason and what supersedes it.
It holds rules of process beside those of architecture. A decision on one issue or pull request
is in the group `decision`.""",
    ("zone",): """The decision zones: which of them a change touches, and what each lets an agent do. These commands
only read; the group `decision` writes a decision on an issue or a pull request.""",
}
"""What a group's help says of it above its commands, where their lines leave a doubt (#3826, #3827)"""

ABOUT = """Release lanes driven by a hand-written CHANGELOG, and the agents' side of a GitHub repo.
--repo PATH names the repository checkout (default: .)."""

NOTES = """gh: every word after it is gh's, --help too, so its rules stand here. With [agents] app_id set it runs gh as
the repo's GitHub App, the token limited to gh's -R/--repo, else origin's repo. Without app_id a read runs as the
host's gh login and a write exits 2 unless [agents] identity = "host" or a leading --as-host allows it (spec 037).
A leading --product OWNER/NAME runs it with the coordinator's token, refusing commands that write code or pull
requests (D-47); in a component, with a read-only token over its product's other repos (D-84).
`issue|pr comment <n> --status` writes the item's one status comment (spec 090).

Exit codes: 0 done; 1 a check found something, as the command's own --help says, or it failed unexpectedly;
2 bad arguments or a refused state."""


def load_module(name: str) -> Command:
    """A command's module by its name"""
    return cast(Command, importlib.import_module(f"shipmill.commands.{name}"))


def run(argv: Sequence[str] | None = None) -> None:
    """The console script and `python -m shipmill`: argv, else the process's arguments, run, and the
    process exited with its code"""
    code = answered(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.flush()
    except OSError:  # a reader gone: the interpreter's own flush at exit would change the code
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    sys.exit(code)


def execute(found: Found, out: TextIO, err: TextIO, load: Load = load_module, view_of: ViewOf = View.of) -> int:
    """A command run as the output rule says (spec 166 section 5, O-1, O-2), and its exit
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
    its code, its fix and who takes the next step when it isn't the caller (`Refused.told`), then each URL a partial
    failure already wrote (#3841), and a leak's block, which names its own command, as it is"""
    if isinstance(exc, LeakRefused):
        return [str(exc)]
    if isinstance(exc, RulesFailed):  # #3114: as the triage read's fail wrote it when the rules lived there
        return [f"error: {exc}"]
    if isinstance(exc, Invalid):  # its message names no fix, and a gate's log is where an owner looks for it
        return [f"shipmill: {exc}", *([f"shipmill: fix: {exc.fix}"] if exc.fix else [])]
    if not isinstance(exc, ops.Refused):
        return [f"shipmill: {exc}"]
    written = exc.written if isinstance(exc, ops.Partial) else ()
    return [f"shipmill: {line}" for line in [*exc.told(), *(f"written: {url}" for url in written)]]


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


def answered(
    argv: Sequence[str],
    moved: Mapping[Words, str] = MOVED,
    out: TextIO | None = None,
    err: TextIO | None = None,
    load: Load = load_module,
    view_of: ViewOf = View.of,
) -> int:
    """argv's exit code: a command run, and any other argument list answered here (S-175-29): the help and
    the version printed, else a refusal"""
    out, err = out or sys.stdout, err or sys.stderr
    found = commands.find(argv, moved)
    if found is not None:
        return execute(found, out, err, load, view_of)
    repo, rest = commands.ahead(argv)
    group = group_of(rest, moved)
    word = rest[len(group)] if len(rest) > len(group) else None
    if word in HELP_FLAGS:
        lines = listing(group, moved, load)
        if group:
            about = f"{ABOUT_GROUP[group]}\n\n" if group in ABOUT_GROUP else ""
            out.write(f"usage: shipmill {' '.join(group)} <command> [options]\n\n{about}{lines}")
        else:
            out.write(f"usage: shipmill [--repo PATH] <command> [options]\n\n{ABOUT}\n\n")
            out.write(f"commands, each with its own --help:\n{lines}\n{NOTES}\n")
        return 0
    if word == VERSION_FLAG and not group:
        out.write(f"shipmill {importlib.metadata.version('shipmill')}\n")
        return 0
    failure = refused(" ".join(group) or PROGRAM, unknown(group, word, rest, repo, moved))
    out.write(present.render(failure, present.Format.JSON))
    return failure.exit_code


def unknown(
    group: Words, word: str | None, rest: Sequence[str], repo: Sequence[str], known: Iterable[Words]
) -> ops.Refused:
    """The refusal of arguments that name no command: what follows the group they do name, if any"""
    if word == "queue" and not group:
        return ops.refuse(ops.Code.BAD_ARGUMENTS, queue_dropped(rest[1:], Path(repo[1]) if repo else Path(".")))
    old = (*group, word) if word is not None else group
    if old in RENAMED:
        return renamed(old, rest[len(old) :], known)
    if group:
        names = ", ".join(" ".join(words) for words in under(group, known))
        return ops.refuse(ops.Code.BAD_ARGUMENTS, f"shipmill {' '.join(group)} takes a command: {names}")
    listed = f"`{cli_command()} --help` lists the commands"
    if word is None:
        said = "shipmill takes a command"
    elif word == "--repo":  # `commands.ahead` leaves it in place only when nothing follows it
        said = "--repo takes a path, and a command follows it"
    elif word.startswith("-"):
        said = f"shipmill has no option {word!r} before a command"
    else:
        said = f"shipmill has no command {word!r}"
    return ops.refuse(ops.Code.BAD_ARGUMENTS, said, listed)


def renamed(old: Words, after: Sequence[str], known: Iterable[Words]) -> ops.Refused:
    """The refusal of a group's old name: the command the arguments mean under its name now, or the whole group
    when they name none of its commands"""
    new = RENAMED[old]
    verb = tuple(after[:1])
    if (*new, *verb) in known:
        was, now = " ".join((*old, *verb)), " ".join((*new, *verb))
        said, fix = f"`shipmill {was}` is now `shipmill {now}`", f"{cli_command()} {now}, with the same arguments"
    else:
        was, now = " ".join(old), " ".join(new)
        said, fix = f"the commands of `shipmill {was}` are now under `shipmill {now}`", f"{cli_command()} {now} --help"
    return ops.refuse(ops.Code.BAD_ARGUMENTS, said, fix)


def queue_dropped(words: Sequence[str], checkout: Path) -> str:
    """S-161-17, D-205: `queue`'s refusal, naming the gate's own listing, for the repo given after
    `queue`, else the checkout's GitHub origin (#3086 N-2, one local git read), else `owner/name`.
    An origin that is no plain slug reaches no message"""
    from shipmill.host.checkout import origin  # here: no other answer of this module needs it

    repo = next((word for word in words if is_plain_repo(word)), None)
    if repo is None:
        repo = origin(checkout)
    if repo is None or not is_plain_repo(repo):
        repo = "owner/name"
    return f"queue is dropped (spec 161): run `{cli_command()} gate {repo} --dry-run --walk`, the gate's own listing"


def group_of(rest: Words, known: Iterable[Words]) -> Words:
    """The most words at the start of `rest` that a longer command starts with; none for no group"""
    names = tuple(known)
    return max((rest[:n] for n in range(len(rest) + 1) if under(rest[:n], names)), key=len, default=())


def under(group: Words, known: Iterable[Words]) -> list[Words]:
    """The commands of a group, every one for no words"""
    return [words for words in known if len(words) > len(group) and words[: len(group)] == group]


def listing(group: Words, moved: Mapping[Words, str], load: Load) -> str:
    """One line per command of a group, sorted by its words: them and its help"""
    about = {" ".join(words): load(moved[words]).HELP for words in sorted(under(group, moved))}
    width = max(len(name) for name in about)
    return "".join(f"  {name:<{width}}  {text}\n" for name, text in about.items())
