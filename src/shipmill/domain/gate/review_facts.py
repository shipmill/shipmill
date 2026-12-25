"""A pull request's reviews and commits as the merge gate judges them (spec 055, spec 118)"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GivenReview:
    """A review as GitHub's REST API gives it"""

    state: str
    login: str
    bot: bool
    association: str
    body: str
    commit: str | None
    submitted: str | None


@dataclass(frozen=True, slots=True)
class PullCommit:
    """A commit of the pull request: the sessions its message names on `Shipmill-Session: <id>` lines of
    their own, in lowercase, and its parents' count"""

    sha: str
    sessions: frozenset[str]
    parents: int
