"""Whether a milestone's goal is done, read from the checkout and GitHub by `domain.release.milestone_goal`'s
rules (spec 022)"""

from collections.abc import Sequence
from typing import Protocol

from shipmill.domain import author as author_rules
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import HOLD, NEEDS_DECISION
from shipmill.domain.marks import thread_marks
from shipmill.domain.release.hub_items import CloseReason, IssueClose, IssueComment, MilestoneIssues
from shipmill.domain.release.milestone_goal import (
    GoalError,
    GoalVerdict,
    Holdup,
    ParkedMilestone,
    SpecStatus,
    SpecWait,
    belonging,
    specs_of,
)


class GoalHub(Protocol):
    """What a goal reads of GitHub"""

    def milestone_issues(self, title: str) -> MilestoneIssues:
        """The milestone's issues, open and closed"""
        ...

    def issue_closes(self, numbers: Sequence[int]) -> list[IssueClose]:
        """How each of the issues closed, by number"""
        ...

    def app_id(self, slug: str) -> int: ...


class Ancestry(Protocol):
    def is_ancestor(self, commit: str, of: str) -> bool: ...


class SpecFiles(Protocol):
    def specs_at(self, rev: str) -> list[tuple[str, str]]:
        """Each spec file's name and text at rev, by name; none when rev has no specs folder"""
        ...


def held(github: GoalHub, title: str, open_issues: int) -> ParkedMilestone | None:
    """The milestone as a hold when it has open issues and each carries the hold label or
    needs-decision; None when any open issue carries neither, or none is open. open_issues is
    the milestone's own count, which holds its open pull requests too: one the issue read
    leaves out is unfinished work, so the milestone is no hold. GoalError for a read that
    fails, as a goal's"""
    try:
        listed = github.milestone_issues(title)
    except ShipmillError as error:
        raise GoalError(str(error)) from error
    holding = (HOLD, NEEDS_DECISION)
    if not listed.open or len(listed.open) != open_issues:
        return None
    if any(not any(name in i.labels for name in holding) for i in listed.open):
        return None
    return ParkedMilestone(title, listed.open)


def confirmed(close: IssueClose, github: GoalHub, app_id: int | None) -> bool:
    """A comment after the issue's last close opening with the close-confirmed pair, by an OWNER,
    MEMBER, or COLLABORATOR or by the App of [agents] app_id (D-29). Spec 160 part 3d narrows
    D-29 to text the agent marked: the pair counts only in a comment carrying the agent marker,
    and a maintainer's hand-typed line counts for nothing (D18)"""
    if close.closed_at is None:
        return False
    for c in close.comments:
        confirms = thread_marks.opens(c.body, thread_marks.CLOSE_CONFIRMED)
        if c.created_at > close.closed_at and confirms and _trusted(c, github, app_id):
            return True
    return False


def _trusted(comment: IssueComment, github: GoalHub, app_id: int | None) -> bool:
    if author_rules.trusted(comment.association, comment.author, comment.bot):
        return True
    return comment.bot and app_id is not None and github.app_id(comment.author) == app_id


def _holdup(close: IssueClose, git: Ancestry, github: GoalHub, base: str, app_id: int | None) -> Holdup | None:
    if close.open:
        return Holdup.OPEN
    if close.reason is CloseReason.NOT_PLANNED:
        return None
    if any(git.is_ancestor(fix, base) for fix in close.fixes) or confirmed(close, github, app_id):
        return None
    return Holdup.NOT_IN_BASE if close.fixes else Holdup.NO_MERGED_PULL


def verdict(
    git: Ancestry,
    files: SpecFiles,
    github: GoalHub,
    title: str,
    head: str,
    base: str,
    where: str,
    app_id: int | None = None,
) -> GoalVerdict:
    """Whether the milestone, which has no open issues, holds a finished goal: its specs read
    at head (main's), their build issues' fixes looked for in base (the candidate's, which
    `where` names). With no spec in the repository, GitHub isn't asked anything more.
    GoalError for any of it that can't be read"""
    try:
        return _verdict(git, files, github, title, head, base, where, app_id)
    except GoalError:
        raise
    except ShipmillError as error:
        raise GoalError(str(error)) from error


def _verdict(
    git: Ancestry, files: SpecFiles, github: GoalHub, title: str, head: str, base: str, where: str, app_id: int | None
) -> GoalVerdict:
    texts = files.specs_at(head)
    if not texts:
        return GoalVerdict(title, (), ())
    listed = github.milestone_issues(title)
    specs = specs_of(texts, listed.repo)  # S-153-1: a spec's #N is an item of the milestone's repo
    members = belonging(specs, listed)
    waits: list[SpecWait] = []
    built = []
    for spec in members:
        status = spec.built()
        if status is SpecStatus.BUILT:
            built.append(spec)
        else:
            waits.append(SpecWait(spec.id, Holdup.NOT_BUILT, status=status))
    numbers = sorted({n for s in built for n in s.numbers(listed.repo)})
    closes = {c.number: c for c in github.issue_closes(numbers)} if numbers else {}
    for spec in built:
        for n in spec.numbers(listed.repo):
            holdup = _holdup(closes[n], git, github, base, app_id)
            if holdup is not None:
                waits.append(SpecWait(spec.id, holdup, issue=n, where=where))
                break
    waits.sort(key=lambda w: w.spec)
    return GoalVerdict(title, tuple(s.id for s in members), tuple(waits))
