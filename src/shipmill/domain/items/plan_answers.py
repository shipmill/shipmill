"""A goal plan's issue as its comments leave it (specs 028, 096, 097, 098 and 106): its pair, its newest
answer, what an accept keeps, a hold, and its outcome.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain import author as author_rules
from shipmill.domain.author import Association, Author
from shipmill.domain.items import item_text, plan_rule, readings
from shipmill.domain.items.intake_text import (
    answerer,
    by_login,
    issue_repo,
    labels,
    reading_of,
    readings_of,
    relay_of,
    timestamp,
)
from shipmill.domain.items.item_text import UTC
from shipmill.domain.items.label_registry import GOAL_PLAN as PLAN_LABEL
from shipmill.domain.items.plan_rule import HOLD_RELEASE, Answer, reading_answer, relay_answer
from shipmill.domain.marks import codec, plan_marks, question_family
from shipmill.domain.marks.codec import Marker

STILL_MISSING = "Still missing:"  # the outcome's list of what the plan's end state still lacks
NOTHING = "nothing"  # `- nothing`: a list with no part


def own_body(issue: dict[str, Any], bot_login: str | None) -> str | None:
    """#3067, D-62, spec 160 section 2: the issue's body when it is shipmill's own text, so its
    markers count, as the item cache's read path decides it (`readings.facts`): it carries the
    agent marker on a line of its own, and its author may write shipmill's own (`readings.writes`):
    where the App is set (a --bot-login `<slug>[bot]`), the App alone; else the --bot-login
    shipmill writes as or an author D-16 trusts. None for a person's body, whose pair is prose"""
    body = issue.get("body") or ""
    node = issue.get("author")
    bot = isinstance(node, dict) and node.get("__typename") == "Bot"
    try:
        association = Association(str(issue.get("authorAssociation") or "NONE"))
    except ValueError:
        association = Association.NONE  # an association GitHub doesn't give: trusted by none
    author = Author(item_text.login(node if isinstance(node, dict) else None), association, bot)
    app, person = author_rules.app_of(bot_login), readings.person_of(bot_login)
    return body if codec.own(body, author, app) and readings.writes(author, app, person) else None


def plan_pair(issue: dict[str, Any], bot_login: str | None) -> plan_marks.Plan | None:
    """The plan pair a plan issue's body opens with (spec 160): its goal, revision and Work ids;
    None without a well-formed one, or in a body that is no text of shipmill's own (#3067: a pair
    a person typed is prose, as the item cache reads it)"""
    body = own_body(issue, bot_login)
    return None if body is None else plan_marks.plan(body)


def plan_goal(issue: dict[str, Any], bot_login: str | None) -> str | None:
    """The goal a plan issue's plan pair names, None without the pair"""
    found = plan_pair(issue, bot_login)
    return None if found is None else found.goal


def newest_plans(plan_issues: list[dict[str, Any]], bot_login: str | None) -> dict[str, dict[str, Any]]:
    """Each goal's newest plan issue: the highest number whose first-line marker, in a body of
    shipmill's own, names it"""
    newest: dict[str, dict[str, Any]] = {}
    for issue in plan_issues:
        goal = plan_goal(issue, bot_login)
        if goal is not None and (goal not in newest or issue["number"] > newest[goal]["number"]):
            newest[goal] = issue
    return newest


def plan_outcome(issue: dict[str, Any], bot_login: str | None) -> dict[str, Any] | None:
    """A closed plan's newest outcome comment (spec 097): the --bot-login opened it with the
    plan-outcome pair (spec 160), and posted it at or after the plan's last close; anyone
    else's counts for nothing. None without one"""
    if not issue.get("closedAt"):
        return None
    closed = timestamp(issue["closedAt"])
    found: dict[str, Any] | None = None
    for comment in issue["comments"]["nodes"]:
        if not by_login(comment, bot_login) or plan_marks.outcome(comment.get("body") or "") is None:
            continue
        at = timestamp(comment["createdAt"])
        if at >= closed and (found is None or at >= timestamp(found["createdAt"])):
            found = comment
    return found


def replaced(issue: dict[str, Any], bot_login: str | None) -> bool:
    """spec 106: a plan the App closed for a newer one: a comment the --bot-login opened with
    the plan-replaced pair (spec 160, `plan-replaced by=#<new>`); anyone else's counts for nothing"""
    return any(
        by_login(c, bot_login) and plan_marks.replaced(c.get("body") or "") is not None
        for c in (issue.get("comments") or {}).get("nodes") or []
    )


def goal_check_holds(body: str) -> bool:
    """spec 106: a finished plan's trusted outcome says its goal's check holds (its pair's
    `goal_check=holds`); the goal reads planned, and no plan is proposed for it, until the
    maintainer merges the goal met"""
    found = plan_marks.outcome(body)
    return found is not None and found.holds


