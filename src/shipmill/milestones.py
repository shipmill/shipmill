"""Whether a milestone's goal is done (spec 022): the specs behind its issues are built, and
every build issue of theirs is in the candidate's base.

A spec belongs to a milestone when its Issues section names an issue of this repository in
the milestone, or when an issue in the milestone links the spec's file in its body. Specs
are read at main's head. A milestone that holds no spec is done as it was before: no open
issues and at least one closed, which the caller checks first.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill import label_registry, thread_marks
from shipmill.autonomy import HOLD_LABEL
from shipmill.errors import ReleaseError
from shipmill.fragments import AtRevision
from shipmill.github import CloseReason, GitHub, IssueClose, IssueComment, MilestoneIssues, OpenIssue
from shipmill.gitrepo import Git
from shipmill.model import ItemRef

SPECS = "docs/specs"
NOT_SPECS = ("TEMPLATE.md", "README.md")
_SPEC_NAME = r"(\d{3,})-[a-z0-9]+(?:-[a-z0-9]+)*\.md"
SPEC_FILE = re.compile(rf"^{_SPEC_NAME}$")
SPEC_LINK = re.compile(rf"{SPECS}/({_SPEC_NAME})")
STATUS = re.compile(r"^status: (\S+)$")
ISSUE_ITEM = re.compile(r"^- (?:([\w.-]+/[\w.-]+))?#(\d+)(?![\w])")
TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
DECISION_LABEL = label_registry.NEEDS_DECISION  # github-issue-triage's needs-decision.md, as walk.py names it


class GoalError(ReleaseError):
    """A milestone's goal that can't be read: a spec, a build issue, or how one closed. It
    fails the stable lane only, so rc and dev still release (spec 022); every other error,
    the milestone's own read included, fails the plan as before"""


class SpecStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    BUILT = "built"


@dataclass(frozen=True, slots=True, order=True)
class SpecId:
    number: int

    def __str__(self) -> str:
        return f"S-{self.number:03d}"


@dataclass(frozen=True, slots=True)
class Spec:
    id: SpecId
    file: str  # its name in docs/specs
    status: str  # as written; checked once the spec belongs to a milestone
    issues: tuple[ItemRef, ...]  # S-153-1: its Issues lines, #N an item of the repo it was read in

    def built(self) -> SpecStatus:
        """Its status; ReleaseError for one the spec gate doesn't know"""
        if self.status not in set(SpecStatus):
            known = ", ".join(SpecStatus)
            raise ReleaseError(f"{SPECS}/{self.file} says status {self.status!r}; a spec's status is one of {known}")
        return SpecStatus(self.status)

    def numbers(self, repo: str) -> list[int]:
        """Its build issues in this repository, in the order it lists them"""
        return [ref.number for ref in self.issues if ref == ItemRef(repo, ref.number)]


def parse_spec(name: str, text: str, repo: str) -> Spec:
    """The status line under the title and the Issues section's items, #N an item of repo, the
    one the milestone is read in; a line of another shape is the spec checker's to report, and is
    skipped here"""
    match = SPEC_FILE.match(name)
    if match is None:
        raise ReleaseError(f"{SPECS}/{name} is not named NNN-<slug>.md")
    status = ""
    section: str | None = None
    issues = []
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section is None and not status and (found := STATUS.match(line)):
            status = found.group(1)
        elif section == "Issues" and (item := ISSUE_ITEM.match(line.strip())) and int(item.group(2)) > 0:
            issues.append(ItemRef(item.group(1) or repo, int(item.group(2))))
    return Spec(SpecId(int(match.group(1))), name, status, tuple(issues))


def spec_texts(git: Git, rev: str) -> list[tuple[str, str]]:
    """Each spec file's name and text in docs/specs at rev, by name; none when rev has no such
    folder. A file not named NNN-<slug>.md is no spec: the spec checker reports it, and a
    repository that keeps other notes there plans as before (S-022-7)"""
    source = AtRevision(git, rev)
    if not source.has(SPECS):
        return []
    names = sorted(n for n in source.files(SPECS) if n not in NOT_SPECS and SPEC_FILE.match(n))
    return [(n, source.text(f"{SPECS}/{n}")) for n in names]


def specs_of(texts: Sequence[tuple[str, str]], repo: str) -> list[Spec]:
    """The specs of texts, read in repo, by number"""
    return sorted((parse_spec(n, text, repo) for n, text in texts), key=lambda s: s.id)


def specs_at(git: Git, rev: str, repo: str) -> list[Spec]:
    """The specs in docs/specs at rev, by number, read in repo (spec_texts)"""
    return specs_of(spec_texts(git, rev), repo)


def belonging(specs: Sequence[Spec], listed: MilestoneIssues) -> list[Spec]:
    """The specs of the milestone: each whose Issues section names one of its issues, or
    whose file one of its issues links"""
    numbers = {n for n, _ in listed.issues}
    linked = {m.group(1) for _, body in listed.issues for m in SPEC_LINK.finditer(body)}
    return [s for s in specs if s.file in linked or any(n in numbers for n in s.numbers(listed.repo))]


class Holdup(StrEnum):
    NOT_BUILT = "not built"
    OPEN = "open"
    NOT_IN_BASE = "not in base"
    NO_MERGED_PULL = "no merged pull request"


