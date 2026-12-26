"""A repository's pull requests as judging its worktrees reads them (spec 002): the open ones, and the
merged and closed unmerged ones found by head branch name or number, with every commit that was a
head. Anything GitHub prints that can't be read is refused, since a pull request misread could prove a
branch landed that didn't"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.worktrees import BranchPull, EndedPull
from shipmill.forge import gh_call

type Run = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""Runs one gh command"""

GH_MISSING = "gh not found on PATH; install GitHub's CLI, https://cli.github.com"
PULL_LIMIT = 1000  # open pull requests read at once; gh's own default is 30
MERGED_PER_BRANCH = 20  # merged pull requests read per head branch name, the newest
HISTORY_LIMIT = 100  # a merged pull request's commits, and its force-pushes, read: the last ones
# head branch names read per GraphQL query by `ended`: each costs GitHub up to
# 20 + 20 * 2 * 100 = 4,020 nodes of the 500,000 a query may ask for, so 126 local branches
# in one query were refused; the closed unmerged ones of the name add 20 more (#2062)
BRANCHES_PER_QUERY = 50
# apart, since GitHub refuses a query that defines a fragment it doesn't use: a batch of pull
# request numbers alone has no connection to spread `merged` on
_MERGED_FRAGMENT = "fragment merged on PullRequestConnection { nodes { ...pull } } "
# a pull request closed unmerged proves no commit landed, so only where it was found is read (#2062)
_UNMERGED_FRAGMENT = "fragment unmerged on PullRequestConnection { nodes { number headRefName baseRefName } } "
_PULL_FRAGMENT = (
    "fragment pull on PullRequest { number merged state headRefName baseRefName headRefOid "
    f"commits(last: {HISTORY_LIMIT}) {{ nodes {{ commit {{ oid }} }} }} "
    f"timelineItems(itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT], last: {HISTORY_LIMIT}) "
    "{ nodes { ... on HeadRefForcePushedEvent { beforeCommit { oid } afterCommit { oid } } } } }"
)


class WorktreePulls:
    """`domain.gate.worktrees.TreePulls` over gh in the checkout at root, whose repo gh finds"""

    def __init__(self, root: Path, run: Run | None = None) -> None:
        self._run = run or (lambda cmd: _call(cmd, root))

    def _read(self, *args: str) -> str:
        done = self._run(["gh", *args])
        if done.returncode != 0:
            raise _failed(args, done.stderr)
        return done.stdout

    def open(self) -> list[BranchPull]:
        return parse_open_pulls(self._read(*open_pulls_command()))

    def ended(self, branches: Sequence[str], numbers: Sequence[int] = ()) -> list[EndedPull]:
        # a number alias costs GitHub less than a name's, so both count against one limit
        wanted: list[str | int] = [*sorted(set(branches)), *sorted(set(numbers))]
        pulls: dict[int, EndedPull] = {}
        for start in range(0, len(wanted), BRANCHES_PER_QUERY):
            chunk = wanted[start : start + BRANCHES_PER_QUERY]
            names = [w for w in chunk if isinstance(w, str)]
            nums = [w for w in chunk if isinstance(w, int)]
            params = "".join(f", $b{i}: String!" for i in range(len(names)))
            params += "".join(f", $n{i}: Int!" for i in range(len(nums)))
            aliases = " ".join(
                [
                    f"b{i}: pullRequests(headRefName: $b{i}, states: MERGED, last: {MERGED_PER_BRANCH}) "
                    "{ ...merged } "
                    f"c{i}: pullRequests(headRefName: $b{i}, states: CLOSED, last: {MERGED_PER_BRANCH}) "
                    "{ ...unmerged }"
                    for i in range(len(names))
                ]
                + [f"n{i}: pullRequest(number: $n{i}) {{ ...pull }}" for i in range(len(nums))]
            )
            fragments = f"{_MERGED_FRAGMENT}{_UNMERGED_FRAGMENT}{_PULL_FRAGMENT}" if names else _PULL_FRAGMENT
            query = (
                f"query($owner: String!, $name: String!{params}) "
                f"{{ repository(owner: $owner, name: $name) {{ {aliases} }} }} {fragments}"
            )
            variables = [a for i, n in enumerate(names) for a in ("-f", f"b{i}={n}")]
            variables += [a for i, n in enumerate(nums) for a in ("-F", f"n{i}={n}")]
            args = ("api", "graphql", "-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={query}", *variables)
            proc = self._run(["gh", *args])
            # gh exits 1 on any GraphQL error, printing the answer: a number GitHub has no pull
            # request for is one (NOT_FOUND on its alias), and only such answers are read on
            if proc.returncode != 0 and not missing_numbers_only(proc.stdout, len(nums)):
                raise _failed(args, proc.stderr)
            found = json.loads(proc.stdout)
            pulls.update((pull.number, pull) for pull in parse_merged_pulls(found, len(names), len(nums)))
        return [pulls[n] for n in sorted(pulls)]


