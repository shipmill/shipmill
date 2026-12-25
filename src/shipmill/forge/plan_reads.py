"""The reads of the plan rows: the plan issues, the open pull requests and specs that serve a goal, and
what a held plan waits for (spec 098).

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import STABLE_TAG, Pattern
from shipmill.domain.items import item_text, plan_rule
from shipmill.domain.items.intake_rows import Intake
from shipmill.domain.items.intake_text import IntakeStopped, fail, timestamp
from shipmill.domain.items.item_text import UTC
from shipmill.domain.items.label_registry import GOAL_PLAN as PLAN_LABEL
from shipmill.domain.items.plan_answers import Hold, HoldMet, HoldReader, is_plan, unmet
from shipmill.domain.items.plan_rows import (
    PLAN_ORDER,
    FilingReader,
    Goal,
    GoalReport,
    PlanRow,
    ReportReader,
    RoomReader,
    once,
    plan_rows,
    plan_state,
)
from shipmill.forge.graphql_pages import Runner, Variables
from shipmill.forge.intake_queries import HELD_ITEM, OLDER_PLAN_COMMENTS, ONE_PLAN, PLAN_ISSUES, PULLS, TAGS
from shipmill.forge.intake_runs import paged, repository, split_repo, unreadable
from shipmill.forge.plan_filing import Pools, gh_filing, plan_issue_rows
from shipmill.forge.repo_reads import PAGE_SIZES, TAGS_PAGE
from shipmill.forge.whole_reads import to_end

NOT_SPECS = ("TEMPLATE.md", "README.md")  # as specs.py skips them
READ_CLOSED = ("NOT_PLANNED", "COMPLETED")  # the closed plans whose comments are paged back to their first
# Reads the direction's goals, in the direction's order
GoalsReader = Callable[[], list[Goal]]


def tag_time(tag: dict[str, Any]) -> dt.datetime | None:
    """When a tag was made, or its commit where it is a plain one; None for a tag of anything else"""
    target = tag.get("target") or {}
    date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
    return timestamp(date) if date else None


def tags_since(at: dt.datetime, page: Callable[[str | None], object], what: str) -> list[tuple[dt.datetime, str]]:
    """The tags made after ``at`` (#3496), paged back until a whole page was made before it: GitHub orders
    them by date but for a few minutes, so one older tag doesn't end the read"""

    def older(tags: list[Any]) -> bool:
        times = [time for tag in tags if (time := tag_time(tag)) is not None]
        return bool(times) and max(times) <= at

    found = to_end(page(None), page, what, back=True, enough=older)
    return [(time, tag["name"]) for tag in found if (time := tag_time(tag)) is not None and time > at]


def gh_holds(repo: str, run: Runner, now: dt.datetime, stable: Pattern = STABLE_TAG) -> HoldReader:
    """The default hold reader (spec 098): a date from now; an item with one GraphQL read, an
    item or repository GitHub answers null for unreadable; a release from the tags since the
    hold (tags_since), as triage_state.py reads a stable tag's time, each page read once a run"""
    owner, name = split_repo(repo)

    @cache
    def tags_page(cursor: str | None) -> object:
        base: Variables = {"owner": owner, "name": name}
        if cursor is None:
            return repository(run, TAGS, base).get("tags")
        older: Variables = {**base, "cursor": cursor, "size": PAGE_SIZES[TAGS_PAGE]}
        return repository(run, TAGS_PAGE, older).get("tags")

    def read(hold: Hold) -> HoldMet:
        if hold.date is not None:
            return HoldMet(plan_rule.date_met(hold.date, now), hold.until)
        if hold.item is not None:
            item_owner, item_name, number = hold.item
            item_owner, item_name = (item_owner, item_name) if item_owner else (owner, name)
            response = run(HELD_ITEM, {"owner": item_owner, "name": item_name, "number": number})
            errors = response.get("errors") or []
            if errors and not unreadable(errors):
                fail(f"GitHub GraphQL errors: {json.dumps(errors)}")
            node = ((response.get("data") or {}).get("repository") or {}).get("issueOrPullRequest")
            if node is None:
                return HoldMet(None, hold.until, unreadable=True)
            if node.get("state") == "OPEN":
                return HoldMet(None, f"{hold.until} closed")
            closed = node.get("closedAt")
            if not closed:
                fail(f"{item_owner}/{item_name}#{number} is {node.get('state')!r} with no closedAt")
            return HoldMet(timestamp(str(closed)), f"{hold.until} closed")
        after = sorted(t for t in tags_since(hold.at, tags_page, f"tags of {repo}") if stable.match(t[1]))
        return HoldMet(after[0][0], after[0][1]) if after else HoldMet(None, "")

    return read


def complete_plan_comments(run: Runner, owner: str, name: str, issue: dict[str, Any]) -> None:
    """Page a plan issue's comments back to its first: an answer is read against every revision"""
    comments = issue["comments"]
    seen: set[str] = set()
    while comments["pageInfo"]["hasPreviousPage"]:
        cursor = comments["pageInfo"]["startCursor"]
        if not cursor or cursor in seen:
            fail(f"GitHub reported more comments on #{issue['number']}, but the page cursor did not advance")
        seen.add(cursor)
        variables: Variables = {"owner": owner, "name": name, "number": issue["number"], "cursor": cursor}
        page = (repository(run, OLDER_PLAN_COMMENTS, variables).get("issue") or {}).get("comments")
        if page is None:
            fail(f"issue #{issue['number']} vanished while paging its comments")
        comments["nodes"] = page["nodes"] + comments["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def spec_texts(tree: dict[str, Any] | None) -> list[str]:
    """The text of each spec in docs/specs/ at the default branch's head"""
    entries = (tree or {}).get("entries") or []
    texts = []
    for entry in entries:
        name = str(entry.get("name") or "")
        if name.endswith(".md") and name not in NOT_SPECS:
            texts.append(str((entry.get("object") or {}).get("text") or ""))
    return texts


def fetch_plans(
    repo: str,
    intake: Intake,
    *,
    goals: GoalsReader,
    bot_login: str | None,
    wip: int | None,
    room: RoomReader,
    run: Runner,
    filing: FilingReader | None = None,
    maintainers: frozenset[str] = frozenset(),
    holds: HoldReader | None = None,
    now: dt.datetime | None = None,
    stable: Pattern = STABLE_TAG,
    checked: set[str] | None = None,
    into: dict[str, tuple[int, dt.datetime]] | None = None,
    opportunities: dict[int, set[str]] | None = None,
    report: ReportReader | None = None,
    readings: list[tuple[Goal, GoalReport]] | None = None,
    triggers: bool = True,
    plan_reads: int = 1,
    pools: Pools = ThreadPoolExecutor,
) -> list[PlanRow]:
    """The plan rows: two queries more than fetch, the open pull requests with the specs at the
    default branch's head, and the plan issues; then a plan's older comments when it has more
    than PAGE, for each accepted plan its items' issues, and for each held plan its item, or
    the tags once (spec 098); triage_state.py only when a goal waits on --wip, and spec 027's
    report only when a goal reaches the `stalled` and `no-work` triggers (#1764) or readings is
    given. Given readings (spec 110), it gains each goal of the direction, in its order, with
    what that same report, read once, says of it. Without triggers (--no-goal-triggers,
    #1866), no goal's row is read, so neither the report nor the room is, and every plan
    issue's row is as with them. plan_reads: how many accepted plans' filing reads run at once
    on a pool pools makes (plan_issue_rows, #1995)"""
    owner, name = split_repo(repo)
    if holds is None:
        holds = gh_holds(repo, run, now or dt.datetime.now(UTC), stable)
    base: Variables = {"owner": owner, "name": name}
    direction = goals()
    if not direction:
        return []
    if readings is not None and report is None:
        fail("the goal-report lines read spec 027's report, and none was given")
    if readings is not None and not triggers:
        fail("the goal-report lines read spec 027's report, which --no-goal-triggers never reads")
    report = once(report) if report is not None and triggers else None
    pulls, first = paged(run, PULLS, base, "pullRequests")
    plan_issues, _ = paged(run, PLAN_ISSUES, {**base, "label": PLAN_LABEL}, "issues")
    for issue in plan_issues:
        # a plan closed as completed too: the items its newest answer dropped stay dropped (spec
        # 096), and a goal's newest one's outcome comment is read (spec 097)
        if is_plan(issue, bot_login) and (issue["state"] == "OPEN" or issue["stateReason"] in READ_CLOSED):
            complete_plan_comments(run, owner, name, issue)
    by_issue = plan_issue_rows(
        plan_issues,
        bot_login=bot_login,
        filing=filing or gh_filing(repo, bot_login, run, opportunities or {}),
        maintainers=maintainers,
        holds=holds,
        now=now,
        plan_reads=plan_reads,
        pools=pools,
    )
    by_goal = (
        plan_rows(
            direction,
            maintainers=maintainers,
            open_issues=intake.open_issues,
            opportunities=intake.opportunity_issues,
            plan_issues=plan_issues,
            pulls=pulls,
            specs=spec_texts(first.get("specs")),
            bot_login=bot_login,
            wip=wip,
            room=room,
            checked=checked,
            into=into,
            report=report,
        )
        if triggers
        else []
    )
    if readings is not None and report is not None:  # S-110-1: the report the triggers read
        reports = report()
        left_out = [g.id for g in direction if g.id not in reports]
        if left_out:
            fail(f"retro gather --goals reported no {', '.join(left_out)}, a goal the direction lists")
        readings.extend((goal, reports[goal.id]) for goal in direction)
    found = by_goal + by_issue
    found.sort(key=lambda r: PLAN_ORDER.index(r.state))
    return found


class NoPlanIssue(ShipmillError):
    """The issue read_plan_state was asked about isn't in the repo"""


def read_plan_state(run: Runner, repo: str, number: int, maintainers: frozenset[str] = frozenset()) -> str | None:
    """The state goal-plan issue repo#number reads (spec 122), by plan_state's rule and gh_filing's
    read; None for an issue that is no plan, or a closed plan that reads no row. Read alone, not beside
    the repo's other plans: the plan's own opener, when a Bot, is the login whose revisions and filed
    items count (no --bot-login is known here), a relay counts when it names one of maintainers (the
    base's [agents.roles] maintainer, as the gate passes --role), the plan pair's goal isn't checked
    against the direction, a hold reads held, and an older plan a newer one of its goal replaces reads
    as itself"""
    try:
        owner, name = split_repo(repo)
        issue = repository(run, ONE_PLAN, {"owner": owner, "name": name, "number": number}).get("issue")
        if issue is None:
            raise NoPlanIssue(f"no issue {repo}#{number}, which an issue names as its parent")
        author = issue.get("author") or {}
        bot = item_text.login(author) if author.get("__typename") == "Bot" else None
        if not is_plan(issue, bot):
            return None
        complete_plan_comments(run, owner, name, issue)
        row = plan_state(issue, bot_login=bot, filing=gh_filing(repo, bot, run), maintainers=maintainers, holds=unmet)
    except IntakeStopped as stopped:
        raise ShipmillError(f"plan {repo}#{number}'s state can't be read: {str(stopped).strip()}") from stopped
    return None if row is None else row.state
