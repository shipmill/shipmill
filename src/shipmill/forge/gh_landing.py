"""What a gh call would land on a branch, read as gh and GitHub read it: every form of a merge but
`gh pr merge`, whose checks are `ops.merge`'s, and every write to a branch that takes changes only through a
pull request. A call that can't be read for certain is refused; a read, and any other write, is none of this"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_output
from shipmill.forge.gh_kind import API_FIELDS, API_LONG, API_SHORT, READ_METHODS, scan
from shipmill.forge.gh_text import PLACEHOLDER, BodyRead, field, method, query_texts

# gh's commands (2.108, `gh help reference`) and its own short names. Any other word is an alias or an
# extension, which may run anything; a command gh adds later is refused until it is listed here
_SUBCOMMANDS: Mapping[str, str] = {
    "agent-task": "create list view",
    "alias": "delete import list ls set",
    "attestation": "download trusted-root verify",
    "auth": "login logout refresh setup-git status switch token",
    "cache": "delete list ls",
    "codespace": "code cp create delete edit jupyter list ls logs ports rebuild ssh stop view",
    "config": "clear-cache get list ls set",
    "discussion": "comment create edit list ls view",
    "event": "listen subscription",
    "extension": "browse create install list ls remove search upgrade",
    "gist": "clone create new delete edit list ls rename view",
    "gpg-key": "add delete list ls",
    "issue": "artifact close comment create new delete develop edit list ls lock pin reopen status transfer unlock "
    "unpin view",
    "label": "clone create delete edit list ls",
    "org": "list ls",
    "pr": "checkout co checks close comment create new diff edit list ls lock merge ready reopen revert review status "
    "unlock update-branch view",
    "project": "close copy create delete edit field-create field-delete field-list item-add item-archive item-create "
    "item-delete item-edit item-list link list ls mark-template unlink view",
    "release": "create new delete delete-asset download edit list ls upload verify verify-asset view",
    "repo": "archive autolink clone create new delete deploy-key edit fork gitignore license list ls read-dir "
    "read-file rename set-default sync unarchive view",
    "ruleset": "check list ls view",
    "run": "cancel delete download list ls rerun view watch",
    "search": "code commits issues prs repos",
    "secret": "delete remove list ls set",
    "skill": "install list ls preview publish search update",
    "ssh-key": "add delete list ls",
    "variable": "delete remove get list ls set",
    "workflow": "disable enable list ls run view",
}
_ALONE = frozenset({"browse", "completion", "help", "licenses", "status", "version"})
_HELP = frozenset({"-h", "--help", "--version"})
_DEVELOP = frozenset("bnR")  # the short flags of `gh issue develop` that take a value
_OVERRIDES = frozenset({"x-http-method-override", "x-http-method", "x-method-override"})
_UNREAD = "\0"  # a value the words don't show as gh sends it
_WRITE_OUT = "write gh's own command out, its name first and its subcommand right after"

type DefaultBranch = Callable[[str], str | None]
"""A repo in, its default branch out; None where the checkout doesn't tell it"""


@dataclass(frozen=True, slots=True)
class _Call:
    """One `gh api` write: how a refusal names it, the path's parts past its repo, the repo (None by its
    numeric id), and its query and flags"""

    what: str
    parts: tuple[str, ...]
    repo: str | None
    query: tuple[tuple[str, str], ...]
    flags: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class HeadWrite:
    """A call that writes a pull request's head branch, which its words don't name: how a refusal names it, the
    pull request as gh takes it (None for the current branch's), and its repo where the call names it"""

    what: str
    selector: str | None
    repo: str | None = None


