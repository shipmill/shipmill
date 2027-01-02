"""Spec 169 slices 18 and 19 (S-169-29, S-169-30): what the watch reads of GitHub, git and PyPI, each
answer checked and typed. Lifted from `state/watch.py`, which gives each read the way it runs a command:
`read` returns a command's output, or stops the watch when it fails.
"""

import datetime as dt
import json
import shlex
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_expedite import SUB_ISSUES_FIRST, ByPerson, Opportunity, opportunity
from shipmill.domain.gate.watch_facts import (
    PR_FIELDS,
    Issue,
    Job,
    Run,
    Tag,
    WatchRefused,
    by_bot,
    parse_time,
    trusted_row,
)
from shipmill.domain.gate.watch_landing import Queued
from shipmill.domain.gate.watch_operate import POSTMORTEMS, ActiveRun, Deployment, Status
from shipmill.domain.gate.watch_plans import title_key
from shipmill.domain.gate.watch_questions import DIRECTION_BRANCH, UPGRADE_BRANCH, declined
from shipmill.domain.gate.watch_release import MARKETPLACE_FILE, marketplace_release
from shipmill.domain.gate.watch_tiers import UNFINISHED
from shipmill.domain.gate.watch_waits import Subject, moment_of
from shipmill.domain.grammar import JOBS_UNREADABLE, NO_INTEGRATION_ACCESS, SUBJECT_ALIAS, VERSION_TAG, WORK_BRANCH
from shipmill.domain.items import label_registry
from shipmill.domain.items.item_rules import DECIDED_LABEL, Comment, comment_tuples
from shipmill.domain.items.item_text import GHOST, Ref
from shipmill.forge import whole_reads
from shipmill.forge.change_check import INCIDENT_FACTS
from shipmill.forge.gh_call import GH_FIELDS
from shipmill.forge.item_facts import PULL_DEPENDS, complete_thread, pull_depends, written_node
from shipmill.forge.triage_queries import states_query
from shipmill.forge.triage_reads import VETO_WINDOW, gh_thread_read, read_states

type Read = Callable[[list[str]], str]
"""A command's output"""

type ReadIn = Callable[[list[str], Path], str]
"""A command's output, run in a folder"""

type Answer = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""A command's whole answer, a failed one's too"""

type Checked = Callable[[list[str], subprocess.CompletedProcess[str]], str]
"""A command's output from its answer, or the watch stopped when it failed"""

ISSUE_LIMIT = 1000  # per label or search; no repo has that many holds, incidents, or proposals
PULL_LIMIT = 1000  # open pull requests listed; gh asks for 100 a page, so a short list costs one page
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
    """The issues a filter picks, such as a label, so no repo has too many"""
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


