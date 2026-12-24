"""The plan rows (specs 028, 097 and 106): the goals a plan is due for, each plan issue's state, and the
product's overdue plans.

Lifted from `state/intake.py` (spec 169, slice 15), which imports each name back.
"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from shipmill.domain.grammar import PLAN_FIELD_SERVES, SPEC_SERVES, SPEC_STATUS_LINE
from shipmill.domain.items import goal_plan, item_text, plan_rule, plan_section
from shipmill.domain.items.intake_answers import decline_reason, served_goals
from shipmill.domain.items.intake_text import (
    fail,
    filed_item,
    goal_ids,
    issue_repo,
    labels,
    timestamp,
    trusted_author,
    trusted_triage,
)
from shipmill.domain.items.label_registry import GOAL_PLAN as PLAN_LABEL
from shipmill.domain.items.plan_answers import (
    EDITED_AFTER_ACCEPT,
    HoldReader,
    accept_of,
    edited_after,
    goal_check_holds,
    held_row,
    is_plan,
    newest_plans,
    plan_answer,
    plan_goal,
    plan_outcome,
    plan_pair,
    replaced,
    said_of,
    still_missing,
    unclear_asked,
    unmet,
)
from shipmill.domain.marks import plan_marks
from shipmill.domain.marks import verdicts as verdict_marks

REPORT_STATUSES = ("met", "not met", "no data", "no measure")  # policy.goal_status.Status, a goal's measure status
SERVING_STATUSES = ("draft", "approved")
# PLAN_REPLACED (spec 106): an older open plan of a goal, to be closed for the newer one
PLAN_ACTION = {"PLAN_DUE", "PLAN_ANSWERED", "PLAN_ACCEPTED", "PLAN_DONE", "PLAN_HOLD_MET"}
PLAN_ACTION |= {"PLAN_REPLACED"}
# PLAN_OVERDUE (spec 106): an open plan past its answer date, no action
PLAN_ORDER = (
    "PLAN_DUE",
    "PLAN_ANSWERED",
    "PLAN_ACCEPTED",
    "PLAN_DONE",
    "PLAN_HOLD_MET",
    "PLAN_REPLACED",
    "PLAN_WAITS",
    "PLAN_OPEN",
    "PLAN_OVERDUE",
    "PLAN_HELD",
    "PLAN_FILED",
    "PLAN_DECLINED",
)


@dataclass(frozen=True)
class Goal:
    id: str  # G-<n>
    text: str
    kind: str | None = None  # spec 105: goal, measure, or None for neither form (or a shipmill before it)
    state: str | None = None  # spec 106: met, dropped, or None while open (or a shipmill before it)
    by: str | None = None  # spec 105: a goal's horizon as written, a date or a release; None otherwise
    past: bool | None = None  # spec 105: a date horizon has ended; None for a release or no horizon


@dataclass
class PlanRow:
    goal: str | None  # None for a plan whose marker names no goal
    state: str
    title: str  # the goal's text, or the plan issue's title
    note: str
    number: int | None = None  # the request issue for a requested plan, the plan issue for a plan's row
    kind: str = "goal"  # goal: a row per goal (PLAN_DUE, PLAN_WAITS); plan: a row per plan issue
    author: str | None = None  # a plan issue's opener, as --bot-login spells a login; None for a goal's row
    association: str | None = None  # the opener's author association (#1680); None for a goal's row
    # spec 096: an accepted plan's kept and dropped ids, in Work order, None on any other row;
    # on a PLAN_DUE row, dropped holds each item an earlier plan of the goal dropped instead
    kept: tuple[str, ...] | None = None
    dropped: tuple[Any, ...] | None = None
    # spec 097: on a goal's row after a finished plan with a trusted outcome, that plan's
    # number and the outcome's `Still missing:` items; None otherwise
    follows: int | None = None
    missing: tuple[str, ...] | None = None
    # spec 098: on a PLAN_HELD, PLAN_HOLD_MET, or a re-checked PLAN_OPEN row, the hold's
    # condition as written and when it was met (ISO 8601 UTC, None while not met); None otherwise
    hold: tuple[str, str | None] | None = None
    answer_by: str | None = None  # spec 106: a PLAN_OPEN or PLAN_OVERDUE row's answer date, YYYY-MM-DD


# The room `triage_state.py --wip N` reports under the limit N
RoomReader = Callable[[int], int]


@dataclass(frozen=True)
class GoalReport:
    """What spec 027's report says of one goal: its measure's status this week and metrics.py's
    text for its value (None for no measure), the weeks in a row it was met, whether it is
    stalled, and the weeks in a row nothing served it"""

    status: str
    stalled: bool
    value_text: str | None = None
    met_weeks: int = 0
    weeks_unserved: int = 0

    @property
    def met(self) -> bool:
        return self.status == "met"


# Reads spec 027's report per goal, by goal id
ReportReader = Callable[[], dict[str, GoalReport]]


def once(read: ReportReader) -> ReportReader:
    """The reader that runs read the first time it is called and returns that report after, so
    the plan triggers and the goal-report lines read one report per run (S-110-1)"""
    cache: list[dict[str, GoalReport]] = []

    def cached() -> dict[str, GoalReport]:
        if not cache:
            cache.append(read())
        return cache[0]

    return cached


def spec_serves(text: str) -> set[str]:
    """The goals a spec serves while its status is draft or approved: its serves: line, read
    from its header (the lines before the first `## ` heading)"""
    status: str | None = None
    named: set[str] = set()
    for line in text.splitlines():
        if line.startswith("## "):
            break
        found = SPEC_STATUS_LINE.match(line)
        if found and status is None:
            status = found.group(1)
            continue
        listed = SPEC_SERVES.match(line)
        if listed:
            named |= goal_ids(listed.group(1))
    return named if status in SERVING_STATUSES else set()


def plan_serves(body: str) -> set[str]:
    """The goals a pull request's `## Plan` names in its `Serves:` line"""
    named: set[str] = set()
    for section in plan_section.plans(body or ""):
        for line in section.lines:
            field_ = PLAN_FIELD_SERVES.match(line)
            if field_:
                named |= goal_ids(field_.group(1))
    return named


