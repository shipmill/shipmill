"""One of triage_state.py's JSON lines as `shipmill status`, the walk and `items show` read it.

Moved from `status` (#3178), which keeps it under its old name, so a reader of the line imports
neither the status report nor the gate behind it.
"""

import datetime as dt
from dataclasses import dataclass, field

from shipmill.model import Holder, ItemRef
from shipmill.start import Start


@dataclass(frozen=True, slots=True)
class Issue:
    """One of triage_state.py's JSON lines; note is its note, such as the pull requests that
    cover it (`#409:open`) or what a blocked issue waits on (`owner/repo#5:open`); assignees
    the logins a WITH_PERSON issue waits on (spec 017), empty for any other; teams the
    @org/team entries its roles resolve to (spec 036), which may stand without assignees;
    closed a closed issue's VETOED line (`"closed": true`, spec 030)"""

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
    # S-104-7: its line's title, as GitHub gave it, None on a line without one; shown text, so it
    # takes no part in comparing two lines
    title: str | None = field(default=None, compare=False)
    # S-092-15: the day a TRIAGED issue goes back to triage under [agents] parked_days, None
    # when it never does (parked_days 0, a proposal, a request handed to intake)
    parked: dt.date | None = None
    # #2485: its line's holder, S-094-4's included, which triage_state.py alone computes; None
    # on a line without one
    holder: Holder | None = None
    # #2266: the condition a TRIAGED opportunity issue is kept open on, its note's last part
    # "kept open until: <condition>"; None for any other
    kept: str | None = None
    # S-130-11: a candidate's start record, which triage_state.py gives a candidate for build
    # work alone; None for any other issue
    start: Start | None = None
    # S-130-9: triage_state.py --wip counts it among the agents' issues in progress ("in_flight")
    flight: bool = False