def fetch_incidents(read: Read, repo: str, label: str) -> list[Issue]:
    """The open issues with the incident label, as fetch_issues lists them, each with its node as the change
    check's query reads it (INCIDENT_FACTS: its author's type and association, its body and its whole thread), from
    one GraphQL query per COMMENTS_CHUNK of them, so the triage rules read who holds it (#4033); none without one"""
    found = fetch_issues(read, repo, "--label", label)
    wanted = sorted({i.number for i in found})
    owner, _, name = repo.partition("/")
    fields = f"... on Issue {{ number title createdAt {INCIDENT_FACTS} labels(first: 100) {{ nodes {{ name }} }} }}"
    nodes: dict[int, dict[str, Any]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        items = graphql(read, repo, " ".join(f"n{n}: issueOrPullRequest(number: {n}) {{ {fields} }}" for n in chunk))
        for n in chunk:
            item = items.get(f"n{n}")
            if not isinstance(item, dict):
                raise WatchRefused(f"{repo}#{n} is no issue GitHub's GraphQL reads")
            complete_thread(item, (owner, name), gh_thread_read(read))  # #2960: its older comments
            nodes[n] = item
    return [replace(i, node={**listed_node(i), **nodes[i.number]}) for i in found]


def listed_node(issue: Issue) -> dict[str, Any]:
    """What the list gave of an issue, as its node spells it, under what its node's read gives"""
    return {
        "number": issue.number,
        "title": issue.title,
        "body": issue.body,
        "createdAt": issue.created.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "labels": {"nodes": [{"name": label} for label in issue.labels]},
    }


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
    """The checkout's version tags, newest first, each with its commit's first parent: an annotated tag's
    peeled commit's (%(*parent)), a lightweight one's (%(parent)); a failed release run's tag is the one
    whose release commit land made on the run's head (#2393)"""
    out = read(
        [
            "git",
            "for-each-ref",
            "--sort=-creatordate",
            "--format=%(refname:short)%00%(creatordate:iso-strict)%00%(*parent)%00%(parent)",
            "refs/tags",
        ],
        repo_dir,
    )
    tags = []
    for line in out.splitlines():
        name, created, *parents = line.split("\x00")
        if VERSION_TAG.match(name):
            first = next((p.split()[0] for p in parents if p.strip()), "")
            tags.append(Tag(name, parse_time(created), first))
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


# -- a failed command, shown -----------------------------------------------------------------


SHOWN_LIMIT = 200  # characters of a failed command an error line shows, its endpoint always whole
GH_VALUES = (*GH_FIELDS, "-H", "--header")  # gh flags whose value a body or a header carries


def shown_command(cmd: Sequence[str]) -> str:
    """#853: a failed command as its error line names it, shlex-joined, so a gh api read names
    its endpoint. A gh field's or header's value is left out (`-f query=...`, `-H Accept:...`),
    since a request body or a header can carry a token; past SHOWN_LIMIT characters the words
    after the endpoint (gh api's first positional word, else the third word) are cut, a whole
    word at a time, and the line ends `...`"""
    words = [shlex.quote(w) for w in (hidden_values(cmd) if list(cmd[:1]) == ["gh"] else list(cmd))]
    endpoint = min(2, len(words) - 1)
    if list(cmd[:1]) == ["gh"] and list(cmd[1:2]) == ["api"]:
        at = 2
        while at < len(cmd) and cmd[at].startswith("-"):
            at += 2 if cmd[at] in (*GH_VALUES, "-X", "--method", "-q", "--jq", "-t", "--template") else 1
        endpoint = min(at, len(words) - 1)
    kept = words[: endpoint + 1]
    for word in words[endpoint + 1 :]:
        if len(" ".join([*kept, word])) > SHOWN_LIMIT:
            return f"{' '.join(kept)} ..."
        kept.append(word)
    return " ".join(kept)


def hidden_values(cmd: Sequence[str]) -> list[str]:
    """A gh command's words with each field's and header's value replaced by `...`, keeping a
    field's key and a header's name"""

    def hide(value: str) -> str:
        # kept up to the first `=` or `:`, whichever comes first: a header's value may hold an `=`
        cuts = [at for at in (value.find("="), value.find(":")) if at >= 0]
        return f"{value[: min(cuts) + 1]}..." if cuts else "..."

    words: list[str] = []
    for at, word in enumerate(cmd):
        if at and cmd[at - 1] in GH_VALUES:
            words.append(hide(word))
        elif word.startswith("--") and word.partition("=")[0] in GH_VALUES and "=" in word:
            words.append(f"{word.partition('=')[0]}={hide(word.partition('=')[2])}")
        elif word[:2] in ("-f", "-F", "-H") and len(word) > 2:
            words.append(word[:2] + hide(word[2:]))
        else:
            words.append(word)
    return words


# -- what runs -------------------------------------------------------------------------------


class DeploymentsForbidden(Exception):
    """A deployments or deployment-statuses read GitHub refused the token's App (#973)"""


def deployments_read(answer: Answer, checked: Checked, cmd: list[str]) -> str:
    """A deployments read's output; GitHub's integration 403 is DeploymentsForbidden, and any
    other failure stops the watch (exit 2), as run's does"""
    proc = answer(cmd)
    if proc.returncode != 0 and NO_INTEGRATION_ACCESS.search(proc.stderr):
        raise DeploymentsForbidden(shown_command(cmd))
    return checked(cmd, proc)


def fetch_deployments(answer: Answer, checked: Checked, repo: str, environment: str) -> list[Deployment]:
    query = ["-f", f"environment={environment}", "-f", "per_page=100"]  # as shipmill operate reads them
    out = deployments_read(answer, checked, ["gh", "api", "-X", "GET", f"repos/{repo}/deployments", *query])
    found = [Deployment(int(d["id"]), d["ref"], d["sha"], parse_time(d["created_at"])) for d in json.loads(out)]
    return sorted(found, key=lambda d: d.id, reverse=True)


def fetch_statuses(answer: Answer, checked: Checked, repo: str, deployment: int) -> list[Status]:
    cmd = ["gh", "api", "-X", "GET", f"repos/{repo}/deployments/{deployment}/statuses", "-f", "per_page=100"]
    out = deployments_read(answer, checked, cmd)
    found = [
        Status(int(s["id"]), s["state"], s["description"] or "", parse_time(s["created_at"])) for s in json.loads(out)
    ]
    return sorted(found, key=lambda s: s.id)


def fetch_jobs(answer: Answer, checked: Checked, repo: str, run_id: int) -> list[Job] | None:
    """The run's jobs of its latest attempt; None when GitHub refuses or hides them (403,
    404), and any other failure stops the watch as a failed read does (#1014)"""
    cmd = ["gh", "api", "--paginate", f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", "--jq", ".jobs[]"]
    proc = answer(cmd)
    if proc.returncode != 0 and JOBS_UNREADABLE.search(proc.stderr):
        return None
    found = []
    for line in checked(cmd, proc).splitlines():
        if not line.strip():
            continue
        j = json.loads(line)
        if not isinstance(j, dict) or not isinstance(j.get("name"), str) or not isinstance(j.get("status"), str):
            raise WatchRefused(f"{shown_command(cmd)} listed a job without a name and a status: {line}")
        started = j.get("started_at")
        conclusion, head = j.get("conclusion"), j.get("head_sha")
        found.append(
            Job(
                j["name"],
                j["status"],
                parse_time(started) if isinstance(started, str) else None,
                conclusion if isinstance(conclusion, str) else "",
                head if isinstance(head, str) else "",
            )
        )
    return found


NO_RELEASE = "(HTTP 404)"  # gh api's error line ends so for a tag with no GitHub release


def release_exists(answer: Answer, checked: Checked, repo: str, tag: str) -> bool:
    """Whether the tag has a published GitHub release, asked of GitHub by the tag (#2393); GitHub's 404 is
    none, and any other failure stops the watch as a failed read does"""
    cmd = ["gh", "api", f"repos/{repo}/releases/tags/{tag}", "--jq", ".tag_name"]
    proc = answer(cmd)
    if proc.returncode != 0 and NO_RELEASE in proc.stderr:
        return False
    return checked(cmd, proc).strip() == tag


def fetch_active(read: Read, repo: str) -> list[ActiveRun]:
    """The repo's newest runs of every workflow; a run still active is among them"""
    fields = "workflowName,status,event,headBranch,createdAt,url,databaseId"
    out = read(["gh", "run", "list", "-R", repo, "-L", "100", "--json", fields])
    return [
        ActiveRun(
            r["workflowName"],
            r["status"],
            r["event"],
            r["headBranch"],
            parse_time(r["createdAt"]),
            r["url"],
            int(r["databaseId"]),
        )
        for r in json.loads(out)
    ]


SYMLINK_MODE = 0o120000  # a tree entry's git mode for a symlink, whose blob text is its target, not the file


class TooMany(WatchRefused):
    """More open issues than one list holds, so a walk over them would leave some out"""


class NoBranch(ShipmillError):
    """The branch a read names isn't on GitHub"""


def postmortem_texts(read: Read, repo: str, branch: str) -> list[str]:
    """Every docs/postmortems/*.md on the default branch, the folder and its files' texts in
    one GraphQL query (#842); none without the folder. A file the query holds no whole text
    of (a symlink, binary, or truncated blob) is read through the contents API, as before. A
    branch GitHub doesn't have stops the watch"""
    owner, _, name = repo.partition("/")
    entries = "entries { name path type mode object { ... on Blob { text isBinary isTruncated } } }"
    query = (
        "query($owner: String!, $name: String!, $ref: String!, $folder: String!) "
        "{ repository(owner: $owner, name: $name) { ref: object(expression: $ref) { oid } "
        f"folder: object(expression: $folder) {{ __typename ... on Tree {{ {entries} }} }} }} }}"
    )
    fields = ["-f", f"owner={owner}", "-f", f"name={name}", "-f", f"ref={branch}"]
    cmd = ["gh", "api", "graphql", "-f", f"query={query}", *fields, "-f", f"folder={branch}:{POSTMORTEMS}"]
    found = json.loads(read(cmd))["data"]["repository"]
    if found["ref"] is None:
        raise NoBranch(f"gh api {POSTMORTEMS}: no branch {branch} on {repo}")
    folder = found["folder"]
    if folder is None:
        return []
    if folder["__typename"] != "Tree":
        raise WatchRefused(f"{repo}: {POSTMORTEMS} on {branch} is not a folder")
    raw = ["gh", "api", "-X", "GET", "-H", "Accept: application/vnd.github.raw+json"]
    texts = []
    for entry in folder["entries"]:
        if entry["type"] != "blob" or not entry["name"].endswith(".md"):
            continue
        blob = entry["object"] or {}
        whole = entry["mode"] != SYMLINK_MODE and not blob.get("isBinary") and not blob.get("isTruncated")
        if whole and isinstance(blob.get("text"), str):
            texts.append(blob["text"])
        else:
            texts.append(read([*raw, f"repos/{repo}/contents/{entry['path']}", "-f", f"ref={branch}"]))
    return texts


# -- shipmill's questions and releases -------------------------------------------------------


READ_MARKETPLACE = [
    "gh",
    "api",
    "-H",
    "Accept: application/vnd.github.raw+json",
    f"repos/shipmill/shipmill/contents/{MARKETPLACE_FILE}",
]


def latest_release(read: Read) -> str:
    """shipmill's latest release tag: the ref of the marketplace entry on shipmill/shipmill's
    default branch (S-031-2), never `gh release view`: an install can only be updated to what
    the marketplace serves"""
    return marketplace_release(read(READ_MARKETPLACE))


def direction_found(read: Read, repo: str) -> list[dict[str, Any]]:
    """The issues labelled shipmill-direction, open and closed, through the REST API, which
    gives each author's association (gh issue list doesn't), every page: one read"""
    path = f"repos/{repo}/issues?labels={label_registry.DIRECTION}&state=all&per_page=100"
    out = read(["gh", "api", "--paginate", path, "--jq", ".[]"])
    return [json.loads(line) for line in out.splitlines() if line]


def direction_prs(read: Read, repo: str) -> list[dict[str, Any]]:
    """The pull requests from shipmill/direction, open, closed, and merged"""
    cmd = ["gh", "pr", "list", "-R", repo, "--head", DIRECTION_BRANCH, "--state", "all"]
    fields = "number,state,isCrossRepository,closedAt"
    found: list[dict[str, Any]] = json.loads(read([*cmd, "--json", fields, "-L", "100"]))
    return found


def direction_reopened(read: Read, repo: str, number: int) -> dt.datetime | None:
    """When the direction issue was last reopened, from its events, every page; None if never"""
    jq = '.[] | select(.event == "reopened") | .created_at'
    out = read(["gh", "api", "--paginate", f"repos/{repo}/issues/{number}/events", "--jq", jq])
    times = [parse_time(line) for line in out.splitlines() if line]
    return max(times) if times else None


def declined_prs(read: Read, repo: str, name: str) -> list[int]:
    """The pull requests from the repo's own upgrade branch that closed without merging. gh's
    closed state lists merged ones too, which GitHub tells apart as MERGED; a fork's branch of
    the same name is anyone's, so it never declines (D-16)"""
    cmd = ["gh", "pr", "list", "-R", repo, "--head", f"{UPGRADE_BRANCH}{name}", "--state", "closed"]
    found = json.loads(read([*cmd, "--json", "number,state,isCrossRepository", "-L", "100"]))
    return declined(found)


# -- the gate's handed subjects --------------------------------------------------------------


SUBJECTS_CHUNK = 50  # subjects one query of their updatedAt reads, as change_check.PAGE


def subject_answer(answer: Answer, checked: Checked, cmd: list[str]) -> str:
    """subject_reads' gh api graphql answer. gh exits 1 on any GraphQL error, and GitHub adds a
    NOT_FOUND error on its alias to the null it answers for a gone subject, which reads changed:
    an answer with only such errors is read; any other failure stops the watch (exit 2)"""
    proc = answer(cmd)
    if proc.returncode != 0 and gone_only(proc.stdout):
        return proc.stdout
    return checked(cmd, proc)


def gone_only(stdout: str) -> bool:
    """A GraphQL answer whose errors are all NOT_FOUND on a subject's alias, `repository.h<N>`"""
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return False
    return whole_reads.gone_only(data, SUBJECT_ALIAS.fullmatch, ("repository",))


def subject_reads(read: Read, repo: str, numbers: Sequence[int]) -> dict[int, Subject]:
    """#2085: each subject's updatedAt, and a pull request's head and check rollup, in one
    GraphQL query per SUBJECTS_CHUNK of them; no query without a number. One GitHub answers
    null for (gone) is left out, so it reads changed, as shipmill's walk reads it"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    pull = "updatedAt headRefOid commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"
    found: dict[int, Subject] = {}
    for start in range(0, len(wanted), SUBJECTS_CHUNK):
        chunk = wanted[start : start + SUBJECTS_CHUNK]
        parts = " ".join(
            f"h{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ updatedAt }} ... on PullRequest {{ {pull} }} }}"
            for n in chunk
        )
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
        data = json.loads(
            read(["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"])
        )
        repository = data.get("data", {}).get("repository") if isinstance(data, dict) else None
        if not isinstance(repository, dict):
            raise WatchRefused(f"gh api graphql printed no repository for {repo}'s handed subjects")
        for n in chunk:
            item = repository.get(f"h{n}")
            if item is None:
                continue
            found[n] = subject_of(repo, n, item)
    return found


def subject_of(repo: str, number: int, item: object) -> Subject:
    """One subject of subject_reads' answer; anything else is refused"""
    where = f"gh api graphql printed {str(item)[:200]} for {repo}#{number}"
    stamp = item.get("updatedAt") if isinstance(item, dict) else None
    updated = moment_of(stamp.replace("Z", "+00:00")) if isinstance(stamp, str) else None
    if not isinstance(item, dict) or updated is None:
        raise WatchRefused(f"{where}, not its updatedAt")
    if "headRefOid" not in item:
        return Subject(updated)
    head, commits = item["headRefOid"], item.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, dict) else None
    if not isinstance(head, str) or not head or not isinstance(nodes, list):
        raise WatchRefused(f"{where}, not a pull request's head and commits")
    commit = nodes[0].get("commit") if nodes and isinstance(nodes[0], dict) else None
    if nodes and (not isinstance(commit, dict) or "statusCheckRollup" not in commit):
        raise WatchRefused(f"{where}, not its head commit's check rollup")
    status = commit["statusCheckRollup"] if isinstance(commit, dict) else None
    if status is not None and (not isinstance(status, dict) or not isinstance(status.get("state"), str)):
        raise WatchRefused(f"{where}, not a check rollup state")
    return Subject(updated, head, None if status is None else status["state"])


# -- comments, pull requests and starts (spec 169, slice 19, part 2) --------------------------

COMMENTS_LAST = 100  # comments a batched read takes of each item; one with more is read whole
# every page of an item's comments through REST, one JSON array a line: its login, association, text,
# databaseId, createdAt, updatedAt (a REST comment's edit time, which a reading binds to) and author type
REST_COMMENT = (
    '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), .id, .created_at, '
    '.updated_at, (.user.type // "User")] | @json'
)
DIRECTION_SEARCH = 'in:title "Direction:"'  # spec 110's proposals, which the retro's step 4 opens


def graphql(read: Read, repo: str, parts: str) -> dict[str, Any]:
    """The repository node one query of parts reads"""
    owner, _, name = repo.partition("/")
    query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"
    cmd = ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]
    found: dict[str, Any] = json.loads(read(cmd))["data"]["repository"]
    return found


