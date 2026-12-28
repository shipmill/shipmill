"""The console script, `shipmill.commands.entry:run` (spec 169 section 2, D-224 (5)), and the
runner of a moved command. It answers what names no command too: `--help`, `--version`, an unknown
command, the dropped `queue` (S-175-29). It routes before it imports the old CLI: only a command of
`LEFT` is handed to `cli.run`, whose import is most of a short command's start.

The runner prints and a command never does: it takes the result `run` returns, finds its view and
writes the output. It is the one module of `commands` that imports `present`, `views` and the old
CLI"""

import importlib
import importlib.metadata
import os
import sys
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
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
type Old = Callable[[list[str]], int]
type ViewOf = Callable[[object], View[Any]]

HELP_FLAGS = frozenset({"-h", "--help"})
VERSION_FLAG = "--version"
PROGRAM = "shipmill"
"""What a refusal names as its command when the arguments name none"""

LEFT: Mapping[Words, str] = MappingProxyType(
    {
        ("app-create",): "create the gate's GitHub App in one click (spec 006)",
        ("app-install",): "guide installing the gate's GitHub App on more repos (spec 007)",
        ("app-login",): "let [agents] app_id's GitHub App write as you, by GitHub's device flow (spec 051)",
        ("app-logout",): "delete a login's stored user token, and revoke it where the client secret is set (spec 051)",
        ("app-token",): "print an installation token of a GitHub App, limited to one repo",
        ("cleanup",): "delete a release commit's work branch",
        ("close-milestone",): "close the milestone titled a stable release once land released it (spec 068)",
        ("close-proposal",): "close the lane's proposal issue once land released it",
        ("deprecations",): "print which connected repos still rely on each deprecated key (spec 047)",
        ("doctor",): "check that the repository is ready for the bot",
        ("init",): "write the starting policy and the workflow that calls shipmill's",
        ("land",): "push, tag, sync, and publish a release commit that passed CI",
        ("launchd",): "run the gate for a dedicated checkout every few minutes (macOS)",
        ("milestones",): "print the milestones a lane waits on, a stable tag overtook or shipped, or is missing",
        ("operate",): "check environment health, promote after the bake",
        ("plan",): "decide whether a lane releases now, the release plan; not a goal's (`goal-plan`, `product plans`)",
        ("prepare",): "stamp a planned release into the checkout",
        ("propose",): "open or update the issue for each release a plan proposed",
        ("script", "gh-call"): "run gh as the skills' scripts do, within the host's budget",
        ("settle-minutes",): "print the longest quiet_minutes in the policy, 0 when its mode is off",
    }
)
"""The commands the old CLI still runs, each under its words, with its line in `shipmill --help`. A
command leaves it with the change that moves it"""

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
    code = answered(sys.argv[1:] if argv is None else argv, old_cli)
    try:
        sys.stdout.flush()
    except OSError:  # a reader gone: the interpreter's own flush at exit would change the code
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    sys.exit(code)


def old_cli(argv: list[str]) -> int:
    """A command of `LEFT` run by the old CLI, imported for it alone, which exits the process itself"""
    from shipmill import cli

    cli.run(argv)
    return 0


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
    if isinstance(exc, Invalid):  # its message names no fix, and a gate's log is where an owner looks for it
        return [f"shipmill: {exc}", *([f"shipmill: fix: {exc.fix}"] if exc.fix else [])]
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


def answered(
    argv: Sequence[str],
    old: Old,
    left: Mapping[Words, str] = LEFT,
    moved: Mapping[Words, str] = MOVED,
    out: TextIO | None = None,
    err: TextIO | None = None,
    load: Load = load_module,
    view_of: ViewOf = View.of,
) -> int:
    """argv's exit code: a moved command run here, one of `left` by `old`, given the very arguments, and
    any other argument list answered here (S-175-29): the help and the version printed, else a refusal"""
    out, err = out or sys.stdout, err or sys.stderr
    found = commands.find(argv, moved)
    if found is not None:
        return execute(found, out, err, load, view_of)
    if commands.find(argv, left) is not None:
        return old(list(argv))
    repo, rest = commands.ahead(argv)
    group = group_of(rest, (*moved, *left))
    word = rest[len(group)] if len(rest) > len(group) else None
    if word in HELP_FLAGS:
        lines = listing(group, moved, left, load)
        if group:
            out.write(f"usage: shipmill {' '.join(group)} <command> [options]\n\n{lines}")
        else:
            out.write(f"usage: shipmill [--repo PATH] <command> [options]\n\n{ABOUT}\n\n")
            out.write(f"commands, each with its own --help:\n{lines}\n{NOTES}\n")
        return 0
    if word == VERSION_FLAG and not group:
        out.write(f"shipmill {importlib.metadata.version('shipmill')}\n")
        return 0
    failure = refused(" ".join(group) or PROGRAM, unknown(group, word, rest, repo, (*moved, *left)))
    out.write(present.render(failure, present.Format.JSON))
    return failure.exit_code


def route(argv: Sequence[str], old: Old, knows: Callable[[Words], bool]) -> int:
    """`cli.run`'s way in. `knows`, whether the old parser has the words, is not asked: `LEFT` says it"""
    return answered(argv, old)


def unknown(
    group: Words, word: str | None, rest: Sequence[str], repo: Sequence[str], known: Iterable[Words]
) -> ops.Refused:
    """The refusal of arguments that name no command: what follows the group they do name, if any"""
    if word == "queue" and not group:
        return ops.refuse(ops.Code.BAD_ARGUMENTS, queue_dropped(rest[1:], Path(repo[1]) if repo else Path(".")))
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


def listing(group: Words, moved: Mapping[Words, str], left: Mapping[Words, str], load: Load) -> str:
    """One line per command of a group, sorted by its words: them and its help"""
    lines = dict(left) | {words: load(moved[words]).HELP for words in under(group, moved)}
    about = {" ".join(words): lines[words] for words in sorted(under(group, lines))}
    width = max(len(name) for name in about)
    return "".join(f"  {name:<{width}}  {text}\n" for name, text in about.items())
