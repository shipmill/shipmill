"""What a pull request changes, as GitHub gives it (specs 030, 063, 067, 083, 122): its files and their
diffs, the runs its body names, and the issue it is the spec for"""

from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels


@dataclass(frozen=True, slots=True)
class RepoPath:
    """A changed path relative to the repo's root, as git and GitHub spell it"""

    value: str

    def __post_init__(self) -> None:
        pure = PurePosixPath(self.value)
        if not self.value or self.value != self.value.strip() or pure.is_absolute() or ".." in pure.parts:
            raise ShipmillError(f"a changed path is relative to the repo's root, without '..'; got {self.value!r}")
        if str(pure) != self.value or self.value == ".":
            raise ShipmillError(f"a changed path is written as git writes it, such as src/x.py; got {self.value!r}")

    @classmethod
    def given(cls, text: str) -> RepoPath:
        """A path as a person types it: a leading ./ is dropped"""
        return cls(text.removeprefix("./"))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class FileChange:
    """A file a pull request changes, as GitHub's pull request files list it: its unified diff
    hunks in patch, None when GitHub gives none (a binary file, a diff too large), and its
    added plus deleted lines, None when GitHub's entry gives no count (spec 083)"""

    path: str
    status: str  # added, removed, modified, renamed, copied, changed
    patch: str | None = None
    previous: str | None = None  # a renamed file's old path
    lines: int | None = None

    @property
    def paths(self) -> tuple[str, ...]:
        """The paths the change touches: a rename touches its old path too"""
        return (self.path,) if self.previous is None else (self.path, self.previous)


@dataclass(frozen=True, slots=True)
class PullChange:
    """A pull request's change: the commit it branched from on its base (the merge base, the
    side its diff is against), its head commit, its files, its labels' names as GitHub
    spells them (S-030-23), its body, its base repo's owner/name (spec 063), and the number of
    files GitHub says it changes, None when its answer gives none (spec 083: the files list
    stops at 3000, so fewer listed than changed is a change that can't be measured)"""

    number: int
    base: str
    head: str
    files: tuple[FileChange, ...]
    labels: tuple[str, ...] = ()
    body: str = ""
    repo: str | None = None
    changed: int | None = None


@dataclass(frozen=True, slots=True)
class RunAttempt:
    """A workflow run as of one attempt: the workflow file it ran (its `path`) and the commit it
    ran at (spec 063)"""

    run: int
    attempt: int
    path: str
    head_sha: str


@dataclass(frozen=True, slots=True)
class RunJob:
    """A job of a run's attempt, by the name GitHub shows, with its status and conclusion"""

    name: str
    status: str
    conclusion: str | None

    @property
    def succeeded(self) -> bool:
        return self.status == "completed" and self.conclusion == "success"


@dataclass(frozen=True, slots=True)
class SpecIssue:
    """An issue a spec pull request's `Spec for #N` line names, as classify reads it (spec 067).
    A field GitHub gave no readable value for is None, and counts as not accepted: an issue with
    no labels read is no accepted opportunity, one with no author or body read no maintainer's
    (D-62). A GitHub body of null is an empty body, which reads"""

    number: int
    state: str | None  # open or closed, as GitHub's REST API spells it
    labels: Labels | None
    login: str | None  # the author's; None for a deleted account
    bot: bool | None  # whether the author is a Bot account, such as an App
    association: str | None  # the author's: OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...
    body: str | None
    kind: Kind = Kind.ISSUE  # S-153-2: pull when the number is a pull request's, not an issue's


@dataclass(frozen=True, slots=True)
class IssueParent:
    """An issue's parent, as GitHub's sub-issues read it (spec 122): its number, its repository
    as owner/name, its state (open or closed) and labels. A field GitHub gave no readable value
    for is None, and counts as not accepted"""

    number: int
    repo: str | None
    state: str | None
    labels: Labels | None
