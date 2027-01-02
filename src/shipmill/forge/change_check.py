"""The change check's reads of GitHub (spec 046, D-58), lifted from `walk.py` (spec 173, slice 11).

One GraphQL query and one read of each watched workflow's newest runs say whether anything changed since the
last walk (`check`). Beside them stand the subjects' `updatedAt` (`issue_updates`, spec 061) and the items
their `waits-on` pairs name (`waits`, `waited_items`, specs 089 and 092). `ChangeReads` makes them with the
runners its caller gives; each answer is checked, and one the gate can't read fails the tick"""

import datetime as dt
import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import (
    BASE_GREEN,
    BASE_READ,
    FAILS_CI,
    LANDS,
    WAITS_ON_CI,
    Changes,
    Marker,
    Mergeable,
    Pull,
)
from shipmill.domain.gate.gate_records import LANDED, Flight, Head, Landed, WaitedItem
from shipmill.domain.grammar import AUTHOR, LOGIN, WAITED_NAME, zoned
from shipmill.domain.items.command_marks import waits_on as wait_said
from shipmill.domain.items.label import HUMAN, NEEDS_DECISION, ROLE, Labels
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.forge.graphql_pages import advance
from shipmill.forge.held_merges import last_held_merge
from shipmill.forge.item_facts import AUTHOR as AUTHOR_FIELDS
from shipmill.forge.item_facts import (
    COMMENT,
    PULL_DEPENDS,
    THREAD_WINDOW,
    WINDOW_INFO,
    complete_thread,
    pull_depends,
)
from shipmill.forge.item_list import GraphQL

RestRead = Callable[[str], Any]  # a gh api path -> its JSON
PAGE = 100  # issue_updates' subjects per aliased query (S-061-7)
# #1458: the change check's page of open issues, pull requests, and incidents; GitHub charges a
# query by its worst-case requests (its nested connections times their pages), so a page of 100
# cost 6 points a tick and a page of 20 costs 1
CHANGE_PAGE = 20
GOOD = frozenset({"success", "skipped", "neutral"})  # the conclusions of a run that failed nothing
RUNS = 10  # the newest runs of each watched workflow the change check reads
SEQUENTIAL = 2  # at most this many watched workflows are read one after the other
WAIT_COMMENTS = 50  # the newest comments of a subject read for its marker
LABELS = "labels(first: 50) { nodes { name } }"
# the newest labels taken off a pull request: when its needs-decision question was answered (#1447)
UNLABELLED = (
    "unlabelled: timelineItems(itemTypes: [UNLABELED_EVENT], last: 20) "
    "{ nodes { ... on UnlabeledEvent { createdAt label { name } } } }"
)
ASSIGNEES = "assignees(first: 10) { nodes { login } }"  # GitHub allows 10 per item
# #4033: what the triage rules read who holds an incident from (issue_origin.origin and the question rule): its
# author's type and association, its body and its newest comments, with where older ones start (complete_thread)
INCIDENT_FACTS = (
    f"{AUTHOR_FIELDS} body lastEditedAt comments(last: {THREAD_WINDOW}) {{ {WINDOW_INFO} nodes {{ {COMMENT} }} }}"
)
CONNECTIONS = {
    "updated": (
        "issues(states: OPEN, first: {page}{after}, filterBy: {{since: $since}})",
        f"number updatedAt {LABELS}",
    ),
    "pulls": (
        "pullRequests(states: OPEN, first: {page}{after}, orderBy: {{field: CREATED_AT, direction: DESC}})",
        f"number updatedAt isDraft isCrossRepository mergeable headRefOid headRefName baseRefName {LABELS} {ASSIGNEES}"
        f" {UNLABELLED}"
        f" {PULL_DEPENDS}"
        " commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }",
    ),
    "incidents": (
        "issues(states: OPEN, labels: [$label], first: {page}{after})",
        f"number title createdAt {INCIDENT_FACTS} {LABELS}"
        " closedByPullRequestsReferences(first: 20) { nodes { number } }",
    ),
    # S-092-19: the issues closed, or touched while closed, since the cursor, so a blocker's close
    # wakes an open issue whose kept tier 6 reading links it, though the open issue isn't updated
    "closed": ("issues(states: CLOSED, first: {page}{after}, filterBy: {{since: $since}})", "number"),
}
# the default branch's last LANDED commits, each with the pull request it came in by (spec 048)
HISTORY = (
    f"... on Commit {{ history(first: {LANDED}) {{ nodes {{ associatedPullRequests(first: 1)"
    " { nodes { number title mergedAt } } } } }"
)
# spec 079: the default head's check rollup, so a check finishing there is a change the gate sees
BASE_ROLLUP = "... on Commit { statusCheckRollup { state } }"
VARIABLES = {"owner": "String!", "name": "String!", "since": "DateTime!", "label": "String!"}


