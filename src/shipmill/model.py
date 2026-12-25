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
the direction's reads, the goal's state and the item graph; #3336: the land window's one rule,
S-159-17), and it imports each moved name back as the same object, so no importer changes. It
declares nothing of its own.
"""

from shipmill.domain.author import Association as Association
from shipmill.domain.author import Author as Author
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
from shipmill.domain.items.change import CHANGES as CHANGES
from shipmill.domain.items.change import Change as Change
from shipmill.domain.items.change import Commented as Commented
from shipmill.domain.items.change import CommentEdited as CommentEdited
from shipmill.domain.items.change import Created as Created
from shipmill.domain.items.change import Extract as Extract
from shipmill.domain.items.change import ItemClosed as ItemClosed
from shipmill.domain.items.change import Labelled as Labelled
from shipmill.domain.items.change import Linked as Linked
from shipmill.domain.items.change import Reopened as Reopened
from shipmill.domain.items.change import Unlinked as Unlinked
from shipmill.domain.items.change import apply_change as apply_change
from shipmill.domain.items.change import changed as changed
from shipmill.domain.items.change import created_facts as created_facts
from shipmill.domain.items.change import github_time as github_time
from shipmill.domain.items.goal import DirectionReads as DirectionReads
from shipmill.domain.items.goal import DirectionTree as DirectionTree
from shipmill.domain.items.goal import GoalEnd as GoalEnd
from shipmill.domain.items.goal import GoalFacts as GoalFacts
from shipmill.domain.items.goal import KeptDirection as KeptDirection
from shipmill.domain.items.goal_state import GOAL_STATES as GOAL_STATES
from shipmill.domain.items.goal_state import GoalState as GoalState
from shipmill.domain.items.goal_state import goal_state as goal_state
from shipmill.domain.items.graph import Action as Action
from shipmill.domain.items.graph import Answer as Answer
from shipmill.domain.items.graph import Because as Because
from shipmill.domain.items.graph import Detail as Detail
from shipmill.domain.items.graph import Edge as Edge
from shipmill.domain.items.graph import EdgeType as EdgeType
from shipmill.domain.items.graph import ItemGraph as ItemGraph
from shipmill.domain.items.graph import Node as Node
from shipmill.domain.items.graph import Record as Record
from shipmill.domain.items.graph import Take as Take
from shipmill.domain.items.holder import GOAL_HOLDER as GOAL_HOLDER
from shipmill.domain.items.holder import HEAD_HOLDER as HEAD_HOLDER
from shipmill.domain.items.holder import LINES as LINES
from shipmill.domain.items.holder import PRECEDENCE as PRECEDENCE
from shipmill.domain.items.holder import WHO_HOLDER as WHO_HOLDER
from shipmill.domain.items.holder import Condition as Condition
from shipmill.domain.items.holder import Holder as Holder
from shipmill.domain.items.holder import Who as Who
from shipmill.domain.items.holder import carrier as carrier
from shipmill.domain.items.holder import own_holder as own_holder
from shipmill.domain.items.holder import placed as placed
from shipmill.domain.items.item import LEGACY_CUTOFF as LEGACY_CUTOFF
from shipmill.domain.items.item import PULL_CLOSES as PULL_CLOSES
from shipmill.domain.items.item import Closed as Closed
from shipmill.domain.items.item import CloseEvent as CloseEvent
from shipmill.domain.items.item import Item as Item
from shipmill.domain.items.item import ItemFacts as ItemFacts
from shipmill.domain.items.item import LinkedPull as LinkedPull
from shipmill.domain.items.item import MergeState as MergeState
from shipmill.domain.items.item import PullFacts as PullFacts
from shipmill.domain.items.item import PullLink as PullLink
from shipmill.domain.items.item import PullState as PullState
from shipmill.domain.items.item import Remark as Remark
from shipmill.domain.items.item import Rollup as Rollup
from shipmill.domain.items.item import TextFacts as TextFacts
from shipmill.domain.items.item import Waiter as Waiter
from shipmill.domain.items.item import is_legacy as is_legacy
from shipmill.domain.items.item import opening as opening
from shipmill.domain.items.kind import Kind as Kind
from shipmill.domain.items.label import LabelName as LabelName
from shipmill.domain.items.label import Labels as Labels
from shipmill.domain.items.link import LinkKind as LinkKind
from shipmill.domain.items.source import AS_IS as AS_IS
from shipmill.domain.items.source import ItemSource as ItemSource
from shipmill.domain.items.source import ItemWrites as ItemWrites
from shipmill.domain.items.source import Known as Known
from shipmill.domain.items.source import Unread as Unread
from shipmill.domain.items.state import HANDOFF_KIND as HANDOFF_KIND
from shipmill.domain.items.state import LEGACY as LEGACY
from shipmill.domain.items.state import MARKER_MALFORMED as MARKER_MALFORMED
from shipmill.domain.items.state import NOTE_LISTS as NOTE_LISTS
from shipmill.domain.items.state import PLAN_ROW as PLAN_ROW
from shipmill.domain.items.state import UNREAD as UNREAD
from shipmill.domain.items.state import WAITING as WAITING
from shipmill.domain.items.state import Derivation as Derivation
from shipmill.domain.items.state import Handed as Handed
from shipmill.domain.items.state import PullRow as PullRow
from shipmill.domain.items.state import Rules as Rules
from shipmill.domain.items.state import Triaged as Triaged
from shipmill.domain.items.state import bound as bound
from shipmill.domain.items.state import handed as handed
from shipmill.domain.items.state import legacy_rule as legacy_rule
from shipmill.domain.items.state import owed as owed
from shipmill.domain.items.state import plan_waits as plan_waits
from shipmill.domain.items.state import prose_rule as prose_rule
from shipmill.domain.items.state import read_marks as read_marks
from shipmill.domain.items.state import trusts as trusts
from shipmill.domain.items.state import unread as unread
from shipmill.domain.items.state import waiting_holder as waiting_holder
from shipmill.domain.items.step import Step as Step
from shipmill.domain.items.verdict import QUEUED as QUEUED
from shipmill.domain.items.verdict import VERDICT_KEY_SCHEMA as VERDICT_KEY_SCHEMA
from shipmill.domain.items.verdict import VERDICT_WORDS as VERDICT_WORDS
from shipmill.domain.items.verdict import BaseHead as BaseHead
from shipmill.domain.items.verdict import StoredRefusal as StoredRefusal
from shipmill.domain.items.verdict import StoredVerdict as StoredVerdict
from shipmill.domain.items.verdict import VerdictKey as VerdictKey
from shipmill.domain.items.verdict import VerdictStore as VerdictStore
from shipmill.domain.items.walk import DIRECT_CLAUSES as DIRECT_CLAUSES
from shipmill.domain.items.walk import ClauseHold as ClauseHold
from shipmill.domain.items.walk import Frees as Frees
from shipmill.domain.items.walk import GateRecord as GateRecord
from shipmill.domain.items.walk import Next as Next
from shipmill.domain.items.walk import Placement as Placement
from shipmill.domain.items.walk import Reading as Reading
from shipmill.domain.items.walk import Walk as Walk
from shipmill.domain.items.walk import WalkReading as WalkReading
from shipmill.domain.items.walk import chain as chain
from shipmill.domain.items.walk import derive as derive
from shipmill.domain.items.walk import lapsed as lapsed
from shipmill.domain.items.walk import links as links
from shipmill.domain.items.walk import next_of as next_of
from shipmill.domain.items.window import Hold as Hold
from shipmill.domain.items.window import QueuedLine as QueuedLine
from shipmill.domain.items.window import WindowNow as WindowNow
from shipmill.domain.items.window import queued as queued
from shipmill.domain.marks.codec import AGENT_KIND as AGENT_KIND
from shipmill.domain.marks.codec import BODY as BODY
from shipmill.domain.marks.codec import FILED_KIND as FILED_KIND
from shipmill.domain.marks.codec import MARKS as MARKS
from shipmill.domain.marks.codec import READ_KIND as READ_KIND
from shipmill.domain.marks.codec import READ_VERSION as READ_VERSION
from shipmill.domain.marks.codec import READINGS_KIND as READINGS_KIND
from shipmill.domain.marks.codec import CommentRef as CommentRef
from shipmill.domain.marks.codec import KeyRule as KeyRule
from shipmill.domain.marks.codec import KeyType as KeyType
from shipmill.domain.marks.codec import Malformed as Malformed
from shipmill.domain.marks.codec import Marker as Marker
from shipmill.domain.marks.codec import MarkKey as MarkKey
from shipmill.domain.marks.codec import MarkKind as MarkKind
from shipmill.domain.marks.codec import MarkScalar as MarkScalar
from shipmill.domain.marks.codec import MarkSpot as MarkSpot
from shipmill.domain.marks.codec import MarkValue as MarkValue
from shipmill.domain.marks.codec import Token as Token
from shipmill.domain.marks.codec import Writer as Writer
from shipmill.domain.reference import GoalRef as GoalRef
from shipmill.domain.reference import ItemRef as ItemRef
