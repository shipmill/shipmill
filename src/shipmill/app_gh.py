"""`shipmill gh` (spec 012): run the `gh` on PATH as the repo's GitHub App when its config
sets [agents] app_id, so a session a person starts writes as the App too (D-14).

The arguments reach gh as given, but for the bodies a create writes, which end with the agent
marker (spec 050, `marked_args`), and those an edit writes, which carry it exactly when the
record's current body does (`body_edit`). Only the repo gh's `-R`/`--repo` names is read from them
besides, to limit the token to it, and a merge they ask for (`merge_of`), which spec 030
holds when the pull request has a `never` zone. shipmill's own `--decided-in <n>` of `issue
create` is taken out (spec 051, `decided_in`), and so is its `--status` of `issue|pr comment`,
which turns the comment into a create or an edit of the item's one status comment (spec 090,
`status_write`). A write's text gh would read from stdin is read
first by the leak check and fed to gh's stdin, its args unchanged (spec 081, `sent_texts`,
`feed_gh`). The token goes to gh in GH_TOKEN, never to output. gh runs by docs/retry-policy.md
(D-174): a read through gh_call.run, a write once, saying when it may have gone through
(`run_gh`, #2490).
"""

import datetime as dt
import io
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Protocol, TextIO, cast
from urllib.parse import unquote

from shipmill import UVX, cli_command, command_marks, gh_call, item_marks, marker_text, verdicts
from shipmill.agent_marker import BODY_LIMIT, carries, closed_with, decided_by, marked, stripped
from shipmill.agents import MergeMethod
from shipmill.classify import Pulls
from shipmill.config import CONFIG_PATH, read_unchecked
from shipmill.credit import NO_SESSION, ORIGIN_KEY, SESSION_ID, SESSION_KEY, Origin
from shipmill.errors import ReleaseError
from shipmill.github import MergeMethods
from shipmill.github_budget import reads_stdin, run_relayed
from shipmill.label_registry import NEEDS_DECISION
from shipmill.leaks import Text
from shipmill.model import (
    AGENT_KIND,
    LOGIN,
    MARKS,
    MENTIONED,
    Change,
    Created,
    ItemClosed,
    ItemRef,
    Kind,
    Labelled,
    LabelName,
    Labels,
    Malformed,
    Marker,
    Reopened,
    Writer,
)
from shipmill.operations import Code, Next, Refusal, collect, refuse
from shipmill.question_family import DECISION_BY_NAMED, first_line, is_decided, is_question, is_relay

GhRunner = Callable[[Sequence[str], Mapping[str, str]], int]  # argv and env in, gh's exit code out

_REPO_FLAGS = ("-R", "--repo")
_REPO = re.compile(r"(?:github\.com/)?([A-Za-z0-9-]+/[A-Za-z0-9._-]+)", re.IGNORECASE)


def on_terminal() -> bool:
    """Whether shipmill's stdin, stdout, or stderr is a terminal, where gh prints its tables,
    colours, and prompts, so its stdio is left alone"""
    return any(stream is not None and stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))


def _code(code: int) -> int:
    """gh's exit code, a signal's death as 128 + its number, as a shell reports it"""
    return code if code >= 0 else 128 - code


def run_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] = on_terminal,
) -> int:
    """Run gh by docs/retry-policy.md (D-174, #2490); its exit code. From a terminal, and for a
    read `retried` leaves out (a `--paginate` read, one of stdin, `run watch`, `pr checks
    --watch`), with the terminal's stdin, stdout, and stderr, as before. A read `retried` takes
    runs through gh_call.run, its output captured and written once it is done, so a read run
    again prints once (`read_gh`). A write runs once, its stderr relayed line by line as it
    comes (`github_budget.run_relayed`), and one that failed on a transient error ends with
    WRITE_UNSURE (`unsure`)"""
    if terminal():
        return _code(subprocess.run(list(argv), env=dict(env), check=False).returncode)
    if retried(argv):
        return read_gh(argv, env, pause)
    if is_read(argv[1:]):
        return _code(subprocess.run(list(argv), env=dict(env), check=False).returncode)
    ran = run_relayed(argv, env)
    _say_unsure(argv, ran.code, ran.stderr or "")
    return ran.code


# -- #2490: a read run again by gh_call.run, a write that may have gone through -----------------

WRITE_UNSURE = (
    "shipmill gh: {command} failed on a transient GitHub or network error and was not run again, since it may "
    "have gone through; read the item before you retry it (`gh issue view <n> --comments`, `gh pr view <n> "
    "--comments`, or `gh api repos/<owner>/<repo>/issues/<n>/comments`), and if the network is down wait a "
    "minute first (docs/retry-policy.md)"
)
_STREAMS = ("--paginate", "--watch")  # flags whose output comes as it goes, so it is never captured


def retried(argv: Sequence[str]) -> bool:
    """Whether gh's argv is a read gh_call.run runs again (its `gh_read`: a list or view, a GET
    through gh api, a GraphQL query) that `is_read` takes for a read too, so a GraphQL query from
    a file or one naming a mutation past its first word is never run twice; save one whose output
    streams (`--paginate`, `--watch`) and one that reads its stdin, which went to the first run
    (`github_budget.reads_stdin`)"""
    words = list(argv)
    if any(word == flag or word.startswith(f"{flag}=") for word in words for flag in _STREAMS):
        return False
    return bool(gh_call.module().gh_read(words)) and is_read(words[1:]) and not reads_stdin(words[1:])