def plan_rows(
    goals: list[Goal],
    *,
    open_issues: list[dict[str, Any]],
    opportunities: list[dict[str, Any]],
    plan_issues: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    specs: list[str],
    bot_login: str | None,
    wip: int | None,
    room: RoomReader,
    maintainers: frozenset[str] = frozenset(),
    checked: set[str] | None = None,
    into: dict[str, tuple[int, dt.datetime]] | None = None,
    report: ReportReader | None = None,
) -> list[PlanRow]:
    """One PLAN_DUE or PLAN_WAITS row per goal a trigger holds for and no open plan has; a
    PLAN_DUE row's dropped lists the items the goal's earlier plans dropped (spec 096). After
    the goal's newest plan closed as completed with a trusted outcome, the row follows it (its
    note ends `; follows #P`, with the outcome's `Still missing:` items); without an outcome,
    that plan reads PLAN_DONE and no `no-work` row is read for its goal (spec 097). report is
    spec 027's report, read once and only when a goal reaches the `stalled` and `no-work`
    triggers: a goal it reads stalled reads `stalled`, and one whose measure it reads met reads
    no `no-work` (#1764); main always passes it, and without one neither is read"""
    listed = {g.id for g in goals}
    cut = dropped_items(plan_issues, frozenset(listed), bot_login, maintainers)
    plans_of: dict[int, str] = {}  # each plan issue's goal
    newest = newest_plans(plan_issues, bot_login)  # each goal's newest plan issue
    planned: set[str] = set()  # goals with an open plan issue
    opened: dict[str, dt.datetime] = {}  # spec 106: when each goal's newest open plan was opened
    for issue in plan_issues:
        ident = plan_goal(issue, bot_login)
        if ident is None:
            continue
        plans_of[issue["number"]] = ident
        if issue["state"] == "OPEN":
            planned.add(ident)
            at = timestamp(issue["createdAt"])
            opened[ident] = max(opened.get(ident, at), at)
    # a replaced plan (spec 106) is neither declined nor answered: its goal's no-work trigger reads on
    declined = {
        g
        for g, i in newest.items()
        if i["state"] == "CLOSED" and i["stateReason"] == "NOT_PLANNED" and not replaced(i, bot_login)
    }
    finished: set[str] = set()  # goals whose newest plan reads PLAN_DONE `closed without an outcome`
    follows: dict[str, tuple[int, tuple[str, ...]]] = {}  # the plan a goal's next one follows, and what it left missing
    for ident, issue in newest.items():
        if issue["state"] != "CLOSED" or issue["stateReason"] != "COMPLETED":
            continue
        outcome = plan_outcome(issue, bot_login)
        if outcome is None:
            finished.add(ident)
        elif goal_check_holds(outcome.get("body") or ""):  # spec 106: the Met pull request waits
            finished.add(ident)
            if checked is not None:
                checked.add(ident)
        else:
            follows[ident] = (issue["number"], still_missing(outcome.get("body") or ""))

    def row(goal: Goal, state: str, note: str, number: int | None = None) -> PlanRow:
        dropped = cut.get(goal.id, ()) if state == "PLAN_DUE" else None  # spec 096: a PLAN_DUE row's alone
        if goal.id not in follows:
            return PlanRow(goal.id, state, goal.text, note, number, dropped=dropped)
        plan, missing = follows[goal.id]
        note = f"{note}; follows #{plan}"
        return PlanRow(goal.id, state, goal.text, note, number, dropped=dropped, follows=plan, missing=missing)

    served: set[str] = set()
    for text in specs:
        served |= spec_serves(text)
    for pull in pulls:
        served |= plan_serves(pull.get("body") or "")
    for opp in opportunities:
        if opp["state"] == "OPEN":
            served |= set(served_goals(opp, bot_login))
    requests: dict[str, int] = {}
    for issue in open_issues:
        triage = trusted_triage(issue, bot_login)  # D-16: a stranger's verdict serves nothing (#1384)
        read = None if triage is None else verdict_marks.read(triage["body"], verdict_marks.REPO)
        served |= set() if read is None else {goal.goal for goal in read.serves}
        item = filed_item(issue)
        here = (issue_repo(issue) or plan_marks.REPO).lower()  # the plan issues are this repo's
        ours = item is not None and item.plan.repo.lower() == here and item.plan.number in plans_of
        if item is not None and ours and item_text.by_trusted(issue, bot_login):
            served.add(plans_of[item.plan.number])
        if PLAN_LABEL not in labels(issue) or is_plan(issue, bot_login):
            continue
        if not trusted_author(issue):
            continue  # D-16: only the maintainer's side requests a plan
        named = goal_ids(issue.get("title") or "")
        if len(named) == 1 and named <= listed:
            (ident,) = named
            asked_at = timestamp(issue["createdAt"]) if issue.get("createdAt") else None
            if ident in opened and (asked_at is None or asked_at <= opened[ident]):
                continue  # S-106-10: a plan opened since the request answers it
            requests[ident] = min(requests.get(ident, issue["number"]), issue["number"])

    found: list[PlanRow] = []
    left: int | None = None  # the room under --wip, read once and only when a goal waits on it
    reports: dict[str, GoalReport] | None = None  # spec 027's report, read once and only when needed
    for goal in goals:
        if goal.state is not None:  # S-106-3: a met or dropped goal reads no trigger, a request's either
            continue
        if goal.id in requests:  # S-106-10: with or without an open plan, which the new one replaces
            number = requests[goal.id]
            found.append(row(goal, "PLAN_DUE", f"requested in #{number}", number))
            continue
        accepted = (into or {}).get(goal.id)
        latest = newest.get(goal.id)  # its newest plan in any state: a declined one answered it too
        if accepted is not None and (latest is None or accepted[1] > timestamp(latest["createdAt"])):
            found.append(row(goal, "PLAN_DUE", f"opportunity #{accepted[0]} accepted", accepted[0]))  # S-106-22
            continue
        if goal.id in planned:
            continue
        if goal.kind == "measure":  # spec 105: a standing measure is planned only on request
            continue
        reading = GoalReport("no measure", stalled=False)
        if report is not None:  # spec 027's report (#1764): a goal it leaves out can't be read
            reports = report() if reports is None else reports
            if goal.id not in reports:
                fail(f"retro gather --goals reported no {goal.id}, a goal the direction lists")
            reading = reports[goal.id]
        if reading.stalled:  # spec 028: a stalled goal is planned again, after a decline too
            trigger = "stalled"
        elif goal.id in served or goal.id in declined or goal.id in finished or reading.met:
            continue  # the outcome comes first, and a goal spec 027 reports met needs no work (spec 028)
        else:
            trigger = "no-work"
        if wip is not None:
            left = room(wip) if left is None else left
            if left <= 0:
                found.append(row(goal, "PLAN_WAITS", f"{trigger}; waits for room"))
                continue
        found.append(row(goal, "PLAN_DUE", trigger))
    found.sort(key=lambda r: PLAN_ORDER.index(r.state))
    return found