def connection(name: str, after: str | None) -> str:
    head, nodes = CONNECTIONS[name]
    cursor = "" if after is None else f", after: {json.dumps(after)}"
    page = head.format(page=CHANGE_PAGE, after=cursor)
    return f"{name}: {page} {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {nodes} }} }}"


def change_query(names: Sequence[str], after: Mapping[str, str] | None = None, first: bool = True) -> str:
    """The change check's one query (S-046-3): the default branch with its head's check rollup
    (S-079-7) and its last LANDED commits' merged pull requests (S-048-21), the newest release,
    and the connections; a later page asks only for the connections that have more"""
    pages = " ".join(connection(n, None if after is None else after.get(n)) for n in names)
    target = f"target {{ oid {BASE_ROLLUP} {HISTORY} }}"
    head = f"defaultBranchRef {{ name {target} }} latestRelease {{ tagName }} " if first else ""
    declared = ", ".join(f"${v}: {VARIABLES[v]}" for v in query_variables(names))
    return f"query({declared}) {{ repository(owner: $owner, name: $name) {{ {head}{pages} }} }}"


def query_variables(names: Sequence[str]) -> tuple[str, ...]:
    """The variables a query over these connections uses: GitHub refuses one declared and
    unused, so a later page with no updated issues or incidents declares neither"""
    used = {"since"} if {"updated", "closed"} & set(names) else set()
    used |= {"label"} if "incidents" in names else set()
    return ("owner", "name", *(v for v in ("since", "label") if v in used))


def check(
    repo: str,
    since: dt.datetime | None,
    label: str,
    workflows: Sequence[str],
    graphql: GraphQL,
    rest: RestRead,
    now: dt.datetime,
    bot_login: str | None = None,
    trusted_only: bool = False,
) -> Changes:
    """The change check: one GraphQL query, paged only past CHANGE_PAGE open issues, pull requests, or
    incidents, and one read of each watched workflow's newest runs. Without a cursor, every item is new
    and none is read as updated: the tick walks anyway. Each open pull request's dependencies are read
    from its body and comments as the --bot-login reads them, with trusted_only a trusted
    author's waits-on pair alone (pull_depends, S-160-23). Each open incident comes with its author, body and
    whole thread, fields of the same query, so the tier reads who holds it from them (#4033)"""
    owner, _, name = repo.partition("/")
    stamp = (now if since is None else since).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"owner": owner, "name": name, "since": stamp, "label": label}
    names = tuple(CONNECTIONS)
    data = repository(graphql(change_query(names), variables), "the change check")
    nodes = {n: list(nodes_of(data, n)) for n in names}
    more = {n: data[n]["pageInfo"] for n in names}
    seen: dict[str, set[str]] = {n: set() for n in names}  # #3496: a cursor that doesn't move on is refused
    while pending := {n: advance(p["endCursor"], seen[n], n) for n, p in more.items() if p["hasNextPage"]}:
        wanted = {k: variables[k] for k in query_variables(tuple(pending))}
        page = repository(graphql(change_query(tuple(pending), pending, first=False), wanted), "a page")
        for n in pending:
            nodes[n] += nodes_of(page, n)
        more = {n: page[n]["pageInfo"] for n in pending}
    # #2960: a long thread's older comments, its readings comment among them; #4033: an incident's too, where its
    # question or its answer may sit
    for item in (*nodes["pulls"], *nodes["incidents"]):
        complete_thread(item, (owner, name), graphql)
    runs = watched_runs(repo, workflows, rest)
    return changes_of(data, nodes, runs, since, (owner, name), bot_login, trusted_only)


