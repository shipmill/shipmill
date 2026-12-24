"""The watch rows' parts the gate's walk reads an item by: a plan's and an opportunity's state
and its answer date, read from watch_state.py's PLANS, PLAN_STATE and OPPORTUNITY_STATE rows,
and the triage read's printed lines, which the walk reads as `Issue`s (`parse_issues`, moved here
from `status`, spec 169 slice 20, whose `status` reads the triage rows in its process).
What spec 088's `status --item` explained with went with it (spec 161, D-205). It only reads"""

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from shipmill.domain.gate.start_record import Start, parse_start
from shipmill.domain.gate.triage_line import TriageIssue as Issue
from shipmill.domain.gate.triage_line import kept_of
from shipmill.domain.grammar import LOGIN, REF
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_states import HOLDERS
from shipmill.domain.reference import ItemRef
from shipmill.errors import ReleaseError

# spec 088: the verdicts the triage read names on a TRIAGED line, the bold words the skills'
# triage comments start with (its TRIAGE_VERDICTS; tests/test_status_item.py keeps them equal)
TRIAGE_VERDICTS = frozenset(
    {"opportunity", "feature", "clarify", "needs a decision", "plan", "postponed", "won't fix", "duplicate", "upstream"}
)
# a team as @<org>/<team-slug>, as the WITH_PERSON line's teams name them (spec 036):
# triage_state.py's TEAM (tests/test_roles_wiring.py keeps them equal)
TEAM = re.compile(r"@[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
# S-130-9: the last line triage_state.py --wip --json prints, the room left under the limit
WIP_LINE = frozenset({"wip", "in_progress", "room", "ready"})
PARKED_DATE = re.compile(r"\d{4}-\d\d-\d\d")  # S-092-15: a TRIAGED line's "parked", the day it goes back


def parse_issues(text: str) -> list[Issue]:
    """The triage read's JSON lines as the walk reads them, each refused when the read doesn't write it"""
    found = (r for r in map(json.loads, text.splitlines()) if r)
    issues = []
    for r in found:
        if isinstance(r, dict) and "number" not in r and set(r) == WIP_LINE:
            continue  # S-130-9: the room --wip prints; each issue it counts says so on its own line
        people, teams = person_logins(r)
        verdict = r.get("verdict")
        if verdict is not None and (r["state"] != "TRIAGED" or verdict not in TRIAGE_VERDICTS):
            raise ReleaseError(f"triage_state.py printed a verdict it doesn't write: {r!r}")
        parent = parent_of(r)
        proposal, grouped = intake_of(r, verdict)
        title = r.get("title")
        if title is not None and not isinstance(title, str):
            raise ReleaseError(f"triage_state.py printed a title that isn't a string: {r!r}")
        number, state, note, closed = int(r["number"]), str(r["state"]), str(r["note"]), r.get("closed") is True
        parked = parked_of(r)
        holder = holder_of(r)
        kept = kept_of(state, verdict, proposal, note)
        start = start_of(r, number)
        flight = r.get("in_flight", False)
        if flight is not True and flight is not False:
            raise ReleaseError(f"triage_state.py printed an in_flight it doesn't write: {r!r}")
        issues.append(
            Issue(
                number,
                state,
                note,
                people,
                closed,
                teams,
                verdict,
                parent,
                proposal,
                grouped,
                title,
                parked,
                holder,
                kept,
                start,
                flight,
            )
        )
    return issues


def parent_of(raw: Mapping[str, Any]) -> ItemRef | None:
    """Spec 094: a line's "parent"; S-153-4: parsed with ItemRef.parse, None without one"""
    parent = raw.get("parent")
    if parent is None:
        return None
    if isinstance(parent, str) and REF.fullmatch(parent) is not None:
        return ItemRef.parse(parent)
    raise ReleaseError(f"triage_state.py printed a parent that is no owner/name#N: {raw!r}")


def start_of(raw: Mapping[str, Any], number: int) -> Start | None:
    """S-130-11: a line's start record, read as watch_state.py reads it; None without one"""
    if "start" not in raw:
        return None
    ((_, record),) = parse_start({str(number): raw["start"]})
    return record


def holder_of(raw: Mapping[str, Any]) -> Holder | None:
    """#2485: a line's "holder", the one triage_state.py computes (S-094-4's included); absent
    reads None, and a value no Holder names is malformed"""
    found = raw.get("holder")
    if found is None:
        return None
    if not isinstance(found, str) or found not in HOLDERS:
        raise ReleaseError(f"triage_state.py printed a holder it doesn't write: {raw!r}")
    return Holder(found)


def parked_of(raw: Mapping[str, Any]) -> dt.date | None:
    """S-092-15: a TRIAGED line's "parked", the UTC day it goes back to triage under
    --parked-days; absent reads None, and anything but a TRIAGED line's YYYY-MM-DD is malformed"""
    parked = raw.get("parked")
    if parked is None:
        return None
    if raw["state"] != "TRIAGED" or not isinstance(parked, str) or PARKED_DATE.fullmatch(parked) is None:
        raise ReleaseError(f"triage_state.py printed a parked it doesn't write: {raw!r}")
    try:
        return dt.date.fromisoformat(parked)
    except ValueError:
        raise ReleaseError(f"triage_state.py printed a parked it doesn't write: {raw!r}") from None


def intake_of(raw: Mapping[str, Any], verdict: str | None) -> tuple[bool, tuple[int, ...]]:
    """#1643: a TRIAGED line's "proposal" (true, on an opportunity or a plan) and "grouped" (a
    non-empty list of issue numbers, on an opportunity that is no proposal); either absent reads
    False and none, and anything else is malformed"""
    proposal, grouped = raw.get("proposal"), raw.get("grouped")
    if proposal is not None and (proposal is not True or verdict not in ("opportunity", "plan")):
        raise ReleaseError(f"triage_state.py printed a proposal it doesn't write: {raw!r}")
    if grouped is not None and (
        verdict != "opportunity"
        or proposal is not None
        or not isinstance(grouped, list)
        or not grouped
        or not all(type(n) is int and n > 0 for n in grouped)
    ):
        raise ReleaseError(f"triage_state.py printed a grouped it doesn't write: {raw!r}")
    return proposal is True, tuple(grouped or ())


def person_logins(raw: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A WITH_PERSON line's assignees and teams, whom it waits on, as watch_state.py reads them:
    assignees a list of logins, teams (spec 036, absent from a line without --role flags) a
    list of @org/team entries; the assignees may be empty only with a team. Anything else is
    malformed. Any other line has neither"""
    if raw["state"] != "WITH_PERSON":
        return (), ()
    found = raw.get("assignees")
    teams = raw.get("teams", [])
    if (
        not isinstance(found, list)
        or not all(isinstance(p, str) and LOGIN.fullmatch(p) for p in found)
        or not isinstance(teams, list)
        or not all(isinstance(t, str) and TEAM.fullmatch(t) for t in teams)
        or not (found or teams)
    ):
        raise ReleaseError(f"triage_state.py printed a WITH_PERSON line without its assignees or teams: {raw!r}")
    return tuple(found), tuple(teams)


# a #N of this repo in a row's subject or detail, never one of owner/repo#N
OWN_NUMBER = re.compile(r"(?<![\w/#])#(\d+)\b")


PLANS = "PLANS"  # watch_state.py's row `PLAN_DUE G-1; PLAN_ACCEPTED #N ...`, from intake_state.py --plans


def accepts(facts: Rowed, issue: Issue) -> str | None:
    """S-094-6: the verdict the maintainer accepts or declines on the issue: a plan, or an
    opportunity issue itself (labelled opportunity or goal-plan, #1643); None for any other,
    and for an opportunity accepted by the goal its accept names (#2009, #2068): its goal, or
    its goal proposal, holds it, as explain reads it; #2266: and for one kept open on a
    condition, which holds it"""
    if issue.state != "TRIAGED" or issue.verdict not in ("opportunity", "plan") or issue.kept is not None:
        return None
    if issue.verdict == "opportunity" and issue.number in opportunity_states(facts):
        return None
    return issue.verdict if issue.verdict == "plan" or issue.proposal else None


PLAN_STATE = "PLAN_STATE"
PLAN_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:(?P<state>PLAN_OPEN|PLAN_OVERDUE) answer_by=(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?P<edited> edited)?"  # #2100: its body edited after its accept, which reads unread
    r"|PLAN_REPLACED replaced_by=#(?P<by>[1-9]\d*)|PLAN_ANSWERED answer=(?P<answer>edit))"
)
# #2009: an accepted opportunity's state by the goal its accept names (watch_state.py's item_states)
OPPORTUNITY_STATE = "OPPORTUNITY_STATE"
OPPORTUNITY_PART = re.compile(
    r"#(?P<number>[1-9]\d*) (?:ACCEPTED_INTO goal=(?P<goal>G-[1-9]\d*)"
    r"|GOAL_PROPOSED proposal=#(?P<proposal>[1-9]\d*)|(?P<state>GOAL_PROPOSAL_DUE|NEEDS_GOAL))"
)
# #2068: the PLANS row's parts naming an accepted opportunity (watch_state.py's OPPORTUNITY_ACTION
# that OPPORTUNITY_PART reads)
OPPORTUNITY_ACTIONS = ("GOAL_PROPOSAL_DUE", "NEEDS_GOAL")


class ReadRow(Protocol):
    """A watch_state.py row as the row readers read it: a status Row or a gate Finding"""

    @property
    def state(self) -> str: ...
    @property
    def detail(self) -> str: ...


class Rowed(Protocol):
    """What the row readers read: the rows of a read, a status read's facts or the listing's
    walk rows (S-141-1)"""

    @property
    def rows(self) -> Sequence[ReadRow]: ...


def parts_of(facts: Rowed, state: str) -> list[str]:
    return [part for r in facts.rows if r.state == state for part in r.detail.split("; ") if part]


def unreadable(state: str, part: str) -> ReleaseError:
    return ReleaseError(f"watch_state.py's {state} row is unreadable: {part!r}")


def plan_states(facts: Rowed) -> dict[int, re.Match[str]]:
    """S-106-25: each open plan's answer date, or the plan that replaced it, from the watch's
    PLAN_STATE row"""
    found: dict[int, re.Match[str]] = {}
    for part in parts_of(facts, PLAN_STATE):
        plan = PLAN_PART.fullmatch(part)
        if plan is None:
            raise unreadable(PLAN_STATE, part)
        found[int(plan["number"])] = plan
    return found


def answer_dates(facts: Rowed) -> dict[int, str]:
    """S-094-17: each goal plan's answer date, "YYYY-MM-DD", from its own PLAN_STATE part when
    that is PLAN_OPEN or PLAN_OVERDUE, edited after its accept or not; a plan replaced or sent
    back has none, nor has one the row doesn't name (held, hold met, accepted, or left out of an
    --open-items read for an unreadable date); no read of its own"""
    return {n: plan["date"] for n, plan in plan_states(facts).items() if plan["state"] is not None}


def held_opportunities(facts: Rowed) -> list[str]:
    """#2068: the OPPORTUNITY_STATE parts a read holds without that row: the PLANS row's
    GOAL_PROPOSAL_DUE and NEEDS_GOAL parts. GOAL_PROPOSED comes from the row alone, which the
    --open-items read carries too (#2098): intake_state.py reads it only for an opportunity
    accepted with `accept new goal` whose parent is the App's open goal proposal (S-106-24),
    so `queue` and `status --item` read it alike (S-094-8); no read of its own"""
    return [
        f"#{n} {state}"
        for part in parts_of(facts, PLANS)
        for state in OPPORTUNITY_ACTIONS
        if part.startswith(f"{state} ")
        for n in OWN_NUMBER.findall(part)
    ]


def opportunity_states(facts: Rowed) -> dict[int, re.Match[str]]:
    """#2009: each accepted opportunity's state by the goal its accept names, from the watch's
    OPPORTUNITY_STATE row (an --item or --open-items read's, #2098), or, for one that row
    doesn't name, from the PLANS row (#2068, held_opportunities); no read of its own"""
    found: dict[int, re.Match[str]] = {}
    for part in [*held_opportunities(facts), *parts_of(facts, OPPORTUNITY_STATE)]:  # the row's last: it wins
        state = OPPORTUNITY_PART.fullmatch(part)
        if state is None:
            raise unreadable(OPPORTUNITY_STATE, part)
        found[int(state["number"])] = state
    return found


WAIT = re.compile(r"(?P<ref>[\w.-]+/[\w.-]+#\d+):(?P<state>\w+)")
