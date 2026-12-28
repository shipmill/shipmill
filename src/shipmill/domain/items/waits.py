"""D-245 (#3760, S-094-18): what an open issue waits on, one rule that `items show` (`walk.derive`), the
gate's listing and the tick's items (`domain.gate.triage_line.waits_on`) all call, each from the data its
own read holds: the not-closed targets of the issue's blocked-by relations and of shipmill's marks (the
`item depends=` pair of shipmill's own body, the App's `waits-on` comment), its open sub-issues, and what its
state note adds (`note_adds`). It reads plain data, never a forge or a store."""

from collections.abc import Collection, Iterable

from shipmill.domain.grammar import NOTE_PULL
from shipmill.domain.reference import ItemRef

LINKED_STATES = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})  # whose note lists its pull requests


def open_waits(
    ref: ItemRef,
    *,
    blocked_by: Iterable[ItemRef] = (),
    marks: Iterable[ItemRef] = (),
    sub_issues: Iterable[ItemRef] = (),
    added: Iterable[ItemRef] = (),
    closed: Collection[ItemRef] = frozenset(),
) -> tuple[ItemRef, ...]:
    """D-245: the items an open issue waits on, in this order: its blocked-by relations' targets, its marks'
    targets, its sub-issues, then what its state note adds; each once (one item under two spellings of its
    repo is one, the first), the issue itself none, and none its caller's read knows ``closed``. A target
    the read holds no state for waits, as a hold whose state couldn't be read does"""
    found = dict.fromkeys((*blocked_by, *marks, *sub_issues, *added))
    return tuple(r for r in found if r != ref and r not in closed)


def note_adds(repo: str, state: str | None, note: str | None, grouped: Iterable[int] = ()) -> tuple[ItemRef, ...]:
    """D-245: what an open issue's state note adds to what it waits on: the open (or draft) pull requests of
    an IN_PROGRESS or AGENT_DRAFT note, of repo, then the open opportunity issues of repo a request triaged
    as an opportunity is grouped into (S-094-6, #1643), which its caller reads off its line. A BLOCKED
    note adds nothing: the relations, marks and sub-issues it names are open_waits' own"""
    pulls = [ItemRef(repo, int(n)) for n in NOTE_PULL.findall(note or "")] if state in LINKED_STATES else []
    return tuple(dict.fromkeys((*pulls, *(ItemRef(repo, n) for n in grouped))))