def watched_runs(repo: str, workflows: Sequence[str], rest: RestRead) -> list[dict[str, Any]]:
    """Each watched workflow's newest RUNS runs, one read of its own runs each (S-046-3), so a
    burst of other workflows' runs never hides them; more than two are read concurrently. A
    failed read, such as a workflow file GitHub doesn't know, fails the check"""

    def read(workflow: str) -> list[dict[str, Any]]:
        return workflow_runs(rest(f"repos/{repo}/actions/workflows/{workflow}/runs?per_page={RUNS}"), (workflow,))

    if len(workflows) <= SEQUENTIAL:
        answers = [read(w) for w in workflows]
    else:
        with ThreadPoolExecutor(max_workers=len(workflows)) as pool:
            answers = list(pool.map(read, workflows))
    return [run for answer in answers for run in answer]


def workflow_runs(answer: Any, workflows: Sequence[str]) -> list[dict[str, Any]]:
    """The newest runs of the watched workflows, as watch_state.py --known reads them"""
    if not isinstance(answer, dict) or not isinstance(answer.get("workflow_runs"), list):
        raise ShipmillError(f"gh api .../runs printed no workflow_runs: {str(answer)[:300]}")
    runs = []
    for run in answer["workflow_runs"]:
        workflow = Path(str(run["path"]).split("@", 1)[0]).name
        if workflow in workflows:
            runs.append(
                {
                    "workflow": workflow,
                    "id": int(run["id"]),
                    "status": str(run["status"]),
                    "conclusion": run["conclusion"],
                    "createdAt": str(run["created_at"]),
                    "url": str(run["html_url"]),
                }
            )
    return runs


def run_state(runs: Sequence[Mapping[str, Any]], workflow: str) -> list[object]:
    """What of a workflow's runs makes a change (S-046-2): the newest finished run that isn't
    cancelled, by its id when it failed. A run still going is none, and a success after a
    success is none, so a scheduled operate run every 10 minutes is quiet"""
    mine = sorted((r for r in runs if r["workflow"] == workflow), key=lambda r: r["id"], reverse=True)
    done = [r for r in mine if r["status"] == "completed" and r["conclusion"] != "cancelled"]
    if not done:
        return [workflow, None]
    newest = done[0]
    return [workflow, "ok" if newest["conclusion"] in GOOD else f"{newest['conclusion']} {newest['id']}"]


def repository(answer: dict[str, Any], what: str) -> dict[str, Any]:
    found = answer.get("data", {}).get("repository") if isinstance(answer, dict) else None
    if not isinstance(found, dict):
        raise ShipmillError(f"gh api graphql printed no repository for {what}: {str(answer)[:300]}")
    return found


