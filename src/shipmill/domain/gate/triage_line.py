"""One issue as `state triage` reads it, as `shipmill status`, the gate's walk and `items show` take it.

Moved from `triage_line.py` (spec 169, slice 20), which `status` once held (#3178): `status` builds it
from the triage read's rows in its process, and the walk from a printed line, which `domain.gate.item_status`
parses.
"""

import datetime as dt
from dataclasses import dataclass, field

from shipmill.domain.gate.start_record import Start
from shipmill.domain.grammar import NOTE_PULL, NOTE_WAIT
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_text import KEPT_NOTE
from shipmill.domain.reference import ItemRef

LINKED_STATES = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})  # whose note lists its pull requests
DONE = frozenset({"closed", "merged", "not_planned"})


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
    """S-094-3: the not-closed targets of a BLOCKED note, of this repo or another, and the open
    pull requests of an IN_PROGRESS or AGENT_DRAFT note; and the open opportunity issues a
    request triaged as an opportunity is grouped into (S-094-6, #1643). S-153-4: each parsed
    once here, and one item under two spellings of its repo is one, the first"""
    if issue.state == "TRIAGED" and issue.verdict == "opportunity" and not issue.proposal:
        return tuple(dict.fromkeys(ItemRef(repo, n) for n in issue.grouped))
    return note_waits(repo, issue.state, issue.note)


def note_waits(repo: str, state: str, note: str) -> tuple[ItemRef, ...]:
    """#2947: what an open issue's state note says it waits on, as `status --item` reads it: the
    open pull requests of an IN_PROGRESS or AGENT_DRAFT note, the not-closed targets of a BLOCKED
    note (an `unknown` one among them), of this repo or another; none for any other state"""
    if state in LINKED_STATES:
        found = [ItemRef(repo, int(n)) for n in NOTE_PULL.findall(note)]
    elif state == "BLOCKED":
        found = [ItemRef.parse(w["ref"]) for w in NOTE_WAIT.finditer(note) if w["state"].lower() not in DONE]
    else:
        found = []
    return tuple(dict.fromkeys(found))