def _spawn(argv: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    """gh run once as gh_call.py's spawn runs it (a single-page gh api read with --include, its
    status and headers taken off the body), no stdin, its output kept byte for byte: what isn't
    UTF-8 is held as surrogates and written back as it came"""
    script = gh_call.module()
    done = subprocess.run(
        script.included(argv), env=dict(env), stdin=subprocess.DEVNULL, capture_output=True, check=False
    )
    out = done.stdout.decode("utf-8", errors="surrogateescape")
    err = done.stderr.decode("utf-8", errors="surrogateescape")
    if not script.includes(argv):
        return subprocess.CompletedProcess(argv, done.returncode, out, err)
    status, headers, body = script.split_response(out)
    return cast(subprocess.CompletedProcess[str], script.Response(argv, done.returncode, body, err, status, headers))


def _write(stream: TextIO, text: str) -> None:
    """text on stream, its bytes as gh wrote them where the stream has a buffer"""
    if not text:
        return
    raw = getattr(stream, "buffer", None)
    if raw is None:
        stream.write(text)
        return
    stream.flush()
    raw.write(text.encode("utf-8", errors="surrogateescape"))
    raw.flush()


def read_gh(argv: Sequence[str], env: Mapping[str, str], pause: Callable[[float], None] = time.sleep) -> int:
    """A read run through gh_call.run: once more after GH_PAUSE on a transient failure, after
    GitHub's wait up to GH_LIMIT_WAIT on a rate limit, never after the budget shim waited
    (S-011-23); the last run's stdout and stderr written once it is done"""
    done = gh_call.run(argv, execute=lambda words: _spawn(words, env), pause=pause)
    _write(sys.stdout, done.stdout)
    _write(sys.stderr, done.stderr)
    return _code(done.returncode)


def unsure(argv: Sequence[str], code: int, stderr: str) -> bool:
    """Whether a write gh ran failed on a transient error (a 5xx, a timeout, a reset or refused
    connection, a cut-off response), after which it may have gone through; never a read, a
    success, or a failure GitHub answered with a 4xx"""
    script = gh_call.module()
    if code == 0 or is_read(argv[1:]) or script.GH_CLIENT_ERROR.search(stderr):
        return False
    return script.GH_TRANSIENT.search(stderr) is not None


_SPEAKER = "shipmill gh: "  # WRITE_UNSURE's opening; the session's gh helper says it as `shipmill: `


def _say_unsure(argv: Sequence[str], code: int, stderr: str) -> None:
    """WRITE_UNSURE on stderr when the write `unsure` reads may have gone through, unless gh's
    stderr already ends a line with it for this command: the session's gh helper, which a gate
    session's `shipmill gh` runs as its gh, says it itself since #2670, so a write says it once
    (#2681)"""
    if not unsure(argv, code, stderr):
        return
    words = [word for word in argv[1:3] if not word.startswith("-")]
    line = WRITE_UNSURE.format(command=" ".join(["gh", *words]))
    said = line.removeprefix(_SPEAKER)
    if any(given.endswith(said) for given in stderr.splitlines()):
        return
    print(line, file=sys.stderr)


def named_repo(args: Sequence[str]) -> str | None:
    """The owner/name gh's `-R`/`--repo` names in args (`-R x`, `--repo x`, `--repo=x`, `-Rx`,
    `-R=x`), the last when given twice, as gh takes it; None when no flag names one. Nothing
    after `--` is a flag"""
    found = repo_value(args)
    if found is None:
        return None
    matched = _REPO.fullmatch(found)
    if matched is None or any(part in {".", ".."} for part in matched.group(1).split("/")):
        raise ReleaseError(f"gh's -R/--repo is {found!r}; the App's token needs owner/name on github.com")
    return matched.group(1)


def repo_value(args: Sequence[str]) -> str | None:
    """The value of gh's last `-R`/`--repo` in args as written, unchecked; None without one"""
    found: str | None = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if arg in _REPO_FLAGS:
            if index + 1 == len(args):
                raise ReleaseError(f"gh's {arg} needs a repo, such as owner/name")
            found = args[index + 1]
            index += 2
            continue
        if arg.startswith("--repo="):
            found = arg.removeprefix("--repo=")
        elif arg.startswith("-R") and len(arg) > 2:
            found = arg[2:].removeprefix("=")
        index += 1
    return found


def bundled_repo_flag(args: Sequence[str]) -> str | None:
    """The first short-flag cluster in args that holds -R after another flag (`-sR x`, `-dRx`),
    which gh's flag parser reads as -R naming a repo, though `named_repo` can't tell its value
    from another flag's; None when there is none. Nothing after `--` is a flag"""
    for arg in args:
        if arg == "--":
            return None
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 2 and arg[1] != "R" and "R" in arg:
            return arg
    return None


# S-038-9, D-47: under --product, the groups whose commands write code or pull requests. A
# group in _READS runs only the subcommands named; one in _WRITES runs all but those named
_READS = {
    "pr": frozenset({"list", "view", "diff", "checks", "status"}),
    "release": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list"}),
}
_WRITES = {"workflow": frozenset({"run"}), "run": frozenset({"rerun", "cancel"})}


def product_refusal(args: Sequence[str]) -> str | None:
    """The gh command `--product` refuses (`gh pr merge`), or None for one it runs. The command
    comes first and its subcommand right after it, so no flag can make gh read another
    subcommand than the one checked: gh's parser takes `pr -R list merge` as `pr merge`. An
    alias isn't read: an allowlisted group runs only the subcommands it names"""
    if not args:
        return None
    group = args[0]
    if group.startswith("-"):
        return f"gh {group}"
    if group not in _READS and group not in _WRITES:
        return None
    sub = args[1] if len(args) > 1 else None
    if sub is None or sub.startswith("-"):
        return f"gh {group}" if sub is None else f"gh {group} {sub}"
    if group in _READS and sub not in _READS[group]:
        return f"gh {group} {sub}"
    if group in _WRITES and sub in _WRITES[group]:
        return f"gh {group} {sub}"
    return None


# S-065-7, D-84: under --product in a component, the commands its read token runs: a group runs
# only the subcommands named, or any (None); every other command is refused, so a gh command
# added later is refused until it is listed. `api` runs with no method or GET alone
_COMPONENT_READS: Mapping[str, frozenset[str] | None] = {
    "issue": frozenset({"list", "view", "status"}),
    "pr": frozenset({"list", "view", "diff", "checks", "status"}),
    "label": frozenset({"list"}),
    "release": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list"}),
    "workflow": frozenset({"list", "view"}),
    "run": frozenset({"list", "view", "watch"}),
    "search": None,
}


def read_refusal(args: Sequence[str]) -> str | None:
    """The gh command a component's `--product` refuses (`gh issue comment`, `gh api -X POST`),
    or None for one it runs. The command comes first and its subcommand right after it, as
    `product_refusal` reads them, so no flag can make gh run another subcommand than the one
    checked. `api` is refused with any -X/--method other than GET, in every form gh reads
    (`-X POST`, `-XPOST`, `-X=POST`, `--method POST`, `--method=POST`); a write it makes without
    one (a GraphQL mutation, a field that makes it POST) is the token's to refuse"""
    if not args:
        return "gh"
    group = args[0]
    if group == "api":
        _, flags = _scan(args[1:], _API_LONG, _API_SHORT)
        methods = [value for name, value in flags if name in _METHOD_FLAGS]
        refused = next((m for m in methods if m.upper() != "GET"), None)
        return None if refused is None else f"gh api -X {refused}"
    if group.startswith("-") or group not in _COMPONENT_READS:
        return f"gh {group}"
    subs = _COMPONENT_READS[group]
    if subs is None:
        return None
    sub = args[1] if len(args) > 1 else None
    if sub is None or sub not in subs:
        return f"gh {group}" if sub is None else f"gh {group} {sub}"
    return None


def as_host(environ: Mapping[str, str]) -> dict[str, str]:
    """gh's env with no App: the caller's, less a GH_TOKEN set but empty, so gh uses the
    host's login as the repo chose rather than by a silent fallback"""
    env = dict(environ)
    if env.get("GH_TOKEN") == "":
        del env["GH_TOKEN"]
    return env


def as_app(environ: Mapping[str, str], token: str) -> dict[str, str]:
    """gh's env as the App: the caller's, with GH_TOKEN replaced by the App's token"""
    return {**environ, "GH_TOKEN": token}


# -- S-030-13: the merges `shipmill gh` holds ---------------------------------------------------

# The flags that take a value, as gh's own parser reads them; any other flag is a switch, so
# a value never reads as the pull request, and a flag between `pr` and `merge` is skipped
_PR_MERGE_LONG = frozenset({"--author-email", "--body", "--body-file", "--match-head-commit", "--subject", "--repo"})
_PR_MERGE_SHORT = frozenset("AbFtR")
_API_LONG = frozenset(
    {
        "--cache",
        "--field",
        "--header",
        "--hostname",
        "--input",
        "--jq",
        "--method",
        "--preview",
        "--raw-field",
        "--template",
    }
)
_API_SHORT = frozenset("FHqXpft")
_METHOD_FLAGS = ("-X", "--method")
_PULL_URL = re.compile(r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/pull/([1-9][0-9]*)(?:[/?#].*)?")
_NUMBER = re.compile(r"#?([1-9][0-9]*)")
_API_HOST = re.compile(r"^https?://api\.github\.com/", re.IGNORECASE)
_QUERY = re.compile(r"[?#]")  # where an endpoint's path ends: its query or its fragment
# GitHub reads the number with leading zeros (pulls/007 is #7), so they don't hide a merge
_MERGE_PATH = re.compile(r"repos/([^/]+)/([^/]+)/pulls/0*([1-9][0-9]*)/merge/?")
PLACEHOLDER = ("{owner}", "{repo}")  # gh api fills them with the current repo


@dataclass(frozen=True, slots=True)
class Merge:
    """A merge gh's arguments ask for: the pull request by number, or by the selector gh
    resolves (a branch; None for the current branch's), in repo (owner/name; None for the
    repo gh picks: GH_REPO, else the checkout's)"""

    command: str  # as the refusal names it, such as `gh pr merge`
    number: int | None
    selector: str | None
    repo: str | None  # gh api's {owner} and {repo} placeholders kept, for target to fill

    def target(self, default: str) -> str:
        """The repo the merge is in: repo, its placeholders filled from default, else default"""
        if self.repo is None:
            return default
        owner, name = self.repo.split("/")
        default_owner, default_name = default.split("/")
        owner = default_owner if owner == PLACEHOLDER[0] else owner
        return f"{owner}/{default_name if name == PLACEHOLDER[1] else name}"


class MergeReads(Pulls, Protocol):
    """What the hold reads of the pull request; GhCli is one, tests pass a fake"""

    def pull_of(self, selector: str | None) -> str:
        """The pull request's URL, as `gh pr view <selector> --json url` prints it"""
        ...

    def merge_methods(self) -> MergeMethods:
        """The merge methods the repo's settings allow (spec 072)"""
        ...


MergeReader = Callable[[Path, Path, Mapping[str, str]], MergeReads]  # checkout, gh, and env in


def _scan(
    args: Sequence[str], long_values: frozenset[str], short_values: frozenset[str]
) -> tuple[list[str], list[tuple[str, str]]]:
    """gh's positional arguments and its flags with their values, in order. A value flag takes
    the next argument, or its rest after `=` (or, for a short one, after its letter); nothing
    after `--` is a flag"""
    positional: list[str] = []
    flags: list[tuple[str, str]] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            positional.extend(args[index:])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name in long_values and not equals and index < len(args):
                value, index = args[index], index + 1
            flags.append((name, value))
        elif arg.startswith("-") and len(arg) > 1:
            for at, letter in enumerate(arg[1:], start=2):
                if letter not in short_values:
                    flags.append((f"-{letter}", ""))
                    continue
                value = arg[at:].removeprefix("=")
                if not value and index < len(args):
                    value, index = args[index], index + 1
                flags.append((f"-{letter}", value))
                break
        else:
            positional.append(arg)
    return positional, flags


def merge_of(args: Sequence[str]) -> Merge | None:
    """The merge gh's args ask for: `pr merge [<number> | <url> | <branch>]`, flags anywhere,
    or `api` with `-X`/`--method PUT` on `repos/<owner>/<repo>/pulls/<n>/merge`; None for any
    other gh call, read from the arguments alone"""
    if not args or args[0] not in ("pr", "api"):
        return None
    if args[0] == "pr":
        positional, _ = _scan(args[1:], _PR_MERGE_LONG, _PR_MERGE_SHORT)
        if not positional or positional[0] != "merge":
            return None
        selector = positional[1] if len(positional) > 1 else None
        named = named_repo(args)
        url = None if selector is None else _PULL_URL.fullmatch(selector)
        if url is not None:
            return Merge("gh pr merge", int(url.group(2)), None, url.group(1))
        numbered = None if selector is None else _NUMBER.fullmatch(selector)
        if numbered is not None:
            return Merge("gh pr merge", int(numbered.group(1)), None, named)
        return Merge("gh pr merge", None, selector, named)
    positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    methods = [value for name, value in flags if name in _METHOD_FLAGS]
    if not positional or not methods or methods[-1].upper() != "PUT":
        return None
    # percent-decoded as GitHub decodes it: pulls/%37/merge merges #7
    path = unquote(_API_HOST.sub("", positional[0]).lstrip("/").partition("?")[0])
    found = _MERGE_PATH.fullmatch(path)
    if found is None:
        return None
    owner, name, number = found.groups()
    return Merge("gh api -X PUT .../merge", int(number), None, f"{owner}/{name}")


# -- S-030-24: a head commit named by less than its full SHA -------------------------------------

_FULL_SHA = re.compile(r"[0-9a-fA-F]{40}")
_FIELD_FLAGS = frozenset({"-f", "-F", "--field", "--raw-field"})


def hold_short_head(args: Sequence[str]) -> None:
    """S-030-24: a merge whose `--match-head-commit` of `gh pr merge`, or `sha` field of the
    merge API's PUT, isn't 40 hex characters exits 2, naming the value and the command that
    prints the full SHA, since GitHub refuses a short one with nothing to act on; nothing is
    expanded. Read from the arguments alone; any other call passes"""
    merge = merge_of(args)
    if merge is None:
        return
    flag, given = _pins(args)
    short = next((value for value in given if _FULL_SHA.fullmatch(value) is None), None)
    if short is None:
        return
    pull = merge.number if merge.number is not None else merge.selector
    view = "gh pr view" if pull is None else f"gh pr view {pull}"
    fix = f"{view} --json headRefOid -q .headRefOid"
    raise refuse(  # S-154-2
        Code.SHORT_HEAD,
        f"{merge.command} is refused: GitHub matches the head commit only by its full 40-character SHA, got "
        f"{short!r} for {flag}; `{fix}` prints it (spec 030)",
        fix,
    )


def _pins(args: Sequence[str]) -> tuple[str, list[str]]:
    """The pin a merge's args name, as the refusal names it, and each value given for it:
    `gh pr merge`'s --match-head-commit, or the merge API's sha field"""
    if args[0] == "pr":
        flag = "--match-head-commit"
        _, flags = _scan(args[1:], _PR_MERGE_LONG, _PR_MERGE_SHORT)
        return flag, [value for name, value in flags if name == flag]
    _, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    fields = [value.partition("=") for name, value in flags if name in _FIELD_FLAGS]
    return "the sha field", [value for key, equals, value in fields if key == "sha" and equals]


def merge_pins(args: Sequence[str]) -> list[str]:
    """S-055-2: the head SHAs a merge's args pin it to, in order; none when they pin none. The
    merge API's PUT with --input is refused: its body may hold a sha the args don't show, so
    the head the gate judged can't be pinned. `shipmill gh` refuses that PUT as the App before
    the gate (S-119-9, S-049-10), so only `gh pr merge` reaches here from it"""
    if args[0] == "api":
        _, flags = _scan(args[1:], _API_LONG, _API_SHORT)
        if any(name == "--input" for name, _ in flags):
            raise ReleaseError(
                "gh api -X PUT .../merge is refused: with --input its sha can't be read, so the head pr_gate.py "
                f"judged can't be pinned (spec 055); pass the fields with -f, or run `{cli_command()} gh pr merge <n>`"
            )
    return _pins(args)[1]


def pinned(args: Sequence[str], head: str) -> list[str]:
    """S-055-2: a merge's args pinned to head: `--match-head-commit <head>` for `gh pr merge`,
    `-f sha=<head>` for the merge API's PUT, added before any `--`. `shipmill gh` refuses that
    PUT as the App before the gate (S-119-9, S-049-10), so only `gh pr merge` reaches here from it"""
    pr = args[0] == "pr"
    longs, shorts = (_PR_MERGE_LONG, _PR_MERGE_SHORT) if pr else (_API_LONG, _API_SHORT)
    end = _flags_end(args, longs, shorts)
    added = ["--match-head-commit", head] if pr else ["-f", f"sha={head}"]
    return [*args[:end], *added, *args[end:]]


def _flags_end(args: Sequence[str], long_values: frozenset[str], short_values: frozenset[str]) -> int:
    """The index of the `--` after which gh reads no flag, as `_scan` reads args (a flag's value
    is never it); len(args) when there is none"""
    index = 1
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            return index - 1
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            index += 1 if name in long_values and not equals else 0
        elif arg.startswith("-") and len(arg) > 1:
            letter = next((at for at, c in enumerate(arg[1:], start=2) if c in short_values), None)
            index += 1 if letter is not None and not arg[letter:] else 0
    return len(args)


# -- S-049-8: the flags of `gh pr merge` the credit reads and rewrites ---------------------------

_BODY_LONG = frozenset({"--body", "--body-file"})
_BODY_SHORT = frozenset("bF")
_METHODS = {
    "-s": "squash",
    "--squash": "squash",
    "-m": "merge",
    "--merge": "merge",
    "-r": "rebase",
    "--rebase": "rebase",
}


@dataclass(frozen=True, slots=True)
class MergeFlags:
    """What the credit reads of `gh pr merge`'s flags: the method, the body given by --body or
    by --body-file (its path, `-` for stdin), and whether it only turns auto-merge off"""

    method: str | None  # squash, merge, or rebase; None when no flag names one
    body: str | None
    body_file: str | None
    disable_auto: bool


def merge_flags(args: Sequence[str]) -> MergeFlags:
    """The flags of `gh pr merge` in args, read as `merge_of` reads them; the last of a flag
    given twice counts, as gh takes it. Two methods, or --body with --body-file, exit 2, as
    gh refuses them too"""
    _, flags = _scan(args[1:], _PR_MERGE_LONG, _PR_MERGE_SHORT)
    switched = [(name, value) for name, value in flags if value.lower() != "false"]  # --squash=false is off
    methods = {_METHODS[name] for name, _ in switched if name in _METHODS}
    if len(methods) > 1:
        raise ReleaseError(f"gh pr merge takes one of --merge, --rebase, or --squash; got {sorted(methods)}")
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    files = [value for name, value in flags if name in ("--body-file", "-F")]
    if bodies and files:
        raise ReleaseError("gh pr merge takes --body or --body-file, not both")
    return MergeFlags(
        next(iter(methods), None),
        bodies[-1] if bodies else None,
        files[-1] if files else None,
        any(name == "--disable-auto" for name, _ in switched),
    )


# -- S-072-6: a method the repo's settings don't allow -------------------------------------------

_ALLOWS = {
    MergeMethod.SQUASH: ("allow_squash_merge", "squash merges"),
    MergeMethod.MERGE: ("allow_merge_commit", "merge commits"),
}


def named_method(args: Sequence[str]) -> MergeMethod | None:
    """The method a merge's args name: `gh pr merge`'s --squash/-s or --merge/-m, read as
    `merge_flags` reads them, or the merge API's merge_method field, the last given; None for a
    rebase and when they name none"""
    if args[0] == "pr":
        method = merge_flags(args).method
    else:
        _, flags = _scan(args[1:], _API_LONG, _API_SHORT)
        fields = [value.partition("=") for name, value in flags if name in _FIELD_FLAGS]
        given = [value for key, equals, value in fields if key == "merge_method" and equals]
        method = given[-1] if given else None
    return MergeMethod(method) if method in {m.value for m in MergeMethod} else None


def method_flag(args: Sequence[str], method: MergeMethod) -> str:
    """How a merge of args names method: `--squash` for `gh pr merge`, `merge_method=squash`
    for the merge API"""
    return f"--{method}" if args[0] == "pr" else f"merge_method={method}"


def hold_method(merge: Merge, args: Sequence[str], allowed: MergeMethods, setting: MergeMethod | None) -> None:
    """S-072-6: a merge naming a method the repo's settings don't allow exits 2 before gh runs,
    naming the repo setting, and [agents] merge when that names the method; never retried with
    the other method (D-96). setting is the key's value, None without it. A merge naming no
    method, or a rebase, passes"""
    method = named_method(args)
    if method is None or (allowed.squash if method is MergeMethod.SQUASH else allowed.merge):
        return
    key, what = _ALLOWS[method]
    where = f"{key}, Settings > General > Pull Requests"
    other = MergeMethod.MERGE if method is MergeMethod.SQUASH else MergeMethod.SQUASH
    if setting is method:  # S-154-2: only a setting clears it (D-96)
        raise refuse(
            Code.METHOD_NOT_ALLOWED,
            f'{merge.command} is refused: [agents] merge = "{method}" in {CONFIG_PATH}, but the repo doesn\'t allow '
            f'{what} ({where}); allow them, or set [agents] merge = "{other}" (D-96)',
            None,
            Next.MAINTAINER,
        )
    landed: str | None = None  # the other method's merge, when one lands it
    step = Next.YOU  # the other method lands it
    if (setting or MergeMethod.SQUASH) is method:  # no key: the default, squash
        fix = f'allow them, or set [agents] merge = "{other}" in {CONFIG_PATH}'
        step = Next.MAINTAINER
    elif method is MergeMethod.MERGE:  # a stack's base under "squash"
        fix = f"allow them, or land the stack's base with {method_flag(args, other)} and rebase its child"
        landed = _other_merge(merge, other)
    else:
        fix = f'allow them, or land with {method_flag(args, other)}, which [agents] merge = "{other}" names'
        landed = _other_merge(merge, other)
    raise refuse(
        Code.METHOD_NOT_ALLOWED,
        f"{merge.command} is refused: {method_flag(args, method)} needs {what}, which the repo doesn't allow "
        f"({where}); {fix} (D-96)",
        landed,
        step,
    )


def _other_merge(merge: Merge, other: MergeMethod) -> str | None:
    """S-154-2: the pinned `shipmill gh pr merge <n> --<other>` that lands a merge refused for its
    method; None when the merge names no pull request by number"""
    if merge.number is None:
        return None
    return f"{UVX} gh pr merge {merge.number} --{other}"


def with_body(args: Sequence[str], body: str) -> list[str]:
    """`gh pr merge`'s args with every --body/-b and --body-file/-F and its value dropped, as
    `_scan` reads them, and one `--body <body>` in their place, before any `--`; every other
    argument is kept as written, a short flag bundled with a dropped one too (`-sb x` keeps `-s`)"""
    return _merge_replaced(args, _BODY_LONG, _BODY_SHORT, ("--body", body))


def without_author_email(args: Sequence[str]) -> list[str]:
    """S-051-11: `gh pr merge`'s args with every --author-email/-A and its value dropped, as
    `with_body` drops a body: GitHub refuses it with a user access token and keeps the pull
    request's opener as the merge's author (D-133)"""
    return _merge_replaced(args, frozenset({"--author-email"}), frozenset("A"), ())


def _merge_replaced(
    args: Sequence[str], longs: frozenset[str], shorts: frozenset[str], added: Sequence[str]
) -> list[str]:
    """`gh pr merge`'s args with each of the flags longs and shorts name dropped with its
    value, and added before any `--`"""
    kept: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            index -= 1
            break
        if arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            takes = name in _PR_MERGE_LONG and not equals and index < len(args)
            if name not in longs:
                kept.append(arg)
                kept.extend(args[index : index + 1] if takes else [])
            index += 1 if takes else 0
        elif arg.startswith("-") and len(arg) > 1:
            for at, letter in enumerate(arg[1:], start=2):
                if letter not in _PR_MERGE_SHORT:
                    continue
                takes = not arg[at:] and index < len(args)
                if letter in shorts:
                    kept.extend([arg[: at - 1]] if at > 2 else [])
                else:
                    kept.append(arg)
                    kept.extend(args[index : index + 1] if takes else [])
                index += 1 if takes else 0
                break
            else:
                kept.append(arg)
        else:
            kept.append(arg)
    return [*kept, *added, *args[index:]]


def pull_url(url: str) -> tuple[str, int]:
    """owner/name and the number of a pull request's URL on github.com"""
    found = _PULL_URL.fullmatch(url.strip())
    if found is None:
        raise ReleaseError(f"gh pr view named the pull request {url.strip()!r}, not a github.com pull request URL")
    return found.group(1), int(found.group(2))


# -- S-037-4, S-037-5: the reads `shipmill gh` runs as the host without an App --------------------

# A group reads with the subcommands named, or with any (None). Every command not named here
# is a write, so a gh subcommand added later is refused until it is listed: `shipmill gh` fails
# safe, where the delivery hook's is_gh_write fails open (D-54)
_HOST_READS: Mapping[str, frozenset[str] | None] = {
    "help": None,
    "version": None,
    "status": None,
    "search": None,
    "issue": frozenset({"list", "view", "status"}),
    "pr": frozenset({"list", "view", "status", "diff", "checks"}),
    "release": frozenset({"list", "view", "download"}),
    "label": frozenset({"list"}),
    "run": frozenset({"list", "view", "watch", "download"}),
    "workflow": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list", "clone"}),
    "secret": frozenset({"list"}),
    "variable": frozenset({"list", "get"}),
    "cache": frozenset({"list"}),
    "ruleset": frozenset({"list", "view", "check"}),
    "gist": frozenset({"list", "view"}),
    "org": frozenset({"list"}),
    "project": frozenset({"list", "view", "field-list", "item-list"}),
    "auth": frozenset({"status", "token"}),
    "config": frozenset({"get", "list"}),
    "alias": frozenset({"list"}),
    "extension": frozenset({"list"}),
}
_READ_METHODS = frozenset({"GET", "HEAD"})
_API_FIELDS = frozenset({"-f", "-F", "--field", "--raw-field"})


def is_read(args: Sequence[str]) -> bool:
    """Whether gh's args only read, by the list spec 037 names; anything else is a write. The
    command comes first and its subcommand right after it, as `product_refusal` reads them, so
    no flag can make gh run another subcommand than the one checked; `--help` makes nothing a
    read. Only the arguments before `--` name the command"""
    if not args:
        return True  # gh alone prints its help
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if head == ["--version"]:
        return True
    if not head or head[0].startswith("-"):
        return False
    group = head[0]
    if group == "api":
        return _api_read(args[1:])
    if group not in _HOST_READS:
        return False
    subs = _HOST_READS[group]
    return subs is None or (len(head) > 1 and head[1] in subs)


def api_endpoint(args: Sequence[str]) -> str:
    """The endpoint `gh api`'s args (those after `api`) name, its host and slashes stripped and
    in lower case, as `_api_read` reads it; empty when none is given"""
    positional, _ = _scan(args, _API_LONG, _API_SHORT)
    return _API_HOST.sub("", positional[0]).strip("/").lower() if positional else ""


def api_flags(args: Sequence[str]) -> tuple[str | None, list[str], bool]:
    """`gh api`'s args (those after `api`) as gh reads them: its last -X/--method (None without
    one), its fields as given (`name=value`), and whether it passes --input"""
    _, flags = _scan(args, _API_LONG, _API_SHORT)
    methods = [value for name, value in flags if name in _METHOD_FLAGS]
    fields = [value for name, value in flags if name in _API_FIELDS]
    return (methods[-1] if methods else None), fields, any(name == "--input" for name, _ in flags)


def _api_read(args: Sequence[str]) -> bool:
    """`gh api`: GET or HEAD, given with -X/--method or implied (no field and no --input, which
    make gh POST); graphql only with every query given inline and none holding a mutation, since
    a query from a file (`-F query=@file`) or --input isn't read here"""
    positional, flags = _scan(args, _API_LONG, _API_SHORT)
    fields = [value for name, value in flags if name in _API_FIELDS]
    has_input = any(name == "--input" for name, _ in flags)
    endpoint = _API_HOST.sub("", positional[0]).strip("/").lower() if positional else ""
    if endpoint == "graphql":
        queries = [
            (name, value.partition("=")[2])
            for name, value in flags
            if name in _API_FIELDS and value.partition("=")[0] == "query"
        ]
        from_file = any(name in ("-F", "--field") and query.startswith("@") for name, query in queries)
        return not has_input and not from_file and not any("mutation" in query for _, query in queries)
    methods = [value for name, value in flags if name in _METHOD_FLAGS]
    if methods:
        return methods[-1].upper() in _READ_METHODS
    return not fields and not has_input


# -- Spec 050: the agent marker on every body `shipmill gh` creates ------------------------------

BodyRead = Callable[[str, str], str]  # a body flag and its path (`-` for stdin) in, the text out


def body_reader(stdin: TextIO) -> BodyRead:
    """The text a body flag's path names: stdin for `-`, else the file's; a file that can't be
    read exits 2, so a body is never written empty for a typo"""

    def read(flag: str, path: str) -> str:
        if path == "-":
            return stdin.read()
        try:
            return Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            why = exc.strerror if isinstance(exc, OSError) else str(exc)
            raise ReleaseError(f"gh's {flag} {path} can't be read: {why}") from None

    return read


@dataclass(frozen=True, slots=True)
class _Flags:
    """The flags of one gh command that take a value, long and short; any other is a switch"""

    long: frozenset[str]
    short: frozenset[str]


_COMMENT_FLAGS = _Flags(frozenset({"--body", "--body-file", "--repo"}), frozenset("bFR"))
_ISSUE_CREATE = _Flags(
    frozenset(
        {
            "--assignee",
            "--body",
            "--body-file",
            "--label",
            "--milestone",
            "--project",
            "--recover",
            "--repo",
            "--template",
            "--title",
        }
    ),
    frozenset("abFlmpRTt"),
)
_PR_CREATE = _Flags(
    _ISSUE_CREATE.long | {"--base", "--head", "--reviewer"},
    _ISSUE_CREATE.short | frozenset("BHr"),
)
_CLOSE_FLAGS = _Flags(frozenset({"--comment", "--reason", "--duplicate-of", "--repo"}), frozenset("crR"))
_CREATES: Mapping[tuple[str, str], _Flags] = {
    ("issue", "create"): _ISSUE_CREATE,
    ("issue", "new"): _ISSUE_CREATE,
    ("issue", "comment"): _COMMENT_FLAGS,
    ("pr", "create"): _PR_CREATE,
    ("pr", "new"): _PR_CREATE,
    ("pr", "comment"): _COMMENT_FLAGS,
}
_REVIEW = _COMMENT_FLAGS  # -a, -c, and -r are switches of `gh pr review`: approve, comment, request changes
_CLOSES = frozenset({("issue", "close"), ("issue", "reopen"), ("pr", "close"), ("pr", "reopen")})
_EDIT_FLAGS = _Flags(  # `gh issue edit` and `gh pr edit` (S-050-3)
    frozenset(
        {
            "--add-assignee",
            "--add-label",
            "--add-project",
            "--add-reviewer",
            "--base",
            "--body",
            "--body-file",
            "--milestone",
            "--remove-assignee",
            "--remove-label",
            "--remove-project",
            "--remove-reviewer",
            "--repo",
            "--title",
        }
    ),
    frozenset("BbFmRt"),
)
# what finds the subcommand when a flag comes before it: every flag of the group's commands
_GROUP_FLAGS = {
    group: _Flags(
        frozenset().union(
            *(f.long for (g, _), f in _CREATES.items() if g == group), _CLOSE_FLAGS.long, _EDIT_FLAGS.long
        ),
        frozenset().union(
            *(f.short for (g, _), f in _CREATES.items() if g == group), _CLOSE_FLAGS.short, _EDIT_FLAGS.short
        ),
    )
    for group in ("issue", "pr")
}
_BODY_FLAGS = frozenset({"--body", "-b", "--body-file", "-F"})
_COMMENT_FLAG = frozenset({"--comment", "-c"})
_HELP = frozenset({"-h", "--help"})
# The REST endpoints that create a record with a body, past `repos/<owner>/<repo>/`
_API_CREATES = re.compile(
    r"repos/[^/]+/[^/]+/(?:issues|issues/[0-9]+/comments|pulls|pulls/[0-9]+/comments"
    r"|pulls/[0-9]+/comments/[0-9]+/replies|pulls/[0-9]+/reviews)/?",
    re.IGNORECASE,
)
# The GraphQL mutations that write a body, a create or an edit: shipmill gh can neither mark
# the one nor keep the other's origin, so each takes the REST form (spec 050)
_MUTATIONS = re.compile(
    r"\b(addComment|updateIssueComment|createIssue|updateIssue|createPullRequest|updatePullRequest"
    r"|addPullRequestReview|submitPullRequestReview|updatePullRequestReview|addPullRequestReviewComment"
    r"|addPullRequestReviewThread|addDiscussionComment|updateDiscussionComment|createDiscussion"
    r"|updateDiscussion)\b"
)
_REST_FORM = (
    "the REST form instead, such as `gh api repos/<owner>/<repo>/issues/<n>/comments -f body=...` for a comment or "
    "`gh api -X PATCH repos/<owner>/<repo>/issues/<n> -F body=@<file>` for an edit"
)


def _split(
    args: Sequence[str], flags: _Flags, take: Callable[[str, str], bool]
) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    """args before any `--` less the flags take picks, with their values, read as `_scan` reads
    them; the flags picked, in order; and args from `--` on. A short flag bundled with a picked
    one is kept (`-wb x` keeps `-w`). A picked flag with no value left exits 2, as gh would"""
    kept: list[str] = []
    taken: list[tuple[str, str]] = []
    index = 0
    while index < len(args) and args[index] != "--":
        arg = args[index]
        index += 1
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            takes = name in flags.long and not equals
            if takes and index == len(args):
                raise ReleaseError(f"gh's {name} needs a value")
            value = args[index] if takes else value
            if take(name, value):
                taken.append((name, value))
            else:
                kept.extend([arg, args[index]] if takes else [arg])
            index += 1 if takes else 0
            continue
        if not arg.startswith("-") or len(arg) == 1:
            kept.append(arg)
            continue
        for at, letter in enumerate(arg[1:], start=2):
            if letter not in flags.short:
                continue
            rest = arg[at:]
            if not rest and index == len(args):
                raise ReleaseError(f"gh's -{letter} needs a value")
            value = rest.removeprefix("=") if rest else args[index]
            if take(f"-{letter}", value):
                taken.append((f"-{letter}", value))
                kept.extend([arg[: at - 1]] if at > 2 else [])
            else:
                kept.extend([arg] if rest else [arg, args[index]])
            index += 0 if rest else 1
            break
        else:
            kept.append(arg)
    return kept, taken, list(args[index:])


def _on(flags: Sequence[tuple[str, str]], *names: str) -> bool:
    """Whether a switch in names is given and not turned off (`--web=false`)"""
    return any(name in names and value.lower() != "false" for name, value in flags)


def _helped(flags: Sequence[tuple[str, str]]) -> bool:
    """Whether -h/--help is given as a flag, not as a flag's value: gh prints help, writing nothing"""
    return _on(flags, *_HELP)


def _sized(body: str, what: str) -> str:
    """body marked, refused when GitHub would cut the marker off"""
    text = marked(body)
    if len(text) > BODY_LIMIT:
        raise ReleaseError(
            f"{what}'s body, marked as an agent's (spec 050), is {len(text):,} characters, over GitHub's limit of "
            f"{BODY_LIMIT:,}, which would cut the marker off; shorten it"
        )
    return text


def marked_args(args: Sequence[str], read: BodyRead) -> list[str]:
    """Spec 050: gh's args with the agent marker ending every body they create: `issue create`,
    `issue comment`, `pr create`, `pr comment`, `pr review`, `issue|pr close|reopen --comment`,
    and the `gh api` creates; every other command's args as given (S-050-6). A create whose body
    can't be marked exits 2 before gh runs. read gives a body file's text"""
    if not args or args[0] == "--":
        return list(args)
    if args[0] == "api":
        return ["api", *_marked_api(args[1:], read)]
    if args[0] not in _GROUP_FLAGS:
        return list(args)
    positional, _ = _scan(args[1:], _GROUP_FLAGS[args[0]].long, _GROUP_FLAGS[args[0]].short)
    if not positional:
        return list(args)
    command = (args[0], positional[0])
    what = f"gh {' '.join(command)}"
    if command in _CLOSES:
        _, flags = _scan(args[1:], _CLOSE_FLAGS.long, _CLOSE_FLAGS.short)
        comments = [value for name, value in flags if name in _COMMENT_FLAG]
        if not comments or _helped(flags):
            return list(args)  # no comment: no body written
        kept, _, tail = _split(args, _CLOSE_FLAGS, lambda name, _: name in _COMMENT_FLAG)
        return [*kept, "--comment", _sized(comments[-1], what), *tail]
    review = command == ("pr", "review")
    if not review and command not in _CREATES:
        return list(args)
    table = _REVIEW if review else _CREATES[command]
    _, flags = _scan(args[1:], table.long, table.short)
    if _helped(flags):
        return list(args)
    if not review:
        _refuse_unmarkable(what, flags)
    if command[1] == "comment" and _on(flags, "--delete-last"):
        return list(args)  # deletes the last comment: no body written
    kept, taken, tail = _split(args, table, lambda name, _: name in _BODY_FLAGS)
    names = {name for name, _ in taken}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ReleaseError(f"{what} takes --body or --body-file, not both")
    if not taken:
        if review and _on(flags, "--approve", "-a"):
            return [*kept, "--body", marked(""), *tail]
        raise ReleaseError(
            f"{what} with no --body or --body-file is refused: shipmill gh marks the body it writes as an agent's "
            "(spec 050), and gh would ask for it in an editor or prompt; write it to a file and pass --body-file"
        )
    name, value = taken[-1]
    body = value if name in ("--body", "-b") else read(name, value)
    return [*kept, "--body", _sized(body, what), *tail]


def _refuse_unmarkable(what: str, flags: Sequence[tuple[str, str]]) -> None:
    """S-050-2: a create whose body gh would take from an editor, a browser, or an edit of the
    last comment, which shipmill gh can't mark"""
    if _on(flags, "--edit-last"):
        raise ReleaseError(
            f"{what} --edit-last is refused: it edits a comment shipmill gh can't mark (spec 050); edit it with "
            "`gh api -X PATCH repos/<owner>/<repo>/issues/comments/<id> -f body=...` instead"
        )
    given = [name for name in ("--web", "-w", "--editor", "-e") if _on(flags, name)]
    if given:
        raise ReleaseError(
            f"{what} {given[0]} is refused: shipmill gh marks the body it writes as an agent's (spec 050), and "
            "can't mark one written in a browser or an editor; write it to a file and pass --body-file"
        )


def _field(name: str, value: str) -> str | None:
    """The key of a gh api field flag's `key=value`; None for any other flag"""
    if name not in _API_FIELDS or "=" not in value:
        return None
    return value.partition("=")[0]


def _endpoint(given: str) -> str:
    """gh api's endpoint as GitHub reads it: no host, leading slash, query, or fragment (gh's URL
    parser drops it), percent-decoded"""
    return unquote(_QUERY.split(_API_HOST.sub("", given).lstrip("/"), maxsplit=1)[0])


def _api_method(flags: Sequence[tuple[str, str]]) -> str:
    """The method gh api sends: its last -X/--method, else POST with a field or --input, else GET"""
    methods = [value for name, value in flags if name in _METHOD_FLAGS]
    if methods:
        return methods[-1].upper()
    return "POST" if any(name in _API_FIELDS or name == "--input" for name, _ in flags) else "GET"


def _marked_api(args: Sequence[str], read: BodyRead) -> list[str]:
    """`gh api`'s args past `api`: a create on a body endpoint gets its `body` field marked, or
    one holding the marker alone; such a create with --input, and a graphql mutation that
    writes a body, exit 2"""
    positional, flags = _scan(args, _API_LONG, _API_SHORT)
    if not positional:
        return list(args)
    endpoint = _endpoint(positional[0])
    has_input = [value for name, value in flags if name == "--input"]
    if endpoint.strip("/").lower() == "graphql":
        queries = [
            (name, value.partition("=")[2]) for name, value in flags if _field(name, value) in ("query", "mutation")
        ]
        if "-" in has_input or any(name in ("-F", "--field") and query == "@-" for name, query in queries):
            raise ReleaseError(
                "gh api graphql reading its query from stdin is refused: shipmill gh reads it first for a mutation "
                "that writes a body it can't mark (spec 050), and gh couldn't read stdin again; pass the query "
                "inline (-f query=...) or from a file (-F query=@<file>)"
            )
        texts = [
            read(name, query[1:]) if name in ("-F", "--field") and query.startswith("@") else query
            for name, query in queries
        ]
        texts.extend(read("--input", path) for path in has_input)
        found = next((m.group(1) for m in map(_MUTATIONS.search, texts) if m is not None), None)
        if found is not None:
            raise ReleaseError(
                f"gh api graphql with {found} is refused: it writes a body shipmill gh can't mark as an agent's "
                f"or keep as its record's (spec 050); use {_REST_FORM}"
            )
        return list(args)
    if _api_method(flags) != "POST" or _API_CREATES.fullmatch(endpoint) is None:
        return list(args)
    what = f"gh api {positional[0]}"
    if has_input:
        raise ReleaseError(
            f"{what} with --input is refused: shipmill gh marks the body it creates as an agent's (spec 050) and "
            "can't read one from --input; pass the body with -F body=@<file> instead"
        )
    kept, taken, tail = _split(args, _Flags(_API_LONG, _API_SHORT), lambda name, value: _field(name, value) == "body")
    if not taken:
        return [*kept, "-f", f"body={marked('')}", *tail]
    name, value = taken[-1]
    body = value.partition("=")[2]
    if name in ("-F", "--field") and body.startswith("@"):
        body = read(name, body[1:])
    return [*kept, "-f", f"body={_sized(body, what)}", *tail]


# -- #1491, #1484: the comment a write posts, for the relay and needs-decision holds (D-61) -------

# The REST endpoint that posts a comment on an issue's or a pull request's thread, past the host
_API_COMMENT = re.compile(r"repos/[^/]+/[^/]+/issues/[0-9]+/comments/?", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class PostedComment:
    """A comment on an issue's or a pull request's thread that gh's args post: the command as a
    refusal names it, and its body"""

    what: str  # such as `gh pr comment`
    body: str


def posted_comment(args: Sequence[str]) -> PostedComment | None:
    """The comment gh's args post once `marked_args` made them, its body one --body, --comment,
    or `body` field: `issue comment`, `pr comment`, `issue|pr close|reopen --comment`, or `gh
    api`'s POST on `repos/<owner>/<repo>/issues/<n>/comments`; None for every other call, and
    for one that writes no comment (--delete-last, --help, a close without --comment)"""
    if not args or args[0] == "--":
        return None
    if args[0] == "api":
        positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
        if not positional or _api_method(flags) != "POST" or _API_COMMENT.fullmatch(_endpoint(positional[0])) is None:
            return None
        bodies = [value.partition("=")[2] for name, value in flags if _field(name, value) == "body"]
        return PostedComment(f"gh api {positional[0]}", bodies[-1]) if bodies else None
    if args[0] not in _GROUP_FLAGS:
        return None
    positional, _ = _scan(args[1:], _GROUP_FLAGS[args[0]].long, _GROUP_FLAGS[args[0]].short)
    if not positional:
        return None
    command = (args[0], positional[0])
    what = f"gh {' '.join(command)}"
    if command in _CLOSES:
        _, flags = _scan(args[1:], _CLOSE_FLAGS.long, _CLOSE_FLAGS.short)
        comments = [value for name, value in flags if name in _COMMENT_FLAG]
        return None if not comments or _helped(flags) else PostedComment(what, comments[-1])
    if command[1] != "comment" or command not in _CREATES:
        return None
    _, flags = _scan(args[1:], _COMMENT_FLAGS.long, _COMMENT_FLAGS.short)
    if _helped(flags) or _on(flags, "--delete-last"):
        return None
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    return PostedComment(what, bodies[-1]) if bodies else None


def written_body(args: Sequence[str]) -> PostedComment | None:
    """#1922: the body gh's args create once `marked_args` made them, as a comment, an issue, a
    pull request, or a review: `posted_comment`'s comments, `issue|pr create`, `pr review`, and
    `gh api`'s POST on a create endpoint `marked_args` marks (an issue, a pull request, a
    comment, a review); None for every other call, an edit of an existing record included"""
    comment = posted_comment(args)
    if comment is not None or not args:
        return comment
    if args[0] == "api":
        positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
        if not positional or _api_method(flags) != "POST" or _API_CREATES.fullmatch(_endpoint(positional[0])) is None:
            return None
        bodies = [value.partition("=")[2] for name, value in flags if _field(name, value) == "body"]
        return PostedComment(f"gh api {positional[0]}", bodies[-1]) if bodies else None
    if args[0] not in _GROUP_FLAGS:
        return None
    positional, _ = _scan(args[1:], _GROUP_FLAGS[args[0]].long, _GROUP_FLAGS[args[0]].short)
    if not positional:
        return None
    command = (args[0], positional[0])
    review = command == ("pr", "review")
    if not review and (command not in _CREATES or command[1] == "comment"):
        return None
    table = _REVIEW if review else _CREATES[command]
    _, flags = _scan(args[1:], table.long, table.short)
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    return None if _helped(flags) or not bodies else PostedComment(f"gh {' '.join(command)}", bodies[-1])


# -- S-051-7, S-051-12: the three writes assisted mode makes as the decider ----------------------

DECIDED_IN = "--decided-in"  # shipmill's own flag of `gh issue create`, never passed to gh
ISSUE_CREATE = "issue create"
PR_CREATE = "pr create"
PR_MERGE = "pr merge"
_SUBCOMMANDS = {"create": "create", "new": "create"}  # gh's alias of create


def write_command(args: Sequence[str]) -> str | None:
    """The write gh's args run that assisted mode makes as the decider: ISSUE_CREATE (or `issue
    new`), PR_CREATE (or `pr new`), or PR_MERGE, read as `marked_args` and `merge_of` read the
    command; None for any other command, and for one asking for help, which writes nothing"""
    if not args or args[0] not in _GROUP_FLAGS:
        return None
    if args[0] == "pr" and merge_of(args) is not None:
        _, flags = _scan(args[1:], _PR_MERGE_LONG, _PR_MERGE_SHORT)
        return None if _helped(flags) else PR_MERGE
    group = _GROUP_FLAGS[args[0]]
    positional, flags = _scan(args[1:], group.long, group.short)
    if not positional or positional[0] not in _SUBCOMMANDS or _helped(flags):
        return None
    return f"{args[0]} {_SUBCOMMANDS[positional[0]]}"


def decided_in(args: Sequence[str]) -> tuple[int | None, list[str]]:
    """Spec 051: the issue or pull request shipmill's `--decided-in <n>` (or `--decided-in=<n>`,
    `#n` too) names, and gh's args without it, the other flags' values read as gh reads them;
    None and args as given without the flag. Given to any command but `gh issue create`, given
    twice, or with no number, it exits 2 before gh runs. Nothing after `--` is a flag"""
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if not any(arg == DECIDED_IN or arg.startswith(f"{DECIDED_IN}=") for arg in head):
        return None, list(args)
    refused = ReleaseError(
        f"{DECIDED_IN} is refused on gh {' '.join(a for a in head[:2] if not a.startswith(DECIDED_IN))}: it names the "
        "record that decided an issue, and only `gh issue create` takes it (spec 051); a pull request's decider comes "
        "from the issues its body closes, a merge's from its pull request"
    )
    if head[0] != "issue":
        raise refused
    flags = _Flags(_ISSUE_CREATE.long | {DECIDED_IN}, _ISSUE_CREATE.short)
    kept, taken, tail = _split(args, flags, lambda name, _: name == DECIDED_IN)
    if not taken:  # only another flag's value, such as a title
        return None, list(args)
    rest = [*kept, *tail]
    if write_command(rest) != ISSUE_CREATE:
        raise refused
    if len(taken) > 1:
        raise ReleaseError(f"{DECIDED_IN} is given {len(taken)} times; name the one record that decided this issue")
    number = _NUMBER.fullmatch(taken[0][1])
    if number is None:
        raise ReleaseError(
            f"{DECIDED_IN} is {taken[0][1]!r}; it takes the number of the issue or pull request that decided this "
            "issue, such as 793"
        )
    return int(number.group(1)), rest


def created_body(args: Sequence[str]) -> str:
    """The body `gh pr create`'s args give once `marked_args` made them: its last --body"""
    _, flags = _scan(args[1:], _PR_CREATE.long, _PR_CREATE.short)
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    if not bodies:
        raise ReleaseError("gh pr create has no --body to read the issues it closes from")
    return bodies[-1]


_API_PULL_CREATE = re.compile(r"repos/[^/]+/[^/]+/pulls/?", re.IGNORECASE)  # as _API_CREATES reads it


def created_pull_body(args: Sequence[str]) -> tuple[str, str] | None:
    """S-055-17: a pull request `gh api` creates, a POST on `repos/<owner>/<repo>/pulls` (named
    or implied by a field), read from gh's args once `marked_args` made them: the command as a
    refusal names it, and the body its last `body` field sends, which `marked_args` made the one
    inline field; None for every other call"""
    if not args or args[0] != "api":
        return None
    positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    if not positional or _api_method(flags) != "POST" or _API_PULL_CREATE.fullmatch(_endpoint(positional[0])) is None:
        return None
    what = f"gh api {positional[0]}"
    bodies = [(name, value.partition("=")[2]) for name, value in flags if _field(name, value) == "body"]
    if [name for name, _ in bodies] != ["-f"]:
        raise ReleaseError(f"{what} has no one -f body= to read its plan from (spec 055)")
    return what, bodies[0][1]


# the switches and flags of `gh pr create` by which gh may send a body other than its --body
_OTHER_BODY = ("--fill", "-f", "--fill-first", "--fill-verbose", "--template", "-T", "--recover")


def other_body(args: Sequence[str]) -> str | None:
    """S-055-17: the first flag of `gh pr create`'s args that would let gh send a body from
    commits, a template, or a recovery file rather than its --body; None when there is none"""
    _, flags = _scan(args[1:], _PR_CREATE.long, _PR_CREATE.short)
    return next((name for name in _OTHER_BODY if _on(flags, name)), None)


def person_args(args: Sequence[str], login: str) -> list[str]:
    """S-051-10: `gh issue create`'s or `gh pr create`'s args once `marked_args` made them, with
    their one --body kept marked and ended with `decided_by` login, before the marker; a body
    that ends with it already keeps it once. Refused, as `marked_args` refuses it, when GitHub
    would cut the marker off"""
    command = write_command(args)
    if command not in (ISSUE_CREATE, PR_CREATE):
        raise ReleaseError(f"gh {' '.join(args[:2])} is no issue or pull request create to write as a person")
    table = _ISSUE_CREATE if command == ISSUE_CREATE else _PR_CREATE
    kept, taken, tail = _split(args, table, lambda name, _: name in _BODY_FLAGS)
    if [name for name, _ in taken] != ["--body"]:
        raise ReleaseError(f"gh {command} has no one --body to end with the line naming its decider")
    body = closed_with(taken[0][1], decided_by(login))
    if len(body) > BODY_LIMIT:
        raise ReleaseError(
            f"gh {command}'s body, marked as an agent's and naming `@{login}`'s decision (spec 051), is "
            f"{len(body):,} characters, over GitHub's limit of {BODY_LIMIT:,}, which would cut the marker off; "
            "shorten it"
        )
    return [*kept, "--body", body, *tail]


# -- S-050-3: an edit keeps the marker its record was created with, or its lack ------------------

GhCapture = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str]]  # argv and env in, exit code and stdout out


def capture_gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
    """Run gh with no stdin and the terminal's stderr, its stdout captured as text; a signal's
    death is 128 + its number, as `run_gh` reports it"""
    done = subprocess.run(
        list(argv), env=dict(env), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf-8", check=False
    )
    code = done.returncode
    return (code if code >= 0 else 128 - code), done.stdout


# argv and env in, exit code, stdout, and stderr out: a read whose error may be an expected answer (#2067)
GhProbe = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str, str]]


def probe_gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
    """Run gh as `capture_gh` does, its stderr captured too, for the caller to tell an expected
    answer (#2067) from an error it passes on"""
    done = subprocess.run(
        list(argv), env=dict(env), stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", check=False
    )
    code = done.returncode
    return (code if code >= 0 else 128 - code), done.stdout, done.stderr


def probe_through(capture: GhCapture) -> GhProbe:
    """A probe that reads with capture, whose stderr goes where capture's does: for a stand-in
    capture given alone"""

    def probe(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
        code, out = capture(argv, env)
        return code, out, ""

    return probe


_EDITS = {"issue": "issues", "pr": "pulls"}  # `gh <group> edit`, and the REST path of its record
_ITEM_URL = re.compile(
    r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/(?:issues|pull)/([1-9][0-9]*)(?:[/?#].*)?"
)
# The REST endpoints that edit a record with a body: its repo, and its path past the repo
_API_EDITS = re.compile(
    r"repos/([^/]+/[^/]+)/(issues/[0-9]+|pulls/[0-9]+|issues/comments/[0-9]+|pulls/comments/[0-9]+"
    r"|pulls/[0-9]+/reviews/[0-9]+)/?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class BodyEdit:
    """S-050-3: an edit of a record's body that gh's args ask for: the record's repo as the args
    name it (None for the repo gh picks; gh api's {owner} and {repo} kept, for `record` to
    fill) and its REST path past the repo; the new body as given; and gh's args around it"""

    what: str  # as a refusal names it, such as `gh issue edit`
    repo: str | None
    path: str  # such as issues/5 or pulls/comments/9
    body: str
    given: tuple[str, ...]  # gh's args as given
    kept: tuple[str, ...]  # gh's args less every body flag, before any `--`
    tail: tuple[str, ...]  # gh's args from `--` on
    field: bool  # the body goes to gh as gh api's `-f body=`, else as `--body`
    as_given: bool  # one body flag, from no stdin: args as given carry a body that needs no change

    def record(self, default: str | None) -> str:
        """The record's REST path, `repos/<owner>/<name>/<path>`, a repo the args leave to gh
        (or a placeholder) filled from default, the repo gh works on; exit 2 without one"""
        repo = self.repo
        if repo is None or PLACEHOLDER[0] in repo.split("/") or PLACEHOLDER[1] in repo.split("/"):
            if default is None:
                raise ReleaseError(
                    f"{self.what} is refused: shipmill gh reads the record's current body before an edit (spec 050), "
                    "and can't tell its repo here; name it with -R owner/name, or owner/name in the endpoint"
                )
            if repo is None:
                repo = default
            else:
                owner, name = repo.split("/")
                default_owner, default_name = default.split("/")
                repo = f"{default_owner if owner == PLACEHOLDER[0] else owner}/"
                repo += default_name if name == PLACEHOLDER[1] else name
        return f"repos/{repo}/{self.path}"

    def args(self, carried: bool, origin: OriginLines | None = None) -> list[str]:
        """gh's args with the new body ending with the marker when the record's current body
        carries it, and with any marker removed when it doesn't: an edit never marks a
        person's record nor unmarks an agent's. origin: the lines the new body gets back as its
        text's last paragraph, above the marker (S-119-6). A body that needs no change keeps
        its args"""
        base = stripped(self.body)
        if origin is not None:
            base = with_origin(base, origin)
        text = _sized(base, self.what) if carried else base
        if text == self.body and self.as_given:
            return list(self.given)
        body = ["-f", f"body={text}"] if self.field else ["--body", text]
        return [*self.kept, *body, *self.tail]


def body_edit(args: Sequence[str], read: BodyRead) -> BodyEdit | None:
    """S-050-3: the body edit gh's args ask for: `issue edit` or `pr edit` of one record with
    --body/-b or --body-file/-F, or `api -X PATCH` on an issue, pull request, comment, review
    comment, or review with a `body` field; None for every other call, whose args reach gh as
    given (S-050-6). read gives a body file's text. An edit whose record shipmill gh can't name,
    and an api edit with --input, exit 2 before gh runs"""
    if not args or args[0] == "--":
        return None
    if args[0] == "api":
        return _api_edit(args, read)
    if args[0] not in _EDITS:
        return None
    group = _GROUP_FLAGS[args[0]]
    positional, _ = _scan(args[1:], group.long, group.short)
    if not positional or positional[0] != "edit":
        return None
    what = f"gh {args[0]} edit"
    positional, flags = _scan(args[1:], _EDIT_FLAGS.long, _EDIT_FLAGS.short)
    if _helped(flags):
        return None
    kept, taken, tail = _split(args, _EDIT_FLAGS, lambda name, _: name in _BODY_FLAGS)
    if not taken:
        return None  # no body written: labels, a title, assignees
    names = {name for name, _ in taken}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ReleaseError(f"{what} takes --body or --body-file, not both")
    targets = positional[1:]
    kind = "issue" if args[0] == "issue" else "pull request"
    url = _ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = _NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
    if url is not None:
        repo, number = url.group(1), int(url.group(2))
    elif numbered is not None:
        repo, number = named_repo(args), int(numbered.group(1))
    else:
        named = "names none" if not targets else f"names {' '.join(targets)}"
        raise ReleaseError(
            f"{what} with a body flag {named}: shipmill gh reads the {kind}'s current body before it edits it "
            f"(spec 050), and needs one {kind} by its number or URL; edit each on its own"
        )
    name, value = taken[-1]
    stdin = name in ("--body-file", "-F") and value == "-"
    body = value if name in ("--body", "-b") else read(name, value)
    path = f"{_EDITS[args[0]]}/{number}"
    return BodyEdit(what, repo, path, body, tuple(args), tuple(kept), tuple(tail), False, len(taken) == 1 and not stdin)


# -- #1312: the needs-decision label moves only as the protocol says -------------------------------

DECISION_LABEL = NEEDS_DECISION
_LABEL_KINDS = {"issue": "issue", "pr": "pull request"}


@dataclass(frozen=True, slots=True)
class LabelEdit:
    """An edit gh's args ask for that adds or removes the needs-decision label: the command as
    a refusal names it, the item's repo as the args name it (None for the repo gh picks), its
    number, and which way the label goes"""

    what: str  # such as `gh issue edit`
    repo: str | None
    number: int
    adds: bool
    removes: bool

    def target(self, default: str | None) -> str:
        """The item's repo: the one the args name, else default, the repo gh works on; exit 2
        without one"""
        repo = self.repo or default
        if repo is None:
            raise ReleaseError(
                f"{self.what} with {DECISION_LABEL} is refused: shipmill gh reads the item's question before the label "
                "moves (#1312), and can't tell its repo here; name it with -R owner/name"
            )
        return repo


def _names_decision(value: str) -> bool:
    """Whether a label flag's value names needs-decision, alone or in gh's comma list, in any case"""
    return DECISION_LABEL in Labels.of(part.strip() for part in value.split(",") if part.strip())


def label_edit(args: Sequence[str]) -> LabelEdit | None:
    """#1312: the needs-decision label edit gh's args ask for: `issue edit` or `pr edit` with
    --add-label or --remove-label naming it, alone or in a comma list; None for every other
    call. One that names no one item by its number or URL exits 2, since its question can't be
    read"""
    if not args or args[0] not in _LABEL_KINDS:
        return None
    group = _GROUP_FLAGS[args[0]]
    positional, _ = _scan(args[1:], group.long, group.short)
    if not positional or positional[0] != "edit":
        return None
    positional, flags = _scan(args[1:], _EDIT_FLAGS.long, _EDIT_FLAGS.short)
    if _helped(flags):
        return None
    adds = any(name == "--add-label" and _names_decision(value) for name, value in flags)
    removes = any(name == "--remove-label" and _names_decision(value) for name, value in flags)
    if not adds and not removes:
        return None
    what = f"gh {args[0]} edit"
    kind = _LABEL_KINDS[args[0]]
    targets = positional[1:]
    url = _ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = _NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
    if url is not None:
        return LabelEdit(what, url.group(1), int(url.group(2)), adds, removes)
    if numbered is not None:
        return LabelEdit(what, named_repo(args), int(numbered.group(1)), adds, removes)
    named = "names none" if not targets else f"names {' '.join(targets)}"
    raise ReleaseError(
        f"{what} with {DECISION_LABEL} {named}: shipmill gh reads the {kind}'s needs-decision question before the "
        f"label moves (#1312), and needs one {kind} by its number or URL; edit each on its own"
    )


def _api_edit(args: Sequence[str], read: BodyRead) -> BodyEdit | None:
    """`gh api -X PATCH` on a body endpoint with a `body` field, as `body_edit` reads it"""
    positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    methods = [value for name, value in flags if name in _METHOD_FLAGS]
    if not positional or not methods or methods[-1].upper() != "PATCH":
        return None
    found = _API_EDITS.fullmatch(_endpoint(positional[0]))
    if found is None:
        return None
    what = f"gh api -X PATCH {positional[0]}"
    if any(name == "--input" for name, _ in flags):
        raise ReleaseError(
            f"{what} with --input is refused: shipmill gh keeps the agent marker an edit's record was created with, "
            "or its lack (spec 050), and can't read a body from --input; pass it with -F body=@<file> instead"
        )
    kept, taken, tail = _split(
        args[1:], _Flags(_API_LONG, _API_SHORT), lambda name, value: _field(name, value) == "body"
    )
    if not taken:
        return None  # no body written: a state, a title
    name, value = taken[-1]
    body = value.partition("=")[2]
    stdin = False
    if name in ("-F", "--field") and body.startswith("@"):
        stdin = body == "@-"
        body = read(name, body[1:])
    as_given = len(taken) == 1 and not stdin
    return BodyEdit(
        what, found.group(1), found.group(2), body, tuple(args), ("api", *kept), tuple(tail), True, as_given
    )


@dataclass(frozen=True, slots=True)
class CurrentRecord:
    """The record an edit changes, as read before it: its body, and whether it is a pull request"""

    body: str
    kind: Kind  # pull: its path is pulls/<n>, or issues/<n> whose record carries GitHub's pull_request key


def current_body(capture: GhCapture, binary: Path, env: Mapping[str, str], record: str, what: str) -> str:
    """S-050-3: the current body of the record at REST path record, as `current_record` reads it"""
    return current_record(capture, binary, env, record, what).body


def current_record(capture: GhCapture, binary: Path, env: Mapping[str, str], record: str, what: str) -> CurrentRecord:
    """S-050-3: the current body of the record at REST path record, read through gh with env,
    the identity the edit writes with; GitHub's null, a record written with no body, is empty.
    A body that can't be read exits 2, so the edit doesn't run. The same read tells a pull
    request at the issues path, which edits its body too (#2744)"""

    def refused(why: str) -> ReleaseError:
        return ReleaseError(
            f"{what} is refused: the current body of {record} can't be read ({why}), and shipmill gh keeps the agent "
            "marker an edit's record was created with, or its lack (spec 050); the edit didn't run"
        )

    code, out = capture([str(binary), "api", record], env)
    if code != 0:
        raise refused(f"gh api {record} exited {code}")
    try:
        found = json.loads(out)
    except json.JSONDecodeError:
        raise refused("gh's answer isn't JSON") from None
    if not isinstance(found, dict) or "body" not in found:
        raise refused("gh's answer has no body")
    body = found["body"]
    if body is not None and not isinstance(body, str):
        raise refused(f"its body is {type(body).__name__}, not text")
    path = _RECORD_PATH.search(record)
    pull = path is not None and (path.group(1).lower() == "pulls" or found.get("pull_request") is not None)
    return CurrentRecord(body or "", Kind.PULL if pull else Kind.ISSUE)


# -- Spec 160 part 3d (D2): a kind no session writes goes through the operation that writes it ----

# The command each kind whose `model.MARKS` writers lack the session is written by, which a
# WRITER_BY_OPERATION refusal names; a kind left out fails at import, so a kind added to the
# registry is never left unguarded
OPERATION_WRITES: Mapping[str, str] = MappingProxyType(
    {
        "needs-decision": "decision ask",
        "relay-refused": "decision ask --relay-refused <reason>",
        "decided": "decision decide",
        "answers": "decision answer",
        "relay": "decision answer",
        "decision-note": "decision note",
        "status": "progress",
        "reverted": "revert open",
        "waits-on": "wait",
        "review": "review record",
        "findings": "review record --findings",
        "writer": "review record --writer",
        "propose": "propose",
        "tag": "propose",
        "incident": "operate",
        "pool-review": "pool review",
        "pool-run": "pool review",
        "pool-state": "pool review",
        "upgrade": "upgrade --propose",
        "permission": "gate",
        "readings": "readings record",
        "read": "readings record",
    }
)
_UNGUARDED = sorted(
    k.name for k in MARKS.values() if Writer.SESSION not in k.writers and k.name not in OPERATION_WRITES
)
if _UNGUARDED:
    raise ReleaseError(f"app_gh.OPERATION_WRITES names no command for {', '.join(_UNGUARDED)}, which no session writes")
_STALE = sorted(k for k in OPERATION_WRITES if k not in MARKS or Writer.SESSION in MARKS[k].writers)
if _STALE:
    raise ReleaseError(f"app_gh.OPERATION_WRITES names {', '.join(_STALE)}, which a session writes or no kind is")


@dataclass(frozen=True, slots=True)
class ComposedPairs:
    """D2: the kinds of the pairs an operation's own route composes, which WRITER_BY_OPERATION
    passes on that route alone: each a kind no session writes. A route passes only its own kinds,
    so a hand pair of another kind in a text it carries (a review's report, a status comment's
    text) is still refused"""

    kinds: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        stray = sorted(kind for kind in self.kinds if kind not in OPERATION_WRITES)
        if stray:
            raise ReleaseError(f"{', '.join(stray)} is no kind an operation alone writes")

    @classmethod
    def of(cls, *kinds: str) -> ComposedPairs:
        return cls(frozenset(kinds))

    def __or__(self, other: ComposedPairs) -> ComposedPairs:
        return ComposedPairs(self.kinds | other.kinds)


NO_PAIRS = ComposedPairs()
STATUS_PAIRS = ComposedPairs.of("status")  # spec 090: `--status` and `progress` compose the status comment's pair


def _operation_pairs(text: str) -> list[tuple[int, str, frozenset[tuple[str, str]], bool]]:
    """Each well-formed pair in text, opening or further down, of a kind no session writes: its
    line, its kind, its keys as spelled, and whether it is among the pairs that open the text. A
    ref's repo only spells it, so any repo reads it"""
    opens = marker_text.opening_lines(text)
    found: list[tuple[int, str, frozenset[tuple[str, str]], bool]] = []
    for line, _, marker in marker_text.written(text, verdicts.REPO):
        if isinstance(marker, Marker) and marker.kind in OPERATION_WRITES:
            found.append((line, marker.kind, frozenset(marker_text.spelled(marker).items()), line in opens))
    return found


def _hold_hand_pairs(what: str, text: str, composed: ComposedPairs, current: str | None) -> None:
    """D2: exit 2 with WRITER_BY_OPERATION for a pair in text of a kind no session writes, save
    the kinds composed (its route's own) and, for an edit, a pair the current body already holds
    with the same keys in the same place: one the edit puts among the opening pairs counts as new
    unless the current body opens with it, since a pair counts only there, so a pair quoted lower
    down and moved up is refused"""
    held = [] if current is None else _operation_pairs(current)
    kept = frozenset((kind, keys, opening) for _, kind, keys, opening in held)
    lower = frozenset((kind, keys) for _, kind, keys, _ in held)
    hand = [
        (line, kind)
        for line, kind, keys, opening in _operation_pairs(text)
        if kind not in composed.kinds and not ((kind, keys, True) in kept if opening else (kind, keys) in lower)
    ]
    if not hand:
        return
    cli = cli_command()
    named = "; ".join(
        f"line {line}, a `{kind}` pair, which `{cli} {OPERATION_WRITES[kind]}` writes" for line, kind in hand
    )
    change = "adds or changes" if current is not None else "holds"
    raise refuse(
        Code.WRITER_BY_OPERATION,
        f"{what} is refused: it {change} a pair no session writes ({named}). Such a pair is written by its "
        "operation, which checks what it records first, never by hand (spec 160 section 2); run the operation, "
        "and quote a marker in prose without its `<!--` line",
        f"{cli} {OPERATION_WRITES[hand[0][1]].split(' <', 1)[0]}",
    )


# A pending review's submission, whose `body` field becomes the review's body
_API_REVIEW_EVENTS = re.compile(r"repos/[^/]+/[^/]+/pulls/[0-9]+/reviews/[0-9]+/events/?", re.IGNORECASE)


def _submitted_review(args: Sequence[str], read: BodyRead) -> PostedComment | None:
    """The body `gh api`'s submission of a pending review writes (`pulls/N/reviews/M/events`),
    read from its `body` field, a file's included; None for every other call"""
    if not args or args[0] != "api":
        return None
    positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    if not positional or _API_REVIEW_EVENTS.fullmatch(_endpoint(positional[0])) is None:
        return None
    what = f"gh api {positional[0]}"
    bodies = [(name, value.partition("=")[2]) for name, value in flags if _field(name, value) == "body"]
    if not bodies:
        return None
    name, body = bodies[-1]
    if name in ("-F", "--field") and body.startswith("@"):
        if body == "@-":
            raise ReleaseError(
                f"{what} reading its body from stdin is refused: shipmill gh reads a review's body before it is "
                "written (spec 160), and gh couldn't read stdin again; pass it inline or with -F body=@<file>"
            )
        body = read(name, body[1:])
    return PostedComment(what, body)


def hold_writer_by_operation(args: Sequence[str], composed: ComposedPairs, read: BodyRead) -> None:
    """S-160-3, D2: exit 2 with WRITER_BY_OPERATION, before any token or gh, for a text gh's args
    create (`written_body`: a comment, an issue, a pull request, a review; and a pending review's
    submission, whose body becomes the review's) holding a well-formed pair, opening or further
    down, of a kind whose `model.MARKS` writers lack the session, save the kinds its operation's
    route composed. An edit is checked against the body it replaces once that is read
    (`hold_edit_by_operation`)"""
    written = written_body(args) or _submitted_review(args, read)
    if written is not None:
        _hold_hand_pairs(written.what, written.body, composed, None)


def edited_args(
    edit: BodyEdit,
    default: str | None,
    binary: Path,
    env: Mapping[str, str],
    capture: GhCapture,
    *,
    composed_record: bool,
    composed: ComposedPairs = NO_PAIRS,
    keep_origin: bool = False,
) -> list[str]:
    """S-050-3: gh's args for edit, once the record's current body is read with env; default is
    the repo gh works on when the args name none. keep_origin: a pull request's body edit keeps
    the origin lines its current body carries, or exits 2 for lines naming others (S-119-6).
    composed_record: the edit is an operation's own, so `hold_edit_by_operation` passes its
    spec_for and implement pairs; composed: the kinds no session writes that its route composed"""
    record = edit.record(default)
    current = current_record(capture, binary, env, record, edit.what)
    hold_edit_by_operation(edit, current.body, composed_record=composed_record, composed=composed)
    added = kept_origin(edit, current) if keep_origin else None
    return edit.args(carries(current.body), added)


def hold_edit_by_operation(
    edit: BodyEdit, current: str, *, composed_record: bool = False, composed: ComposedPairs = NO_PAIRS
) -> None:
    """S-160-3, S-150-12: exit 2, before gh runs, for an edit that writes by hand a pair only an
    operation writes, against the body it replaces: a pair of a kind no session writes that the
    current body doesn't hold with the same keys, save the kinds its route composed
    (WRITER_BY_OPERATION, D2); and, off an operation's composed_record route, an `item spec_for=`
    pair the current body doesn't open with (`shipmill spec open` writes it), and an implement
    verdict pair a comment didn't open with (`shipmill triage verdict` writes it, with its
    `Files:` line). An edit that keeps the pairs the body holds passes, as `shipmill wait` and
    `shipmill link` rewriting a spec pull request's body, and a status write's PATCH, do"""
    _hold_hand_pairs(edit.what, edit.body, composed, current)
    if composed_record:
        return
    cli = cli_command()
    edited = marked(edit.body)  # as shipmill gh writes it, so its pairs count (D-62)
    spec_for = item_marks.spec_for(edited)
    if spec_for is not None and spec_for != item_marks.spec_for(current):
        raise refuse(
            Code.SPEC_FOR_BY_OPERATION,
            f"{edit.what} is refused: it writes an `item spec_for=` pair the body doesn't open with, which names the "
            f"issue a spec pull request is for, and `{cli} spec open` writes it, after checking the spec and the "
            "issue (spec 053), never by hand",
            f"{cli} spec open docs/specs/NNN-<slug>.md --issue <n>",
        )
    if (
        _COMMENT_EDIT.fullmatch(edit.path) is not None
        and verdicts.word(edited) == "implement"
        and verdicts.word(current) != "implement"
    ):
        raise refuse(
            Code.VERDICT_BY_OPERATION,
            f"{edit.what} is refused: it writes a `verdict word=implement` pair into a comment, and an implement "
            f"verdict is written by `{cli} triage verdict`, which writes its `Files:` line so pr_gate.py reads the "
            "allowed files (spec 150, D-177), never by hand",
            f"{cli} triage verdict <n> implement --plan-file <file> --files <path>...",
        )


# -- Spec 119: a pull request's body carries its origin -------------------------------------------

GATE_ENV = "SHIPMILL_GATE"  # `1` in a session `shipmill gate` started, as the delivery hook reads it (D-82)
SESSION_ENV = "SHIPMILL_SESSION"  # the id `shipmill gate` started its headless session with
# its key read without case, as credit.carried_origin reads a merge's, so a body reads alike at create and merge
_ORIGIN_LINE = re.compile(rf"({SESSION_KEY}|{ORIGIN_KEY}):(.*)", re.IGNORECASE)
_ORIGIN_KEYS = {SESSION_KEY.lower(): SESSION_KEY, ORIGIN_KEY.lower(): ORIGIN_KEY}
_WRITTEN = frozenset({Origin.GATE, Origin.STEERED, Origin.HAND})  # a body names these; unknown only a merge writes
# the end of an issue's or a pull request's REST path, `repos/<owner>/<name>/<kind>/<n>`, as `BodyEdit.record` gives it
_RECORD_PATH = re.compile(r"/(issues|pulls)/[0-9]+\Z", re.IGNORECASE)  # as _API_EDITS reads it


@dataclass(frozen=True, slots=True)
class SessionId:
    """The `Shipmill-Session` value: a session's id as a lowercase UUID, or none"""

    value: str | None

    def __post_init__(self) -> None:
        if self.value is not None and SESSION_ID.fullmatch(self.value) is None:
            raise ReleaseError(f"{self.value!r} is no session id: a lowercase UUID (8-4-4-4-12 hex) or {NO_SESSION}")

    @classmethod
    def of_env(cls, environ: Mapping[str, str]) -> SessionId:
        """The id the gate put in SESSION_ENV, none without one (a session of an older gate);
        a UUID in either case is the same id, written lowercase; anything else exits 2"""
        given = environ.get(SESSION_ENV)
        if given is None:
            return cls(None)
        if SESSION_ID.fullmatch(given.lower()) is None:
            raise ReleaseError(
                f"{SESSION_ENV} is {given!r}, no session id; shipmill gate sets it to its session's UUID (spec 119)"
            )
        return cls(given.lower())

    def __str__(self) -> str:
        return NO_SESSION if self.value is None else self.value


@dataclass(frozen=True, slots=True)
class OriginLines:
    """A pull request's origin as its body carries it, `Shipmill-Session:` and `Shipmill-Origin:`
    lines (spec 119)"""

    session: SessionId
    origin: Origin

    @property
    def text(self) -> str:
        return f"{SESSION_KEY}: {self.session}\n{ORIGIN_KEY}: {self.origin}"

    @property
    def named(self) -> str:
        """The two values as a refusal names them"""
        return f"`{SESSION_KEY}: {self.session}` and `{ORIGIN_KEY}: {self.origin}`"


def _origin_values(body: str) -> dict[str, list[str]]:
    """The values of every line of body that is, stripped, a `Shipmill-Session:` or
    `Shipmill-Origin:` line, its key read without case, by key, each value stripped"""
    found: dict[str, list[str]] = {SESSION_KEY: [], ORIGIN_KEY: []}
    for line in body.splitlines():
        matched = _ORIGIN_LINE.fullmatch(line.strip())
        if matched is not None:
            found[_ORIGIN_KEYS[matched.group(1).lower()]].append(matched.group(2).strip())
    return found


def carries_origin(body: str) -> bool:
    """Whether any line of body is a `Shipmill-Session:` or `Shipmill-Origin:` line"""
    return any(_origin_values(body).values())


def read_origin(body: str) -> tuple[OriginLines | None, list[str]]:
    """S-119-1: the origin lines of body, each key on a line of its own once and well formed;
    else None and each problem, led by its key: a line missing or given more than once, an
    origin other than gate, steered, or hand, a session other than a lowercase UUID or none,
    steered with none, and hand with a UUID"""
    found = _origin_values(body)
    problems: list[str] = []
    for key in (SESSION_KEY, ORIGIN_KEY):
        if not found[key]:
            problems.append(f"{key}: missing")
        elif len(found[key]) > 1:
            problems.append(f"{key}: given {len(found[key])} times; write it once")
    session: SessionId | None = None
    origin: Origin | None = None
    if len(found[SESSION_KEY]) == 1:
        value = found[SESSION_KEY][0]
        if value == NO_SESSION or SESSION_ID.fullmatch(value) is not None:
            session = SessionId(None if value == NO_SESSION else value)
        else:
            problems.append(
                f"{SESSION_KEY}: {value!r} is out of form; write the session's id as a lowercase UUID, or none"
            )
    if len(found[ORIGIN_KEY]) == 1:
        value = found[ORIGIN_KEY][0]
        if value in _WRITTEN:
            origin = Origin(value)
        else:
            problems.append(f"{ORIGIN_KEY}: {value!r} is out of form; write gate, steered, or hand")
    if session is not None and origin is Origin.STEERED and session.value is None:
        problems.append(f"{SESSION_KEY}: none with {ORIGIN_KEY}: steered; a steered session writes its own id")
    if session is not None and origin is Origin.HAND and session.value is not None:
        problems.append(f"{SESSION_KEY}: a session's id with {ORIGIN_KEY}: hand; by hand, write none")
    if problems or session is None or origin is None:
        return None, problems
    return OriginLines(session, origin), []


def with_origin(body: str, lines: OriginLines) -> str:
    """body with lines as its text's last paragraph, above the agent marker when body carries
    it, which then ends the body as `marked` writes it"""
    text = stripped(body).rstrip()
    out = f"{text}\n\n{lines.text}" if text else lines.text
    return marked(out) if carries(body) else out


def _refused_origin(what: str, problems: Sequence[str]) -> ReleaseError:
    listed = "\n".join(f"  {problem}" for problem in problems)
    return ReleaseError(
        f"{what} is refused: the body's origin lines don't hold (spec 119); a person's session writes "
        f"`{SESSION_KEY}: <its session id>` and `{ORIGIN_KEY}: steered`, a person with no session "
        f"`{SESSION_KEY}: none` and `{ORIGIN_KEY}: hand`, each on a line of its own:\n{listed}"
    )


def origin_args(args: Sequence[str], environ: Mapping[str, str]) -> list[str]:
    """S-119-1, S-119-2, S-119-4: gh's args once `marked_args` made them, for a pull request
    `gh pr create` or `gh api`'s POST on `repos/<owner>/<repo>/pulls` opens, by the origin lines
    of the body it would send. In a gate session (GATE_ENV is `1`) a body with neither line gets
    both above the agent marker, the session from SESSION_ENV with origin gate, and one whose
    lines name another session or origin exits 2. Elsewhere the body must carry both lines well
    formed, and origin gate exits 2. Every other call's args are returned as given, and a
    refusal comes before gh runs"""
    api = created_pull_body(args)
    if api is not None:
        what, body = api
    elif write_command(args) == PR_CREATE:
        what, body = "gh pr create", created_body(args)
        flag = other_body(args)
        if flag is not None:
            raise ReleaseError(
                f"gh pr create {flag} is refused: gh may send a body from it rather than the one whose origin lines "
                "shipmill gh reads (spec 119); write the body to a file and pass --body-file"
            )
    else:
        return list(args)
    if environ.get(GATE_ENV) != "1":
        found, problems = read_origin(body)
        if found is None:
            raise _refused_origin(what, problems)
        if found.origin is Origin.GATE:
            raise ReleaseError(
                f"{what} is refused: `{ORIGIN_KEY}: gate` is written only by a session shipmill gate started "
                f"({GATE_ENV}=1), and this one isn't (spec 119); write steered with your session's id, or hand "
                "with none"
            )
        return list(args)
    gate = OriginLines(SessionId.of_env(environ), Origin.GATE)
    if carries_origin(body):
        found, problems = read_origin(body)
        if found is None:
            raise _refused_origin(what, problems)
        if found != gate:
            raise ReleaseError(
                f"{what} is refused: the body names {found.named}, but this session shipmill gate started is "
                f"{gate.named} (spec 119); drop the two lines and shipmill gh writes them"
            )
        return list(args)
    text = with_origin(body, gate)
    if len(text) > BODY_LIMIT:
        raise ReleaseError(
            f"{what}'s body, with its origin lines (spec 119), is {len(text):,} characters, over GitHub's limit of "
            f"{BODY_LIMIT:,}; shorten it"
        )
    if api is not None:
        kept, _, tail = _split(args[1:], _Flags(_API_LONG, _API_SHORT), lambda n, v: _field(n, v) == "body")
        return ["api", *kept, "-f", f"body={text}", *tail]
    kept, _, tail = _split(args, _PR_CREATE, lambda name, _: name in _BODY_FLAGS)
    return [*kept, "--body", text, *tail]


def kept_origin(edit: BodyEdit, current: CurrentRecord) -> OriginLines | None:
    """S-119-6: the origin lines a pull request's body edit adds back: the current body's, when
    it carries a well-formed pair and the new body names neither key; None when there is
    nothing to add, for an edit of any other record, and for a pull request whose current body
    carries no pair (opened before spec 119). A pull request's body edited at the issues path
    is a pull request's edit too (#2744). A new body whose lines aren't the current body's pair
    exits 2"""
    if current.kind is not Kind.PULL:
        return None
    was, _ = read_origin(current.body)
    if was is None:
        return None
    if not carries_origin(edit.body):
        return was
    now, problems = read_origin(edit.body)
    if now is None:
        raise _refused_origin(edit.what, problems)
    if now != was:
        raise ReleaseError(
            f"{edit.what} is refused: the new body names {now.named}, but the pull request's current body names "
            f"{was.named}, and an edit keeps its origin (spec 119); drop the two lines and shipmill gh keeps them"
        )
    return None


# -- #1313: a parent closes only once no person's sub-issue is left open under it ----------------


@dataclass(frozen=True, slots=True)
class IssueClose:
    """The issue `gh issue close` names: its repo as the args name it (None for the repo gh
    picks) and its number"""

    repo: str | None
    number: int

    def target(self, default: str | None) -> str:
        """The issue's repo: the one the args name, else default, the repo gh works on; exit 2
        without one"""
        repo = self.repo or default
        if repo is None:
            raise ReleaseError(
                f"gh issue close {self.number} is refused: shipmill gh reads its open sub-issues before it closes "
                "(#1313), and can't tell its repo here; name it with -R owner/name"
            )
        return repo


def issue_close(args: Sequence[str]) -> IssueClose | None:
    """#1313: the issue `gh issue close <number | url>` closes, flags anywhere; None for every
    other call and for its --help. One that names no one issue by its number or URL exits 2,
    since its sub-issues can't be read"""
    if not args or args[0] != "issue":
        return None
    group = _GROUP_FLAGS["issue"]
    positional, _ = _scan(args[1:], group.long, group.short)
    if not positional or positional[0] != "close":
        return None
    positional, flags = _scan(args[1:], _CLOSE_FLAGS.long, _CLOSE_FLAGS.short)
    if _helped(flags):
        return None
    targets = positional[1:]
    url = _ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = _NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
    if url is not None:
        return IssueClose(url.group(1), int(url.group(2)))
    if numbered is not None:
        return IssueClose(named_repo(args), int(numbered.group(1)))
    named = "names none" if not targets else f"names {' '.join(targets)}"
    raise ReleaseError(
        f"gh issue close {named}: shipmill gh reads the issue's open sub-issues before it closes (#1313), and needs "
        "one issue by its number or URL"
    )


# -- S-081-1, S-081-2: the text a write sends, for the leak check -------------------------------

# Per gh group: the flags that take a value, and, among them, those whose value names a file gh
# reads and sends; a group not listed takes only -R/--repo, so any other flag's value reads as
# an argument, which is checked all the same
_RELEASE_FLAGS = _Flags(
    frozenset(
        {"--discussion-category", "--notes", "--notes-file", "--notes-start-tag", "--repo", "--target", "--title"}
    ),
    frozenset("nFRt"),
)
_WORKFLOW_FLAGS = _Flags(frozenset({"--field", "--raw-field", "--ref", "--repo"}), frozenset("fFrR"))
_GIST_FLAGS = _Flags(frozenset({"--add", "--desc", "--filename", "--remove"}), frozenset("adfr"))
_OTHER_FLAGS = _Flags(frozenset({"--repo"}), frozenset("R"))
_SENT_FLAGS = {
    "issue": _GROUP_FLAGS["issue"],
    "pr": _Flags(_GROUP_FLAGS["pr"].long | _PR_MERGE_LONG, _GROUP_FLAGS["pr"].short | _PR_MERGE_SHORT),
    "api": _Flags(_API_LONG, _API_SHORT),
    "release": _RELEASE_FLAGS,
    "workflow": _WORKFLOW_FLAGS,
    "gist": _GIST_FLAGS,
}
_FILE_FLAGS = {  # the flags whose value is a file gh sends, and how a finding names its text
    "issue": {"--body-file": "the body", "-F": "the body"},
    "pr": {"--body-file": "the body", "-F": "the body"},
    "release": {"--notes-file": "the notes", "-F": "the notes"},
}
_FIELD_FILES = {"api": frozenset({"-F", "--field"}), "workflow": frozenset({"-F", "--field"})}  # key=@file
_FIELDS = {"api": _API_FIELDS, "workflow": frozenset({"-f", "-F", "--field", "--raw-field"})}
_NAMED = {  # how a finding names a flag's value
    "--body": "the body",
    "-b": "the body",
    "--title": "the title",
    "-t": "the title",
    "--notes": "the notes",
    "-n": "the notes",
    "--subject": "the subject",
}


def _values(args: Sequence[str], flags: _Flags) -> list[tuple[str | None, str]]:
    """Every text args hold, with the flag it is the value of (None for an argument): a value
    flag takes the next argument, or its rest after `=` or its letter, as `_scan` reads it; a
    short cluster with no value flag in it is an argument itself, so a value bundled with a
    flag the table doesn't know (`-dtext`) is still read. Nothing after `--` is a flag"""
    found: list[tuple[str | None, str]] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            found.extend((None, rest) for rest in args[index:])
            break
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if name in flags.long and not equals and index < len(args):
                value, index = args[index], index + 1
            if equals or name in flags.long:
                found.append((name, value))
            continue
        if not arg.startswith("-") or len(arg) == 1:
            found.append((None, arg))
            continue
        for at, letter in enumerate(arg[1:], start=2):
            if letter not in flags.short:
                continue
            value = arg[at:].removeprefix("=")
            if not value and index < len(args):
                value, index = args[index], index + 1
            found.append((f"-{letter}", value))
            if at > 2:  # letters before it the table may misread (`-dAcme` as -d, -A, -c...): the cluster too
                found.append((None, arg))
            break
        else:
            found.append((None, arg))
    return found


def sent_texts(args: Sequence[str], read: BodyRead) -> list[Text]:
    """S-081-1, S-081-2: every text gh's args send, as they reach gh: each argument, each flag's
    value (a title, a body, a label, a `-f name=value` field), and the content of each file the
    write reads (`--body-file`, `-F`, `--notes-file`, `--input`, an `@file` field, a gist's
    files), read with read; a file named `-` is stdin, which read gives as well (the caller
    hands gh the same text on its stdin). The args aren't changed"""
    if not args:
        return []
    group = args[0]
    texts: list[Text] = []
    files = _FILE_FLAGS.get(group, {})
    for name, value in _values(args[1:], _SENT_FLAGS.get(group, _OTHER_FLAGS)):
        if name is None:
            texts.append(Text("an argument", value))
        elif name in files:
            texts.append(Text(files[name], read(name, value)))
        elif name == "--input" and group == "api":
            where = "the --input on stdin" if value == "-" else f"the --input file {value}"
            texts.append(Text(where, read(name, value)))
        elif name in _FIELDS.get(group, frozenset()):
            key, _, text = value.partition("=")
            if name in _FIELD_FILES.get(group, frozenset()) and text.startswith("@"):
                text = read(name, text[1:])
            texts.append(Text(f"the field {key}", text))
        else:
            texts.append(Text(_NAMED.get(name, f"the {name}"), value))
    if group == "gist":
        texts.extend(_gist_files(args, read))
    return texts


def _gist_files(args: Sequence[str], read: BodyRead) -> list[Text]:
    """The local files a gist write uploads, `-` for stdin: `gh gist create`'s positional
    arguments past `create`, or stdin when it names none (`cat notes | gh gist create`); `gh
    gist edit`'s source file after the gist, else its `--add` file"""
    positional, flags = _scan(args[1:], _GIST_FLAGS.long, _GIST_FLAGS.short)
    if not positional:
        return []
    if positional[0] in ("create", "new"):
        paths = positional[1:] or ["-"]
    elif positional[0] == "edit":
        added = [value for name, value in flags if name in ("-a", "--add")]
        paths = positional[2:3] or added[-1:]
    else:
        return []
    return [
        Text("the file on stdin" if path == "-" else f"the file {path}", read(f"gist {positional[0]}", path))
        for path in paths
    ]


GhFeed = Callable[[Sequence[str], Mapping[str, str], bytes], int]  # argv, env, and gh's stdin in, its exit code out


def stdin_bytes(stdin: TextIO) -> bytes:
    """stdin's bytes as they came, for gh to get unchanged: a stream over bytes (the terminal's)
    read from its buffer, so no decoder sees them; a text-only stream (a test's) as UTF-8"""
    if isinstance(stdin, io.TextIOWrapper):
        raw: bytes = stdin.buffer.read()
        return raw
    return stdin.read().encode("utf-8")


def feed_gh(
    argv: Sequence[str], env: Mapping[str, str], stdin: bytes, *, terminal: Callable[[], bool] = on_terminal
) -> int:
    """Run gh with stdin fed the bytes shipmill read from its own stdin for the leak check (spec
    081), so gh reads the very bytes that were checked. It is a write, so it runs once: from a
    terminal with its stdout and stderr, else its stderr written once it is done, and one that
    failed on a transient error ends with WRITE_UNSURE (#2490)"""
    if terminal():
        return _code(subprocess.run(list(argv), env=dict(env), input=stdin, check=False).returncode)
    done = subprocess.run(list(argv), env=dict(env), input=stdin, stderr=subprocess.PIPE, check=False)
    stderr = done.stderr.decode("utf-8", errors="surrogateescape")
    _write(sys.stderr, stderr)
    code = _code(done.returncode)
    _say_unsure(argv, code, stderr)
    return code


def has_agents(top: Path | None) -> bool:
    """S-081-19, D-102: whether the checkout at top (None: outside one git reads) has a config
    with an [agents] section, where a public write needs the private file; a config that isn't
    TOML exits 2 naming it"""
    if top is None or not (top / CONFIG_PATH).is_file():
        return False
    return "agents" in read_unchecked(top / CONFIG_PATH)


_REPOS_PATH = re.compile(r"repos/([^/]+)/([^/]+)(?:/.*)?", re.IGNORECASE)
# an issue's or a pull request's URL, whose repo gh writes to whatever repo it works on
_TARGET_URL = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/(?:issues|pull)/.*", re.I)
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def _named_target(args: Sequence[str]) -> tuple[bool, str | None]:
    """The repo an argument of an issue, pr, or repo command names over -R and the checkout's:
    (True, its owner/name), (True, None) for one read as public (a URL that names no repo on
    github.com, a repo without its owner, a project, which belongs to no repo), else (False, None)"""
    group = args[0]
    if group == "project":
        return True, None
    if group not in ("issue", "pr", "repo"):
        return False, None
    flags = _SENT_FLAGS.get(group, _OTHER_FLAGS)
    positional, _ = _scan(args[1:], flags.long, flags.short)
    if group == "repo":
        if len(positional) < 2:
            return False, None
        matched = _REPO.fullmatch(positional[1].removeprefix("https://").removesuffix(".git"))
        return True, None if matched is None else matched.group(1)
    for given in positional[1:]:
        if _URL.match(given):
            matched = _TARGET_URL.fullmatch(given)
            return True, None if matched is None else matched.group(1)
    return False, None


# #1372: gh's own command groups that act on one repo, the one -R, GH_REPO, or the checkout
# names; per group, its value flags and the flags that scope a command to an org, an owner, or
# the user instead, whose repo can't be placed. Any other first word (an alias, an extension,
# a group of the user's or the host's) writes where shipmill can't tell
_SCOPE_FLAGS = frozenset({"--org", "-o", "--owner", "--user", "-u"})
_REPO_GROUPS: Mapping[str, _Flags | None] = {
    "issue": None,
    "pr": None,
    "repo": None,
    "release": None,
    "label": None,
    "run": None,
    "workflow": None,
    "cache": None,
    "browse": None,
    "agent-task": None,
    "ruleset": _Flags(frozenset({"--org", "--repo", "--limit"}), frozenset("oRL")),
    "secret": _Flags(
        frozenset({"--app", "--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("abefoRrv"),
    ),
    "variable": _Flags(
        frozenset({"--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("befoRrv"),
    ),
    "attestation": _Flags(
        frozenset(
            {
                "--owner",
                "--repo",
                "--bundle",
                "--digest-alg",
                "--hostname",
                "--limit",
                "--predicate-type",
                "--signer-repo",
                "--signer-workflow",
                "--cert-identity",
                "--cert-identity-regex",
                "--cert-oidc-issuer",
                "--custom-trusted-root",
                "--format",
                "--jq",
                "--template",
            }
        ),
        frozenset("oRbdLqt"),
    ),
}


def _unplaced(args: Sequence[str]) -> bool:
    """#1372: whether a write's repo can't be placed: its first word isn't one of gh's own
    groups that act on a repo, or a flag scopes it to an org, an owner, or the user"""
    if args[0] not in _REPO_GROUPS:
        return True
    flags = _REPO_GROUPS[args[0]]
    if flags is None:
        return False
    _, given = _scan(args[1:], flags.long, flags.short)
    return any(name in _SCOPE_FLAGS for name, _ in given)


def write_repo(args: Sequence[str], default: str | None) -> str | None:
    """S-081-2, S-081-3: the repo a write goes to, as owner/name: for `gh api`, the endpoint's
    `repos/<owner>/<name>` (its {owner} and {repo} filled from default), and None for any other
    endpoint (graphql, a gist, the user), which names no repo; None for `gh gist`; the repo an
    issue's or a pull request's URL argument names, or `gh repo`'s repo argument; None for `gh
    project`; None for a write whose repo can't be placed (an alias, an extension, an org-,
    owner- or user-scoped command, #1372); else gh's -R/--repo, None when it names a repo off
    github.com, else default, the repo gh works on. None reads as public"""
    if not args:
        return default
    if args[0] == "gist":
        return None
    if args[0] == "api":
        positional, _ = _scan(args[1:], _API_LONG, _API_SHORT)
        found = _REPOS_PATH.fullmatch(_endpoint(positional[0])) if positional else None
        if found is None:
            return None
        owner, name = found.group(1), found.group(2)
        if PLACEHOLDER[0] in (owner, name) or PLACEHOLDER[1] in (owner, name):
            if default is None:
                return None
            default_owner, default_name = default.split("/")
            owner = default_owner if owner == PLACEHOLDER[0] else owner
            name = default_name if name == PLACEHOLDER[1] else name
        return f"{owner}/{name}"
    named, target = _named_target(args)
    if named:
        return target
    if _unplaced(args):
        return None
    head = args[: list(args).index("--")] if "--" in args else args
    if head and head[-1] in _REPO_FLAGS:
        return None  # -R with no repo: gh refuses it, and nothing is sent
    given = repo_value(args)
    if given is None:
        return default
    matched = _REPO.fullmatch(given)
    return None if matched is None else matched.group(1)


# -- S-030-25, D-104: the decided marker, and the advisory ids decision decide reads ---------------

# a CVE or GitHub advisory id, in any case: GHSA's three groups of four use GitHub's 32 letters and digits
ADVISORY = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|GHSA(?:-[23456789cfghjmpqrvwx]{4}){3})\b", re.IGNORECASE)
# a BodyEdit's path of an issue's or a pull request's comment, in any case, as _API_EDITS reads it
_COMMENT_EDIT = re.compile(r"issues/comments/([0-9]+)", re.IGNORECASE)
_API_ITEM_COMMENTS = re.compile(r"repos/([^/]+/[^/]+)/issues/([0-9]+)/comments/?", re.IGNORECASE)


def _target(args: Sequence[str], flags: _Flags) -> tuple[str | None, int | None, str | None]:
    """The item `gh issue|pr <sub> <target>` names, read with flags: its repo as named (a URL's,
    else -R's), its number, or a pull request's branch; (repo, None, None) when it names none"""
    positional, _ = _scan(args[1:], flags.long, flags.short)
    targets = positional[1:]
    if len(targets) != 1:
        return named_repo(args), None, None
    url = _ITEM_URL.fullmatch(targets[0])
    if url is not None:
        return url.group(1), int(url.group(2)), None
    numbered = _NUMBER.fullmatch(targets[0])
    if numbered is not None:
        return named_repo(args), int(numbered.group(1)), None
    return named_repo(args), None, targets[0] if args[0] == "pr" else None


def _posted_on(args: Sequence[str], comment: PostedComment) -> tuple[str | None, int | None, str | None]:
    """The item the comment gh's args post goes on, as `_target` reads it: its repo as named,
    its number, or a pull request's branch"""
    if args[0] == "api":
        positional, _ = _scan(args[1:], _API_LONG, _API_SHORT)
        api = _API_ITEM_COMMENTS.fullmatch(_endpoint(positional[0]))
        if api is None:  # posted_comment read it as one
            raise ReleaseError(f"{comment.what}: its item can't be told from {positional[0]!r}")
        return api.group(1), int(api.group(2)), None
    group = _GROUP_FLAGS[args[0]]
    sub = _scan(args[1:], group.long, group.short)[0][0]
    return _target(args, _CLOSE_FLAGS if (args[0], sub) in _CLOSES else _COMMENT_FLAGS)


# -- S-143-8, S-150-13: a relay is written by its operation ---------------------------------------


def hold_relay_by_operation(args: Sequence[str], composed_relay: bool, edit: BodyEdit | None = None) -> None:
    """S-143-8, S-150-13: exit 2, before any token, thread read, or gh, for a relay gh's args post
    by hand: a comment that opens with a relay marker (spec 160 section 2), a veto relay included,
    or whose first line is a `Decision by` header in the wording relays had before it (S-143-9):
    such a header names a login bare (D-61) and counts for nothing, so a session would think the
    answer recorded while the gate waits. This is a write guard over the text posted, not a reader.
    A relay is written by its operation, which renders its marker, names the login in a code span
    (D-61), and reads its item first (specs 143, 150), so composed_relay (an operation's own
    route) passes. edit, `body_edit`'s read of the args, is an
    edit that makes a comment one when it rewrites a comment's body"""
    if composed_relay:
        return
    comment = posted_comment(args)
    if edit is not None and _COMMENT_EDIT.fullmatch(edit.path) is not None:
        comment = PostedComment(edit.what, edit.body)
    if comment is None:
        return
    if not is_relay(marked(comment.body)) and DECISION_BY_NAMED.match(first_line(comment.body)) is None:
        return
    number = None if edit is not None else _posted_on(args, comment)[1]
    n = "<n>" if number is None else str(number)
    cli = cli_command()
    raise refuse(
        Code.RELAY_BY_OPERATION,
        f"{comment.what} is refused: a relay is written by its operation, which renders its relay marker and "
        f"reads its item first (specs 143, 150), never by hand. Record the maintainer's answer with `{cli} decision "
        f"answer {n} <option> --by <login>` (or `--own <text>`) on an open question, `{cli} decision note {n} --by "
        f'<login> --text "<choice>"` on an item with none, `{cli} decision veto {n} --by <login>` for a veto, and '
        f"`{cli} goal-plan answer {n} accept|decline|hold|send-back --by <login>`, `{cli} project`, or "
        f"`{cli} opportunity` for a plan, a project, or an opportunity",
        f"{cli} decision answer {n} <option> --by <login>",
    )


def hold_malformed_markers(args: Sequence[str], edit: BodyEdit | None = None) -> None:
    """Spec 160 section 2: exit 2 with MARKER_MALFORMED, before any token or gh, for a text gh's
    args post or edit (`written_body`, or `body_edit`'s body: a comment, an issue or pull request
    created or edited, a review, `--body` and `--body-file` alike) holding a line that claims a
    kind of the registry in the grammar and fails it, so a malformed pair never reaches GitHub.
    The rule, over each line that opens `<!-- shipmill` past leading spaces (`marker_text.written`):
    a line claiming a kind `model.MARKS` lists, other than the agent marker, must parse under the
    grammar with every key the registry lists for it and its visible line right above it, the one
    the registry renders from its keys;
    a line that breaks the grammar, holds a key the kind doesn't have or a value its type refuses,
    misses a required key, or stands under no visible line or another one refuses the write with
    its line and why; so does a registered kind's legacy `shipmill-<kind>` spelling, such as
    `shipmill-upgrade:`, `shipmill-direction` and `shipmill-permission:`, which no reader reads
    (D17). A line claiming no kind (a `shipmill-` spelling of no registered kind), a kind the
    registry doesn't know, the agent marker (D-62's sign, which gh writes itself)
    and a line holding the marker after other text pass. Every text is checked, an operation's own included:
    its pairs are rendered, so they pass"""
    written = written_body(args)
    text = edit.body if edit is not None else None if written is None else written.body
    if text is None:
        return
    what = edit.what if edit is not None else written.what if written is not None else "gh"
    lines = text.splitlines()
    broken: list[str] = []
    # a ref's repo only spells it, so any repo reads whether it is well-formed
    for line, kind, found in marker_text.written(text, verdicts.REPO):
        if kind is None or kind not in MARKS or kind == AGENT_KIND:
            continue
        why = found.why if isinstance(found, Malformed) else None
        if isinstance(found, Marker) and found.unknown:
            why = f"kind {kind} has no keys {', '.join(found.unknown)}"
        if why is not None:
            broken.append(f"line {line} {lines[line - 1].strip()!r}: {why}")
    if broken:
        raise refuse(
            Code.MARKER_MALFORMED,
            f"{what} is refused: {'; '.join(broken)}. A marker is written as the pair `{cli_command()} marker render "
            "<kind> key=value...` prints, its visible line right above its marker line, so every reader reads it "
            "(spec 160)",
            f"{cli_command()} marker render <kind> key=value...",
            rule="S-160-7",
        )


def hold_wait_by_operation(args: Sequence[str], composed_wait: bool, edit: BodyEdit | None = None) -> None:
    """S-147-10: exit 2 with WAIT_BY_OPERATION, before any token, thread read, or gh, for a
    comment gh's args post by hand holding a line that claims the waits-on kind, well-formed or
    not, opening the text or anywhere under it (spec 160 D2), through every route
    `hold_relay_by_operation` reads, an edit that makes a comment one included. `shipmill wait`
    writes the marker, naming the waited item as GitHub spells it, after the link it needs, so
    composed_wait (its own route) passes"""
    if composed_wait:
        return
    comment = posted_comment(args)
    if edit is not None and _COMMENT_EDIT.fullmatch(edit.path) is not None:
        comment = PostedComment(edit.what, edit.body)
    if comment is None or not any(
        kind == command_marks.WAITS_ON for _, kind, _ in marker_text.written(comment.body, verdicts.REPO)
    ):
        return
    number = None if edit is not None else _posted_on(args, comment)[1]
    n = "<n>" if number is None else str(number)
    command = f'{cli_command()} wait {n} --on <owner/repo#M> --why "<what it waits for>"'
    raise refuse(
        Code.WAIT_BY_OPERATION,
        f"{comment.what} is refused: a waits-on marker is written by `{cli_command()} wait`, which links the item "
        "first and names the waited item as GitHub spells it (spec 147), never by hand. Record the wait with "
        f"`{command}`, or `{cli_command()} wait {n} --on <owner/repo#M> --turn` for a pull request waiting its turn",
        command,
    )


# -- Spec 150: a question, a decided comment, and an allowing verdict go through their operations -


def hold_record_by_operation(args: Sequence[str], composed_record: bool, edit: BodyEdit | None = None) -> None:
    """S-150-12: exit 2, before any token, thread read, or gh, for a record gh's args write by hand
    that an operation of spec 150 writes, routed by its marker alone and checked for no rule: a
    body that, marked as shipmill writes it, carries the needs-decision marker
    (QUESTION_BY_OPERATION) or a decided marker, or an edit that writes one into a comment
    (DECIDED_BY_OPERATION), and one whose first line past its leading marker lines starts
    `Triage: **implement**` or `Proposed plan:`, or that a `verdict word=implement` pair opens
    (spec 160), (VERDICT_BY_OPERATION), and one an `item` pair naming `spec_for` opens, which
    `shipmill spec open` alone writes (SPEC_FOR_BY_OPERATION, spec 053), as a comment, an issue, a
    pull request, or a review (`written_body`), and an edit that writes a decided marker into a
    comment. An edit's `spec_for` and implement pairs are checked against the body it replaces,
    once that is read (`hold_edit_by_operation`). composed_record, the operations' own route,
    passes; any other edit reads nothing"""
    if composed_record:
        return
    from shipmill.pr_plan import _gate  # pr_plan imports this module

    cli = cli_command()
    if edit is not None:
        edited = marked(edit.body)  # as shipmill gh writes it, so its pairs count (D-62)
        if _COMMENT_EDIT.fullmatch(edit.path) is None:
            return
        if not is_decided(edited):
            return
        raise refuse(
            Code.DECIDED_BY_OPERATION,
            f"{edit.what} is refused: it writes a decided marker into a comment, and a decided comment is written by "
            f"`{cli} decision decide`, which checks the zone's level and the item for a known vulnerability first "
            "(spec 150, D-104), never by hand",
            f'{cli} decision decide <n> --to <login> --zone <id> --text "<decision>" --why "<why>" --not-taken "<x>"',
        )
    written = written_body(args)
    if written is None:
        return
    body = marked(written.body)  # as shipmill gh posts it, so its markers count (D-62)
    n = "<n>"
    if is_question(body):
        raise refuse(
            Code.QUESTION_BY_OPERATION,
            f"{written.what} is refused: a needs-decision question is written by `{cli} decision ask`, which names its "
            "zone, a pull request's head and CI, and its options, and checks that it asks nothing already answered "
            f"(spec 150, D-130, D-182), never by hand. A proposed plan is `{cli} triage verdict {n} plan`",
            f'{cli} decision ask {n} --to <login> --zone <id> --question "<one sentence>" --option "<recommended>" '
            '--option "<other>"',
        )
    if is_decided(body):
        raise refuse(
            Code.DECIDED_BY_OPERATION,
            f"{written.what} is refused: a decided comment is written by `{cli} decision decide`, which checks the "
            "zone's level and the item for a known vulnerability first (spec 150, D-104), never by hand",
            f'{cli} decision decide {n} --to <login> --zone <id> --text "<decision>" --why "<why>" --not-taken "<x>"',
        )
    gate = _gate()
    # spec 160: the readers read an implement verdict from its pair, so a pair by hand is one too
    if gate.allowing_line(written.body).startswith(gate.ALLOWING) or verdicts.word(body) == "implement":
        raise refuse(
            Code.VERDICT_BY_OPERATION,
            f"{written.what} is refused: a `Triage: **implement**` or `Proposed plan:` verdict, or a `verdict "
            f"word=implement` pair, is written by `{cli} "
            "triage verdict`, which writes its `Files:` line so pr_gate.py reads the allowed files (spec 150, D-177), "
            "never by hand",
            f"{cli} triage verdict {n} implement --plan-file <file> --files <path>...",
        )
    # spec 160: a spec pull request's issue is read from its pair, which gives the accepted-spec zone (spec 067)
    if item_marks.spec_for(body) is not None:
        raise refuse(
            Code.SPEC_FOR_BY_OPERATION,
            f"{written.what} is refused: an `item spec_for=` pair names the issue a spec pull request is for, and "
            f"`{cli} spec open` writes it, after checking the spec and the issue (spec 053), never by hand",
            f"{cli} spec open docs/specs/NNN-<slug>.md --issue {n}",
        )


# -- Spec 090: a session's progress on an item goes in its one status comment ---------------------

STATUS = "--status"  # shipmill's own flag of `gh issue comment` and `gh pr comment`, never passed to gh
STATUS_MARKER = command_marks.STATUS_LINE  # the status pair's marker line, which its text may not hold
_STATUS_REFUSED = ("--edit-last", "--delete-last", "--create-if-none", "--web", "-w", "--editor", "-e")
_STATUS_WHY = "it writes the item's one status comment, creating it once and editing it after (spec 090)"
# a login as GitHub serves one, bare, read in prose (model.MENTIONED): not inside a word, an email, a
# path, or a mention's own text
_BARE_MENTION = re.compile(rf"(?<![A-Za-z0-9_`@/.+-])@(?P<login>{MENTIONED})(?![A-Za-z0-9_-])(?!\[bot\])")
_FENCE_LINE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", re.DOTALL)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# every page of an item's comments, oldest first, one JSON line each: (id, author's login, body)
_STATUS_JQ = '.[] | [.id, (.user.login // "ghost"), (.body // "")] | @json'


@dataclass(frozen=True, slots=True)
class StatusWrite:
    """S-090-1: a status write `gh issue|pr comment <n> --status` asks for: the command as a
    refusal names it, the item's repo as the args name it (a URL's, else -R's; None for the repo gh
    picks), its number, and the text the session gave"""

    what: str  # such as `gh issue comment`
    repo: str | None
    number: int
    text: str

    def target(self, default: str | None) -> str:
        """The item's repo: the one the args name, else default, the repo gh works on; exit 2
        without one"""
        repo = self.repo or default
        if repo is None:
            raise ReleaseError(
                f"{self.what} {self.number} {STATUS} is refused: {_STATUS_WHY}, and its repo can't be told here; "
                "name it with -R owner/name"
            )
        return repo


def bare_mention(text: str) -> str | None:
    """The first login text mentions bare, outside a code span, a fenced block, and an HTML
    comment, as GitHub notifies it (D-61); None when it mentions nobody. An email, a path, and an
    App's `@<slug>[bot]` mention nobody"""
    kept: list[str] = []
    fenced: str | None = None
    for line in text.splitlines():
        fence = _FENCE_LINE.match(line)
        closes = fenced is not None and fence is not None and fence.group(1)[0] == fenced[0]
        if fence is not None and (fenced is None or closes and len(fence.group(1)) >= len(fenced)):
            fenced = fence.group(1) if fenced is None else None
            continue
        if fenced is None:
            kept.append(line)
    plain = _CODE_SPAN.sub(" ", _HTML_COMMENT.sub(" ", "\n".join(kept)))
    found = _BARE_MENTION.search(plain)
    return None if found is None else found["login"]


def status_write(args: Sequence[str], read: BodyRead) -> tuple[StatusWrite | None, list[str]]:
    """S-090-1, S-090-4: the status write shipmill's `--status` asks for, and gh's args without
    it; None and args as given without the flag (one that is another flag's value, such as a
    body, is no flag). It exits 2 before anything is read or written: on any command but `issue
    comment` and `pr comment`; given twice or with a value; with no --body or --body-file, or both;
    with --edit-last, --delete-last, --create-if-none, --web, or --editor; naming no one item by
    its number or URL; and when the text has a line that is the status marker or mentions a login
    bare. With --help gh prints its help and writes nothing. Nothing after `--` is a flag"""
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if not any(arg == STATUS or arg.startswith(f"{STATUS}=") for arg in head):
        return None, list(args)
    group = head[0] if head else ""
    sub = None
    if group in _GROUP_FLAGS:
        positional, _ = _scan(args[1:], _GROUP_FLAGS[group].long, _GROUP_FLAGS[group].short)
        sub = positional[0] if positional else None
    if sub != "comment":
        named = " ".join(a for a in head[:2] if not a.startswith(STATUS))
        raise ReleaseError(
            f"{STATUS} is refused on gh {named}: only `gh issue comment <n>` and `gh pr comment <n>` take it, since "
            f"{_STATUS_WHY}"
        )
    what = f"gh {group} comment"
    kept, taken, tail = _split(args, _COMMENT_FLAGS, lambda name, _: name == STATUS)
    if not taken:  # only another flag's value, such as a body
        return None, list(args)
    if len(taken) > 1 or taken[0][1]:
        how = f"given {len(taken)} times" if len(taken) > 1 else f"given a value ({taken[0][1]!r})"
        raise ReleaseError(f"{what} {STATUS} is {how}; it is a switch: pass it once, alone")
    rest = [*kept, *tail]
    positional, flags = _scan(rest[1:], _COMMENT_FLAGS.long, _COMMENT_FLAGS.short)
    if _helped(flags):
        return None, rest
    given = next((name for name in _STATUS_REFUSED if _on(flags, name)), None)
    if given is not None:
        raise ReleaseError(
            f"{what} {STATUS} with {given} is refused: {_STATUS_WHY}; pass its text with --body or --body-file alone"
        )
    bodies = [(name, value) for name, value in flags if name in _BODY_FLAGS]
    if not bodies:
        raise ReleaseError(
            f"{what} {STATUS} with no --body or --body-file is refused: {_STATUS_WHY}, from the text given; write "
            "it to a file and pass --body-file"
        )
    names = {name for name, _ in bodies}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ReleaseError(f"{what} takes --body or --body-file, not both")
    targets = positional[1:]
    url = _ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = _NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
    repo: str | None
    if url is not None:
        repo, number = url.group(1), int(url.group(2))
    elif numbered is not None:
        repo, number = named_repo(rest), int(numbered.group(1))
    else:
        named = "names none" if not targets else f"names {' '.join(targets)}"
        raise ReleaseError(
            f"{what} {STATUS} {named}: {_STATUS_WHY}, and needs one item by its number or URL to find that comment"
        )
    name, value = bodies[-1]
    text = value if name in ("--body", "-b") else read(name, value)
    collect(*status_refusals(f"{what} {number} {STATUS}", text))
    return StatusWrite(what, repo, number, text), rest


def status_refusals(what: str, text: str) -> list[Refusal]:
    """S-147-2: every rule a status comment's text breaks, each with its code, independent ones
    together (S-143-4): an empty text (BAD_ARGUMENTS), a line that is the status marker
    (MARKER_IN_TEXT), a login mentioned bare (MENTION), and a whole body over GitHub's limit
    (TOO_LONG); none when the text may be written. what names the write, such as `shipmill
    progress 12`"""
    if not text.strip():
        return [Refusal(Code.BAD_ARGUMENTS, f"{what} is refused: its text is empty; give the progress to write")]
    found: list[Refusal] = []
    if any(line.strip() == STATUS_MARKER for line in text.splitlines()):
        found.append(
            Refusal(
                Code.MARKER_IN_TEXT,
                f"{what} is refused: its text has a line `{STATUS_MARKER}`, the line shipmill puts first; give the "
                "text alone",
            )
        )
    login = bare_mention(text)
    if login is not None:
        found.append(
            Refusal(
                Code.MENTION,
                f"{what} is refused: its text mentions @{login} bare, which emails them for progress that doesn't "
                f"wait on them (D-61); write the login in a code span: `@{login}`",
            )
        )
    size = len(status_body(text, dt.datetime.now(dt.UTC)))
    if size > BODY_LIMIT:
        found.append(
            Refusal(
                Code.TOO_LONG,
                f"{what} is refused: the status comment would be {size:,} characters, over GitHub's limit of "
                f"{BODY_LIMIT:,}; shorten the text",
            )
        )
    return found


def status_body(text: str, now: dt.datetime) -> str:
    """S-090-2: the status comment's whole body: the status pair (spec 160), `Updated
    <YYYY-MM-DD HH:MM> UTC` at now in UTC, a blank line, the text without any agent marker, and
    the agent marker as its last line, once"""
    when = now.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M")
    return marked(f"{command_marks.STATUS_PAIR}\nUpdated {when} UTC\n\n{stripped(text).strip()}")


def is_status(body: str) -> bool:
    """Whether a comment opens with the status pair, in a text carrying the agent marker"""
    return command_marks.is_status(body)


def own_status(comments: Sequence[tuple[int, str, str]], login: str) -> int | None:
    """S-090-3: the id of the writer's status comment among comments (id, author's login, body),
    oldest first: the oldest the status pair opens (spec 160; a legacy one is unread), whose author is login
    (case ignored), and whose body carries the agent marker; None when there is none. A marker
    comment by anyone else, or without the agent marker, is a person's text (D-62)"""
    return next(
        (
            comment_id
            for comment_id, author, body in comments
            if is_status(body) and author.lower() == login.lower() and carries(body)
        ),
        None,
    )


def status_comments(
    capture: GhCapture, binary: Path, env: Mapping[str, str], write: StatusWrite, repo: str
) -> list[tuple[int, str, str]]:
    """S-090-3: every comment of the item, every page, oldest first, as (id, author's login,
    body), read through gh with env, the identity the write goes out as. Comments that can't be
    read exit 2, since creating then could leave a second status comment (S-090-4)"""
    path = f"repos/{repo}/issues/{write.number}/comments"

    def refused(why: str) -> ReleaseError:
        return ReleaseError(
            f"{write.what} {write.number} {STATUS} is refused: {repo}#{write.number}'s comments can't be read ({why}), "
            "and writing without them could leave a second status comment (spec 090); nothing was written"
        )

    code, out = capture([str(binary), "api", "--paginate", path, "--jq", _STATUS_JQ], env)
    if code != 0:
        raise refused(f"gh api {path} exited {code}")
    found: list[tuple[int, str, str]] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise refused("gh's answer isn't JSON") from None
        if (
            not isinstance(row, list)
            or len(row) != 3
            or not isinstance(row[0], int)
            or isinstance(row[0], bool)
            or not all(isinstance(part, str) for part in row[1:])
        ):
            raise refused(f"gh printed {line[:80]!r}, not a comment")
        found.append((row[0], row[1], row[2]))
    return found


def status_login(capture: GhCapture, binary: Path, env: Mapping[str, str], write: StatusWrite) -> str:
    """S-090-3: the host's gh login, `gh api user --jq .login`, which a status write as the host
    goes out as; exit 2 when it can't be read"""
    code, out = capture([str(binary), "api", "user", "--jq", ".login"], env)
    login = out.strip()
    if code != 0 or LOGIN.fullmatch(login) is None:
        why = f"gh api user exited {code}" if code != 0 else f"gh printed {login[:80]!r}"
        raise ReleaseError(
            f"{write.what} {write.number} {STATUS} is refused: the host's gh login, whose status comment it edits, "
            f"can't be read ({why}); nothing was written"
        )
    return login


def status_args(
    write: StatusWrite, repo: str, login: str, comments: Sequence[tuple[int, str, str]], body: str
) -> list[str]:
    """S-090-1: gh's args for the status write: a PATCH of the writer's status comment among
    comments when there is one, else a create on the item's comments, each with body as its one
    `body` field"""
    found = own_status(comments, login)
    if found is None:
        return ["api", f"repos/{repo}/issues/{write.number}/comments", "-f", f"body={body}"]
    return ["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{found}", "-f", f"body={body}"]


# -- S-158-37 (D-217): a hand-run route names its changes from its arguments and gh's output -----

GhTee = Callable[[Sequence[str], Mapping[str, str], bytes | None], tuple[int, str]]  # argv, env, stdin in


def tee_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes | None,
    *,
    terminal: Callable[[], bool] = on_terminal,
) -> tuple[int, str]:
    """Run a write gh once, as `feed_gh` runs it (fed stdin's bytes when given, else the
    terminal's), its stdout captured and then written to shipmill's own, so the URL a create
    prints can be read (S-158-37); its exit code and stdout. From a terminal gh runs with the
    terminal's streams, as it prompts there, and prints nothing shipmill reads"""
    if terminal():
        done = subprocess.run(list(argv), env=dict(env), input=stdin, check=False)
        return _code(done.returncode), ""
    ran = subprocess.run(list(argv), env=dict(env), input=stdin, capture_output=True, check=False)
    out = ran.stdout.decode("utf-8", errors="replace")
    stderr = ran.stderr.decode("utf-8", errors="surrogateescape")
    _write(sys.stdout, out)
    _write(sys.stderr, stderr)
    code = _code(ran.returncode)
    _say_unsure(argv, code, stderr)
    return code, out


@dataclass(frozen=True, slots=True)
class RouteWrite:
    """S-158-37: what a hand-run `shipmill gh` route wrote, as `operations.Done` names it: the
    items it wrote on and the changes its arguments and gh's output give. A fact they lack (a
    comment's `created_at`, a close's `closed_at`) is left out, so the change applies to no row.
    unlisted: the repos whose kept listing the write moved in a way no change says, which are
    dropped (`item_cache.Cache.unlist`); texts: the items a comment went on, whose listing is
    dropped when the entry is labelled text-wait"""

    touched: tuple[ItemRef, ...] = ()
    wrote: tuple[Change, ...] = ()
    unlisted: tuple[str, ...] = ()
    texts: tuple[ItemRef, ...] = ()


_ROUTE_CLOSES = frozenset({("issue", "close"), ("pr", "close"), ("pr", "merge")})
_ROUTE_REOPENS = frozenset({("issue", "reopen"), ("pr", "reopen")})
_ROUTE_COMMENTS = frozenset({("issue", "comment"), ("pr", "comment")})
_LABEL_FLAGS = frozenset({"--add-label", "--remove-label"})


def route_command(args: Sequence[str]) -> tuple[str, str] | None:
    """The `gh issue|pr <sub>` a write's args run, its group and subcommand; None for a read, for
    --help, and for any other command, `gh api` included, which names no change (S-158-37)"""
    if not args or args[0] not in _GROUP_FLAGS or is_read(args):
        return None
    group = _GROUP_FLAGS[args[0]]
    positional, flags = _scan(args[1:], group.long, group.short)
    if not positional or _helped(flags):
        return None
    return args[0], positional[0]


def creates_issue(args: Sequence[str]) -> bool:
    """Whether the args run `gh issue create`, whose printed URL names the item it filed"""
    return route_command(args) in (("issue", "create"), ("issue", "new"))


def route_write(args: Sequence[str], default: str | None, printed: str = "") -> RouteWrite:
    """S-158-37, spec 158 section 11: the changes a hand-run route that exited 0 names, from its
    args, default (the repo gh works on when they name none), and printed, what gh wrote to stdout.
    `issue|pr comment` touches its item (no `created_at` in gh's output); `issue edit` with label
    flags alone is a `model.Labelled`; `issue|pr close` and `pr merge` an `ItemClosed` with no time,
    which drops the row and the repo's kept listing; `issue|pr reopen` a `Reopened`; `issue
    create` a `Created` from the URL it printed, which holds no `updatedAt`, so the item gets no
    row and the kept listing is dropped. Any other `issue|pr` write touches the items it names.
    Where the listing moved and no change says how, it is dropped: a create whose URL wasn't
    read, a write naming its item by branch or by none, an edit moving labels beside anything
    else. A read, `gh api` and every other command name nothing"""
    command = route_command(args)
    if command is None:
        return RouteWrite()
    group, sub = command
    repo = named_repo(args) or default
    if (group, sub) in (("issue", "create"), ("issue", "new")):
        created = _created(args, printed)
        return created if created.wrote or repo is None else RouteWrite(unlisted=(repo,))
    flags = _EDIT_FLAGS if sub == "edit" else _CLOSE_FLAGS if (group, sub) in _CLOSES else _COMMENT_FLAGS
    if sub == "merge":
        flags = _Flags(_PR_MERGE_LONG, _PR_MERGE_SHORT)
    positional, given = _scan(args[1:], flags.long, flags.short)
    targets = positional[1:]
    refs = tuple(ref for target in targets if (ref := _route_ref(args, target, default)) is not None)
    if len(refs) < len(targets) or not targets:  # a branch, or none: gh picks the item, unread here
        return RouteWrite(refs, unlisted=tuple(dict.fromkeys(r.repo for r in refs)) or ((repo,) if repo else ()))
    if (group, sub) in _ROUTE_CLOSES:
        return RouteWrite(refs, tuple(ItemClosed(ref, None, None) for ref in refs))
    if (group, sub) in _ROUTE_REOPENS:
        return RouteWrite(refs, tuple(Reopened(ref) for ref in refs))
    if (group, sub) in _ROUTE_COMMENTS:
        return RouteWrite(refs, texts=refs)
    if sub == "edit" and any(name in _LABEL_FLAGS for name, _ in given):
        labelled = _labelled(given) if group == "issue" else None
        if labelled is None:  # labels moved beside another edit, or on a pull request: no change says how
            return RouteWrite(refs, unlisted=tuple(dict.fromkeys(ref.repo for ref in refs)))
        added, removed = labelled
        return RouteWrite(refs, tuple(Labelled(ref, added, removed) for ref in refs))
    return RouteWrite(refs)


def _route_ref(args: Sequence[str], target: str, default: str | None) -> ItemRef | None:
    """The item a route's positional target names, by its URL or its number in the repo -R names,
    else default; None for a branch, or a number with no repo to place it in"""
    url = _ITEM_URL.fullmatch(target)
    if url is not None:
        return ItemRef(url.group(1), int(url.group(2)))
    numbered = _NUMBER.fullmatch(target)
    repo = named_repo(args) or default
    if numbered is None or repo is None:
        return None
    return ItemRef(repo, int(numbered.group(1)))


def _labelled(flags: Sequence[tuple[str, str]]) -> tuple[tuple[LabelName, ...], tuple[LabelName, ...]] | None:
    """The labels an `issue edit` adds and removes, from gh's comma lists, when its flags move
    labels and nothing else (-R aside); None when they move anything else, or none, or a label
    both ways, which the table doesn't name, so the row is dropped"""
    moved = [(name, value) for name, value in flags if name not in ("--repo", "-R")]
    if not moved or any(name not in _LABEL_FLAGS for name, _ in moved):
        return None

    def names(flag: str) -> tuple[LabelName, ...]:
        parts = (part.strip() for name, value in moved if name == flag for part in value.split(","))
        return tuple(dict.fromkeys(LabelName(part) for part in parts if part))

    added, removed = names("--add-label"), names("--remove-label")
    if set(added) & set(removed) or not (added or removed):
        return None
    return added, removed


def _created(args: Sequence[str], printed: str) -> RouteWrite:
    """S-158-37: the issue `gh issue create` filed, by the URL it printed, its last line; its
    title from --title. Nothing when gh printed no issue's URL (from a terminal)"""
    lines = printed.strip().splitlines()
    url = _ITEM_URL.fullmatch(lines[-1].strip()) if lines else None
    if url is None or "/issues/" not in url.group(0):
        return RouteWrite()
    ref = ItemRef(url.group(1), int(url.group(2)))
    _, flags = _scan(args[1:], _ISSUE_CREATE.long, _ISSUE_CREATE.short)
    titles = [value for name, value in flags if name in ("--title", "-t")]
    title = titles[-1] if titles else ""
    return RouteWrite((ref,), (Created(ref, Kind.ISSUE, title, url.group(0)),))