def nodes_of(data: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    found = data.get(name)
    if not isinstance(found, dict) or not isinstance(found.get("nodes"), list):
        raise ShipmillError(f"gh api graphql printed no {name} connection: {str(found)[:300]}")
    return list(found["nodes"])


def label_names(node: Mapping[str, Any]) -> Labels:
    """A node's labels in the order GitHub listed them (spec 151); what the walk prints or signs
    takes their names sorted, as GitHub spells them"""
    return Labels.of(str(label["name"]) for label in node["labels"]["nodes"])


def assignee_logins(node: Mapping[str, Any]) -> list[str]:
    found = node["assignees"]["nodes"]
    if not all(isinstance(a, dict) and isinstance(a.get("login"), str) and LOGIN.fullmatch(a["login"]) for a in found):
        raise ShipmillError(f"gh api graphql printed #{node['number']}'s assignees as something other than logins")
    return [str(a["login"]) for a in found]


def pr_author(node: Mapping[str, Any]) -> dict[str, object] | None:
    """A pull request's author as gh pr list prints it, which watch_state.py --known reads (D-67,
    #914): an App's login as app/<slug> with is_bot, a person's as their login; null for a
    deleted account. Every open pull request has an author, so its login is read as GitHub
    spells any (AUTHOR, an Enterprise Managed User's with its _shortcode): one the gate can't
    read would fail every tick"""
    author = node["author"]
    if author is None:
        return None
    login = author.get("login") if isinstance(author, dict) else None
    if not isinstance(login, str) or AUTHOR.fullmatch(login) is None:
        raise ShipmillError(f"gh api graphql printed #{node['number']}'s author as something other than a login")
    bot = author.get("__typename") == "Bot"
    return {"login": f"app/{login}" if bot else login, "is_bot": bot}


def person_item(node: Mapping[str, Any]) -> bool:
    """#853: a pull request that is a person's item, as triage_state.py reads an issue: labelled
    human or role:<name>, compared case-insensitively"""
    labels = label_names(node)
    return HUMAN in labels or bool(labels.prefixed(ROLE))


def rollup(node: Mapping[str, Any]) -> str | None:
    commits = node["commits"]["nodes"]
    status = commits[0]["commit"]["statusCheckRollup"] if commits else None
    return None if status is None else str(status["state"])


def base_rollup(default: Mapping[str, Any]) -> str | None:
    """The default head's check rollup state (S-079-7), None for a head with no checks; an
    answer without the field is one the gate can't read, never a green head"""
    target = default["target"]
    if not isinstance(target, dict) or "statusCheckRollup" not in target:
        raise ShipmillError(f"gh api graphql printed no check rollup for the default head: {str(default)[:300]}")
    status = target["statusCheckRollup"]
    if status is None:
        return None
    if not isinstance(status, dict) or not isinstance(status.get("state"), str):
        raise ShipmillError(f"gh api graphql printed the default head's check rollup as {str(status)[:200]}")
    return str(status["state"])


def conflicts(node: Mapping[str, Any]) -> bool:
    """#2131: whether a pull request conflicts with its base, by its mergeable state; one the
    gate can't read fails the check, as an unknown rollup does"""
    state = node.get("mergeable")
    if state not in frozenset(Mergeable):
        raise ShipmillError(f"gh api graphql printed mergeable state {state!r} for #{node['number']}")
    return bool(state == Mergeable.CONFLICTING)


def answered_at(node: Mapping[str, Any]) -> dt.datetime | None:
    """#1447: when needs-decision last came off a pull request, among its newest unlabelled
    events; None when none took it off, or from an answer without the key (a source that asks
    for none)"""
    if "unlabelled" not in node:
        return None
    what = f"#{node['number']}'s unlabelled event's createdAt"
    # a deleted label's event answers a null label
    events = [e for e in node["unlabelled"]["nodes"] if (e["label"] or {}).get("name") == NEEDS_DECISION]
    return max((zoned(e["createdAt"], what) for e in events), default=None)


def head_branch(node: Mapping[str, Any]) -> str | None:
    """Spec 130: a pull request's head branch, its headRefName; None from an answer without the
    key (a source that asks for none), and a value that is no string fails the check"""
    if "headRefName" not in node:
        return None
    name = node["headRefName"]
    if not isinstance(name, str) or not name:
        raise ShipmillError(f"gh api graphql printed headRefName {str(name)[:100]!r} for #{node['number']}")
    return name


def changes_of(
    data: Mapping[str, Any],
    nodes: Mapping[str, list[dict[str, Any]]],
    runs: list[dict[str, Any]],
    since: dt.datetime | None,
    repo: tuple[str, str],
    bot_login: str | None = None,
    trusted_only: bool = False,
) -> Changes:
    default = data["defaultBranchRef"]
    release = data["latestRelease"]
    tag = None if release is None else str(release["tagName"])
    pulls = sorted(nodes["pulls"], key=lambda p: int(p["number"]))
    incidents = sorted(nodes["incidents"], key=lambda i: int(i["number"]))
    workflows = sorted({str(r["workflow"]) for r in runs})
    base = base_rollup(default)
    signed: dict[str, object] = {
        "head": default["target"]["oid"],
        "tag": tag,
        "pulls": [
            [
                p["number"],
                p["headRefOid"],
                p["isDraft"],
                rollup(p),
                sorted(label_names(p).names),
                p["isCrossRepository"],
            ]
            for p in pulls
        ],
        "incidents": [i["number"] for i in incidents],
        "runs": [run_state(runs, w) for w in workflows],
    }
    # S-079-7: the default head's rollup, so a check failing on an unchanged head is a change; a
    # green head, or one with no checks, signs nothing, so a cursor written before still matches it
    if base not in BASE_GREEN:
        signed["base"] = base
    signature = hashlib.sha256(json.dumps(signed, sort_keys=True).encode()).hexdigest()[:16]
    updated = list(nodes["updated"])
    if since is not None:
        updated += [p for p in pulls if dt.datetime.fromisoformat(p["updatedAt"]) >= since]
    else:
        updated = []
    asked = any(NEEDS_DECISION in label_names(n) for n in updated)
    known = {
        "default_branch": str(default["name"]),
        "held": False,  # the gate walks only without a hold (D-15)
        "prs": [
            {
                "number": p["number"],
                "isDraft": p["isDraft"],
                "isCrossRepository": p["isCrossRepository"],
                "labels": [{"name": n} for n in sorted(label_names(p).names)],
                "headRefOid": p["headRefOid"],
                "assignees": [{"login": login} for login in assignee_logins(p)],
                "author": pr_author(p),
                # S-160-23: what it depends on, its reading's depends= and its waits-on pairs
                "depends": [str(ItemRef(f"{o}/{n}", k)) for o, n, k in pull_depends(p, repo, bot_login, trusted_only)],
                # #4035: its branches, whether it is stacked on another open one, as the query read them
                **{key: str(p[key]) for key in ("baseRefName", "headRefName") if isinstance(p.get(key), str)},
            }
            for p in pulls
        ],
        "incidents": [
            {
                "number": i["number"],
                "title": i["title"],
                "createdAt": i["createdAt"],
                "author": (i["author"] or {}).get("login", "ghost"),
                "labels": sorted(label_names(i).names),
                "closing_prs": [c["number"] for c in i["closedByPullRequestsReferences"]["nodes"]],
                "node": i,  # #4033: who wrote it, its body and its thread, which the triage rules read
            }
            for i in incidents
        ],
        "runs": [{k: r[k] for k in ("workflow", "status", "conclusion", "createdAt", "url")} for r in runs],
        # spec 079: tier 2 reads base_red.py when the head's rollup fails; the tick adds the last reading
        BASE_READ: base in FAILS_CI,
    }
    numbers = tuple(sorted({int(n["number"]) for n in updated}))
    # S-117-16: each updated item's updatedAt, an issue's read beside its number and labels
    stamps = {int(n["number"]): zoned(n.get("updatedAt"), f"#{n['number']}'s updatedAt") for n in updated}
    opened = {
        int(p["number"]): Pull(
            Head(str(p["headRefOid"]), rollup(p)),
            zoned(p["updatedAt"], "updatedAt"),
            NEEDS_DECISION in label_names(p),
            conflicts(p),  # D-168: a conflicting pull request is never read idle
            head_branch(p),  # spec 130: the branch a stack on it branches from
            p["isCrossRepository"] is True,  # spec 130: a fork's head is never a stack's base
            answered_at(p),  # #1447: a question asked and answered while its session ran
        )
        for p in pulls
    }
    flight = flight_of(pulls, default)
    closed = () if since is None else tuple(sorted({int(n["number"]) for n in nodes["closed"]}))
    return Changes(signature, numbers, asked, tag, known, flight=flight, pulls=opened, stamps=stamps, closed=closed)


def flight_of(pulls: Sequence[Mapping[str, Any]], default: Mapping[str, Any]) -> Flight:
    """The work in flight, from what the change check read and nothing more (S-048-22, D-58):
    the open pull requests a session can land, by their head's rollup, a person's with whom it
    waits on (#853), the drafts (#914), those labelled needs-decision, then those that conflict
    with the default branch (#2131), and the last landed one. A pull request goes in the first
    group that applies. It is kept out of the signature: the commits move only with the default
    head, already in it, and a conflict moves with a head or the default head"""
    ci: list[int] = []
    landing: list[int] = []
    failing: list[int] = []
    people: list[tuple[int, tuple[str, ...]]] = []
    drafts: list[int] = []
    decision: list[int] = []
    conflicting: list[int] = []
    for p in pulls:
        if p["isCrossRepository"]:
            continue
        conflict = conflicts(p)
        if p["isDraft"]:
            drafts.append(int(p["number"]))
            continue
        if person_item(p) and (logins := assignee_logins(p)):
            people.append((int(p["number"]), tuple(logins)))  # #853: it waits on them, as watch_state.py reads it
            continue
        if NEEDS_DECISION in label_names(p):
            decision.append(int(p["number"]))  # #2131: it waits on an answer, not to land
            continue
        if conflict:
            conflicting.append(int(p["number"]))  # #2131: GitHub runs no checks on its head until it is rebased
            continue
        state = rollup(p)
        if state in WAITS_ON_CI:
            ci.append(int(p["number"]))
        elif state in LANDS:
            landing.append(int(p["number"]))
        elif state in FAILS_CI:
            failing.append(int(p["number"]))
        else:
            raise ShipmillError(f"gh api graphql printed check rollup {state!r} for #{p['number']}")
    return Flight(
        tuple(ci),
        tuple(landing),
        tuple(failing),
        last_landed(default),
        tuple(people),
        tuple(drafts),
        tuple(decision),
        tuple(conflicting),
        str(default["name"]),
    )


def last_landed(default: Mapping[str, Any]) -> Landed | None:
    """The newest mergedAt among the merged pull requests of the default branch's last LANDED
    commits (S-048-21); None when none of them came in by one"""
    history = default["target"].get("history")
    if not isinstance(history, dict) or not isinstance(history.get("nodes"), list):
        raise ShipmillError(f"gh api graphql printed no history for the default branch: {str(default)[:300]}")
    merged = []
    for commit in history["nodes"]:
        try:
            for pr in commit["associatedPullRequests"]["nodes"]:
                if pr["mergedAt"] is not None:
                    merged.append(Landed(int(pr["number"]), zoned(pr["mergedAt"], "mergedAt"), pr.get("title")))
        except (KeyError, TypeError, ValueError) as exc:
            raise ShipmillError(
                f"gh api graphql printed {str(commit)[:300]} for a commit of the default branch"
            ) from exc
    return max(merged, key=lambda found: found.at, default=None)


def issue_query(numbers: Sequence[int]) -> str:
    """One query for these subjects' updatedAt (spec 061), aliased once per number; a pull
    request no longer open (a vetoed one) answers as one"""
    aliases = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ updatedAt }} ... on PullRequest {{ updatedAt }} }}"
        for n in numbers
    )
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {aliases} }} }}"