def dropped_items(
    plan_issues: list[dict[str, Any]],
    goals: frozenset[str],
    bot_login: str | None,
    maintainers: frozenset[str],
) -> dict[str, tuple[dict[str, Any], ...]]:
    """Each goal's items its plans dropped (spec 096): from every plan issue of the goal, open or
    closed as completed, whose newest answer is a partial accept, each as {plan, id, text}, the
    text from that plan's body, by plan number and then in Work order. A plan closed as not
    planned adds none: its decline already holds"""
    found: dict[str, list[dict[str, Any]]] = {}
    for issue in sorted(plan_issues, key=lambda i: int(i["number"])):
        if not is_plan(issue, bot_login) or (issue["state"] == "CLOSED" and issue["stateReason"] != "COMPLETED"):
            continue
        pair = plan_pair(issue, bot_login)
        if pair is None or pair.goal not in goals:
            continue
        answer = plan_answer(issue, bot_login, maintainers)
        if answer is None or answer.kind != "accept" or edited_after(issue, answer):
            continue
        reading = accept_of(answer, pair.work)
        if isinstance(reading, str) or not reading.dropped:
            continue
        # the dropped items' words, which the session reads to propose none of them again: the
        # Work section's text, as a writer reads it (spec 160 section 4)
        plan, _ = goal_plan.read(issue.get("body") or "")
        texts = {} if plan is None else {item.id: item.text for item in plan.items}
        for ident in reading.dropped:
            found.setdefault(pair.goal, []).append({"plan": issue["number"], "id": ident, "text": texts.get(ident, "")})
    return {goal: tuple(items) for goal, items in found.items()}


