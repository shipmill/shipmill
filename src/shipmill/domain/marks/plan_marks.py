"""A goal plan's markers as every reader reads them (#2960, spec 160 part 3c): the `plan`,
`plan-item`, `plan-revised`, `plan-replaced`, `plan-recheck`, `plan-outcome` and `goal-overdue`
kinds of `codec.MARKS`, read through `codec.opening` and written through
`codec.render`.

Each counts only as a pair that opens a text carrying the agent marker (D-62), as a verdict does
(`verdicts.read`): the opening pairs say what the text is, so a pair a text quotes further down
counts for nothing, and a text whose opening pair is malformed holds none. The lines a writer
puts under the pair (the plan's sections, a revision's or a re-check's words, an outcome's
`Goal check:` line) are for people; no state reader reads them. Whether the App or a trusted
person wrote the text stays each reader's own check (D-16).

The order of a filed plan item's pairs: its `item` pair first (`item_marks.read` reads the first
opening pair), its `plan-item` pair right under it; `item` here reads the `plan-item` pair from
the opening pairs past any well-formed pair of another kind, so each reader finds its own kind.

The writer: the product-intake session alone (spec 160 section 2, "Who writes the session's
kinds"), each pair the one `shipmill marker render <kind> key=value...` prints, at the top of
the text it posts through `shipmill gh`.
"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Malformed, Marker, Token
from shipmill.domain.reference import GoalRef, ItemRef

PLAN = "plan"
ITEM = "plan-item"
REVISED = "plan-revised"
REPLACED = "plan-replaced"
RECHECK = "plan-recheck"
OUTCOME = "plan-outcome"
OVERDUE = "goal-overdue"
KINDS = (PLAN, ITEM, REVISED, REPLACED, RECHECK, OUTCOME, OVERDUE)
# The ref keys (plan-item's plan, plan-replaced's by) read against the item's repo; a reader that
# reads no ref may read against this placeholder, as verdicts.REPO is
REPO = "shipmill/shipmill"
RELEASE = "release"  # a goal-overdue's horizon when it is the next release (`release=yes`)


@dataclass(frozen=True, slots=True)
class Plan:
    """What a plan marker says: the goal it plans, its revision, and its Work items' ids in order"""

    goal: str
    rev: int
    work: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Filed:
    """What a plan-item marker says: the plan whose Work item an issue was filed for, and the item"""

    plan: ItemRef
    work: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a plan-outcome marker says: the goal's check, holds, fails or unknown; None for a goal
    with no check"""

    goal_check: str | None

    @property
    def holds(self) -> bool:
        """spec 106: the goal's check holds, so the goal met waits on the maintainer's merge"""
        return self.goal_check == "holds"


@dataclass(frozen=True, slots=True)
class Overdue:
    """What a goal-overdue marker says: the goal past its horizon, and the horizon, a date or the
    next release, exactly one of them (the registry's `one_of`)"""

    goal: str
    by: dt.date | None
    release: bool

    @property
    def horizon(self) -> str:
        """The horizon as the goal rows compare it: the date, YYYY-MM-DD, or `release`"""
        return RELEASE if self.by is None else self.by.isoformat()


def _first(body: str, kind: str, repo: str) -> Marker | None:
    """The marker of the pair that opens body when it is a well-formed marker of kind; None
    otherwise, a malformed first pair included"""
    found = codec.opening(body, repo)
    first = found[0] if found else None
    return first if isinstance(first, Marker) and first.kind == kind else None


def _token(marker: Marker, key: str) -> str:
    found = marker.values.get(key)
    if not isinstance(found, Token):
        raise ShipmillError(f"a {marker.kind} marker's key {key} holds no token: {found!r}")
    return found.text


def _ref(marker: Marker, key: str) -> ItemRef:
    found = marker.values.get(key)
    if not isinstance(found, ItemRef):
        raise ShipmillError(f"a {marker.kind} marker's key {key} holds no item: {found!r}")
    return found


def of_plan(marker: Marker) -> Plan:
    """The plan a plan marker says"""
    if marker.kind != PLAN:
        raise ShipmillError(f"a {marker.kind} marker is no plan marker")
    goal, rev, work = (marker.values.get(k) for k in ("goal", "rev", "work"))
    if not isinstance(goal, GoalRef) or isinstance(rev, bool) or not isinstance(rev, int):
        raise ShipmillError(f"a plan marker holds a goal and a revision, got {dict(marker.values)!r}")
    if not isinstance(work, tuple) or not all(isinstance(one, Token) for one in work):
        raise ShipmillError(f"a plan marker's work holds work ids, got {work!r}")
    return Plan(str(goal), rev, tuple(one.text for one in work if isinstance(one, Token)))


def plan(body: str, repo: str = REPO) -> Plan | None:
    """The plan of the pair that opens body when it is a well-formed plan marker; None otherwise"""
    found = _first(body, PLAN, repo)
    return None if found is None else of_plan(found)


def item(body: str, repo: str) -> Filed | None:
    """The plan-item pair among the pairs that open body (a filed item opens with its `item`
    pair, this one right under it), its plan read as an item of repo, the item's own; None
    without one, or past a malformed pair, so a well-formed pair after it never counts"""
    for found in codec.opening(body, repo):
        if isinstance(found, Malformed):
            return None
        if found.kind == ITEM:
            return Filed(_ref(found, "plan"), _token(found, "work"))
    return None


def opens(body: str) -> bool:
    """Whether a well-formed pair of a plan kind opens body: a session's plan text, never a
    person's answer"""
    return any(isinstance(found, Marker) and found.kind in KINDS for found in codec.opening(body, REPO))


def revised(body: str) -> int | None:
    """The revision a plan-revised pair that opens body names; None for no revision"""
    found = _first(body, REVISED, REPO)
    if found is None:
        return None
    rev = found.values.get("rev")
    if isinstance(rev, bool) or not isinstance(rev, int):
        raise ShipmillError(f"a plan-revised marker names a revision, got {rev!r}")
    return rev


def replaced(body: str, repo: str = REPO) -> ItemRef | None:
    """The plan a plan-replaced pair that opens body names as the newer one, an item of repo;
    None for no such pair"""
    found = _first(body, REPLACED, repo)
    return None if found is None else _ref(found, "by")


def recheck(body: str) -> bool:
    """Whether a plan-recheck pair opens body"""
    return _first(body, RECHECK, REPO) is not None


def outcome(body: str) -> Outcome | None:
    """The outcome of a plan-outcome pair that opens body; None for no outcome"""
    found = _first(body, OUTCOME, REPO)
    if found is None:
        return None
    return Outcome(_token(found, "goal_check") if "goal_check" in found.values else None)


def overdue(body: str) -> Overdue | None:
    """The goal and horizon of a goal-overdue pair that opens body; None for no such pair"""
    found = _first(body, OVERDUE, REPO)
    if found is None:
        return None
    goal, by = found.values.get("goal"), found.values.get("by")
    if not isinstance(goal, GoalRef) or (by is not None and not isinstance(by, dt.date)):
        raise ShipmillError(f"a goal-overdue marker names a goal and a date or the release, got {dict(found.values)!r}")
    return Overdue(str(goal), by, found.values.get("release") is True)


def pair(kind: str, repo: str = REPO, **keys: object) -> str:
    """The visible line and the marker line of a plan kind, its refs written as items of repo:
    `codec.render` over `Marker.of`, as `shipmill marker render` prints it"""
    if kind not in KINDS:
        raise ShipmillError(f"{kind!r} is no plan kind")
    visible, line = codec.render(Marker.of(kind, repo, **keys))
    return f"{visible}\n{line}"