def _call(cmd: list[str], root: Path) -> subprocess.CompletedProcess[str]:
    if shutil.which(cmd[0], path=os.environ.get("PATH")) is None:
        raise ShipmillError(GH_MISSING)
    return gh_call.run(cmd, root)


def _failed(args: Sequence[str], stderr: str) -> ShipmillError:
    return ShipmillError(f"gh {' '.join(args[:3])} failed: {stderr.strip()}")


def open_pulls_command() -> tuple[str, ...]:
    """gh's arguments that list the open pull requests with their head branches, the newest PULL_LIMIT"""
    return ("pr", "list", "--state", "open", "--json", "number,headRefName", "--limit", str(PULL_LIMIT))


def parse_open_pulls(text: str) -> list[BranchPull]:
    """open_pulls_command's output, by number; anything but a list of numbers and head branches is refused"""
    found = json.loads(text)
    if not isinstance(found, list):
        raise ShipmillError(f"gh pr list printed {type(found).__name__}, not a JSON array")
    pulls = []
    for pr in found:
        if (
            not isinstance(pr, dict)
            or not isinstance(pr.get("number"), int)
            or not isinstance(pr.get("headRefName"), str)
        ):
            raise ShipmillError(f"gh pr list printed {pr!r}: a pull request needs a number and a headRefName")
        pulls.append(BranchPull(pr["number"], pr["headRefName"]))
    return sorted(pulls, key=lambda p: p.number)


def _missing_numbers(found: Any, numbers: int) -> set[str] | None:
    """The `n<i>` aliases a GraphQL answer's errors say GitHub has no pull request for; None when
    it holds an error of any other kind, or for no alias of the numbers asked"""
    errors = found.get("errors") if isinstance(found, dict) else None
    if not errors:
        return set()
    if not isinstance(errors, list):
        return None
    missing = set()
    aliases = {f"n{i}" for i in range(numbers)}
    for error in errors:
        if not isinstance(error, dict):
            return None
        path = error.get("path")
        if error.get("type") != "NOT_FOUND" or not isinstance(path, list) or len(path) != 2:
            return None
        if path[0] != "repository" or path[1] not in aliases:
            return None
        missing.add(str(path[1]))
    return missing


def missing_numbers_only(text: str, numbers: int) -> bool:
    """Whether every error of a GraphQL answer, and it has some, is a number of the `n<i>` aliases
    GitHub has no pull request for"""
    try:
        found = json.loads(text)
    except json.JSONDecodeError:
        return False
    missing = _missing_numbers(found, numbers)
    return bool(missing) and isinstance(found, dict) and isinstance(found.get("data"), dict)