def dated(
    row: PlanRow,
    issue: dict[str, Any],
    now: dt.datetime,
    bot_login: str | None,
    maintainers: frozenset[str],
) -> PlanRow:
    """S-106-7, S-106-8: a PLAN_OPEN row with its answer date, its note ending `answer by
    <date>`, and PLAN_OVERDUE in its place once that date has ended in UTC. A re-checked plan's
    seven days count from its re-check, and one edited after its accept from that edit when it
    is newer than its revision (#2100), so a plan is never overdue the moment it re-opens; a
    held plan (PLAN_HELD, PLAN_HOLD_MET) has none"""
    if row.state != "PLAN_OPEN":
        return row
    said = said_of(issue, bot_login, maintainers)
    since = plan_rule.answered(timestamp(issue["createdAt"]), said).since
    if row.hold is not None and row.hold[1] is not None:  # spec 098: re-checked after its hold was met
        since = plan_rule.recheck_at(said, timestamp(row.hold[1])) or since
    if row.note == EDITED_AFTER_ACCEPT:
        since = max(since, timestamp(issue["lastEditedAt"]))
    state, day = plan_rule.due(said, since, now)  # S-160-25: model.derive's rule too
    note = "; ".join(part for part in (row.note, f"answer by {day.isoformat()}") if part)
    return replace(row, state=state, note=note, answer_by=day.isoformat())


# Where an accepted plan's filing stands, given the plan issue and the Work ids its accept kept,
# in Work order: (PLAN_ACCEPTED, PLAN_FILED, or PLAN_DONE, the note)
FilingReader = Callable[[dict[str, Any], tuple[str, ...]], tuple[str, str]]


