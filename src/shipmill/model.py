"""Spec 146: the model layer's module (`docs/domain-inventory.md`, Layers). One declaration of who
holds an open item, of the open item's record, and of the rules that fill its holder and chain.

It reads and never writes: it imports nothing that reads GitHub, git or the host, and nothing
from the modules that build the record from the repo's facts (`item_status`, `queue`). An issue
line's holder rule, `held_by`, stays in `triage_state.py`, which computes it for its JSON line;
the package reads its value as a `Holder` (S-094-4, #2485), as spec 127 reads the state table.

Spec 151: it declares a label's name and the labels an item carries, the one place a label's name
is compared, case-blind as GitHub compares it.

Spec 166 section 4: phase 4.0 splits it by concept into `domain/` (build 2: the codec, the grammar,
the references and the author; build 3: the item, its facts and changes, kind, label, holder,
state, step, link, the walk, the read path and the verdicts; build 4: the goal and its typed end,
the direction's reads, the goal's state and the item graph), and it imports each moved name back
as the same object, so no importer changes. The land window's one rule stays here, the one place
that builds its `queued:` line (S-159-17), until spec 166 places it.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.author import Association as Association
from shipmill.domain.author import Author as Author
from shipmill.domain.change import CHANGES as CHANGES
from shipmill.domain.change import Change as Change
from shipmill.domain.change import Commented as Commented
from shipmill.domain.change import CommentEdited as CommentEdited
from shipmill.domain.change import Created as Created
from shipmill.domain.change import Extract as Extract
from shipmill.domain.change import ItemClosed as ItemClosed
from shipmill.domain.change import Labelled as Labelled
from shipmill.domain.change import Linked as Linked
from shipmill.domain.change import Reopened as Reopened
from shipmill.domain.change import Unlinked as Unlinked
from shipmill.domain.change import apply_change as apply_change
from shipmill.domain.change import changed as changed
from shipmill.domain.change import created_facts as created_facts
from shipmill.domain.change import github_time as github_time
from shipmill.domain.codec import AGENT_KIND as AGENT_KIND
from shipmill.domain.codec import BODY as BODY
from shipmill.domain.codec import FILED_KIND as FILED_KIND
from shipmill.domain.codec import MARKS as MARKS
from shipmill.domain.codec import READ_KIND as READ_KIND
from shipmill.domain.codec import READ_VERSION as READ_VERSION
from shipmill.domain.codec import READINGS_KIND as READINGS_KIND
from shipmill.domain.codec import CommentRef as CommentRef
from shipmill.domain.codec import KeyRule as KeyRule
from shipmill.domain.codec import KeyType as KeyType
from shipmill.domain.codec import Malformed as Malformed
from shipmill.domain.codec import Marker as Marker
from shipmill.domain.codec import MarkKey as MarkKey
from shipmill.domain.codec import MarkKind as MarkKind
from shipmill.domain.codec import MarkScalar as MarkScalar
from shipmill.domain.codec import MarkSpot as MarkSpot
from shipmill.domain.codec import MarkValue as MarkValue
from shipmill.domain.codec import Token as Token
from shipmill.domain.codec import Writer as Writer
from shipmill.domain.goal import DirectionReads as DirectionReads
from shipmill.domain.goal import DirectionTree as DirectionTree
from shipmill.domain.goal import GoalEnd as GoalEnd
from shipmill.domain.goal import GoalFacts as GoalFacts
from shipmill.domain.goal import KeptDirection as KeptDirection
from shipmill.domain.goal_state import GOAL_STATES as GOAL_STATES
from shipmill.domain.goal_state import GoalState as GoalState
from shipmill.domain.goal_state import goal_state as goal_state
from shipmill.domain.grammar import COMMIT_OID as COMMIT_OID
from shipmill.domain.grammar import GOAL_ID as GOAL_ID
from shipmill.domain.grammar import LOGIN as LOGIN
from shipmill.domain.grammar import MENTIONED as MENTIONED
from shipmill.domain.grammar import NON_GOAL_ID as NON_GOAL_ID
from shipmill.domain.grammar import PERSON as PERSON
from shipmill.domain.grammar import REF as REF
from shipmill.domain.grammar import REPO as REPO
from shipmill.domain.grammar import SHA as SHA
from shipmill.domain.grammar import STAMP as STAMP
from shipmill.domain.grammar import UPGRADE_ID as UPGRADE_ID
from shipmill.domain.grammar import is_plain_repo as is_plain_repo
from shipmill.domain.grammar import plain_part as plain_part
from shipmill.domain.graph import Action as Action
from shipmill.domain.graph import Answer as Answer
from shipmill.domain.graph import Because as Because
from shipmill.domain.graph import Detail as Detail
from shipmill.domain.graph import Edge as Edge
from shipmill.domain.graph import EdgeType as EdgeType
from shipmill.domain.graph import ItemGraph as ItemGraph
from shipmill.domain.graph import Node as Node
from shipmill.domain.graph import Record as Record
from shipmill.domain.graph import Take as Take
from shipmill.domain.holder import GOAL_HOLDER as GOAL_HOLDER
from shipmill.domain.holder import HEAD_HOLDER as HEAD_HOLDER
from shipmill.domain.holder import LINES as LINES
from shipmill.domain.holder import PRECEDENCE as PRECEDENCE
from shipmill.domain.holder import WHO_HOLDER as WHO_HOLDER
from shipmill.domain.holder import Condition as Condition
from shipmill.domain.holder import Holder as Holder
from shipmill.domain.holder import Who as Who
from shipmill.domain.holder import carrier as carrier
from shipmill.domain.holder import own_holder as own_holder
from shipmill.domain.holder import placed as placed
from shipmill.domain.item import LEGACY_CUTOFF as LEGACY_CUTOFF
from shipmill.domain.item import PULL_CLOSES as PULL_CLOSES
from shipmill.domain.item import Closed as Closed
from shipmill.domain.item import CloseEvent as CloseEvent
from shipmill.domain.item import Item as Item
from shipmill.domain.item import ItemFacts as ItemFacts
from shipmill.domain.item import LinkedPull as LinkedPull
from shipmill.domain.item import MergeState as MergeState
from shipmill.domain.item import PullFacts as PullFacts
from shipmill.domain.item import PullLink as PullLink
from shipmill.domain.item import PullState as PullState
from shipmill.domain.item import Remark as Remark
from shipmill.domain.item import Rollup as Rollup
from shipmill.domain.item import TextFacts as TextFacts
from shipmill.domain.item import Waiter as Waiter
from shipmill.domain.item import is_legacy as is_legacy
from shipmill.domain.item import opening as opening
from shipmill.domain.kind import Kind as Kind
from shipmill.domain.label import LabelName as LabelName
from shipmill.domain.label import Labels as Labels
from shipmill.domain.link import LinkKind as LinkKind
from shipmill.domain.reference import GoalRef as GoalRef
from shipmill.domain.reference import ItemRef as ItemRef
from shipmill.domain.source import AS_IS as AS_IS
from shipmill.domain.source import ItemSource as ItemSource
from shipmill.domain.source import ItemWrites as ItemWrites
from shipmill.domain.source import Known as Known
from shipmill.domain.source import Unread as Unread
from shipmill.domain.state import HANDOFF_KIND as HANDOFF_KIND
from shipmill.domain.state import LEGACY as LEGACY
from shipmill.domain.state import MARKER_MALFORMED as MARKER_MALFORMED
from shipmill.domain.state import NOTE_LISTS as NOTE_LISTS
from shipmill.domain.state import PLAN_ROW as PLAN_ROW
from shipmill.domain.state import TRUSTED as TRUSTED
from shipmill.domain.state import UNREAD as UNREAD
from shipmill.domain.state import WAITING as WAITING
from shipmill.domain.state import Handed as Handed
from shipmill.domain.state import PullRow as PullRow
from shipmill.domain.state import Rules as Rules
from shipmill.domain.state import Triaged as Triaged
from shipmill.domain.state import bound as bound
from shipmill.domain.state import handed as handed
from shipmill.domain.state import legacy_rule as legacy_rule
from shipmill.domain.state import owed as owed
from shipmill.domain.state import plan_waits as plan_waits
from shipmill.domain.state import prose_rule as prose_rule
from shipmill.domain.state import read_marks as read_marks
from shipmill.domain.state import trusts as trusts
from shipmill.domain.state import unread as unread
from shipmill.domain.state import waiting_holder as waiting_holder
from shipmill.domain.step import Step as Step
from shipmill.domain.verdict import QUEUED as QUEUED
from shipmill.domain.verdict import VERDICT_KEY_SCHEMA as VERDICT_KEY_SCHEMA
from shipmill.domain.verdict import VERDICT_WORDS as VERDICT_WORDS
from shipmill.domain.verdict import BaseHead as BaseHead
from shipmill.domain.verdict import StoredRefusal as StoredRefusal
from shipmill.domain.verdict import StoredVerdict as StoredVerdict
from shipmill.domain.verdict import VerdictKey as VerdictKey
from shipmill.domain.verdict import VerdictStore as VerdictStore
from shipmill.domain.walk import DIRECT_CLAUSES as DIRECT_CLAUSES
from shipmill.domain.walk import ClauseHold as ClauseHold
from shipmill.domain.walk import Frees as Frees
from shipmill.domain.walk import GateRecord as GateRecord
from shipmill.domain.walk import Next as Next
from shipmill.domain.walk import Placement as Placement
from shipmill.domain.walk import Reading as Reading
from shipmill.domain.walk import Walk as Walk
from shipmill.domain.walk import WalkReading as WalkReading
from shipmill.domain.walk import chain as chain
from shipmill.domain.walk import derive as derive
from shipmill.domain.walk import lapsed as lapsed
from shipmill.domain.walk import links as links
from shipmill.domain.walk import next_of as next_of


@dataclass(frozen=True, slots=True)
class WindowNow:
    """Spec 056: the land window as one reader sees it at its clock: its zone, open or not, the
    next opening when closed, and when the spacing lets the next held merge through, each in the
    window's zone"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime


class Hold(StrEnum):
    """Why the land window holds a READY pull request"""

    CLOSED = "closed"  # S-056-4
    SPACING = "spacing"  # S-056-5


@dataclass(frozen=True, slots=True)
class QueuedLine:
    hold: Hold
    text: str


def queued(window: WindowNow, held: Sequence[str], now: dt.datetime) -> tuple[QueuedLine, ...]:
    """S-159-17, spec 056: the one window rule. The `queued:` line of a READY pull request with
    held labels at now, which makes it QUEUED: while the window is closed, and while it is open
    and the spacing's next held merge is later than now; none when nothing holds it, and it reads
    READY. `pr_gate.py`'s window step and every reader of a stored verdict apply it"""
    if not held:
        return ()
    if not window.open:
        opens = "doesn't open within a week" if window.opens is None else f"opens {window.opens:%Y-%m-%d %H:%M}"
        return (QueuedLine(Hold.CLOSED, f"held by the land window ({', '.join(held)}); {opens} {window.timezone}"),)
    if window.next_merge > now:
        spacing = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        return (QueuedLine(Hold.SPACING, spacing),)
    return ()
