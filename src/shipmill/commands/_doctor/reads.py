"""What the rows read, each as the command gives it: GitHub through the person's gh, and git. A row reads
nothing itself but the files of the checkout"""

from collections.abc import Sequence
from typing import Protocol

from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.items.repo_labels import LabelledItems, RepoLabel


class Allowed(Protocol):
    """The merge methods the repository's settings allow"""

    @property
    def squash(self) -> bool: ...

    @property
    def merge(self) -> bool: ...


class Hub(Protocol):
    """`forge.doctor_hub.DoctorHub`: every read, none a write"""

    def open_issues(self, label: str) -> list[str]: ...

    def open_labelled_issues(self, label: str) -> Sequence[LabelledIssue]: ...

    def labelled_issues(self, label: str) -> Sequence[LabelledIssue]: ...

    def label_names(self) -> frozenset[str]: ...

    def described_labels(self) -> tuple[RepoLabel, ...]: ...

    def open_labelled(self, label: str) -> LabelledItems: ...

    def merge_methods(self) -> Allowed: ...


class Git(Protocol):
    """git in the checkout, as `host.git.Git` runs it"""

    def ok(self, *args: str) -> bool: ...

    def run(self, *args: str) -> str: ...

    def sha(self, rev: str = "HEAD") -> str: ...

    def remote_branch(self, branch: str) -> str | None: ...

    def default_branch(self) -> str: ...