def issue_updates(repo: str, numbers: Iterable[int], graphql: GraphQL) -> dict[int, dt.datetime]:
    """Each subject's updatedAt on GitHub, in one GraphQL query per PAGE of them (S-061-7); none
    for no number. One GitHub answers null for (gone) is left out: it reads as changed"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, dt.datetime] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        data = repository(graphql(issue_query(chunk), {"owner": owner, "name": name}), "the subjects' updatedAt")
        for n in chunk:
            node = data.get(f"i{n}")
            if node is None:
                continue
            if not isinstance(node, dict) or "updatedAt" not in node:
                raise ShipmillError(f"gh api graphql printed {str(node)[:200]} for #{n}, not its updatedAt")
            found[n] = zoned(node["updatedAt"], f"#{n}'s updatedAt")
    return found


def waits_query(numbers: Sequence[int]) -> str:
    """One query for these subjects' newest comments, with their authors (spec 089), and where
    older ones start, which waits_on pages back (#3041)"""
    comments = f"comments(last: {WAIT_COMMENTS}) {{ {WINDOW_INFO} nodes {{ author {{ __typename login }} body }} }}"
    aliases = " ".join(
        f"i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ {comments} }} ... on PullRequest {{ {comments} }} }}"
        for n in numbers
    )
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {aliases} }} }}"


