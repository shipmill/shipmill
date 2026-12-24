"""Spec 169 slice 18 (S-169-29): what the watch's tiers 1 to 3 read of GitHub, git and PyPI, each
answer checked and typed. Lifted from `state/watch.py`, which gives each read the way it runs a command:
`read` returns a command's output, or stops the watch when it fails.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.gate.watch_expedite import SUB_ISSUES_FIRST, ByPerson, Opportunity, opportunity
from shipmill.domain.gate.watch_facts import Issue, Run, Tag, WatchRefused, parse_time
from shipmill.domain.gate.watch_landing import Queued
from shipmill.domain.gate.watch_tiers import UNFINISHED
from shipmill.domain.grammar import VERSION_TAG, WORK_BRANCH

type Read = Callable[[list[str]], str]
"""A command's output"""

type ReadIn = Callable[[list[str], Path], str]
"""A command's output, run in a folder"""

ISSUE_LIMIT = 1000  # per label or search; no repo has that many holds, incidents, or proposals
COMMENTS_CHUNK = 50  # items one batched comment query reads, so a long list never asks too much of one query
LABELED_LAST = 100  # a queued pull request's newest label events read, for when its queued_label was added
CLOSING_FIRST = 50  # the issues a pull request closes, read for whether one is an expedite outcome's


