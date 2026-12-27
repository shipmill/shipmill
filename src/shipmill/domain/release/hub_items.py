"""What a release reads of GitHub, as records: a milestone and its issues, how an issue closed, the merged
pull requests a release ships with the issues they close, and an outcome labelled expedite. `forge.release_reads`
makes each from GitHub's answer"""

import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import EXPEDITE, FIXED_DATE, OPPORTUNITY, PLANNED


@dataclass(frozen=True, slots=True)
class Milestone:
    open_issues: int
    closed_issues: int


@dataclass(frozen=True, slots=True)
class OpenMilestone:
    """An open milestone: GitHub's number for it, which a rename names, its title, and how
    many of its issues are open"""

    number: int
    title: str
    open_issues: int


@dataclass(frozen=True, slots=True)
class OpenIssue:
    """An open issue of a milestone: its number, title, and labels (spec 068)"""

    number: int
    title: str
    labels: Labels


@dataclass(frozen=True, slots=True)
class MilestoneIssues:
    """The issues of a milestone, open and closed, with the repository they belong to, and
    the open ones with their titles and labels"""

    repo: str  # owner/name, as GitHub spells it
    issues: tuple[tuple[int, str], ...]  # (number, body)
    open: tuple[OpenIssue, ...] = ()  # by number


class CloseReason(StrEnum):
    """A closed issue's stateReason, as GitHub's GraphQL API names it"""

    COMPLETED = "COMPLETED"
    NOT_PLANNED = "NOT_PLANNED"
    DUPLICATE = "DUPLICATE"


@dataclass(frozen=True, slots=True)
class IssueComment:
    author: str  # the login; a Bot's without "[bot]", as GraphQL spells it
    bot: bool
    association: str  # OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...
    created_at: dt.datetime
    body: str
    # spec 160 section 3: its databaseId and lastEditedAt, which bind a reading to it; None where
    # the read gave none (never edited, for the latter)
    id: int | None = None
    edited: dt.datetime | None = None


@dataclass(frozen=True, slots=True)
class IssueClose:
    """How an issue closed: its reason, when it last closed, the commits known to close it
    (the merge commit of each merged pull request that closes it, and the commit that closed
    it), and its newest comments; reason and closed_at are None while it is open"""

    number: int
    reason: CloseReason | None
    closed_at: dt.datetime | None
    fixes: tuple[str, ...]  # full commit SHAs
    comments: tuple[IssueComment, ...]  # the newest COMMENTS_READ, oldest first

    @property
    def open(self) -> bool:
        return self.reason is None


@dataclass(frozen=True, slots=True)
class ShippedIssue:
    """An issue a merged pull request closes by GitHub's closing references, with its newest
    comments, oldest first, and its labels; repo is None for one of this repository (spec 059)"""

    number: int
    repo: str | None
    comments: tuple[IssueComment, ...]
    labels: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"{self.repo or ''}#{self.number}"


@dataclass(frozen=True, slots=True)
class ShippedPull:
    """A merged pull request a release may ship: the commit it landed as, when it merged, its
    newest comments, oldest first, and the issues it closes (spec 059)"""

    number: int
    merge: str  # the merge commit's full SHA
    merged_at: dt.datetime
    comments: tuple[IssueComment, ...]
    closes: tuple[ShippedIssue, ...]
    labels: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return f"#{self.number}"


@dataclass(frozen=True, slots=True)
class Closing:
    """An issue of an expedite outcome as it closed: its number, whether it is in this
    repository, when it last closed, and the merge commit of the pull request that closed it
    then; closed_at is None while it is open, merge None when no merged pull request closed it"""

    number: int
    here: bool
    closed_at: dt.datetime | None
    merge: str | None  # the merge commit's full SHA

    @property
    def open(self) -> bool:
        return self.closed_at is None


@dataclass(frozen=True, slots=True)
class Outcome:
    """An issue labelled expedite and its sub-issues (spec 070): its labels, the class labels a
    person added (the newest labeled event for each names a User, never a Bot), and how it and
    each sub-issue closed"""

    issue: Closing
    labels: Labels
    counted: frozenset[str]  # of EXPEDITE and FIXED_DATE, those a person added
    subs: tuple[Closing, ...]

    @property
    def number(self) -> int:
        return self.issue.number

    @property
    def expedite(self) -> bool:
        """An accepted opportunity of class expedite: labelled opportunity and planned, its
        expedite label a person's, and no fixed-date a person added beside it (S-070-1, S-070-2)"""
        accepted = OPPORTUNITY in self.labels and PLANNED in self.labels
        return accepted and EXPEDITE in self.counted and FIXED_DATE not in self.counted

    @property
    def completing(self) -> str | None:
        """The merge commit that completed the outcome: of the pull request that closed the
        last of its sub-issues to close, once all are closed, or with no sub-issue, the one that
        closed the opportunity itself; None while it isn't complete, or when no merged pull
        request of this repository closed it"""
        if not self.expedite:
            return None
        if not self.subs:
            last = self.issue
        elif any(s.open for s in self.subs):
            return None
        else:
            last = max(self.subs, key=lambda s: (s.closed_at or dt.datetime.min.replace(tzinfo=dt.UTC), s.number))
        return last.merge if last.here and not last.open else None
