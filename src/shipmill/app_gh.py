"""`shipmill gh` (spec 012): run the `gh` on PATH as the repo's GitHub App when its config
sets [agents] app_id, so a session a person starts writes as the App too (D-14).

The arguments reach gh as given, but for the texts `ops.text_write` checks and marks (spec 050, spec
171). Only the repo gh's `-R`/`--repo` names is read from them
besides, to limit the token to it, and a merge they ask for (`merge_of`), which spec 030
holds when the pull request has a `never` zone. shipmill's own `--decided-in <n>` of `issue
create` is taken out (spec 051, `forge.gh_text.decided_in`), and so is its `--status` of `issue|pr comment`,
which turns the comment into a create or an edit of the item's one status comment (spec 090,
`status_write`). A write's text gh would read from stdin is read
first by the leak check and fed to gh's stdin, its args unchanged (spec 081, `sent_texts`,
`feed_gh`). The token goes to gh in GH_TOKEN, never to output. gh runs by docs/retry-policy.md
(D-174): a read through gh_call.run, a write once, saying when it may have gone through
(`run_gh`, #2490).
"""

import io
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TextIO, cast
from urllib.parse import unquote

from shipmill import UVX, cli_command, gh_call
from shipmill.agent_marker import BODY_LIMIT, closed_with, decided_by
from shipmill.agents import MergeMethod
from shipmill.config import CONFIG_PATH, read_unchecked
from shipmill.domain.items.origin import sent_origin
from shipmill.domain.marks.hand import OPERATION_WRITES
from shipmill.errors import ReleaseError
from shipmill.forge.budget import run_relayed
from shipmill.forge.gh_kind import API_FIELDS as _API_FIELDS
from shipmill.forge.gh_kind import API_LONG as _API_LONG
from shipmill.forge.gh_kind import API_SHORT as _API_SHORT
from shipmill.forge.gh_kind import METHOD_FLAGS as _METHOD_FLAGS
from shipmill.forge.gh_kind import WRITE_UNSURE as WRITE_UNSURE
from shipmill.forge.gh_kind import api_endpoint as api_endpoint
from shipmill.forge.gh_kind import api_flags as api_flags
from shipmill.forge.gh_kind import is_read as is_read
from shipmill.forge.gh_kind import on_terminal as on_terminal
from shipmill.forge.gh_kind import reads_stdin as reads_stdin
from shipmill.forge.gh_kind import retried as retried
from shipmill.forge.gh_kind import scan as _scan
from shipmill.forge.gh_kind import unsure as unsure
from shipmill.forge.gh_output import API_HOST as _API_HOST
from shipmill.forge.gh_output import ITEM_URL, NUMBER
from shipmill.forge.gh_text import (
    API,
    BODY_FLAGS,
    COMMENT_FLAGS,
    GROUP_FLAGS,
    PLACEHOLDER,
    BodyRead,
    Flags,
    endpoint,
    field,
    helped,
    item_ref,
    method,
    split,
    switched,
)
from shipmill.forge.gh_text import ISSUE_CREATE as ISSUE_CREATE_FLAGS
from shipmill.forge.gh_text import PR_CREATE as PR_CREATE_FLAGS
from shipmill.github import MergeMethods
from shipmill.leaks import Text
from shipmill.model import (
    Change,
    ItemClosed,
    ItemRef,
)
from shipmill.operations import Code, Next, refuse
from shipmill.ops.change_zones import Pulls

GhRunner = Callable[[Sequence[str], Mapping[str, str]], int]  # argv and env in, gh's exit code out

_REPO_FLAGS = ("-R", "--repo")
_REPO = re.compile(r"(?:github\.com/)?([A-Za-z0-9-]+/[A-Za-z0-9._-]+)", re.IGNORECASE)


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
    comes (`forge.budget.run_relayed`), and one that failed on a transient error ends with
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
# (WRITE_UNSURE, `retried` and `unsure` are `forge.gh_kind`'s since spec 166, F-4)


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