def fetch_runs(read: Read, repo: str, workflow: str) -> list[Run]:
    out = read(
        ["gh", "run", "list", "-R", repo, "-w", workflow, "-L", "10", "--json", "status,conclusion,createdAt,url"]
    )
    return [Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"]) for r in json.loads(out)]


def fetch_unfinished(read: Read, repo: str, workflow: str) -> list[Run]:
    """The workflow's runs that haven't finished, newest first, asked of GitHub by status as
    prepare's active_runs does, however many newer runs have finished. A failed query stops
    the watch: it must never read as no owner, which deletes a branch"""
    found = {}
    # in_progress is asked again last: a run approved after the first in_progress query and
    # before the waiting one would otherwise be in neither list
    for status in (*UNFINISHED, "in_progress"):
        cmd = ["gh", "run", "list", "-R", repo, "-w", workflow, "-s", status, "-L", "100"]
        cmd += ["--json", "status,conclusion,createdAt,url"]
        listed = json.loads(read(cmd))
        if not isinstance(listed, list):
            raise WatchRefused(f"gh run list -s {status} printed {type(listed).__name__}, not a JSON array")
        for r in listed:
            found[r["url"]] = Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"])
    return sorted(found.values(), key=lambda r: r.created, reverse=True)


def fetch_tag_runs(read: Read, repo: str, tag: str) -> list[Run]:
    """The workflow runs a tag started, newest first"""
    out = read(
        ["gh", "run", "list", "-R", repo, "--branch", tag, "-L", "20", "--json", "status,conclusion,createdAt,url"]
    )
    found = [Run(r["status"], r["conclusion"] or "", parse_time(r["createdAt"]), r["url"]) for r in json.loads(out)]
    return sorted(found, key=lambda r: r.created, reverse=True)


def fetch_issues(read: Read, repo: str, *filters: str, state: str = "open") -> list[Issue]:
    """The issues a filter picks: a label, or a title search, so no repo has too many"""
    fields = "number,title,body,createdAt,closedAt,stateReason,author,labels,closedByPullRequestsReferences"
    cmd = ["gh", "issue", "list", "-R", repo, "--state", state, *filters, "-L", str(ISSUE_LIMIT), "--json", fields]
    found = json.loads(read(cmd))
    if len(found) >= ISSUE_LIMIT:
        raise WatchRefused(f"{repo} has {ISSUE_LIMIT}+ {state} issues for {' '.join(filters)}")
    return [
        Issue(
            int(i["number"]),
            i["title"],
            i["body"] or "",
            parse_time(i["createdAt"]),
            (i["author"] or {}).get("login", "ghost"),
            tuple(label["name"] for label in i["labels"]),
            tuple(int(p["number"]) for p in i["closedByPullRequestsReferences"]),
            parse_time(i["closedAt"]) if i["closedAt"] else None,
            i["stateReason"],
        )
        for i in found
    ]


def default_branch(read: Read, repo: str) -> str:
    """GitHub's default branch of the repo"""
    view = json.loads(read(["gh", "repo", "view", repo, "--json", "defaultBranchRef"]))
    return str(view["defaultBranchRef"]["name"])


def work_branches(read: ReadIn, repo_dir: Path) -> dict[str, str]:
    """The shipmill/v* work branches on origin, asked of origin itself, with their commits"""
    found = {}
    for line in read(["git", "ls-remote", "--heads", "origin"], repo_dir).splitlines():
        sha, _, ref = line.partition("\t")
        match = WORK_BRANCH.match(ref)
        if match:
            found[match.group(1)] = sha
    return found


def version_tags(read: ReadIn, repo_dir: Path) -> list[Tag]:
    out = read(
        [
            "git",
            "for-each-ref",
            "--sort=-creatordate",
            "--format=%(refname:short)%00%(creatordate:iso-strict)",
            "refs/tags",
        ],
        repo_dir,
    )
    tags = []
    for line in out.splitlines():
        name, _, created = line.partition("\x00")
        if VERSION_TAG.match(name):
            tags.append(Tag(name, parse_time(created)))
    return tags


def fetch_landing(read: ReadIn, repo_dir: Path, branch: str, fetched: str | None = None) -> None:
    """Fetch the landing branch into origin/<branch>, past a rewrite, with the tags; the branch
    reaches git only inside a refs/heads/ refspec, never as a word of its own (#892, D-66).
    fetched, --fetched: the branch shipmill gate's tick has current already, fetched no more
    (D-158); any other branch is fetched"""
    if fetched is not None and fetched == branch:
        return
    refspec = f"+refs/heads/{branch}:refs/remotes/origin/{branch}"
    read(["git", "fetch", "-q", "--force", "--tags", "origin", refspec], repo_dir)


def pypi_json(path: str) -> Any:
    """PyPI's JSON for a project or a project/version, or None when PyPI hasn't it (404);
    any other failure stops the watch (exit 2)"""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{path}/json", timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise WatchRefused(f"PyPI {path}: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise WatchRefused(f"PyPI {path}: {exc.reason}") from exc


def read_opportunities(
    read: Read, repo: str, numbers: Sequence[int], bot_login: str | None, by_person: ByPerson
) -> list[Opportunity]:
    """Each classed opportunity's milestone, sub-issues, and newest LABELED_LAST label events,
    in one GraphQL query per COMMENTS_CHUNK issues; none without a number. An answer that isn't
    the issue asked for, or an opportunity with more than SUB_ISSUES_FIRST sub-issues, is refused"""
    owner, _, name = repo.partition("/")
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_LAST})"
        " { nodes { ... on LabeledEvent { label { name } actor { __typename login } } } }"
    )
    subs = (
        f"subIssues(first: {SUB_ISSUES_FIRST})"
        " { pageInfo { hasNextPage } nodes { number state repository { nameWithOwner } } }"
    )
    fields = f"labels(first: 100) {{ nodes {{ name }} }} milestone {{ dueOn }} {subs} {events}"
    wanted = sorted(set(numbers))
    found: list[Opportunity] = []
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: issue(number: {n}) {{ {fields} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise WatchRefused(f"gh api graphql printed {str(data)[:200]} for the classed opportunities")
        found += [opportunity(repo, n, repository.get(f"n{n}"), bot_login, by_person) for n in chunk]
    return found


def closing_issues(read: Read, repo: str, numbers: Sequence[int]) -> dict[int, frozenset[int]]:
    """The issues of this repo each pull request closes (its closingIssuesReferences), in one
    GraphQL query per COMMENTS_CHUNK pull requests; none without a number. An answer that isn't
    the pull request asked for is refused"""
    owner, _, name = repo.partition("/")
    refs = f"closingIssuesReferences(first: {CLOSING_FIRST}) {{ nodes {{ number repository {{ nameWithOwner }} }} }}"
    wanted = sorted(set(numbers))
    found: dict[int, frozenset[int]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: pullRequest(number: {n}) {{ {refs} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        for n in chunk:
            item = repository.get(f"n{n}") if isinstance(repository, dict) else None
            nodes = ((item or {}).get("closingIssuesReferences") or {}).get("nodes") if isinstance(item, dict) else None
            if not isinstance(nodes, list):
                raise WatchRefused(f"gh api graphql printed {str(item)[:200]} for {repo}#{n}'s closing issues")
            found[n] = frozenset(
                int(c["number"])
                for c in nodes
                if isinstance(c, dict)
                and str((c.get("repository") or {}).get("nameWithOwner", "")).lower() == repo.lower()
            )
    return found


def queued_since(read: Read, repo: str, numbers: Sequence[int], label: str) -> dict[int, Queued]:
    """Each pull request's title and the newest LabeledEvent adding label, from its newest
    LABELED_LAST label events, in one GraphQL query per COMMENTS_CHUNK pull requests; one whose
    events hold none adding it is refused"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, Queued] = {}
    events = (
        f"timelineItems(itemTypes: [LABELED_EVENT], last: {LABELED_LAST})"
        " { nodes { ... on LabeledEvent { createdAt label { name } } } }"
    )
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        parts = " ".join(f"n{n}: pullRequest(number: {n}) {{ title {events} }}" for n in chunk)
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise WatchRefused(f"gh api graphql printed {str(data)[:200]} for the queued pull requests' labels")
        for n in chunk:
            item = repository.get(f"n{n}")
            nodes = item.get("timelineItems", {}).get("nodes") if isinstance(item, dict) else None
            if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not isinstance(nodes, list):
                raise WatchRefused(f"gh api graphql printed {str(item)[:200]} for {repo}#{n}")
            added = [
                parse_time(str(e["createdAt"]))
                for e in nodes
                if isinstance(e, dict) and isinstance(e.get("label"), dict) and e["label"].get("name") == label
            ]
            if not added:
                raise WatchRefused(
                    f"{repo}#{n} carries {label} but none of its newest {LABELED_LAST} label events adds it;"
                    f" remove {label} from {repo}#{n} and add it again"
                )
            found[n] = Queued(n, item["title"], max(added))
    return found
