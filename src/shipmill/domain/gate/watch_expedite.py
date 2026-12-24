"""Spec 169 slice 18 (S-169-29): the class of service of an accepted opportunity (spec 070), and the
rows of tiers 3 and 6 an expedite outcome's issue or pull request is in, cut in two. Lifted from
`state/watch.py`, which imports each name back.
"""

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from shipmill.domain.gate.watch_facts import Issue, WatchRefused, parse_time
from shipmill.domain.gate.watch_row import EXPEDITABLE, WatchRow, made
from shipmill.domain.grammar import LISTED_NUMBER
from shipmill.domain.items import label_registry

# an accepted opportunity is labelled both (D-10); its class is a label a person adds to it
OPPORTUNITY_LABEL = label_registry.OPPORTUNITY
PLANNED_LABEL = label_registry.PLANNED
EXPEDITE_LABEL = label_registry.EXPEDITE
FIXED_DATE_LABEL = label_registry.FIXED_DATE
CLASS_LABELS = (EXPEDITE_LABEL, FIXED_DATE_LABEL)

type ByPerson = Callable[[list[Any], str, str | None], bool]
"""Whether the newest event adding a label names a person, never the --bot-login: the triage read's
`added_by_person`, given by the caller until slice 7 moves it here"""

STANDARD = "standard"  # no class label that counts, or both: everything works as before spec 070
EXPEDITE = "expedite"
FIXED_DATE = "fixed date"
SUB_ISSUES_FIRST = 100  # an opportunity's sub-issues read; one with more is refused


@dataclass(frozen=True)
class Opportunity:
    """An open accepted opportunity with a class label (spec 070): the class labels that count,
    each added by a person (the newest labeled event for it names a User other than the
    --bot-login as its actor); whether it is in a milestone, and that milestone's due date as a
    UTC date (None in no milestone or one without); its sub-issues, and how many are open; and
    the sub-issues' numbers, its outcome's build issues (S-070-3)"""

    number: int
    counted: frozenset[str]
    milestone: bool
    due: dt.date | None
    subs: int
    open_subs: int
    outcome: frozenset[int] = frozenset()

    @property
    def conflict(self) -> bool:
        """Both class labels count: the opportunity reads as standard (S-070-2)"""
        return all(label in self.counted for label in CLASS_LABELS)

    @property
    def service(self) -> str:
        """Its class of service: expedite, fixed date, or standard (S-070-1)"""
        if self.conflict:
            return STANDARD
        if EXPEDITE_LABEL in self.counted:
            return EXPEDITE
        return FIXED_DATE if FIXED_DATE_LABEL in self.counted else STANDARD


def classed(issues: list[Issue]) -> list[int]:
    """The open accepted opportunities carrying a class label, whoever added it"""
    accepted = [i for i in issues if OPPORTUNITY_LABEL in i.labels and PLANNED_LABEL in i.labels]
    return sorted(i.number for i in accepted if any(label in i.labels for label in CLASS_LABELS))


def opportunity(repo: str, number: int, item: object, bot_login: str | None, by_person: ByPerson) -> Opportunity:
    """One issue of read_opportunities' answer, refused unless it has the fields asked for"""
    if not isinstance(item, dict):
        raise WatchRefused(f"gh api graphql printed {str(item)[:200]} for {repo}#{number}")
    labels = (item.get("labels") or {}).get("nodes")
    subs = item.get("subIssues")
    events = (item.get("timelineItems") or {}).get("nodes")
    milestone = item.get("milestone")
    if (
        not isinstance(labels, list)
        or not isinstance(subs, dict)
        or not isinstance(subs.get("nodes"), list)
        or not isinstance(events, list)
        or not (milestone is None or isinstance(milestone, dict))
    ):
        raise WatchRefused(f"gh api graphql printed {str(item)[:200]} for {repo}#{number}")
    if (subs.get("pageInfo") or {}).get("hasNextPage"):
        raise WatchRefused(f"{repo}#{number} has more than {SUB_ISSUES_FIRST} sub-issues")
    names = {label.get("name") for label in labels if isinstance(label, dict)}
    counted = frozenset(x for x in CLASS_LABELS if x in names and by_person(events, x, bot_login))
    due_on = None if milestone is None else milestone.get("dueOn")
    due = None if not due_on else parse_time(str(due_on)).astimezone(dt.UTC).date()
    states = [s.get("state") for s in subs["nodes"] if isinstance(s, dict)]
    numbers = [
        (s.get("number"), (s.get("repository") or {}).get("nameWithOwner"))
        for s in subs["nodes"]
        if isinstance(s, dict)
    ]
    if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 and isinstance(r, str) for n, r in numbers):
        raise WatchRefused(f"gh api graphql printed a sub-issue without its number or repo for {repo}#{number}")
    # a sub-issue in another repo is no issue of this one, whatever its number
    outcome = frozenset(n for n, r in numbers if isinstance(n, int) and str(r).lower() == repo.lower())
    return Opportunity(number, counted, milestone is not None, due, len(states), states.count("OPEN"), outcome)