def rest_comments(out: str, bot_login: str | None) -> list[Comment]:
    """REST_COMMENT's lines as comments, oldest first, each with the reading bound to it
    (comment_tuples over them as GraphQL's nodes; a comment updated since it was posted reads as
    edited then); a line that is no comment raises ValueError"""
    nodes = []
    for line in out.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("gh's answer isn't JSON") from None
        if not isinstance(row, list) or len(row) != 7:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        name, association, body, number, created, updated, kind = row
        texts = (name, association, body, created, updated, kind)
        if not all(isinstance(t, str) for t in texts) or type(number) is not int:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        author = None if name == GHOST else {"login": name.removesuffix("[bot]"), "__typename": kind}
        nodes.append(
            {
                "author": author,
                "authorAssociation": association,
                "body": body,
                "databaseId": number,
                "createdAt": created,
                "lastEditedAt": None if updated == created else updated,
            }
        )
    return comment_tuples({"comments": {"nodes": nodes}}, bot_login)


def pr_comments(read: Read, repo: str, number: int, bot_login: str | None) -> list[Comment]:
    """A pull request's conversation comments, every page, through the REST API (a Bot's
    login carries "[bot]" there, as --bot-login does), each with its time and the reading bound
    to it (item_rules.comment_tuples)"""
    out = read(["gh", "api", "--paginate", f"repos/{repo}/issues/{number}/comments", "--jq", REST_COMMENT])
    try:
        return rest_comments(out, bot_login)
    except ValueError as error:
        raise WatchRefused(f"{repo}#{number}'s comments can't be read: {error}") from None


