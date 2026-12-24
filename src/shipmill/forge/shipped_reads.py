"""What `script shipped` reads: a release's commits from the checkout's git, their pull requests and the
issues they name from GitHub, each in batched GraphQL queries (#754) through plain gh. A number with no
issue or pull request behind it is a None, never a failure (#368); any other GraphQL error is."""

import json
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.closing import Commit
from shipmill.domain.release.shipped import own_range
from shipmill.forge import gh_call
from shipmill.gitrepo import Git

type Gh = Callable[[list[str]], subprocess.CompletedProcess[str]]

# GitHub refuses a query that may ask for more than 500,000 nodes, so each batch is sized from what one
# alias can cost
NODE_LIMIT = 500_000
PRS_READ, CLOSERS_READ = 20, 50  # a commit's pull requests, and each one's closing links
COMMITS_PER_QUERY = 50  # 50 * (20 + 20 * 50) = 51,000 nodes
ISSUES_PER_QUERY = 50
PULL_FIELDS = (
    f"associatedPullRequests(first: {PRS_READ}) {{ nodes {{ number title mergedAt"
    f" closingIssuesReferences(first: {CLOSERS_READ}) {{ nodes {{ number repository {{ nameWithOwner }} }} }} }} }}"
)
# an issue's state and title, and a pull request's url, which tells one from the other
ISSUE_FIELDS = "... on Issue { url state title } ... on PullRequest { url }"


@dataclass(frozen=True, slots=True)
class Variable:
    """A query's variable: its name, its GraphQL type and its value"""

    name: str
    type: str
    value: str


def fetched(root: Path) -> Git:
    """The checkout's git, its tags as origin has them: a bot moves major tags such as v0"""
    git = Git(root)
    git.read("fetch", "-q", "--force", "--tags", "origin")
    return git


def commits(git: Git, revisions: str) -> list[Commit]:
    """Each commit git log lists for revisions"""
    found = []
    for record in git.run("log", "--format=%H%x00%B%x1e", revisions).split("\x1e"):
        if record.strip():
            sha, _, message = record.strip().partition("\x00")
            found.append(Commit(sha, message))
    return found


def release_commits(git: Git, prev: str, tag: str) -> list[Commit]:
    """prev..tag, and for a stable tag its own range too, so a stable release that promotes an rc covers
    every fix the rc held when prev is a later rc (spec 021, D-25)"""
    found = commits(git, f"{prev}..{tag}")
    revisions = own_range(tag, git.run("tag", "--list").split())
    if revisions is not None and revisions != f"{prev}..{tag}":
        seen = {commit.sha for commit in found}
        found += [commit for commit in commits(git, revisions) if commit.sha not in seen]
    return found


def not_found_only(answer: object) -> bool:
    """Whether a failed gh's answer is data with only NOT_FOUND errors, as GitHub gives for an aliased
    number with nothing behind it; narrow, so auth, network, rate limits, and every other failure still
    stop the read (#368)"""
    errors = answer.get("errors") if isinstance(answer, dict) else None
    return (
        isinstance(answer, dict)
        and isinstance(errors, list)
        and bool(errors)
        and answer.get("data") is not None
        and all(isinstance(e, dict) and e.get("type") == "NOT_FOUND" for e in errors)
    )


def missed(error: object, may_miss: frozenset[str]) -> bool:
    """GraphQL's NOT_FOUND for one of the repository's aliased fields in may_miss, and only that"""
    path = error.get("path") if isinstance(error, dict) else None
    return (
        isinstance(error, dict)
        and error.get("type") == "NOT_FOUND"
        and isinstance(path, list)
        and len(path) == 2
        and path[0] == "repository"
        and path[1] in may_miss
    )


def repository(
    repo: RepoName, variables: Sequence[Variable], body: str, gh: Gh, may_miss: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """The repository of one query on repo. An error refuses the read unless it is NOT_FOUND for a field
    named in may_miss, whose value is then null"""
    owner, _, name = repo.value.partition("/")
    declared = "".join(f", ${v.name}: {v.type}" for v in variables)
    query = f"query($owner: String!, $name: String!{declared}) {{"
    query += f" repository(owner: $owner, name: $name) {{ {body} }} }}"
    # -f, not -F: -F would turn a numeric owner or name such as 2048 into a number GraphQL refuses
    cmd = ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]
    for v in variables:
        cmd += ["-F" if v.type == "Int!" else "-f", f"{v.name}={v.value}"]
    proc = gh(cmd)
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or (proc.returncode != 0 and not not_found_only(answer)):
        raise ShipmillError(f"gh api graphql...: {(proc.stderr or '').strip() or f'exited {proc.returncode}'}")
    refused = [e for e in answer.get("errors") or [] if not missed(e, may_miss)]
    found = (answer.get("data") or {}).get("repository")
    if refused or not isinstance(found, dict):
        said = "; ".join(str(e.get("message", e)) if isinstance(e, dict) else str(e) for e in refused)
        raise ShipmillError(f"gh api graphql...: {said or f'no repository {repo}'}")
    return found


def pulls_of(repo: RepoName, shas: Sequence[str], gh: Gh = gh_call.run) -> dict[str, list[dict[str, Any]]]:
    """The pull requests each commit belongs to, with GitHub's closing links, COMMITS_PER_QUERY commits a
    query (#754); no commits, no call"""
    found: dict[str, list[dict[str, Any]]] = {}
    unique = list(dict.fromkeys(shas))
    for start in range(0, len(unique), COMMITS_PER_QUERY):
        batch = unique[start : start + COMMITS_PER_QUERY]
        variables = [Variable(f"o{i}", "GitObjectID!", sha) for i, sha in enumerate(batch)]
        body = " ".join(f"c{i}: object(oid: $o{i}) {{ ... on Commit {{ {PULL_FIELDS} }} }}" for i in range(len(batch)))
        read = repository(repo, variables, body, gh)
        for i, sha in enumerate(batch):
            commit = read[f"c{i}"]
            if commit is None:
                raise ShipmillError(f"{repo} has no commit {sha}")
            found[sha] = commit["associatedPullRequests"]["nodes"]
    return found


def issues_of(repo: RepoName, numbers: Sequence[int], gh: Gh = gh_call.run) -> dict[int, dict[str, Any] | None]:
    """Each number's issue (url, state, title) or a pull request's url; None for a number with no issue or
    pull request behind it (#368). ISSUES_PER_QUERY numbers a query (#754); no numbers, no call"""
    found: dict[int, dict[str, Any] | None] = {}
    unique = list(dict.fromkeys(numbers))
    for start in range(0, len(unique), ISSUES_PER_QUERY):
        batch = unique[start : start + ISSUES_PER_QUERY]
        variables = [Variable(f"n{i}", "Int!", str(n)) for i, n in enumerate(batch)]
        body = " ".join(f"i{i}: issueOrPullRequest(number: $n{i}) {{ {ISSUE_FIELDS} }}" for i in range(len(batch)))
        read = repository(repo, variables, body, gh, may_miss=frozenset(f"i{i}" for i in range(len(batch))))
        found |= {number: read[f"i{i}"] for i, number in enumerate(batch)}
    return found