def hold(args: Sequence[str], default: str | None, branch: DefaultBranch, read: BodyRead) -> HeadWrite | None:
    """Refuse gh's args when they merge a pull request past its checks, write the default branch or a
    `release/` one directly, or can't be read for certain. default is the repo gh works on, read gives a file's
    text. A write to a pull request's head is returned, for `hold_head` to judge once the head is read"""
    if not args or (len(args) == 1 and args[0] in _HELP):
        return None
    group, rest = args[0], args[1:]
    if group == "api":
        return _hold_api(rest, default, branch, read)
    if group in _ALONE:
        return None
    sub, after = _subcommand(rest)
    if group not in _SUBCOMMANDS or (sub is not None and sub not in _SUBCOMMANDS[group].split()):
        raise _unread(f"gh {group}{'' if sub is None else f' {sub}'}", "what it runs: gh names no such command")
    if sub is None and not _HELP.issuperset(rest):
        raise _unread(f"gh {group}", "its subcommand")
    if after and _HELP.issuperset(after):
        return None
    match group, sub:
        case "repo", "sync":
            _hold_sync(after, branch)
        case "repo", "edit" if any(word.partition("=")[0] == "--default-branch" for word in after):
            raise _swaps("gh repo edit --default-branch")
        case "issue", "develop":
            _, flags = scan(after, frozenset({"--base", "--branch-repo", "--name", "--repo", "--worktree"}), _DEVELOP)
            made = [value for name, value in flags if name in ("--name", "-n")]
            if made:  # a new branch, so never the default one
                _hold_branches("gh issue develop", made, "", lambda _: "")
        case "pr", "update-branch":
            positional, _ = scan(after, frozenset({"--repo"}), frozenset("R"))
            return HeadWrite("gh pr update-branch", next(iter(positional), None))
        case "pr", "close":
            positional, flags = scan(after, frozenset({"--comment", "--repo"}), frozenset("cR"))
            if any(name in ("--delete-branch", "-d") for name, _ in flags):
                return HeadWrite("gh pr close --delete-branch", next(iter(positional), None))
    return None


def hold_head(write: HeadWrite, pull: str) -> None:
    """Refuse a write to a pull request's head that is its repo's default branch or a `release/` one; pull is
    GitHub's answer for the pull request. A fork's head is not the repo's branch"""
    try:
        found = json.loads(pull)
        base, head = found["base"]["repo"], found["head"]
        name, main, home = str(head["ref"]), str(base["default_branch"]), str(base["full_name"])
        fork = head["repo"] is None or str(head["repo"]["full_name"]).lower() != home.lower()
    except (ValueError, KeyError, TypeError) as exc:
        raise _unread(write.what, "the pull request's head branch", "run it again") from exc
    if not fork:
        _hold_branches(write.what, [name], home, lambda _: main)


def _subcommand(rest: Sequence[str]) -> tuple[str | None, Sequence[str]]:
    """The word gh runs its group by, past a -R that comes first, and the words after it; None when any other
    flag comes before it, since gh and shipmill may then differ on which word it is"""
    index = 0
    while index < len(rest) and rest[index].startswith("-"):
        if rest[index] in ("-R", "--repo"):
            index += 2
        elif rest[index].startswith(("-R", "--repo=")):
            index += 1
        else:
            return None, rest
    return (rest[index], rest[index + 1 :]) if index < len(rest) else (None, rest)


def _hold_sync(after: Sequence[str], branch: DefaultBranch) -> None:
    """`gh repo sync <repo>` moves a branch on GitHub; with no repo it moves the checkout's"""
    positional, flags = scan(after, frozenset({"--branch", "--source"}), frozenset("bs"))
    if positional:
        found = [value for name, value in flags if name in ("--branch", "-b")]
        _hold_branches("gh repo sync", found, positional[0], branch)


# -- gh api --------------------------------------------------------------------------------------