def by_bot(author: object, bot: str) -> bool:
    """A comment's GraphQL author is the --bot-login: an App's login as GraphQL spells it, without
    the [bot] its REST login carries, or the login itself"""
    if not isinstance(author, dict) or not isinstance(author.get("login"), str):
        return False
    login = author["login"]
    return login == bot or (author.get("__typename") == "Bot" and f"{login}[bot]" == bot)


def waits_on(repo: str, numbers: Iterable[int], bot: str, graphql: GraphQL) -> dict[int, ItemRef]:
    """Spec 089 (S-089-12): each subject's newest comment by the bot that a waits-on pair opens,
    and the item it names; a subject without one is left out, a pair by anyone else counts for
    nothing, and a legacy marker is unread (D-199). One query per PAGE of subjects"""
    owner, _, name = repo.partition("/")
    wanted = sorted(set(numbers))
    found: dict[int, ItemRef] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        data = repository(graphql(waits_query(chunk), {"owner": owner, "name": name}), "the subjects' comments")
        for n in chunk:
            node = data.get(f"i{n}")
            if node is None:
                continue
            newest = newest_wait(nodes_of(node, "comments"), n, repo, bot)
            if newest is None:
                # #3041: a long thread's older comments, where the newest waits-on pair may sit; the
                # comments come oldest first, so a pair in the newest window is the newest (#3110)
                complete_thread({"number": n, "comments": node["comments"]}, (owner, name), graphql)
                newest = newest_wait(nodes_of(node, "comments"), n, repo, bot)
            if newest is not None:
                found[n] = newest
    return found