def _inherited(stream: TextIO, fd: int, text: str) -> None:
    """text on file descriptor fd, where a gh that inherited it wrote before `forge.call`
    captured its output (#3276), its bytes as gh wrote them; stream flushed first, so its
    lines stay in order"""
    if not text:
        return
    stream.flush()
    os.write(fd, text.encode("utf-8", errors="surrogateescape"))


def _spawn(argv: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    """gh run once as gh_call.py's spawn runs it (a single-page gh api read with --include, its
    status and headers taken off the body), no stdin, its output kept byte for byte: what isn't
    UTF-8 is held as surrogates and written back as it came. `shipmill gh`'s own reads, which
    its admission on the bucket covers (`cli._run_checked`); each other command F-8 leaves to
    its move (spec 166, 4.1 to 4.5)"""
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


def read_gh(argv: Sequence[str], env: Mapping[str, str], pause: Callable[[float], None] = time.sleep) -> int:
    """A read run through gh_call.run: once more after GH_PAUSE on a transient failure, after
    GitHub's wait up to GH_LIMIT_WAIT on a rate limit, never after the budget shim waited
    (S-011-23); the last run's stdout and stderr written once it is done"""
    done = gh_call.run(argv, execute=lambda words: _spawn(words, env), pause=pause)
    _write(sys.stdout, done.stdout)
    _write(sys.stderr, done.stderr)
    return _code(done.returncode)


def run_routed(
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    pause: Callable[[float], None] = time.sleep,
    terminal: Callable[[], bool] = on_terminal,
) -> int:
    """`run_gh` for a read that goes through `forge.call` (S-166-28): a component's `shipmill gh
    --product` read (`cli._gh_component_read`). A read `retried` takes runs through gh_call.run
    with no runner of its own, so through the budget on the read token's bucket and into the
    call ledger, its output written once it is done; from a terminal, and a read `retried`
    leaves out, it runs as `run_gh` runs it (spec 155's exceptions)"""
    if terminal() or not retried(argv):
        return run_gh(argv, env, pause=pause, terminal=terminal)
    done = gh_call.run(argv, env=env, pause=pause)
    _write(sys.stdout, done.stdout)
    _write(sys.stderr, done.stderr)
    return _code(done.returncode)


def _through(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes | None = None,
    pause: Callable[[float], None] = time.sleep,
) -> subprocess.CompletedProcess[str]:
    """gh run through gh_call.run, so `forge.call` (S-166-28), fed stdin's bytes as they came:
    `forge.call` encodes the text back with surrogateescape"""
    fed = None if stdin is None else stdin.decode("utf-8", errors="surrogateescape")
    return gh_call.run(argv, env=env, stdin=fed, pause=pause)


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
    named = on_github(found)
    if named is None:
        raise ReleaseError(f"gh's -R/--repo is {found!r}; the App's token needs owner/name on github.com")
    return named


def on_github(repo: str) -> str | None:
    """The owner/name a -R value names on github.com; None for any other"""
    matched = _REPO.fullmatch(repo)
    if matched is None or any(part in {".", ".."} for part in matched.group(1).split("/")):
        return None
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


# -- S-030-13: the merges `shipmill gh` holds ---------------------------------------------------

# The flags that take a value, as gh's own parser reads them; any other flag is a switch, so
# a value never reads as the pull request, and a flag between `pr` and `merge` is skipped
_PR_MERGE_LONG = frozenset({"--author-email", "--body", "--body-file", "--match-head-commit", "--subject", "--repo"})
_PR_MERGE_SHORT = frozenset("AbFtR")
# `gh api`'s value flags (_API_LONG, _API_SHORT), _METHOD_FLAGS, _API_HOST and `_scan` are
# `forge.gh_kind`'s since spec 166 (F-4)
_PULL_URL = re.compile(r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/pull/([1-9][0-9]*)(?:[/?#].*)?")
# GitHub reads the number with leading zeros (pulls/007 is #7), so they don't hide a merge
_MERGE_PATH = re.compile(r"repos/([^/]+)/([^/]+)/pulls/0*([1-9][0-9]*)/merge/?")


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
        numbered = None if selector is None else NUMBER.fullmatch(selector)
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
# (`is_read`, `api_endpoint`, `api_flags` and the read list are `forge.gh_kind`'s since spec 166, F-4)


# -- Spec 050: the agent marker on every body `shipmill gh` creates ------------------------------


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


# -- #1491, #1484: the comment a write posts, for the relay and needs-decision holds (D-61) -------


# -- S-051-7, S-051-12: the three writes assisted mode makes as the decider ----------------------

ISSUE_CREATE = "issue create"
PR_CREATE = "pr create"
PR_MERGE = "pr merge"
_SUBCOMMANDS = {"create": "create", "new": "create"}  # gh's alias of create


def write_command(args: Sequence[str]) -> str | None:
    """The write gh's args run that assisted mode makes as the decider: ISSUE_CREATE (or `issue
    new`), PR_CREATE (or `pr new`), or PR_MERGE, read as `text_call` and `merge_of` read the
    command; None for any other command, and for one asking for help, which writes nothing"""
    if not args or args[0] not in GROUP_FLAGS:
        return None
    if args[0] == "pr" and merge_of(args) is not None:
        _, flags = _scan(args[1:], _PR_MERGE_LONG, _PR_MERGE_SHORT)
        return None if helped(flags) else PR_MERGE
    group = GROUP_FLAGS[args[0]]
    positional, flags = _scan(args[1:], group.long, group.short)
    if not positional or positional[0] not in _SUBCOMMANDS or helped(flags):
        return None
    return f"{args[0]} {_SUBCOMMANDS[positional[0]]}"


def created_body(args: Sequence[str]) -> str:
    """The body `gh pr create`'s args give once `ops.text_write` made them: its last --body"""
    _, flags = _scan(args[1:], PR_CREATE_FLAGS.long, PR_CREATE_FLAGS.short)
    bodies = [value for name, value in flags if name in ("--body", "-b")]
    if not bodies:
        raise ReleaseError("gh pr create has no --body to read the issues it closes from")
    return bodies[-1]


_API_PULL_CREATE = re.compile(r"repos/[^/]+/[^/]+/pulls/?", re.IGNORECASE)  # as _API_CREATES reads it


def created_pull_body(args: Sequence[str]) -> tuple[str, str] | None:
    """S-055-17: a pull request `gh api` creates, a POST on `repos/<owner>/<repo>/pulls` (named
    or implied by a field), read from gh's args once `ops.text_write` made them: the command as a
    refusal names it, and the body its last `body` field sends, which `ops.text_write` made the one
    inline field; None for every other call"""
    if not args or args[0] != "api":
        return None
    positional, flags = _scan(args[1:], _API_LONG, _API_SHORT)
    if not positional or method(flags) != "POST" or _API_PULL_CREATE.fullmatch(endpoint(positional[0])) is None:
        return None
    what = f"gh api {positional[0]}"
    bodies = [(name, value.partition("=")[2]) for name, value in flags if field(name, value) == "body"]
    if [name for name, _ in bodies] != ["-f"]:
        raise ReleaseError(f"{what} has no one -f body= to read its plan from (spec 055)")
    return what, bodies[0][1]


# the switches and flags of `gh pr create` by which gh may send a body other than its --body
_OTHER_BODY = ("--fill", "-f", "--fill-first", "--fill-verbose", "--template", "-T", "--recover")


def other_body(args: Sequence[str]) -> str | None:
    """S-055-17: the first flag of `gh pr create`'s args that would let gh send a body from
    commits, a template, or a recovery file rather than its --body; None when there is none"""
    _, flags = _scan(args[1:], PR_CREATE_FLAGS.long, PR_CREATE_FLAGS.short)
    return next((name for name in _OTHER_BODY if switched(flags, name)), None)


def person_args(args: Sequence[str], login: str) -> list[str]:
    """S-051-10: `gh issue create`'s or `gh pr create`'s args once `ops.text_write` made them, with
    their one --body kept marked and ended with `decided_by` login, before the marker; a body
    that ends with it already keeps it once. Refused, as `ops.text_write` refuses it, when GitHub
    would cut the marker off"""
    command = write_command(args)
    if command not in (ISSUE_CREATE, PR_CREATE):
        raise ReleaseError(f"gh {' '.join(args[:2])} is no issue or pull request create to write as a person")
    table = ISSUE_CREATE_FLAGS if command == ISSUE_CREATE else PR_CREATE_FLAGS
    kept, taken, tail = split(args, table, lambda name, _: name in BODY_FLAGS)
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
    """Run gh through `forge.call` (S-166-28) with no stdin, its stdout captured as text and its
    stderr written to the terminal's once it is done; a signal's death is 128 + its number, as
    `run_gh` reports it"""
    done = _through(argv, env)
    _inherited(sys.stderr, 2, done.stderr)
    return _code(done.returncode), done.stdout


# argv and env in, exit code, stdout, and stderr out: a read whose error may be an expected answer (#2067)
GhProbe = Callable[[Sequence[str], Mapping[str, str]], tuple[int, str, str]]


def probe_gh(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
    """Run gh as `capture_gh` does, its stderr captured too, for the caller to tell an expected
    answer (#2067) from an error it passes on"""
    done = _through(argv, env)
    return _code(done.returncode), done.stdout, done.stderr


def probe_through(capture: GhCapture) -> GhProbe:
    """A probe that reads with capture, whose stderr goes where capture's does: for a stand-in
    capture given alone"""

    def probe(argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str, str]:
        code, out = capture(argv, env)
        return code, out, ""

    return probe


# -- Spec 160 part 3d (D2): a kind no session writes goes through the operation that writes it ----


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


# -- Spec 119: a pull request's body carries its origin -------------------------------------------


def origin_args(args: Sequence[str], environ: Mapping[str, str]) -> list[str]:
    """S-119-1, S-119-2, S-119-4: gh's args once `ops.text_write` made them, for a pull request
    `gh pr create` or `gh api`'s POST on `repos/<owner>/<repo>/pulls` opens, with the body
    `sent_origin` gives it. Every other call's args are returned as given, and a refusal comes
    before gh runs"""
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
    text = sent_origin(what, body, environ)
    if text is None:
        return list(args)
    if api is not None:
        kept, _, tail = split(args[1:], API, lambda n, v: field(n, v) == "body")
        return ["api", *kept, "-f", f"body={text}", *tail]
    kept, _, tail = split(args, PR_CREATE_FLAGS, lambda name, _: name in BODY_FLAGS)
    return [*kept, "--body", text, *tail]


# -- #1313: a parent closes only once no person's sub-issue is left open under it ----------------


# -- S-081-1, S-081-2: the text a write sends, for the leak check -------------------------------

# Per gh group: the flags that take a value, and, among them, those whose value names a file gh
# reads and sends; a group not listed takes only -R/--repo, so any other flag's value reads as
# an argument, which is checked all the same
_RELEASE_FLAGS = Flags(
    frozenset(
        {"--discussion-category", "--notes", "--notes-file", "--notes-start-tag", "--repo", "--target", "--title"}
    ),
    frozenset("nFRt"),
)
_WORKFLOW_FLAGS = Flags(frozenset({"--field", "--raw-field", "--ref", "--repo"}), frozenset("fFrR"))
_GIST_FLAGS = Flags(frozenset({"--add", "--desc", "--filename", "--remove"}), frozenset("adfr"))
_OTHER_FLAGS = Flags(frozenset({"--repo"}), frozenset("R"))
_SENT_FLAGS = {
    "issue": GROUP_FLAGS["issue"],
    "pr": Flags(GROUP_FLAGS["pr"].long | _PR_MERGE_LONG, GROUP_FLAGS["pr"].short | _PR_MERGE_SHORT),
    "api": API,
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


def _values(args: Sequence[str], flags: Flags) -> list[tuple[str | None, str]]:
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
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes,
    *,
    terminal: Callable[[], bool] = on_terminal,
    pause: Callable[[float], None] = time.sleep,
) -> int:
    """Run gh with stdin fed the bytes shipmill read from its own stdin for the leak check (spec
    081), so gh reads the very bytes that were checked. From a terminal it runs once with the
    terminal's stdout and stderr (spec 155's exception: its output can't be captured); else
    through `forge.call` (S-166-28), which runs it by its kind, its stdout and then its stderr
    written once it is done, and one that may have gone through ends with WRITE_UNSURE (#2490)"""
    if terminal():
        return _code(subprocess.run(list(argv), env=dict(env), input=stdin, check=False).returncode)
    done = _through(argv, env, stdin, pause)
    _inherited(sys.stdout, 1, done.stdout)
    _write(sys.stderr, done.stderr)
    code = _code(done.returncode)
    _say_unsure(argv, code, done.stderr)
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
_REPO_GROUPS: Mapping[str, Flags | None] = {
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
    "ruleset": Flags(frozenset({"--org", "--repo", "--limit"}), frozenset("oRL")),
    "secret": Flags(
        frozenset({"--app", "--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("abefoRrv"),
    ),
    "variable": Flags(
        frozenset({"--body", "--env", "--env-file", "--org", "--repos", "--repo", "--visibility"}),
        frozenset("befoRrv"),
    ),
    "attestation": Flags(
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
        found = _REPOS_PATH.fullmatch(endpoint(positional[0])) if positional else None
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


# -- Spec 090: a session's progress on an item goes in its one status comment ---------------------

STATUS = "--status"  # shipmill's own flag of `gh issue comment` and `gh pr comment`, never passed to gh
_STATUS_REFUSED = ("--edit-last", "--delete-last", "--create-if-none", "--web", "-w", "--editor", "-e")
_STATUS_WHY = "it writes the item's one status comment, creating it once and editing it after (spec 090)"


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


def status_write(args: Sequence[str], read: BodyRead) -> tuple[StatusWrite | None, list[str]]:
    """S-090-1, S-090-4: the status write shipmill's `--status` asks for, and gh's args without
    it; None and args as given without the flag (one that is another flag's value, such as a
    body, is no flag). It exits 2 before anything is read or written: on any command but `issue
    comment` and `pr comment`; given twice or with a value; with no --body or --body-file, or both;
    with --edit-last, --delete-last, --create-if-none, --web, or --editor; or naming no one
    item by its number or URL. With --help gh prints its help and writes nothing. Nothing after `--` is a flag"""
    head = list(args[: args.index("--")]) if "--" in args else list(args)
    if not any(arg == STATUS or arg.startswith(f"{STATUS}=") for arg in head):
        return None, list(args)
    group = head[0] if head else ""
    sub = None
    if group in GROUP_FLAGS:
        positional, _ = _scan(args[1:], GROUP_FLAGS[group].long, GROUP_FLAGS[group].short)
        sub = positional[0] if positional else None
    if sub != "comment":
        named = " ".join(a for a in head[:2] if not a.startswith(STATUS))
        raise ReleaseError(
            f"{STATUS} is refused on gh {named}: only `gh issue comment <n>` and `gh pr comment <n>` take it, since "
            f"{_STATUS_WHY}"
        )
    what = f"gh {group} comment"
    kept, taken, tail = split(args, COMMENT_FLAGS, lambda name, _: name == STATUS)
    if not taken:  # only another flag's value, such as a body
        return None, list(args)
    if len(taken) > 1 or taken[0][1]:
        how = f"given {len(taken)} times" if len(taken) > 1 else f"given a value ({taken[0][1]!r})"
        raise ReleaseError(f"{what} {STATUS} is {how}; it is a switch: pass it once, alone")
    rest = [*kept, *tail]
    positional, flags = _scan(rest[1:], COMMENT_FLAGS.long, COMMENT_FLAGS.short)
    if helped(flags):
        return None, rest
    given = next((name for name in _STATUS_REFUSED if switched(flags, name)), None)
    if given is not None:
        raise ReleaseError(
            f"{what} {STATUS} with {given} is refused: {_STATUS_WHY}; pass its text with --body or --body-file alone"
        )
    bodies = [(name, value) for name, value in flags if name in BODY_FLAGS]
    if not bodies:
        raise ReleaseError(
            f"{what} {STATUS} with no --body or --body-file is refused: {_STATUS_WHY}, from the text given; write "
            "it to a file and pass --body-file"
        )
    names = {name for name, _ in bodies}
    if names & {"--body", "-b"} and names & {"--body-file", "-F"}:
        raise ReleaseError(f"{what} takes --body or --body-file, not both")
    targets = positional[1:]
    url = ITEM_URL.fullmatch(targets[0]) if len(targets) == 1 else None
    numbered = NUMBER.fullmatch(targets[0]) if len(targets) == 1 else None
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
    return StatusWrite(what, repo, number, text), rest


# -- S-158-37 (D-217): a hand-run route names its changes from its arguments and gh's output -----

GhTee = Callable[[Sequence[str], Mapping[str, str], bytes | None], tuple[int, str]]  # argv, env, stdin in


def tee_gh(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdin: bytes | None,
    *,
    terminal: Callable[[], bool] = on_terminal,
    pause: Callable[[float], None] = time.sleep,
) -> tuple[int, str]:
    """Run a write gh as `feed_gh` runs it (fed stdin's bytes when given), through `forge.call`
    (S-166-28), its stdout captured and then written to shipmill's own, so the URL a create
    prints can be read (S-158-37); its exit code and stdout. From a terminal gh runs once with
    the terminal's streams, as it prompts there, and prints nothing shipmill reads"""
    if terminal():
        done = subprocess.run(list(argv), env=dict(env), input=stdin, check=False)
        return _code(done.returncode), ""
    ran = _through(argv, env, stdin, pause)
    _write(sys.stdout, ran.stdout)
    _write(sys.stderr, ran.stderr)
    code = _code(ran.returncode)
    _say_unsure(argv, code, ran.stderr)
    return code, ran.stdout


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


def route_command(args: Sequence[str]) -> tuple[str, str] | None:
    """The `gh issue|pr <sub>` a write's args run, its group and subcommand; None for a read, for
    --help, and for any other command, `gh api` included, which names no change (S-158-37)"""
    if not args or args[0] not in GROUP_FLAGS or is_read(args):
        return None
    group = GROUP_FLAGS[args[0]]
    positional, flags = _scan(args[1:], group.long, group.short)
    if not positional or helped(flags):
        return None
    return args[0], positional[0]


def creates_issue(args: Sequence[str]) -> bool:
    """Whether the args run `gh issue create`, whose printed URL names the item it filed"""
    return route_command(args) in (("issue", "create"), ("issue", "new"))


def route_write(args: Sequence[str], default: str | None) -> RouteWrite:
    """S-158-37: the changes a hand-run route that exited 0 names, from its args and default, the repo gh
    works on when they name none, for the calls `ops.text_write` doesn't run: `pr merge` an `ItemClosed`
    with no time, and any other `issue|pr` write the items it touches. Where it names its item by branch
    or by none, the listing is dropped. A read, `gh api` and every other command name nothing"""
    command = route_command(args)
    if command is None:
        return RouteWrite()
    repo = named_repo(args) or default
    merge = command == ("pr", "merge")
    flags = Flags(_PR_MERGE_LONG, _PR_MERGE_SHORT) if merge else COMMENT_FLAGS
    targets = _scan(args[1:], flags.long, flags.short)[0][1:]
    refs = tuple(ref for target in targets if (ref := item_ref(target, repo)) is not None)
    if len(refs) < len(targets) or not targets:  # a branch, or none: gh picks the item, unread here
        return RouteWrite(refs, unlisted=tuple(dict.fromkeys(r.repo for r in refs)) or ((repo,) if repo else ()))
    return RouteWrite(refs, tuple(ItemClosed(ref, None, None) for ref in refs) if merge else ())