def still_missing(body: str) -> tuple[str, ...]:
    """The list items under an outcome's `Still missing:` line, in order; none for `- nothing`"""
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != STILL_MISSING:
            continue
        items: list[str] = []
        for rest in lines[index + 1 :]:
            text = rest.strip()
            if text.startswith("- "):
                items.append(text[2:].strip())
            elif text or items:
                break
        return () if [i.casefold() for i in items] == [NOTHING] else tuple(items)
    return ()


def is_plan(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A goal-plan issue meant as a plan: its body opens with the plan pair (spec 160), or the
    --bot-login opened it. Any other goal-plan issue is a request"""
    if PLAN_LABEL not in labels(issue):
        return False
    return plan_pair(issue, bot_login) is not None or by_login(issue, bot_login)


def said_of(
    issue: dict[str, Any], bot_login: str | None, maintainers: frozenset[str] = frozenset()
) -> tuple[plan_rule.Said, ...]:
    """Each comment of a plan issue as the plan rule reads it (plan_rule.Said, S-160-25), as
    plan_rule.said_of reads the same comments' facts: the --bot-login's plan-revised pair, its rev
    (anyone else's revises nothing, and, starting with a shipmill marker, is no answer either),
    and its plan-recheck pair; the plan answer a comment gives (person_answer); the answer date a
    trusted person's reply sets (reply_day); and a trusted person's reply with no reading bound to
    it, unread (spec 160 section 3: its prose counts for nothing)"""
    repo = issue_repo(issue)
    bound = readings_of(issue, bot_login)
    found: list[plan_rule.Said] = []
    for comment in issue["comments"]["nodes"]:
        body = comment.get("body") or ""
        at = timestamp(comment["createdAt"])
        ours = by_login(comment, bot_login)
        revised = plan_marks.revised(body) if ours else None
        if revised is not None:
            found.append(plan_rule.Said(at, revised=revised))
            continue
        if answerer(comment, bot_login) and reading_of(comment, bound) is None:
            found.append(plan_rule.Said(at, unread=True))
            continue
        answer = person_answer(comment, at, bot_login, maintainers, repo, bound)
        day = reply_day(comment, bot_login, bound)
        found.append(plan_rule.Said(at, recheck=ours and plan_marks.recheck(body), answer=answer, answer_by=day))
    return tuple(found)


def plan_answer(
    issue: dict[str, Any], bot_login: str | None, maintainers: frozenset[str] = frozenset()
) -> Answer | None:
    """The newest trusted answer newer than the plan's newest revision (plan_rule.answered): the
    opening body, or the newest comment the --bot-login opened with a plan-revised pair whose rev
    is higher than the revision before it. A relay by the --bot-login naming one of maintainers is
    the answer its keys carry (D-68, relay_answer); a person's comment is its reading's answer
    (reading_answer), and one with no reading bound to it answers nothing. None while there is none"""
    return plan_rule.answered(timestamp(issue["createdAt"]), said_of(issue, bot_login, maintainers)).answer


def person_answer(
    comment: dict[str, Any],
    at: dt.datetime,
    bot_login: str | None,
    maintainers: frozenset[str],
    repo: str | None,
    bound: Mapping[int, Marker],
) -> Answer | None:
    """A comment's plan answer, None for none: a relay's keys (relay_of naming one of
    maintainers), or a trusted person's reading (spec 160 section 3); a person's prose with no
    reading bound to it answers nothing"""
    relay = relay_of(comment, bot_login, repo)
    if relay is not None:
        return relay_answer(relay, at) if relay.by.lower() in maintainers else None
    if not answerer(comment, bot_login):
        return None
    reading = reading_of(comment, bound)
    return None if reading is None else reading_answer(reading, at, repo or plan_marks.REPO)


@dataclass(frozen=True)
class Hold:
    """A well-formed hold (spec 098): its condition as written, the comment's time, and the
    one condition it names: a date, an item (owner, name, number; owner and name empty for
    `#N`, this repository), or a release"""

    until: str
    at: dt.datetime
    date: dt.date | None = None
    item: tuple[str, str, int] | None = None


def read_hold(answer: Answer) -> Hold | None:
    """A hold answer's condition, its one key (until, item or release, spec 160); None when it
    names not exactly one of them"""
    if answer.conditions != 1:
        return None
    if answer.until is not None:
        return Hold(answer.until.isoformat(), answer.at, date=answer.until)
    if answer.item is not None:  # its line shows it as #N in the plan's repo, owner/name#N in another
        shown = answer.body.removeprefix("hold until ")
        owner, _, name = ("", "", "") if shown.startswith("#") else answer.item.repo.partition("/")
        return Hold(shown, answer.at, item=(owner, name, answer.item.number))
    return Hold(HOLD_RELEASE, answer.at)


@dataclass(frozen=True)
class HoldMet:
    """How a hold's condition reads: met at a time (None while not), what met it as a note
    names it, or unreadable (an item GitHub answers null for)"""

    at: dt.datetime | None
    what: str = ""
    unreadable: bool = False


# Reads whether a hold's condition is met
HoldReader = Callable[[Hold], HoldMet]


def utc(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def rechecked(issue: dict[str, Any], bot_login: str | None, hold: Hold, met: dt.datetime) -> bool:
    """A comment the --bot-login opened with the plan-recheck pair (spec 160), newer than the
    hold's met_at and than the hold itself (spec 098, plan_rule.rechecked); anyone else's counts
    for nothing"""
    return plan_rule.rechecked(revisions(issue, bot_login), hold.at, met)


def revisions(issue: dict[str, Any], bot_login: str | None) -> tuple[plan_rule.Said, ...]:
    """A plan issue's comments as the plan rule reads its revisions and re-checks alone: said_of
    with no answer read"""
    found = []
    for comment in issue["comments"]["nodes"]:
        body = comment.get("body") or ""
        ours = by_login(comment, bot_login)
        revised = plan_marks.revised(body) if ours else None
        at = timestamp(comment["createdAt"])
        found.append(plan_rule.Said(at, revised=revised, recheck=revised is None and ours and plan_marks.recheck(body)))
    return tuple(found)


def reply_day(comment: dict[str, Any], bot_login: str | None, bound: Mapping[int, Marker]) -> dt.date | None:
    """The answer date a trusted person's reply sets (an OWNER, MEMBER, or COLLABORATOR other than
    the --bot-login): its reading's `answer_by` (spec 160 section 3); a typed `answer by` line no
    reading covers sets none. A relay carries no answer date (spec 160 section 2), so none sets one"""
    if not answerer(comment, bot_login):
        return None
    reading = reading_of(comment, bound)
    return None if reading is None else plan_rule.reading_day(reading)


def held_row(
    issue: dict[str, Any], answer: Answer, bot_login: str | None, holds: HoldReader
) -> tuple[str, str, tuple[str, str | None] | None]:
    """A plan whose answer is a hold (spec 098): (state, note, the --json hold)"""
    hold = read_hold(answer)
    if hold is None:
        return "PLAN_OPEN", f"hold not read: {item_text.first_line(answer.body)}", None
    met = holds(hold)
    if met.unreadable:
        return "PLAN_OPEN", f"hold not read: {hold.until} can't be read", None
    if met.at is None:
        return "PLAN_HELD", f"until {hold.until}", (hold.until, None)
    if rechecked(issue, bot_login, hold, met.at):
        return "PLAN_OPEN", f"hold met: {met.what}", (hold.until, utc(met.at))
    return "PLAN_HOLD_MET", f"hold met: {met.what}; re-check due", (hold.until, utc(met.at))


@dataclass(frozen=True)
class Accept:
    """What an accept keeps and drops, each in Work order (spec 096)"""

    kept: tuple[str, ...]
    dropped: tuple[str, ...]


def accept_of(answer: Answer, ids: tuple[str, ...]) -> Accept | str:
    """An accept read against the plan pair's Work ids: its works (kept) or except (dropped),
    neither keeping all (spec 160); for an unclear accept, the rule it breaks"""
    if answer.works and answer.excepted:
        return "both a kept and a dropped list"
    named = answer.works or answer.excepted
    if not named:
        return Accept(ids, ())
    for ident in named:
        if ident not in ids:
            return f"{ident} is not in the plan"
    kept = tuple(i for i in ids if (i in named) != bool(answer.excepted))
    if not kept:
        return "drops every item"
    return Accept(kept, tuple(i for i in ids if i not in kept))


EDITED_AFTER_ACCEPT = "edited after accept"  # an accepted plan's note once its body was edited after


def edited_after(issue: dict[str, Any], answer: Answer) -> bool:
    """The body was edited after the answer: an accept read against it reads nothing (spec 028)"""
    edited = issue.get("lastEditedAt")
    return bool(edited) and timestamp(str(edited)) > answer.at


def unclear_asked(issue: dict[str, Any], bot_login: str | None, answer: Answer) -> bool:
    """A needs-decision question by the --bot-login, newer than the unclear accept: the session
    asked, and the plan waits again (spec 096)"""
    if bot_login is None:
        return False
    for comment in issue["comments"]["nodes"]:
        by_bot = item_text.login(comment.get("author")).lower() == bot_login.lower()
        asked = question_family.is_question(comment.get("body") or "")
        if by_bot and asked and timestamp(comment["createdAt"]) > answer.at:
            return True
    return False


def unmet(hold: Hold) -> HoldMet:
    """Another repo's held plan reads held: its hold isn't read here, and a held plan is never
    overdue (spec 106's product read stays one query a repo)"""
    return HoldMet(None, hold.until)
