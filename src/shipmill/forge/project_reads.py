"""The reads of the project rows: the checkout's heads with their sub-issues in full (#1827).

Lifted from `state/intake.py` (spec 169, slice 15).
"""

import datetime as dt
from collections.abc import Callable
from typing import Any

from shipmill.domain.items.intake_text import fail, timestamp
from shipmill.domain.items.item_rules import is_check
from shipmill.domain.items.project_rows import PROJECT_DAYS, ProjectRow, is_head, is_short, project_action, project_row
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.intake_queries import (
    CLOSED_HEADS,
    ISSUE_SUBS,
    LINKED,
    OPEN_HEADS,
    PART_FIELDS,
    PARTS_PAGE,
    PROJECT_SUBS,
    more_work,
    sub_fields,
)
from shipmill.forge.intake_runs import paged, repository, split_repo
from shipmill.forge.whole_reads import to_end


def issue_subs(
    run: Runner, owner: str, name: str, number: int, fields: str, first: int, counted: int
) -> dict[str, Any]:
    """#1827: every sub-issue of issue #number, with fields, in pages of first, as one
    connection (its totalCount, its nodes); complete() refuses it still short. A first page
    counting other than the head query's read (counted) is refused: the sub-issue's number may
    name another issue in owner/name, a check issue of another repo's (chains.py's own_check)"""
    query = ISSUE_SUBS.replace("FIELDS", fields)
    nodes: list[dict[str, Any]] = []
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        variables: Variables = {"owner": owner, "name": name, "number": number, "first": first}
        issue = repository(run, query, {**variables, **({"cursor": cursor} if cursor else {})}).get("issue")
        if issue is None:
            fail(f"no issue #{number} in {owner}/{name} in the GraphQL response")
        connection = issue["subIssues"]
        if not nodes and int(connection["totalCount"]) != counted:
            fail(
                f"#{number} has {connection['totalCount']} sub-issues in {owner}/{name}, where the first read"
                f" counted {counted}: another repo's issue, or one changed between the reads"
            )
        nodes += connection["nodes"]
        info = connection["pageInfo"]
        if not info["hasNextPage"]:
            return {"totalCount": connection["totalCount"], "nodes": nodes}
        cursor = info["endCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more sub-issues of #{number}, but the page cursor did not advance ({cursor!r})")
        seen.add(cursor)


def read_in_full(run: Runner, owner: str, name: str, head: dict[str, Any], linked: str, summary: bool) -> None:
    """#1827: a head's sub-issues and its check issues' parts read in full, in place, each with
    more than the head query read paged by a follow-up query on its issue; the sub-issues with
    the fields the head query read them with (sub_fields' linked and summary)"""
    subs = head.get("subIssues") or {}
    if is_short(subs):
        fields = sub_fields(linked, summary)
        counted = int(subs["totalCount"])
        head["subIssues"] = issue_subs(run, owner, name, int(head["number"]), fields, PROJECT_SUBS, counted)
    for sub in (head.get("subIssues") or {}).get("nodes") or []:
        parts = sub.get("subIssues")
        if parts is not None and is_check(sub) and is_short(parts):
            counted = int(parts["totalCount"])
            sub["subIssues"] = issue_subs(run, owner, name, int(sub["number"]), PART_FIELDS, PARTS_PAGE, counted)


def work_in_full(head: dict[str, Any], what: str, ask: Callable[[str, str], dict[str, Any]]) -> None:
    """#3738: a head's linked pull requests (WORK) read to their last page, in place, by a query on that head
    alone; a head whose first page holds them all asks nothing. ask gives the repository a query reads at a
    cursor, and a page that can't be read fails the read: a head is never read done from a part of them"""
    prs = head.get("prs")
    if prs is None or not prs["pageInfo"]["hasNextPage"]:
        return
    query = more_work(int(head["number"]))

    def page(cursor: str) -> object:
        return (ask(query, cursor).get("issue") or {}).get("prs")

    nodes = to_end(prs, page, f"cross-references of project #{head['number']} in {what}")
    head["prs"] = {"pageInfo": {"hasNextPage": False}, "nodes": nodes}


def head_reads(owner: str, name: str, now: dt.datetime) -> tuple[tuple[str, str, Variables], ...]:
    """fetch_projects' two reads, each heads' states, query, and variables: the open heads, and
    the heads closed within PROJECT_DAYS days of now"""
    since = (now - dt.timedelta(days=PROJECT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ("OPEN", OPEN_HEADS, {"owner": owner, "name": name}), (
        "CLOSED",
        CLOSED_HEADS,
        {"owner": owner, "name": name, "since": since},
    )


def fetch_projects(
    repo: str,
    bot_login: str | None,
    now: dt.datetime,
    run: Runner,
    maintainers: frozenset[str] = frozenset(),
) -> list[ProjectRow]:
    """S-106-12: a row per open head and per head closed within PROJECT_DAYS days, oldest first,
    an open head's action over its state (project_action); a head's sub-issues and its check
    issue's parts read in full (#1827, read_in_full), and an open head's linked pull requests (work_in_full)"""
    owner, name = split_repo(repo)

    def ask(query: str, cursor: str) -> dict[str, Any]:
        return repository(run, query, {"owner": owner, "name": name, "cursor": cursor})

    found: list[ProjectRow] = []
    for states, query, variables in head_reads(owner, name, now):
        heads, _ = paged(run, query, variables, "issues")
        for head in heads:
            if states == "CLOSED" and timestamp(str(head.get("closedAt"))) < now - dt.timedelta(days=PROJECT_DAYS):
                continue
            if is_head(head, bot_login):  # an issue that is no head costs no follow-up query
                linked, summary = (LINKED, False) if states == "OPEN" else ("", True)
                read_in_full(run, owner, name, head, linked, summary)
                work_in_full(head, repo, ask)
            read = project_row(head, bot_login)
            if read is not None:
                found.append(project_action(head, read, bot_login, now, maintainers))
    return found
