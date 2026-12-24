"""What an open issue waits on, from its triage line's notes (spec 094): read by the gate's
walk and by `items show`. Spec 094's records went with `status --item`, `status --summary` and
`queue` (spec 161, D-205)"""

import re

from shipmill.domain.gate.triage_line import TriageIssue as Issue
from shipmill.item_status import (
    WAIT,
)
from shipmill.model import (
    ItemRef,
)

LINKED_STATES = frozenset({"IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"})  # its open pull requests, as --item reads
OPEN_PULL = re.compile(r"(?<![\w/])#(\d+):(?:open|draft)\b")
DONE = frozenset({"closed", "merged", "not_planned"})


def waits_on(repo: str, issue: Issue) -> tuple[ItemRef, ...]:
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
        found = [ItemRef(repo, int(n)) for n in OPEN_PULL.findall(note)]
    elif state == "BLOCKED":
        found = [ItemRef.parse(w["ref"]) for w in WAIT.finditer(note) if w["state"].lower() not in DONE]
    else:
        found = []
    return tuple(dict.fromkeys(found))
