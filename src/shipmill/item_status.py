"""Spec 088: why one open issue or pull request is not closed. `shipmill status --item REF`
reads the item's own state first (item_state), then the picture's readings an explanation uses
(status.Facts, without the host's checks, #1469), plus one `gh pr view` for a pull request and
the land window at now, and names the item's bucket and every condition that keeps it open,
each with who clears it and how. A closed item names its merged fix and the first release
that carries it, or that it closed without one (#2001). It only reads (S-088-12)."""

import re
from collections.abc import Sequence
from typing import Protocol

from shipmill.errors import ReleaseError
from shipmill.status import (
    Issue,
)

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