def _hold_api(rest: Sequence[str], default: str | None, branch: DefaultBranch, read: BodyRead) -> HeadWrite | None:
    positional, flags = scan(rest, API_LONG, API_SHORT)
    if not positional:
        return None
    what = f"gh api {positional[0]}"
    headers = {value.partition(":")[0].strip().lower() for name, value in flags if name in ("-H", "--header")}
    if headers & _OVERRIDES:
        raise _unread(what, "the method GitHub reads, which a header names", "name it with -X")
    path, _, query = positional[0].partition("#")[0].partition("?")
    parts = _parts(path)
    if parts and parts[-1].lower() == "graphql":
        if query:
            raise _unread(what, "a query in the endpoint", "pass it with -f query=...")
        _hold_graphql(flags, read)
        return None
    if method(flags) in READ_METHODS:
        return None
    if gh_output.FILLED_BRANCH.search("/".join(parts)):
        raise _unread(what, "its endpoint, which gh fills in from the checkout's branch", "write the endpoint out")
    at = next((i for i, part in enumerate(parts) if part.lower() in ("repos", "repositories")), None)
    if at is None:  # an endpoint of no repo
        return None
    asked = tuple(parse_qsl(query, keep_blank_values=True))
    if parts[at].lower() == "repositories":  # by its numeric id
        return _hold_write(_Call(what, parts[at + 2 :], None, asked, tuple(flags)), branch, read)
    owner, _, name = (default or "").partition("/")
    repo = "/".join({PLACEHOLDER[0]: owner, PLACEHOLDER[1]: name}.get(part, part) for part in parts[at + 1 : at + 3])
    return _hold_write(_Call(what, parts[at + 3 :], repo, asked, tuple(flags)), branch, read)


def _parts(path: str) -> tuple[str, ...]:
    """An endpoint's parts as a server may read them, a host's among them: percent-decoded to the end, and empty,
    `.` and `..` parts resolved"""
    while (decoded := unquote(path)) != path:
        path = decoded
    found: list[str] = []
    for part in map(str.strip, path.replace("\\", "/").split("/")):
        if part == "..":
            del found[-1:]
        elif part not in ("", "."):
            found.append(part)
    return tuple(found)


def _hold_write(call: _Call, branch: DefaultBranch, read: BodyRead) -> HeadWrite | None:
    if gh_output.FILLED.search("/".join(call.parts)):
        raise _unread(call.what, "its endpoint, which gh fills in", "write the endpoint out")
    match tuple(part.lower() for part in call.parts):
        case ("pulls", _, action, *_) if action.startswith("merge"):
            raise _merge(call.what)
        case ("pulls", number, action, *_) if action.startswith("update-branch"):
            if call.repo is None or not number.isdecimal():
                raise _unread(
                    call.what, "the pull request", f"run `{cli_command()} gh pr update-branch <number>` instead"
                )
            return HeadWrite(call.what, number, call.repo)
        case ():
            if (call.repo is None or "/" in call.repo) and _values(call, ("default_branch",), read):
                raise _swaps(call.what)
            return None
        case ("code-scanning", "alerts", _, "autofix", "commits"):
            named = _values(call, ("target_ref",), read) or [_UNREAD]
        case ("merges" | "merge-upstream", *_):
            named = _values(call, ("base", "branch"), read)
        case ("contents", *_):
            named = _values(call, ("branch",), read)
        case ("branches", _, *_, "rename"):
            named = ["/".join(call.parts[1:-1]), *_values(call, ("new_name",), read)]
        case ("git", "ref" | "refs", *rest):
            refs = ["/".join(call.parts[2:])] if rest else _values(call, ("ref",), read) or [_UNREAD]
            named = [ref for ref in refs if _short(ref) != ref or _hidden(_short(ref))]
            if not named:  # a tag, or a ref of shipmill's own
                return None
        case _:
            return None
    _hold_branches(call.what, named, call.repo, branch)
    return None


def _short(ref: str) -> str:
    """A branch's name without `refs/heads/` or `heads/`, however often, or space around it; any other ref as it is"""
    return gh_output.HEADS.sub("", ref.strip())


def _hidden(name: str) -> bool:
    """Whether a value isn't for certain the branch GitHub writes: read from a file, a placeholder gh fills in,
    or a name git allows no branch"""
    return gh_output.NO_BRANCH.search(name) is not None


