"""The reads of the feedback and the opportunities: the open issues, the discussions, the opportunities
and when each was accepted.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from typing import Any

from shipmill.domain.items.intake_rows import (
    SKIP_CATEGORIES,
    Accepted,
    Intake,
    Item,
    asked_by_name,
    evidence,
    handed_at,
    held_comment,
    is_feedback,
    opportunity_state,
)
from shipmill.domain.items.intake_text import fail, labels, opener, timestamp, trusted_triage
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.intake_queries import (
    ACCEPTED_OPPORTUNITIES,
    DISCUSSIONS,
    MEMBER_THUMBS,
    OLDER_COMMENTS,
    OLDER_LABEL_EVENTS,
    OPEN_ISSUES,
    OPPORTUNITIES,
)
from shipmill.forge.intake_runs import Ahead, paged, repository, split_repo


def complete_comments(run: Runner, owner: str, name: str, issue: dict[str, Any], bot_login: str | None = None) -> None:
    """Page an issue's comments back, oldest first, only while none of them is a trusted
    triage comment: the newest triage comment, and the newest trusted one, is all intake reads
    from an issue's history"""
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"] and trusted_triage(issue, bot_login) is None:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more comments on #{issue['number']}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": issue["number"], "cursor": cursor}
        page = (repository(run, OLDER_COMMENTS, variables).get("issue") or {}).get("comments")
        if page is None:
            fail(f"issue #{issue['number']} vanished while paging its comments")
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def fetch(
    repo: str,
    *,
    label: str,
    accepted: str,
    skip: set[str],
    categories: set[str] | None,
    autonomy: str,
    bot_login: str | None = None,
    run: Runner,
) -> Intake:
    owner, name = split_repo(repo)
    base: Variables = {"owner": owner, "name": name}
    opened, first = paged(run, OPEN_ISSUES, base, "issues")
    opened = [i for i in opened if label not in labels(i)]  # an open opportunity comes with the rest
    opps, _ = paged(run, OPPORTUNITIES, {**base, "label": label}, "issues")
    for issue in opened + opps:
        complete_comments(run, owner, name, issue, bot_login)
    thumbs = {i["number"]: i["reactions"]["totalCount"] for i in opened + opps}
    feedback = []
    for i in opened:
        if not is_feedback(i, skip, bot_login):
            continue
        held = held_comment(i, bot_login)
        feedback.append(
            Item(
                i["number"],
                "issue",
                i["title"],
                i["reactions"]["totalCount"],
                feedback=True,
                author=opener(i),
                association=i.get("authorAssociation"),
                handed=handed_at(i, bot_login),
                held=None if held is None else str(held["createdAt"]),
                asked=held is not None and asked_by_name(i, held, bot_login),
            )
        )
    if first["hasDiscussionsEnabled"]:
        discussions, _ = paged(run, DISCUSSIONS, base, "discussions")
        for d in discussions:
            thumbs[d["number"]] = d["reactions"]["totalCount"]
            category = (d.get("category") or {}).get("name", "")
            counted = category in categories if categories is not None else category not in SKIP_CATEGORIES
            if not d["closed"] and counted:
                thumbs_up = d["reactions"]["totalCount"]
                feedback.append(Item(d["number"], "discussion", d["title"], thumbs_up, True, author=opener(d)))
    opportunities = []
    for issue in opps:
        state, note = opportunity_state(issue, accepted, bot_login)
        members = sorted(evidence(issue["body"], owner, name) - {issue["number"]})
        item = Item(issue["number"], "opportunity", issue["title"], issue["reactions"]["totalCount"])
        item.state, item.note, item.members = state, note, members
        item.author, item.association = opener(issue), issue.get("authorAssociation")
        opportunities.append(item)
    missing = sorted({m for o in opportunities for m in o.members} - set(thumbs))
    thumbs.update(member_thumbs(run, owner, name, missing))
    return Intake(autonomy, opportunities, feedback, thumbs, opened, opps)


def thumbs_query(numbers: list[int]) -> str:
    """One member_thumbs query, for at most 50 numbers"""
    parts = " ".join(f"m{n}: issueOrPullRequest(number: {n}) {{ {MEMBER_THUMBS} }}" for n in numbers)
    return f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {parts} }} }}"


def member_thumbs(run: Runner, owner: str, name: str, numbers: list[int]) -> dict[int, int]:
    """Thumbs-up counts of members fetch didn't see (closed issues), 50 to a query; a number
    that is a pull request or doesn't exist counts 0. #2287: through Ahead, the queries start
    beside each other and are read in their order"""
    found: dict[int, int] = {}
    chunks = [numbers[start : start + 50] for start in range(0, len(numbers), 50)]
    queries = [thumbs_query(chunk) for chunk in chunks]
    if isinstance(run, Ahead):
        for query in queries:
            run.ahead(query, {"owner": owner, "name": name})
    for chunk, query in zip(chunks, queries, strict=True):
        data = repository(run, query, {"owner": owner, "name": name})
        for n in chunk:
            node = data.get(f"m{n}") or {}
            found[n] = (node.get("reactions") or {}).get("totalCount", 0)
    return found


def accepted_reads(repo: str, label: str, run: Runner) -> dict[int, Accepted]:
    """Each open issue labelled the accept label: when the label was last added, and its parent"""
    owner, name = split_repo(repo)
    nodes, _ = paged(run, ACCEPTED_OPPORTUNITIES, {"owner": owner, "name": name, "label": label}, "issues")
    found: dict[int, Accepted] = {}
    for node in nodes:
        at = accepted_at(run, owner, name, int(node["number"]), node.get("timelineItems") or {}, label)
        found[int(node["number"])] = Accepted(at, (node.get("parent") or {}).get("number"))
    return found


def accepted_at(
    run: Runner, owner: str, name: str, number: int, window: dict[str, Any], label: str
) -> dt.datetime | None:
    """#2554: when the label was last added: the newest of its events in the window, else in the
    older pages, read back only while none holds one; None when the issue has no such event"""
    seen: set[str] = set()
    while True:
        events = window.get("nodes") or []
        times = [timestamp(e["createdAt"]) for e in events if (e.get("label") or {}).get("name") == label]
        if times:
            return max(times)
        info = window.get("pageInfo") or {}
        if not info.get("hasPreviousPage"):
            return None
        cursor = info.get("startCursor")
        if not cursor or cursor in seen:
            fail(f"GitHub reported more label events on #{number}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": number, "cursor": cursor}
        page = (repository(run, OLDER_LABEL_EVENTS, variables).get("issue") or {}).get("timelineItems")
        if page is None:
            fail(f"issue #{number} vanished while paging its label events")
        window = page