def batched_comments(read: Read, repo: str, numbers: Sequence[int], bot_login: str | None) -> dict[int, list[Comment]]:
    """Each issue's or pull request's conversation comments, oldest first, in one GraphQL
    query per COMMENTS_CHUNK items (spec 046): the last COMMENTS_LAST of each, and one with
    more read whole with pr_comments. No query without a number"""
    wanted = sorted(set(numbers))
    found: dict[int, list[Comment]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        found.update(comments_chunk(read, repo, wanted[start : start + COMMENTS_CHUNK], bot_login))
    return found


def comments_chunk(read: Read, repo: str, wanted: list[int], bot_login: str | None) -> dict[int, list[Comment]]:
    """batched_comments' one query, for at most COMMENTS_CHUNK items"""
    nodes = "nodes { author { __typename login } authorAssociation body createdAt databaseId lastEditedAt }"
    fields = f"comments(last: {COMMENTS_LAST}) {{ pageInfo {{ hasPreviousPage }} {nodes} }}"
    parts = " ".join(
        f"n{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ {fields} }} ... on PullRequest {{ {fields} }} }}"
        for n in wanted
    )
    items = graphql(read, repo, parts)
    found: dict[int, list[Comment]] = {}
    for n in wanted:
        item = items[f"n{n}"]
        if item is None:
            raise WatchRefused(f"{repo}#{n} is neither an issue nor a pull request")
        comments = item["comments"]
        if comments["pageInfo"]["hasPreviousPage"]:
            found[n] = pr_comments(read, repo, n, bot_login)
            continue
        read_nodes = [{**c, "body": c["body"] or ""} for c in comments["nodes"]]
        found[n] = comment_tuples({"comments": {"nodes": read_nodes}}, bot_login)
    return found


def listed_prs(read: Read, repo: str, bot_login: str | None, trusted_only: bool) -> list[dict[str, Any]]:
    """The open pull requests as gh pr list prints PR_FIELDS, each with what it depends on as
    --known holds it (S-160-23): its reading's depends= and its waits-on pairs, with trusted_only
    a trusted author's pair alone, read by triage's pull_depends from one GraphQL query per
    COMMENTS_CHUNK of them, as owner/repo#N; no query without one. As many as PULL_LIMIT may be
    a list gh cut, so it is refused (#3486)"""
    cmd = ["gh", "pr", "list", "-R", repo, "--json", PR_FIELDS, "-L", str(PULL_LIMIT)]
    prs: list[dict[str, Any]] = json.loads(read(cmd))
    if len(prs) >= PULL_LIMIT:
        raise WatchRefused(f"{repo} has {PULL_LIMIT}+ open pull requests")
    owner, _, name = repo.partition("/")
    wanted = sorted({int(pr["number"]) for pr in prs})
    depends: dict[int, list[str]] = {}
    for start in range(0, len(wanted), COMMENTS_CHUNK):
        chunk = wanted[start : start + COMMENTS_CHUNK]
        nodes = graphql(read, repo, " ".join(f"n{n}: pullRequest(number: {n}) {{ {PULL_DEPENDS} }}" for n in chunk))
        for n in chunk:
            node = nodes[f"n{n}"]
            if node is None:
                raise WatchRefused(f"{repo}#{n} is no pull request GitHub's GraphQL reads")
            complete_thread(node, (owner, name), gh_thread_read(read))  # #2960: its older comments
            depends[n] = [f"{o}/{r}#{k}" for o, r, k in pull_depends(node, (owner, name), bot_login, trusted_only)]
    return [{**pr, "depends": depends[int(pr["number"])]} for pr in prs]


def decided_prs_command(repo: str, now: dt.datetime) -> list[str]:
    """gh's list of the closed and merged pull requests labelled decided and updated in the triage read's
    veto window (a veto comment updates one): gh's closed state lists merged ones too"""
    since = (now - VETO_WINDOW).astimezone(dt.UTC).strftime("%Y-%m-%d")
    cmd = ["gh", "pr", "list", "-R", repo, "--state", "closed", "--label", DECIDED_LABEL]
    return [*cmd, "--search", f"updated:>={since}", "--json", "number,isCrossRepository", "-L", str(ISSUE_LIMIT)]


def decided_prs(read: Read, repo: str, now: dt.datetime) -> list[dict[str, Any]]:
    """The pull requests decided_prs_command lists; as many as its limit is refused"""
    found: list[dict[str, Any]] = json.loads(read(decided_prs_command(repo, now)))
    if len(found) >= ISSUE_LIMIT:
        raise WatchRefused(f"{repo} has {ISSUE_LIMIT}+ closed pull requests labelled {DECIDED_LABEL}")
    return found


def held_on_states(answer: Answer, refs: set[Ref]) -> dict[Ref, str]:
    """Each held-on item's state, as the triage read reads it: UNKNOWN for one GitHub gives no node for, as
    for each of them after a failed query, so a rule reads it as still open"""
    if not refs:
        return {}
    ordered = sorted(refs)
    said = answer(["gh", "api", "graphql", "-f", f"query={states_query(ordered, frozenset())}"]).stdout
    return read_states(json.loads(said or "{}").get("data") or {}, ordered)[0]


def proposed_titles(read: Read, repo: str, bot_login: str | None) -> frozenset[str]:
    """S-110-7: the titles (title_key's) of the Direction issues that count as proposed, from
    one search of the repo's issues titled Direction:, open or closed: an open one, or one
    closed as not planned (a decline, D-10), as `script retro dedupe` reads DUPLICATE and DECLINED,
    opened by an OWNER, MEMBER, or COLLABORATOR or by the --bot-login (D-16). One by anyone
    else, or closed as completed, counts for nothing"""
    query = f"repo:{repo} is:issue {DIRECTION_SEARCH}"
    jq = ".items[] | {title, state, state_reason, author_association, login: .user.login}"
    cmd = ["gh", "api", "-X", "GET", "search/issues", "-f", f"q={query}", "-f", "per_page=100", "--paginate"]
    found: set[str] = set()
    for line in read([*cmd, "--jq", jq]).splitlines():
        try:
            issue = json.loads(line)
        except json.JSONDecodeError as exc:
            raise WatchRefused(f"gh api search/issues printed {line[:200]!r}, not JSON: {exc}") from None
        if not isinstance(issue, dict) or not isinstance(issue.get("title"), str):
            raise WatchRefused(f"gh api search/issues printed {line[:200]!r}, not an issue")
        login = issue.get("login")
        ours = by_bot(login if isinstance(login, str) else None, bot_login)
        if not (ours or trusted_row(issue.get("author_association"), login)):
            continue
        if issue.get("state") == "open" or issue.get("state_reason") == "not_planned":
            found.add(title_key(issue["title"]))
    return frozenset(found)


def upgrade_untrusted(read: Read, repo: str, numbers: Sequence[int], bot_login: str | None) -> frozenset[int]:
    """#2494: the upgrade issues among numbers whose opener --trusted-only doesn't trust, by the triage
    read's own rule (issue_origin.origin: a trusted person, the --bot-login, or the release workflow's
    upgrade issue), from one GraphQL read of their openers, so the sweep makes no triage read to
    learn it. No query without a number"""
    wanted = sorted(set(numbers))
    if not wanted:
        return frozenset()
    fields = "authorAssociation author { __typename login } body labels(first: 100) { nodes { name } }"
    issues = graphql(read, repo, " ".join(f"n{n}: issue(number: {n}) {{ {fields} }}" for n in wanted))
    found = set()
    for n in wanted:
        issue = issues[f"n{n}"]
        if issue is None:
            raise WatchRefused(f"{repo}#{n} is no issue")
        if not written_node(issue, bot_login).any_session:
            found.add(n)
    return frozenset(found)


def open_starts(read: Read, repo: str) -> list[str]:
    """Tier 4's chain starts (spec 086): the repo's open issues, as owner/repo#N, from one gh
    issue list of their numbers; tier 4's triage read holds only the items asked or decided"""
    cmd = ["gh", "issue", "list", "-R", repo, "--state", "open", "-L", str(ISSUE_LIMIT), "--json", "number"]
    found = json.loads(read(cmd))
    if len(found) >= ISSUE_LIMIT:
        raise TooMany(f"{repo} has {ISSUE_LIMIT}+ open issues")
    return [f"{repo}#{n}" for n in sorted({int(i["number"]) for i in found})]


def adding_pulls(read: Read, repo: str, sha: str) -> list[int]:
    """The merged pull requests GitHub associates with the commit that added a spec: one REST
    read, made only for an approved spec nobody split whose file no open issue links"""
    found = json.loads(read(["gh", "api", f"repos/{repo}/commits/{sha}/pulls"]))
    if not isinstance(found, list) or not all(isinstance(p, dict) and isinstance(p.get("number"), int) for p in found):
        raise WatchRefused(f"gh api repos/{repo}/commits/{sha}/pulls printed no list of pull requests")
    return sorted(int(p["number"]) for p in found if p.get("merged_at"))