def newest_wait(comments: Sequence[object], number: int, repo: str, bot: str) -> ItemRef | None:
    """The item the newest of these comments (oldest first) by the bot that a waits-on pair opens
    names, None when none does"""
    for comment in reversed(comments):
        if not isinstance(comment, dict) or not isinstance(comment.get("body"), str):
            raise ShipmillError(f"gh api graphql printed a comment on #{number} without a body: {str(comment)[:200]}")
        wait = wait_said(comment["body"], repo)
        # a repo outside WAITED_NAME is never spliced into waited_query
        if wait is None or WAITED_NAME.fullmatch(wait.item.repo) is None:
            continue
        if by_bot(comment.get("author"), bot):
            return wait.item
    return None


def waited_query(items: Sequence[ItemRef]) -> str:
    """One query for these items' updatedAt, each in its own repo, read by its URL: GitHub answers
    a resource() it can't resolve (gone, or a repo the token can't read) with null alone, where a
    repository() or issueOrPullRequest() it can't resolve adds a NOT_FOUND error, on which gh api
    graphql exits 1 and the tick would fail on every walk while the marker stands. A URL's owner
    reads only as GitHub spells it: a marker naming it in another case wakes nothing. Each item's
    closed too, which spec 092 reads, and its closedAt, which spec 137 reads (S-137-6): GitHub
    answers a pull request's /issues/ URL as the Issue, whose closedAt is the merge's or close's"""
    updated = "... on Issue { updatedAt closed closedAt } ... on PullRequest { updatedAt closed closedAt }"
    aliases = " ".join(
        f'w{i}: resource(url: "https://github.com/{w.repo}/issues/{w.number}") {{ {updated} }}'
        for i, w in enumerate(items)
    )
    return f"query {{ {aliases} }}"


def waited_items(items: Iterable[ItemRef], graphql: GraphQL) -> dict[ItemRef, WaitedItem]:
    """The updatedAt, closed and closedAt of the items markers and open pull requests' dependencies
    name (S-160-23), one query per PAGE of them; an item GitHub answers null for (gone, or a repo the
    token can't read) is left out: nothing woke. A closed one without its closedAt is refused"""
    wanted = sorted(set(items), key=lambda w: (w.repo, w.number))
    found: dict[ItemRef, WaitedItem] = {}
    for start in range(0, len(wanted), PAGE):
        chunk = wanted[start : start + PAGE]
        answer = graphql(waited_query(chunk), {})
        data = answer.get("data") if isinstance(answer, dict) else None
        if not isinstance(data, dict):
            raise ShipmillError(f"gh api graphql printed no data for the items subjects wait on: {str(answer)[:300]}")
        for i, w in enumerate(chunk):
            node = data.get(f"w{i}")
            if node is None:
                continue
            if not isinstance(node, dict) or "updatedAt" not in node or not isinstance(node.get("closed"), bool):
                raise ShipmillError(f"gh api graphql printed {str(node)[:200]} for {w}, not its updatedAt and closed")
            found[w] = waited_item(w, node)
    return found


