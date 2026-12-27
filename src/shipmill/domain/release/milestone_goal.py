"""Whether a milestone's goal is done (spec 022): the specs behind its issues are built, and every build
issue of theirs is in the candidate's base. `reconcile.release_goal` reads what these rules judge.

A spec belongs to a milestone when its Issues section names an issue of this repository in the milestone, or
when an issue in the milestone links the spec's file in its body. Specs are read at main's head. A milestone
that holds no spec is done as it was before: no open issues and at least one closed, which the caller checks
first"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import HOLD
from shipmill.domain.reference import ItemRef
from shipmill.domain.release.hub_items import MilestoneIssues, OpenIssue

SPECS = "docs/specs"
NOT_SPECS = ("TEMPLATE.md", "README.md")
_SPEC_NAME = r"(\d{3,})-[a-z0-9]+(?:-[a-z0-9]+)*\.md"
SPEC_FILE = re.compile(rf"^{_SPEC_NAME}$")
SPEC_LINK = re.compile(rf"{SPECS}/({_SPEC_NAME})")
STATUS = re.compile(r"^status: (\S+)$")
ISSUE_ITEM = re.compile(r"^- (?:([\w.-]+/[\w.-]+))?#(\d+)(?![\w])")


class GoalError(ShipmillError):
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
        """Its status; ShipmillError for one the spec gate doesn't know"""
        if self.status not in set(SpecStatus):
            known = ", ".join(SpecStatus)
            raise ShipmillError(f"{SPECS}/{self.file} says status {self.status!r}; a spec's status is one of {known}")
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
        raise ShipmillError(f"{SPECS}/{name} is not named NNN-<slug>.md")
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


def specs_of(texts: Sequence[tuple[str, str]], repo: str) -> list[Spec]:
    """The specs of texts, read in repo, by number"""
    return sorted((parse_spec(n, text, repo) for n, text in texts), key=lambda s: s.id)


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
class SpecWait:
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
class GoalVerdict:
    """A milestone with no open issues: the specs it holds, and what holds any of them"""

    milestone: str
    specs: tuple[SpecId, ...]
    waits: tuple[SpecWait, ...]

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


def held_by(issue: OpenIssue) -> str:
    if HOLD in issue.labels:
        return f"#{issue.number} holds it ({HOLD}): {issue.title}"
    return f"#{issue.number} waits on a decision: {issue.title}"


@dataclass(frozen=True, slots=True)
class ParkedMilestone:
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
        return [f"milestone {self.milestone}: {held_by(i)}" for i in self.issues]

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons)
