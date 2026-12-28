"""A pull request's head and what its checks say, as an operation reads them before it asks a question
there, beside `hub.py`"""

import datetime as dt
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.items.hub import Hub


@dataclass(frozen=True, slots=True, kw_only=True)
class HeadChecks:
    """How many of a head's checks ended each way, the newest run of each check alone. `failed` is every
    end the merge gate doesn't take, a cancelled run's too"""

    passed: int = 0
    skipped: int = 0
    neutral: int = 0
    pending: int = 0
    failed: int = 0

    @property
    def total(self) -> int:
        return self.passed + self.skipped + self.neutral + self.pending + self.failed


@dataclass(frozen=True, slots=True)
class PullHead:
    """A pull request's head, its full SHA, and its checks"""

    sha: str
    checks: HeadChecks

    @property
    def line(self) -> str:
        """The `CI on` line of a question asked at this head, once every check on it finished well"""
        found = self.checks
        if found.total == 0:
            return f"CI on {self.sha[:7]}: no checks ran"
        said = [f"{found.passed} check{'s' if found.passed != 1 else ''} green"]
        said += [f"{n} {word}" for n, word in ((found.skipped, "skipped"), (found.neutral, "neutral")) if n]
        return f"CI on {self.sha[:7]}: {', '.join(said)}"


class Heads(Hub, Protocol):
    def pull_head(self, number: int) -> PullHead: ...

    def pull_updated(self, number: int) -> dt.datetime:
        """When the pull request last changed: a push counts, so its head is there since then or longer"""
        ...
