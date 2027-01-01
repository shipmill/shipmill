"""#3843: what `shipmill status` answers from instead of GitHub, as this host's state folder keeps it: the
last full live read (`KeptReport`) and the rows of the gate's last walk
(`KeptWalk`), beside the gate's sweep, its triage readings (`IssueReadings`) and the item cache's list of the open
items (`Open`), each with when it was read. `store.kept_facts` reads them, and `ops.status_facts` puts them
together. #3920: the goals' report a full `state watch` read last (`KeptGoals`), the weekly retro's among them.
"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field

from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_plans import GOALS
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.agent_as_person import Flagged
from shipmill.domain.items.item import MergeState, PullFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.listing import Listing
from shipmill.domain.items.triage_shown import TriageRow

GOALS_PART = frozenset({GOALS, "PLANS"})  # #3920: the goals' report's rows, which only a full read makes (D-165)


@dataclass(frozen=True, slots=True)
class KeptPull:
    """An open pull request; merge is GitHub's mergeStateStatus (spec 166 Part 5 step 10: the
    item model's `MergeState`), base its base branch, ready whether it is labelled shipmill-ready
    (spec 040), maintainer whether it is labelled role:maintainer or human, which counts as it
    (spec 036, D-153)"""

    number: int
    draft: bool
    merge: MergeState
    base: str
    ready: bool = False
    maintainer: bool = False
    # spec 130: labelled needs-decision, its head branch (None: not read), and whether that head
    # is in another repo, which the start predicate's stack clause reads
    asked: bool = False
    branch: str | None = None
    fork: bool = False
    # #3235: shown text, never compared and never written to the kept report: the open items' list has it
    title: str | None = field(default=None, compare=False)
    # #3992: the goals its plan names as the last full read gave them; None: not read, or it changed since
    serves: tuple[str, ...] | None = field(default=None, compare=False)


@dataclass(frozen=True, slots=True)
class KeptReport:
    """What a full live read found: the watch's rows without this host's sections, triage's rows, the open
    pull requests, and the items an agent wrote as a person, None when that wasn't read (no App)"""

    at: dt.datetime
    rows: tuple[WatchRow, ...]
    issues: tuple[TriageRow, ...]
    pulls: tuple[KeptPull, ...]
    people: Flagged | None = None


@dataclass(frozen=True, slots=True)
class KeptWalk:
    """The rows of the tiers one walk of the gate read, and which tiers those are: a tier it read without a
    row had nothing to act on"""

    at: dt.datetime
    tiers: tuple[int, ...]
    rows: tuple[WatchRow, ...]


@dataclass(frozen=True, slots=True)
class KeptGoals:
    """#3920: the rows of the goals' report (GOALS_PART) one full `state watch` read found, none when it found
    none: the weekly retro's run keeps them, as `status --fresh` keeps its whole read, and no gate tick reads
    them (D-165)"""

    at: dt.datetime
    rows: tuple[WatchRow, ...]


@dataclass(frozen=True, slots=True)
class IssueReadings:
    """The gate's newest triage read: the open issues' rows, and whether it read with --trusted-only, where each
    outsider's is UNTRUSTED (D-16)"""

    at: dt.datetime
    issues: tuple[TriageRow, ...]
    trusted_only: bool = False


@dataclass(frozen=True, slots=True)
class Open:
    """The item cache's list of the open items, and what it knows of each pull request in it, with when it
    read that"""

    at: dt.datetime
    listing: Listing
    pulls: Mapping[int, tuple[dt.datetime, PullFacts]]

    def labelled(self, label: str) -> frozenset[int]:
        return frozenset(n for n, item in self.listing.items.items() if label in item.labels)

    @property
    def requests(self) -> frozenset[int]:
        return frozenset(n for n, item in self.listing.items.items() if item.kind is Kind.PULL)


@dataclass(frozen=True, slots=True)
class Kept:
    """What this host keeps of the repo, each part None when it keeps none"""

    report: KeptReport | None = None
    walk: KeptWalk | None = None
    swept: Swept | None = None
    readings: IssueReadings | None = None
    open: Open | None = None
    goals: KeptGoals | None = None

    @property
    def answers(self) -> bool:
        """Whether there is enough to answer from: the issues as some read placed them"""
        return self.report is not None or self.readings is not None