@dataclass(frozen=True, slots=True)
class Wait:
    """What holds one spec of a milestone: the first reason found"""

    spec: SpecId
    holdup: Holdup
    status: SpecStatus | None = None  # with NOT_BUILT
    issue: int | None = None  # with the others
    where: str = ""  # with NOT_IN_BASE: what the candidate's base is, such as the rc's tag

    def __str__(self) -> str:
        match self.holdup:
            case Holdup.NOT_BUILT:
                return f"{self.spec} is {self.status}, not built"
            case Holdup.OPEN:
                return f"{self.spec}'s #{self.issue} is open"
            case Holdup.NOT_IN_BASE:
                return f"{self.spec}'s #{self.issue} is not in {self.where}"
            case Holdup.NO_MERGED_PULL:
                return f"{self.spec}'s #{self.issue} closed with no merged pull request"


@dataclass(frozen=True, slots=True)
class Verdict:
    """A milestone with no open issues: the specs it holds, and what holds any of them"""

    milestone: str
    specs: tuple[SpecId, ...]
    waits: tuple[Wait, ...]

    @property
    def done(self) -> bool:
        return not self.waits

    @property
    def reasons(self) -> list[str]:
        """One line per spec that waits, `milestone <title>: <what holds it>`"""
        return [f"milestone {self.milestone}: {w}" for w in self.waits]

    @property
    def reason(self) -> str:
        if self.waits:
            return "; ".join(self.reasons)
        if self.specs:
            return f"milestone {self.milestone} built: {', '.join(str(s) for s in self.specs)}"
        return f"milestone {self.milestone} has no open issues"


@dataclass(frozen=True, slots=True)
class Held:
    """A milestone whose open issues each carry the hold label or needs-decision: an issue
    parked to stop a release is a hold, not unfinished work (spec 068, D-8)"""

    milestone: str
    issues: tuple[OpenIssue, ...]  # its open issues, every one held, by number

    @property
    def done(self) -> bool:
        return False

    @property
    def reasons(self) -> list[str]:
        """One line per issue: `milestone <title>: #N holds it (<label>): <issue title>`, or
        `#N waits on a decision: <issue title>`"""
        return [f"milestone {self.milestone}: {_held_by(i)}" for i in self.issues]

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons)


def _held_by(issue: OpenIssue) -> str:
    if HOLD_LABEL in issue.labels:
        return f"#{issue.number} holds it ({HOLD_LABEL}): {issue.title}"
    return f"#{issue.number} waits on a decision: {issue.title}"


def held(github: GitHub, title: str, open_issues: int) -> Held | None:
    """The milestone as a hold when it has open issues and each carries the hold label or
    needs-decision; None when any open issue carries neither, or none is open. open_issues is
    the milestone's own count, which holds its open pull requests too: one the issue read
    leaves out is unfinished work, so the milestone is no hold. GoalError for a read that
    fails, as a goal's"""
    try:
        listed = github.milestone_issues(title)
    except ReleaseError as error:
        raise GoalError(str(error)) from error
    holding = (HOLD_LABEL, DECISION_LABEL)
    if not listed.open or len(listed.open) != open_issues:
        return None
    if any(not any(name in i.labels for name in holding) for i in listed.open):
        return None
    return Held(title, listed.open)


def confirmed(close: IssueClose, github: GitHub, app_id: int | None) -> bool:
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


def _trusted(comment: IssueComment, github: GitHub, app_id: int | None) -> bool:
    if comment.association in TRUSTED:
        return True
    return comment.bot and app_id is not None and github.app_id(comment.author) == app_id


def _holdup(close: IssueClose, git: Git, github: GitHub, base: str, app_id: int | None) -> Holdup | None:
    if close.open:
        return Holdup.OPEN
    if close.reason is CloseReason.NOT_PLANNED:
        return None
    if any(git.is_ancestor(fix, base) for fix in close.fixes) or confirmed(close, github, app_id):
        return None
    return Holdup.NOT_IN_BASE if close.fixes else Holdup.NO_MERGED_PULL


def verdict(
    git: Git, github: GitHub, title: str, head: str, base: str, where: str, app_id: int | None = None
) -> Verdict:
    """Whether the milestone, which has no open issues, holds a finished goal: its specs read
    at head (main's), their build issues' fixes looked for in base (the candidate's, which
    `where` names). With no spec in the repository, GitHub isn't asked anything more.
    GoalError for any of it that can't be read"""
    try:
        return _verdict(git, github, title, head, base, where, app_id)
    except GoalError:
        raise
    except ReleaseError as error:
        raise GoalError(str(error)) from error


def _verdict(git: Git, github: GitHub, title: str, head: str, base: str, where: str, app_id: int | None) -> Verdict:
    texts = spec_texts(git, head)
    if not texts:
        return Verdict(title, (), ())
    listed = github.milestone_issues(title)
    specs = specs_of(texts, listed.repo)  # S-153-1: a spec's #N is an item of the milestone's repo
    members = belonging(specs, listed)
    waits: list[Wait] = []
    built = []
    for spec in members:
        status = spec.built()
        if status is SpecStatus.BUILT:
            built.append(spec)
        else:
            waits.append(Wait(spec.id, Holdup.NOT_BUILT, status=status))
    numbers = sorted({n for s in built for n in s.numbers(listed.repo)})
    closes = {c.number: c for c in github.issue_closes(numbers)} if numbers else {}
    for spec in built:
        for n in spec.numbers(listed.repo):
            holdup = _holdup(closes[n], git, github, base, app_id)
            if holdup is not None:
                waits.append(Wait(spec.id, holdup, issue=n, where=where))
                break
    waits.sort(key=lambda w: w.spec)
    return Verdict(title, tuple(s.id for s in members), tuple(waits))