def plan_state(
    issue: dict[str, Any],
    *,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str] = frozenset(),
    newest: bool = False,
    holds: HoldReader | None = None,
) -> PlanRow | None:
    """A plan issue's row; None for a plan closed but not as not planned, save its goal's
    newest plan closed as completed with no trusted outcome after its last close, which reads
    PLAN_DONE (spec 097), and for an open plan with no well-formed plan pair (spec 160: its
    goal, revision and Work ids come from the pair alone, and a malformed one is the triage
    read's MARKER_MALFORMED). A hold answer reads by holds (spec 098). The
    plan's goal isn't checked against the direction here: `script plans check` does, on its body"""
    goal = plan_goal(issue, bot_login)
    title = issue.get("title") or ""
    number = issue["number"]
    if issue["state"] == "CLOSED":
        if issue["stateReason"] == "COMPLETED" and newest and plan_outcome(issue, bot_login) is None:
            return PlanRow(goal, "PLAN_DONE", title, "closed without an outcome", number, "plan")
        if issue["stateReason"] != "NOT_PLANNED" or replaced(issue, bot_login):
            return None  # a replaced plan is no decline (spec 106)
        answer = plan_answer(issue, bot_login, maintainers)
        reason = (answer.reason or "") if answer is not None and answer.kind == "decline" else ""
        reason = reason or decline_reason(issue, bot_login) or "closed as not planned with no reason"
        return PlanRow(goal, "PLAN_DECLINED", title, reason, number, "plan")
    plan = plan_pair(issue, bot_login)
    if plan is None:
        return None
    answer = plan_answer(issue, bot_login, maintainers)
    if answer is None:
        return PlanRow(goal, "PLAN_OPEN", title, "", number, "plan")
    if answer.kind == "hold":
        if holds is None:
            fail(f"plan #{number} is held, and no hold reader was given")
        state, note, hold = held_row(issue, answer, bot_login, holds)
        return PlanRow(goal, state, title, note, number, "plan", hold=hold)
    if answer.kind != "accept":
        return PlanRow(goal, "PLAN_ANSWERED", title, answer.kind, number, "plan")
    if edited_after(issue, answer):
        return PlanRow(goal, "PLAN_OPEN", title, EDITED_AFTER_ACCEPT, number, "plan")
    reading = accept_of(answer, plan.work)
    if isinstance(reading, str):
        if unclear_asked(issue, bot_login, answer):
            return PlanRow(goal, "PLAN_OPEN", title, "unclear accept asked", number, "plan")
        return PlanRow(goal, "PLAN_ANSWERED", title, f"unclear accept: {reading}", number, "plan")
    state, note = filing(issue, reading.kept)  # the filing reader looks at the kept items alone
    if reading.dropped:
        note = "; ".join(part for part in (note, f"dropped: {', '.join(reading.dropped)}") if part)
    return PlanRow(goal, state, title, note, number, "plan", kept=reading.kept, dropped=reading.dropped)


def plan_rows_read(
    plan_issues: list[dict[str, Any]],
    newest: set[Any],
    *,
    bot_login: str | None,
    filing: FilingReader,
    maintainers: frozenset[str],
    holds: HoldReader | None,
    now: dt.datetime,
) -> list[PlanRow]:
    """Each plan issue's row, read one after another in plan_issues' order"""
    found: list[PlanRow] = []
    # S-106-10: of a goal's open plans, all but the newest read PLAN_REPLACED by it
    open_of: dict[str, list[dict[str, Any]]] = {}
    for issue in plan_issues:
        goal = plan_goal(issue, bot_login)
        if goal is not None and issue["state"] == "OPEN" and is_plan(issue, bot_login):
            open_of.setdefault(goal, []).append(issue)
    newer: dict[int, int] = {}
    for issues in open_of.values():
        ordered = sorted(issues, key=lambda i: (timestamp(i["createdAt"]), int(i["number"])))
        newer |= {int(i["number"]): int(ordered[-1]["number"]) for i in ordered[:-1]}
    for issue in plan_issues:
        if is_plan(issue, bot_login):
            row = plan_state(
                issue,
                bot_login=bot_login,
                filing=filing,
                maintainers=maintainers,
                newest=issue["number"] in newest,
                holds=holds,
            )
            if row is None:
                continue
            if int(issue["number"]) in newer:  # S-106-10: the newer plan of its goal replaces it
                row = replace(row, state="PLAN_REPLACED", note=f"by #{newer[int(issue['number'])]}")
            else:
                row = dated(row, issue, now, bot_login, maintainers)
            opener = item_text.login(issue.get("author"))
            found.append(replace(row, author=opener, association=str(issue.get("authorAssociation") or "NONE")))
    return found