def _hold_branches(what: str, named: Sequence[str], repo: str | None, branch: DefaultBranch) -> None:
    """Refuse a write to these branches of repo, none named being its default one, unless each is read for
    certain and is neither the default branch nor a `release/` one"""
    main = None if repo is None else branch(repo)
    for name in map(_short, named or ["HEAD"]):
        if _hidden(name):
            raise _unread(what, "the branch it writes", "write the branch's name out in the call")
        if main is None and name != "HEAD":
            raise _unread(what, f"whether {name} is that repo's default branch", _pull())
        if name in ("HEAD", "") or name.casefold() == str(main).casefold() or name.casefold().startswith("release/"):
            shown = "the default branch" if name in ("HEAD", "") else name
            raise ShipmillError(
                f"{what} is refused: it writes to {shown}, which takes changes only by a merge; {_pull()}"
            )


def _values(call: _Call, keys: Sequence[str], read: BodyRead) -> list[str]:
    """What the call gives for keys, in its fields, its query and its --input alike, since each may count"""
    found = [value for key, value in call.query if key.partition("[")[0].lower() in keys]
    for name, value in call.flags:
        key, equals, text = value.partition("=")
        if name in API_FIELDS and equals and key.partition("[")[0].lower() in keys:
            typed = name in ("-F", "--field") and (text.startswith("@") or gh_output.TYPED.fullmatch(text))
            found.append(_UNREAD if typed or "[" in key else text)
        if name == "--input":
            if value == "-":
                raise _unread(call.what, "a request body on stdin", "pass it with -f, or with --input <file>")
            try:
                body = json.loads(read(name, value))
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise _unread(call.what, f"the JSON object of --input {value}", "pass it with -f")
            found.extend(v if isinstance(v, str) else _UNREAD for k, v in body.items() if k.lower() in keys)
    return found


def _hold_graphql(flags: Sequence[tuple[str, str]], read: BodyRead) -> None:
    """A mutation that merges, or that moves a branch its ids and variables may hide"""
    for name, value in flags:  # -F fills the query in too, with a name the checkout chose
        text = value.partition("=")[2]
        if name in ("-F", "--field") and field(name, value) == "query" and gh_output.FILLED_BRANCH.search(text):
            writes = gh_output.GRAPHQL_MUTATION.search(text) or gh_output.LANDINGS.search(text)
            if writes is not None:
                raise _unread("gh api graphql", "its query, which gh fills in", "pass the branch as a variable")
    for text in query_texts(flags, read):
        code = gh_output.GRAPHQL_TEXT.sub(" ", text)  # a string or a comment runs nothing
        found = gh_output.LANDINGS.search(code) if gh_output.GRAPHQL_MUTATION.search(code) else None
        if found is None:
            continue
        what = f"gh api graphql with {found[0]}"
        if found[0] in gh_output.PULL_LANDINGS:
            raise _merge(what)
        if found[0] == "updatePullRequestBranch":
            raise _unread(what, "the pull request", f"run `{cli_command()} gh pr update-branch <number>` instead")
        raise _unread(what, "the branch it writes", f"use the REST form, which names it, or {_pull()}")


# -- the refusals --------------------------------------------------------------------------------


def _pull() -> str:
    return f"open a pull request and merge it with `{cli_command()} gh pr merge <number>`"


def _merge(what: str) -> ShipmillError:
    return ShipmillError(
        f"{what} is refused: an agent's merge passes the merge's checks; run "
        f"`{cli_command()} gh pr merge <number>` instead"
    )


def _swaps(what: str) -> ShipmillError:
    return ShipmillError(
        f"{what} is refused: it changes what the default branch holds, which takes changes only by a merge "
        f"(`{cli_command()} gh pr merge <number>`); a maintainer changes it in the repo's settings"
    )


def _unread(what: str, part: str, fix: str = _WRITE_OUT) -> ShipmillError:
    return ShipmillError(
        f"{what} is refused: shipmill gh can't tell {part}, and an agent's merge must pass the merge's checks "
        f"(`{cli_command()} gh pr merge <number>`); {fix}"
    )
