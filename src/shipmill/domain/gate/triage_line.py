"""One issue as `state triage` reads it, as `shipmill status`, the gate's walk and `items show` take it.

Moved from `triage_line.py` (spec 169, slice 20), which `status` once held (#3178): `status` builds it
from the triage read's rows in its process, and the walk from a printed line, which `domain.gate.item_status`
parses.
"""

import datetime as dt
from dataclasses import dataclass, field

from shipmill.domain.gate.start_record import Start, start_of
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.triage_text import KEPT_NOTE
from shipmill.domain.items.waits import note_adds, open_waits
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class TriageIssue:
    """One issue as triage reads it, `status.Issue` (`watch_facts.Issue` holds that name in this
    area, S-170-9); note is its note, such as the pull requests that cover it (`#409:open`) or
    what a blocked issue waits on (`owner/repo#5:open`); assignees the logins a WITH_PERSON issue
    waits on (spec 017), empty for any other; teams the @org/team entries its roles resolve to
    (spec 036), which may stand without assignees; closed a closed issue's VETOED line
    (`"closed": true`, spec 030)"""

    number: int
    state: str
    note: str = ""
    assignees: tuple[str, ...] = ()
    closed: bool = False
    teams: tuple[str, ...] = ()
    verdict: str | None = None  # spec 088: a TRIAGED line's verdict, one of TRIAGE_VERDICTS
    parent: ItemRef | None = None  # spec 094: the open issue it is a sub-issue of; S-153-4
    # #1643: a TRIAGED opportunity or plan that is itself the maintainer's to accept or decline
    # (labelled opportunity or goal-plan), and the open opportunity issues that name a request
    proposal: bool = False
    grouped: tuple[int, ...] = ()
    # S-104-7: its title, as GitHub gave it, None without one; shown text, so it takes no part in
    # comparing two issues
    title: str | None = field(default=None, compare=False)
    # S-092-15: the day a TRIAGED issue goes back to triage under [agents] parked_days, None
    # when it never does (parked_days 0, a proposal, a request handed to intake)
    parked: dt.date | None = None
    # #2485: its holder, S-094-4's included, which the triage read alone computes; None without one
    holder: Holder | None = None
    # #2266: the condition a TRIAGED opportunity issue is kept open on, its note's last part
    # "kept open until: <condition>"; None for any other
    kept: str | None = None
    # S-130-11: a candidate's start record, which the triage read gives a candidate for build
    # work alone; None for any other issue
    start: Start | None = None
    # S-130-9: the triage read with a wip counts it among the agents' issues in progress ("in_flight")
    flight: bool = False
    # S-094-18 (D-245): the not-closed targets of its blocked-by relations and of its marks, and its open
    # sub-issues, as the triage read read them; none where it has none
    blocked_by: tuple[ItemRef, ...] = ()
    depends: tuple[ItemRef, ...] = ()
    sub_issues: tuple[ItemRef, ...] = ()


def issue_of(row: TriageRow) -> TriageIssue:
    """A triage row as the summary reads an issue: its state and note, whom a WITH_PERSON issue
    waits on, and what an intake or a start record adds; its title is shown text, never compared"""
    parent = None if row.parent is None else ItemRef.parse(row.parent)
    parked = None if row.parked is None else dt.date.fromisoformat(row.parked)
    start = None if row.start is None else start_of(str(row.number), dict(row.start))
    holder = Holder(row.holder) if row.holder else None
    return TriageIssue(
        row.number,
        row.state,
        row.note,
        tuple(row.assignees or ()),
        row.closed,
        tuple(row.teams or ()),
        row.verdict,
        parent,
        row.proposal,
        tuple(row.grouped or ()),
        row.title,
        parked,
        holder,
        kept_of(row.state, row.verdict, row.proposal, row.note),
        start,
        row.in_flight,
        tuple(ItemRef.parse(r) for r in row.blocked_by or ()),  # S-094-18
        tuple(ItemRef.parse(r) for r in row.depends or ()),
        tuple(ItemRef.parse(r) for r in row.sub_issues or ()),
    )


def kept_of(state: str, verdict: str | None, proposal: bool, note: str) -> str | None:
    """#2266: the condition a TRIAGED opportunity issue (a proposal) is kept open on, from its
    note's last part, which the triage read writes only from a trusted triage comment's line:
    the rest of the note after the first `kept open until: ` that starts it or follows `; `, when
    that rest starts with a visible character; None for any other issue, or a note without it.
    Read without `re`, which `domain` leaves to the grammar and the codec (S-166-9)"""
    if state != "TRIAGED" or verdict != "opportunity" or not proposal:
        return None
    starts = [len(KEPT_NOTE)] if note.startswith(KEPT_NOTE) else []
    after = f"; {KEPT_NOTE}"
    at = note.find(after)
    while at != -1:
        starts.append(at + len(after))
        at = note.find(after, at + 1)
    for start in starts:
        if note[start : start + 1] and not note[start].isspace():
            return note[start:]
    return None


def waits_on(repo: str, issue: TriageIssue) -> tuple[ItemRef, ...]:
    """S-094-18 (D-245): what an open issue of the triage read's lines waits on, by the one rule
    (`domain.items.waits.open_waits`): the not-closed targets of its blocked-by relations and marks and its
    open sub-issues, as its line names them, then what its note adds (note_adds), the open opportunity
    issues a request triaged as an opportunity is grouped into among them (S-094-6, #1643). S-153-4: each
    parsed once, and one item under two spellings of its repo is one, the first"""
    request = issue.state == "TRIAGED" and issue.verdict == "opportunity" and not issue.proposal
    added = note_adds(repo, issue.state, issue.note, issue.grouped if request else ())
    return open_waits(
        ItemRef(repo, issue.number),
        blocked_by=issue.blocked_by,
        marks=issue.depends,
        sub_issues=issue.sub_issues,
        added=added,
    )


def note_waits(repo: str, state: str, note: str) -> tuple[ItemRef, ...]:
    """#2947, D-245: what an open issue's state note adds to what it waits on, as `items show` reads it
    beside its facts: the open pull requests of an IN_PROGRESS or AGENT_DRAFT note (note_adds); a BLOCKED
    note adds nothing, its relations, marks and sub-issues being the facts' own"""
    return note_adds(repo, state, note)