# the rows of tiers 3 and 6 an expedite outcome's issue or pull request can be in (S-070-3)
BY_PULL = frozenset({"LAND_DUE", "PRS_OPEN", "AGENT_DRAFT"})  # rows naming pull requests, not issues


def listed_numbers(row: WatchRow) -> tuple[str, list[int]] | None:
    """An expeditable row's issues or pull requests, with the prefix its detail keeps: an ISSUES
    row's `STATE ` and its `#N ...`, PRS_OPEN's and AGENT_DRAFT's `#N ...`, LAND_DUE's subject.
    None for a row of any other shape, as SPEC_UNSPLIT's, which names a spec"""
    if row.state == "LAND_DUE":
        found = LISTED_NUMBER.fullmatch(row.subject)
        return ("", [int(found.group(1))]) if found else None
    head, _, rest = row.detail.partition(" ") if row.state == "ISSUES" else ("", "", row.detail)
    words = rest.split(" ")
    if not rest or not all(LISTED_NUMBER.fullmatch(w) for w in words):
        return None
    return (f"{head} " if head else "", [int(w[1:]) for w in words])


def expedite_marked(
    rows: list[WatchRow], issues: frozenset[int], closing: Mapping[int, frozenset[int]]
) -> list[WatchRow]:
    """S-070-3: each row of tier 3 or 6 cut in two, an expedite row naming the issues of an
    expedite outcome (issues) or the pull requests closing one (closing), and the row of the
    others, which stays as it was; a row naming none stays whole, and every other row as it is"""
    marked: list[WatchRow] = []
    for row in rows:
        listed = listed_numbers(row) if row.state in EXPEDITABLE else None
        if listed is None:
            marked.append(row)
            continue
        prefix, numbers = listed
        if row.state in BY_PULL:
            fast = [n for n in numbers if closing.get(n, frozenset()) & issues]
        else:
            fast = [n for n in numbers if n in issues]
        if not fast:
            marked.append(row)
            continue
        if row.state == "LAND_DUE":
            marked.append(replace(row, expedite=True))
            continue
        slow = [n for n in numbers if n not in fast]
        for part, flag in ((fast, True), (slow, False)):
            if part:
                heads = tuple((n, sha) for n, sha in row.heads if n in part)
                detail = prefix + " ".join(f"#{n}" for n in part)
                marked.append(replace(row, detail=detail, heads=heads, expedite=flag))
    return marked


# -- the classes that wait on the maintainer --------------------------------------------------

AT_RISK_DAYS = 2  # a fixed date this many days away or fewer, or past, with work open, is at risk
CLASS_STATES = ("CLASS_CONFLICT", "FIXED_DATE_AT_RISK", "FIXED_DATE_NO_DATE")


def class_rows(opportunities: list[Opportunity], now: dt.datetime) -> list[WatchRow]:
    """S-070-2, S-070-11, S-070-12: the classes that wait on the maintainer's choice, each an
    action but never an agent's, since no session makes that choice: CLASS_CONFLICT for both
    labels, and for a fixed date FIXED_DATE_NO_DATE without a due date, FIXED_DATE_AT_RISK when it
    is AT_RISK_DAYS away or fewer, or past, while a sub-issue is open or none was filed"""
    rows: list[WatchRow] = []
    today = now.astimezone(dt.UTC).date()
    for o in sorted(opportunities, key=lambda o: o.number):
        subject = f"#{o.number}"
        if o.conflict:
            detail = f"labelled both {EXPEDITE_LABEL} and {FIXED_DATE_LABEL}: reads as {STANDARD}"
            fix = f"remove one of `{EXPEDITE_LABEL}` and `{FIXED_DATE_LABEL}` from #{o.number}"
            rows.append(made("CLASS_CONFLICT", subject, detail, fix))
        elif o.service == FIXED_DATE and o.due is None:
            where = "its milestone has no due date" if o.milestone else "it is in no milestone"
            rows.append(made("FIXED_DATE_NO_DATE", subject, where, f"set the due date of #{o.number}'s milestone"))
        elif o.service == FIXED_DATE and o.due is not None and (o.due - today).days <= AT_RISK_DAYS:
            if o.open_subs or not o.subs:
                detail = f"due {o.due:%Y-%m-%d}, {o.open_subs} build issues open"
                late = f"expedite #{o.number} or move its milestone's due date"
                rows.append(made("FIXED_DATE_AT_RISK", subject, detail, late))
    return rows
