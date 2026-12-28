"""An issue found by its label, as a list of a repository's issues gives it"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.items.label import Labels


@dataclass(frozen=True, slots=True)
class LabelledIssue:
    number: int
    title: str
    body: str
    closed_at: dt.datetime | None = None  # None while open
    labels: Labels = Labels()  # empty where the read doesn't take them
    author: str | None = None  # its login as gh lists it, an App's as `app/<slug>`; None where the read doesn't take it

    @property
    def closed(self) -> bool:
        return self.closed_at is not None


@dataclass(frozen=True, slots=True)
class AuthoredIssue:
    """An issue with who opened it: whether the account is a Bot, and its author_association
    (OWNER, MEMBER, COLLABORATOR, CONTRIBUTOR, NONE, ...), as the issues REST endpoint gives them;
    login is the author's, which the trust read asks write access of (D-223), None unread"""

    issue: LabelledIssue
    bot: bool
    association: str
    login: str | None = None