def parse_merged_pulls(found: Any, aliases: int, numbers: int = 0) -> list[EndedPull]:
    """The `b<i>` connections (merged), `c<i>` connections (closed unmerged, #2062), and `n<i>`
    pull requests of `ended`'s GraphQL answer; an `n<i>` that is null with
    GitHub's NOT_FOUND error for it, or open, finds nothing, and one closed unmerged is read as
    a `c<i>` one is. Anything else is refused, since a pull request misread could prove a
    branch landed that didn't, or remove a worktree still in use"""

    def refuse(what: str) -> ShipmillError:
        return ShipmillError(f"gh api graphql printed {what} for the merged pull requests: {str(found)[:300]}")

    missing = _missing_numbers(found, numbers)
    if not isinstance(found, dict) or missing is None:
        raise refuse("errors or no object")
    data = found.get("data")
    repository = data.get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict):
        raise refuse("no repository")
    unreadable = "a pull request without a number, headRefName, baseRefName, headRefOid, commits, or timeline"
    pulls: dict[int, EndedPull] = {}
    for i in range(aliases):
        connection = repository.get(f"b{i}")
        if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
            raise refuse(f"no b{i} connection")
        for node in connection["nodes"]:
            pull = _merged_pull(node)
            if pull is None:
                raise refuse(unreadable)
            pulls[pull.number] = pull
    for i in range(aliases):
        connection = repository.get(f"c{i}")
        if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
            raise refuse(f"no c{i} connection")
        for node in connection["nodes"]:
            closed = _closed_pull(node)
            if closed is None:
                raise refuse("a closed pull request without a number, headRefName, or baseRefName")
            pulls.setdefault(closed.number, closed)
    for i in range(numbers):
        node = repository.get(f"n{i}")
        if node is None:
            if f"n{i}" not in missing:
                raise refuse(f"no n{i} pull request and no NOT_FOUND error for it")
            continue
        merged = node.get("merged") if isinstance(node, dict) else None
        state = node.get("state") if isinstance(node, dict) else None
        pull = _merged_pull(node)
        if pull is None or not isinstance(merged, bool) or state not in PULL_STATES:
            raise refuse(unreadable + ", merged, or state")
        if merged:
            pulls[pull.number] = pull
        elif state == "CLOSED":
            pulls.setdefault(pull.number, EndedPull(pull.number, pull.head, frozenset(), pull.base, merged=False))
    return [pulls[n] for n in sorted(pulls)]


PULL_STATES = ("OPEN", "CLOSED", "MERGED")  # GraphQL's PullRequestState


def _closed_pull(node: Any) -> EndedPull | None:
    """A `c<i>` node: a pull request closed unmerged, with no history, as it proves nothing landed"""
    if not isinstance(node, dict):
        return None
    number, head, base = node.get("number"), node.get("headRefName"), node.get("baseRefName")
    if not isinstance(number, int) or not isinstance(head, str) or not isinstance(base, str):
        return None
    return EndedPull(number, head, frozenset(), base, merged=False)


def commit_oid(holder: Any, key: str) -> str | None:
    """holder[key]["oid"]; None when holder[key] is null (a commit GitHub no longer has)"""
    if not isinstance(holder, dict):
        raise ShipmillError(f"gh api graphql printed {holder!r} where an object holds {key}")
    value = holder.get(key)
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("oid"), str) or not value["oid"]:
        raise ShipmillError(f"gh api graphql printed {holder!r}: {key} needs an oid")
    return str(value["oid"])


def _merged_pull(node: Any) -> EndedPull | None:
    if not isinstance(node, dict):
        return None
    number, head, oid = node.get("number"), node.get("headRefName"), node.get("headRefOid")
    base, commits, timeline = node.get("baseRefName"), node.get("commits"), node.get("timelineItems")
    if (
        not isinstance(number, int)
        or not isinstance(head, str)
        or not isinstance(base, str)
        or not isinstance(oid, str)
        or not isinstance(commits, dict)
        or not isinstance(commits.get("nodes"), list)
        or not isinstance(timeline, dict)
        or not isinstance(timeline.get("nodes"), list)
    ):
        return None
    heads = {oid}
    own = set()
    for c in commits["nodes"]:
        sha = commit_oid(c, "commit")
        if sha is None:
            raise ShipmillError(f"gh api graphql printed {c!r} for #{number}: a commit needs an oid")
        own.add(sha)
    heads |= own
    for event in timeline["nodes"]:
        if not isinstance(event, dict):
            raise ShipmillError(f"gh api graphql printed {event!r} for #{number}: not a force-push event")
        for key in ("beforeCommit", "afterCommit"):
            sha = commit_oid(event, key)
            if sha is not None:
                heads.add(sha)
    return EndedPull(number, head, frozenset(heads), base, frozenset(own))