def waited_item(w: ItemRef, node: Mapping[str, Any]) -> WaitedItem:
    """S-137-6: one item as waited_query answered it; an open one's closedAt counts for nothing
    (a reopened item may keep its last), a closed one must carry it"""
    updated = zoned(node["updatedAt"], f"{w}'s updatedAt")
    if not node["closed"]:
        return WaitedItem(updated, False)
    at = node.get("closedAt")
    if at is None:
        raise ShipmillError(f"gh api graphql printed {w} closed with no closedAt: {str(node)[:200]}")
    return WaitedItem(updated, True, zoned(at, f"{w}'s closedAt"))


def waits(repo: str, numbers: Iterable[int], bot: str, graphql: GraphQL) -> dict[int, Marker]:
    """Spec 089: for each subject whose newest bot marker names an item, that item and what
    GitHub says of it (None when it answered null)"""
    marked = waits_on(repo, numbers, bot, graphql)
    read = waited_items(marked.values(), graphql) if marked else {}
    return {n: Marker(w, read.get(w)) for n, w in marked.items()}


@dataclass(frozen=True, slots=True)
class ChangeReads:
    """`domain`'s port for the tick's reads beside its tiers, over the two runners: each asks GitHub as
    many times as the functions above say, and keeps nothing"""

    repo: str
    graphql: GraphQL
    rest: RestRead
    now: dt.datetime
    bot_login: str | None = None
    trusted_only: bool = False
    recorded: Callable[[], Mapping[int, RecordedWaits]] = dict  # what the item cache keeps of issues' marks (D-242)

    def check(self, since: dt.datetime | None, label: str, workflows: Sequence[str]) -> Changes:
        return check(
            self.repo, since, label, workflows, self.graphql, self.rest, self.now, self.bot_login, self.trusted_only
        )

    def held_merge(self, labels: Sequence[str]) -> dt.datetime | None:
        """When the last merge the land window holds went in (spec 056)"""
        owner, _, name = self.repo.partition("/")
        return last_held_merge(_Repository(self.graphql, {"owner": owner, "name": name}), labels)

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        """The issue subjects' updatedAt (spec 061): one GraphQL query per 100 of them"""
        return issue_updates(self.repo, numbers, self.graphql)

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        """Spec 089 (S-089-12): for each subject whose newest waits-on marker is by the bot, the
        item it names and what GitHub says of it; none without an App's bot, since only its
        marker counts"""
        return {} if self.bot_login is None else waits(self.repo, numbers, self.bot_login, self.graphql)

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        """Spec 092 (S-092-4, S-092-17): the updatedAt and closed of the items idle hands wait
        on and open pull requests depend on (S-160-23), one GraphQL query per 100 of them by URL"""
        return waited_items(items, self.graphql)

    def listing(self) -> Listing:
        """Spec 123 (S-123-1): the open items with their labels, updatedAt and blockers, in one
        paged GraphQL query, and one more for the items recorded waits name"""
        return item_list.read(self.repo, self.graphql, self.recorded())


@dataclass(frozen=True, slots=True)
class _Repository:
    """GitHub's GraphQL for the repository, with $owner and $name set, as held_merges reads it"""

    ask: GraphQL
    names: Mapping[str, str]

    def graphql(self, query: str) -> Any:
        return self.ask(query, self.names)


type Run = Callable[[list[str]], str]
"""A gh command's stdout, run in the gate's checkout"""


def through_gh(run: Run) -> tuple[GraphQL, RestRead]:
    """The two runners over `gh api`, each call one command"""

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        fields = [arg for key, value in variables.items() for arg in ("-f", f"{key}={value}")]
        found = json.loads(run(["gh", "api", "graphql", "-f", f"query={query}", *fields]))
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api graphql printed {str(found)[:200]}, not an object")
        return found

    return graphql, lambda path: json.loads(run(["gh", "api", path]))