def show_plan(row: PlanRow) -> str:
    if row.kind == "plan":
        note = "; ".join(part for part in (row.goal, row.note) if part)
        return f"#{row.number:<5} {row.state:<16} {row.title[:70]}  [{note}]"
    return f"{row.goal:<6} {row.state:<16} {row.title[:70]}  [{row.note}]"


@dataclass(frozen=True)
class ProductPlans:
    """What the product's open plans say (spec 106): the overdue ones, as owner/repo#P, and when
    each accepted plan was accepted, by (owner/repo lowercased, P)"""

    overdue: tuple[str, ...]
    accepted: dict[tuple[str, int], dt.datetime]


def read_product_plans(
    issues: dict[str, list[dict[str, Any]]],
    now: dt.datetime,
    bot_login: str | None,
    maintainers: frozenset[str],
    own: tuple[str, HoldReader, frozenset[str]] | None = None,
) -> ProductPlans:
    """S-106-9, S-106-14: each repo's open plan issues read as --plans reads them: overdue past
    its answer date, or accepted at its answer's time. own is the checkout's repo, its hold
    reader, and its direction's goals, so its plans read exactly as --plans prints them; another
    repo's held plan reads held, and its goals are each plan's own"""
    overdue: list[str] = []
    accepted: dict[tuple[str, int], dt.datetime] = {}
    for repo, plans in issues.items():
        for issue in plans:
            if issue.get("state") != "OPEN" or not is_plan(issue, bot_login):
                continue
            mine = own is not None and repo.lower() == own[0].lower()
            row = plan_state(
                issue,
                bot_login=bot_login,
                filing=lambda issue, plan: ("PLAN_FILED", ""),
                maintainers=maintainers,
                holds=own[1] if own is not None and mine else unmet,
            )
            if row is None:
                continue
            row = dated(row, issue, now, bot_login, maintainers)
            if row.state == "PLAN_OVERDUE":
                overdue.append(f"{repo}#{issue['number']}")
            answer = plan_answer(issue, bot_login, maintainers)
            if row.state in ("PLAN_ACCEPTED", "PLAN_FILED") and answer is not None and answer.kind == "accept":
                accepted[(repo.lower(), int(issue["number"]))] = answer.at
    return ProductPlans(tuple(sorted(overdue)), accepted)


def overdue_waits(rows: list[PlanRow], overdue: tuple[str, ...]) -> list[PlanRow]:
    """S-106-9: while a plan of the product reads PLAN_OVERDUE, a goal's no-work PLAN_DUE reads
    PLAN_WAITS `plan <owner/repo>#P overdue`; a request's PLAN_DUE stays"""
    if not overdue:
        return rows
    note = f"plan {overdue[0]} overdue"
    found = []
    for row in rows:
        automatic = row.kind == "goal" and row.state in ("PLAN_DUE", "PLAN_WAITS") and row.note.startswith("no-work")
        found.append(replace(row, state="PLAN_WAITS", note=note, dropped=None) if automatic else row)
    return found


def plan_json(row: PlanRow) -> dict[str, Any]:
    """A plan row's --json line: its opener and their author association, which the watch's
    trust reads (D-16, #1680), null on a goal's row; an accepted plan's row also has kept and
    dropped, and a PLAN_DUE row dropped, the items the goal's earlier plans dropped (spec 096)"""
    found: dict[str, Any] = {"goal": row.goal, "kind": row.kind, "number": row.number, "state": row.state}
    found.update(title=row.title, note=row.note, author=row.author, association=row.association)
    if row.kept is not None:
        found["kept"] = list(row.kept)
    if row.dropped is not None:
        found["dropped"] = list(row.dropped)
    if row.follows is not None:  # spec 097: the finished plan a goal's row follows, and what it left missing
        found.update(follows=row.follows, missing=list(row.missing or ()))
    if row.hold is not None:  # spec 098: a held plan's condition and when it was met
        found["hold"] = {"until": row.hold[0], "met_at": row.hold[1]}
    if row.answer_by is not None:  # spec 106: a PLAN_OPEN or PLAN_OVERDUE plan's answer date
        found["answer_by"] = row.answer_by
    return found
